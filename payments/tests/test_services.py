from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
from datetime import timezone as dt_timezone
from decimal import Decimal
from unittest.mock import MagicMock, patch

from django.db import connection, connections
from django.test import TestCase, TransactionTestCase
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from app.exceptions import ConflictError
from payments.gateways.base import (
    PaymentGatewayDefinitiveError,
    PaymentGatewayTransientError,
    PixChargeResult,
)
from payments.models import Payment, PaymentWebhookEvent
from payments.services import (
    PAYMENT_CHARGE_LEASE_SECONDS,
    apply_charge_result,
    create_payment_for_appointment,
    process_payment_webhook,
)
from payments.tests.factories import FakeData
from scheduling.models import Appointment


class PaymentServiceTests(TestCase):
    def setUp(self):
        self.fake = FakeData()
        self.company = self.fake.company()
        self.customer = self.fake.user()
        self.other_customer = self.fake.user()
        self.barber = self.fake.barber(self.company)
        self.service = self.fake.service(self.company, price=Decimal("75.90"))
        self.fake.assignment(self.barber, self.service)
        self.appointment = self.fake.appointment(
            self.company,
            self.customer,
            self.barber,
            self.service,
        )

    def test_creates_payment_using_service_price(self):
        payment, created = create_payment_for_appointment(
            self.customer,
            self.appointment.id,
            "payment-create-key",
        )

        self.assertTrue(created)
        self.assertEqual(payment.amount, Decimal("75.90"))
        self.assertEqual(payment.appointment, self.appointment)
        self.assertEqual(payment.provider, Payment.Provider.INTERNAL)
        self.assertEqual(payment.payment_method, Payment.Method.PIX)
        self.assertTrue(payment.provider_payment_id.startswith("internal-"))
        self.assertTrue(payment.payment_code)

    def test_returns_same_payment_for_same_idempotency_key(self):
        first_payment, first_created = create_payment_for_appointment(
            self.customer,
            self.appointment.id,
            "payment-same-key",
        )
        second_payment, second_created = create_payment_for_appointment(
            self.customer,
            self.appointment.id,
            "payment-same-key",
        )

        self.assertTrue(first_created)
        self.assertFalse(second_created)
        self.assertEqual(second_payment.id, first_payment.id)
        self.assertEqual(Payment.objects.count(), 1)

    def test_returns_existing_pending_payment_for_same_appointment(self):
        first_payment, first_created = create_payment_for_appointment(
            self.customer,
            self.appointment.id,
            "payment-first-key",
        )
        second_payment, second_created = create_payment_for_appointment(
            self.customer,
            self.appointment.id,
            "payment-second-key",
        )

        self.assertTrue(first_created)
        self.assertFalse(second_created)
        self.assertEqual(second_payment.id, first_payment.id)
        self.assertEqual(Payment.objects.count(), 1)

    def test_rejects_idempotency_key_from_other_user(self):
        create_payment_for_appointment(
            self.customer,
            self.appointment.id,
            "payment-private-key",
        )

        with self.assertRaises(ValidationError):
            create_payment_for_appointment(
                self.other_customer,
                self.appointment.id,
                "payment-private-key",
            )

    def test_rejects_cancelled_appointment(self):
        appointment = self.fake.appointment(
            self.company,
            self.customer,
            self.barber,
            self.service,
            status=Appointment.Status.CANCELLED,
        )

        with self.assertRaises(ValidationError):
            create_payment_for_appointment(
                self.customer,
                appointment.id,
                "payment-cancelled-appointment",
            )

    def test_rejects_completed_appointment(self):
        appointment = self.fake.appointment(
            self.company,
            self.customer,
            self.barber,
            self.service,
            status=Appointment.Status.COMPLETED,
        )

        with self.assertRaises(ValidationError):
            create_payment_for_appointment(
                self.customer,
                appointment.id,
                "payment-completed-appointment",
            )

    def test_rejects_appointment_with_paid_payment(self):
        Payment.objects.create(
            user=self.customer,
            appointment=self.appointment,
            amount=self.service.price,
            status=Payment.Status.PAID,
            idempotency_key="payment-paid-key",
            paid_at=timezone.now(),
        )

        with self.assertRaises(ValidationError):
            create_payment_for_appointment(
                self.customer,
                self.appointment.id,
                "payment-after-paid-key",
            )

    @patch("payments.services.send_appointment_confirmation_email.delay")
    def test_processes_paid_webhook_once_and_confirms_appointment(
        self,
        confirmation_email_delay_mock,
    ):
        self.appointment.status = Appointment.Status.PENDING
        self.appointment.save(update_fields=["status", "updated_at"])
        payment, _ = create_payment_for_appointment(
            self.customer,
            self.appointment.id,
            "payment-webhook-key",
        )

        with timezone.override("America/Sao_Paulo"):
            started_at = timezone.now()
            with self.captureOnCommitCallbacks(execute=True):
                event, processed = process_payment_webhook(
                    {
                        "id": "event-1",
                        "provider_payment_id": payment.provider_payment_id,
                        "status": "paid",
                        "type": "payment",
                        "action": "payment.updated",
                    },
                    provider=Payment.Provider.INTERNAL,
                )
            finished_at = timezone.now()

        event.refresh_from_db()
        payment.refresh_from_db()
        self.appointment.refresh_from_db()
        self.assertTrue(processed)
        self.assertIsNotNone(event.processed_at)
        self.assertTrue(timezone.is_aware(event.processed_at))
        self.assertGreaterEqual(event.processed_at, started_at)
        self.assertLessEqual(event.processed_at, finished_at)
        self.assertEqual(payment.status, Payment.Status.PAID)
        self.assertIsNotNone(payment.paid_at)
        self.assertGreaterEqual(payment.paid_at, started_at)
        self.assertLessEqual(payment.paid_at, finished_at)
        self.assertEqual(self.appointment.status, Appointment.Status.CONFIRMED)
        confirmation_email_delay_mock.assert_called_once_with(str(self.appointment.id))

    @patch("payments.services.send_appointment_confirmation_email.delay")
    def test_processes_paid_webhook_across_utc_and_local_date_boundary(
        self,
        confirmation_email_delay_mock,
    ):
        self.appointment.status = Appointment.Status.PENDING
        self.appointment.save(update_fields=["status", "updated_at"])
        payment, _ = create_payment_for_appointment(
            self.customer,
            self.appointment.id,
            "payment-webhook-tz-boundary-key",
        )
        fixed_now = datetime(2026, 12, 20, 1, 20, 4, tzinfo=dt_timezone.utc)

        with (
            timezone.override("America/Sao_Paulo"),
            patch("payments.services.timezone.now", return_value=fixed_now),
            self.captureOnCommitCallbacks(execute=True),
        ):
            event, processed = process_payment_webhook(
                {
                    "id": "event-tz-boundary",
                    "provider_payment_id": payment.provider_payment_id,
                    "status": "paid",
                    "type": "payment",
                    "action": "payment.updated",
                },
                provider=Payment.Provider.INTERNAL,
            )
            local_processed_date = timezone.localdate(event.processed_at)

        event.refresh_from_db()
        payment.refresh_from_db()
        self.appointment.refresh_from_db()
        self.assertTrue(processed)
        self.assertEqual(event.processed_at, fixed_now)
        self.assertEqual(local_processed_date, date(2026, 12, 19))
        self.assertEqual(payment.status, Payment.Status.PAID)
        self.assertEqual(payment.paid_at, fixed_now)
        self.assertEqual(self.appointment.status, Appointment.Status.CONFIRMED)
        confirmation_email_delay_mock.assert_called_once_with(str(self.appointment.id))

    def test_ignores_repeated_webhook_event(self):
        payment, _ = create_payment_for_appointment(
            self.customer,
            self.appointment.id,
            "payment-duplicated-webhook-key",
        )
        payload = {
            "id": "event-duplicated",
            "provider_payment_id": payment.provider_payment_id,
            "status": "paid",
            "type": "payment",
            "action": "payment.updated",
        }

        process_payment_webhook(payload, provider=Payment.Provider.INTERNAL)
        event, processed = process_payment_webhook(
            payload,
            provider=Payment.Provider.INTERNAL,
        )

        self.assertFalse(processed)
        self.assertEqual(PaymentWebhookEvent.objects.count(), 1)
        self.assertIsNotNone(event.processed_at)

    def test_paid_webhook_does_not_confirm_cancelled_payment(self):
        payment, _ = create_payment_for_appointment(
            self.customer,
            self.appointment.id,
            "payment-cancelled-webhook-key",
        )
        payment.status = Payment.Status.CANCELLED
        payment.save(update_fields=["status", "updated_at"])
        self.appointment.status = Appointment.Status.CANCELLED
        self.appointment.save(update_fields=["status", "updated_at"])

        event, processed = process_payment_webhook(
            {
                "id": "event-after-local-cancel",
                "provider_payment_id": payment.provider_payment_id,
                "status": "paid",
                "type": "payment",
                "action": "payment.updated",
            },
            provider=Payment.Provider.INTERNAL,
        )

        payment.refresh_from_db()
        self.appointment.refresh_from_db()
        self.assertTrue(processed)
        self.assertIsNotNone(event.processed_at)
        self.assertEqual(payment.status, Payment.Status.CANCELLED)
        self.assertIsNone(payment.paid_at)
        self.assertEqual(self.appointment.status, Appointment.Status.CANCELLED)

    def test_rejects_idempotency_key_for_different_appointment(self):
        other_appointment = self.fake.appointment(
            self.company,
            self.customer,
            self.barber,
            self.service,
        )
        create_payment_for_appointment(
            self.customer,
            self.appointment.id,
            "payment-reused-other-appointment",
        )

        with self.assertRaises(ValidationError) as ctx:
            create_payment_for_appointment(
                self.customer,
                other_appointment.id,
                "payment-reused-other-appointment",
            )
        self.assertIn("idempotency_key", ctx.exception.detail)

    def test_transient_gateway_error_keeps_initiated_and_reuses_idempotency_key(self):
        seen_keys = []
        calls = {"count": 0}

        def fake_create_pix_charge(charge_request):
            seen_keys.append(charge_request.idempotency_key)
            calls["count"] += 1
            if calls["count"] == 1:
                raise PaymentGatewayTransientError()
            return PixChargeResult(
                provider=Payment.Provider.MERCADO_PAGO,
                provider_payment_id="mp-recovered-1",
                status="pending",
                payment_method=Payment.Method.PIX,
                payment_code="pix-recovered-code",
            )

        fake_gateway = MagicMock()
        fake_gateway.create_pix_charge.side_effect = fake_create_pix_charge

        with patch("payments.services.get_payment_gateway", return_value=fake_gateway):
            with self.assertRaises(PaymentGatewayTransientError):
                create_payment_for_appointment(
                    self.customer,
                    self.appointment.id,
                    "payment-transient-key",
                )

            payment = Payment.objects.get(appointment=self.appointment)
            self.assertEqual(payment.status, Payment.Status.INITIATED)
            self.assertEqual(payment.idempotency_key, "payment-transient-key")

            # While lease is active, retry must fail with ConflictError without calling gateway
            with self.assertRaises(ConflictError):
                create_payment_for_appointment(
                    self.customer,
                    self.appointment.id,
                    "different-retry-key",
                )
            self.assertEqual(calls["count"], 1)

            # Once lease expires, retry reuses original payment.idempotency_key
            Payment.objects.filter(id=payment.id).update(
                charge_attempt_started_at=timezone.now()
                - timedelta(seconds=PAYMENT_CHARGE_LEASE_SECONDS + 5)
            )
            recovered, created = create_payment_for_appointment(
                self.customer,
                self.appointment.id,
                "different-retry-key",
            )

        self.assertFalse(created)
        self.assertEqual(recovered.id, payment.id)
        self.assertEqual(recovered.status, Payment.Status.PENDING)
        self.assertEqual(recovered.provider_payment_id, "mp-recovered-1")
        self.assertEqual(seen_keys, ["payment-transient-key", "payment-transient-key"])

    def test_definitive_gateway_error_marks_failed_and_allows_retry(self):
        failing_gateway = MagicMock()
        failing_gateway.create_pix_charge.side_effect = PaymentGatewayDefinitiveError(
            {"provider": "Invalid payer"}
        )

        with patch(
            "payments.services.get_payment_gateway", return_value=failing_gateway
        ):
            with self.assertRaises(PaymentGatewayDefinitiveError):
                create_payment_for_appointment(
                    self.customer,
                    self.appointment.id,
                    "payment-definitive-fail-key",
                )

        failed = Payment.objects.get(idempotency_key="payment-definitive-fail-key")
        self.assertEqual(failed.status, Payment.Status.FAILED)
        self.assertIsNone(failed.charge_attempt_started_at)

        retried, created = create_payment_for_appointment(
            self.customer,
            self.appointment.id,
            "payment-retry-after-fail-key",
        )
        self.assertTrue(created)
        self.assertNotEqual(retried.id, failed.id)
        self.assertEqual(retried.status, Payment.Status.PENDING)

    def test_savepoint_recovers_from_integrity_error_without_aborting_transaction(self):
        from payments.services import _reserve_or_acquire_payment

        existing = Payment.objects.create(
            user=self.customer,
            appointment=self.appointment,
            amount=self.service.price,
            status=Payment.Status.PENDING,
            provider=Payment.Provider.INTERNAL,
            provider_payment_id="internal-existing",
            idempotency_key="existing-savepoint-key",
        )

        def fail_create_via_real_db_constraint(**kwargs):
            with connection.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO payments_payment "
                    "(id, user_id, appointment_id, amount, status, provider, "
                    "provider_payment_id, idempotency_key, payment_method, "
                    "checkout_url, payment_code, qr_code_base64, provider_payload, "
                    "created_at, updated_at) VALUES "
                    "(gen_random_uuid(), %s, %s, %s, %s, %s, '', %s, 'pix', "
                    "'', '', '', '{}'::jsonb, NOW(), NOW())",
                    [
                        self.customer.id,
                        self.appointment.id,
                        self.service.price,
                        Payment.Status.INITIATED,
                        Payment.Provider.INTERNAL,
                        "dup-real-constraint-key",
                    ],
                )

        first_calls = {"count": 0}
        real_qs_first = type(Payment.objects.all()).first

        def patched_qs_first(qs):
            if qs.model is Payment:
                first_calls["count"] += 1
                # 1st call: idempotency_key lookup; 2nd call: existing_active_payment
                # Force miss on 2nd call so create() hits the real PG unique constraint.
                if first_calls["count"] == 2:
                    return None
            return real_qs_first(qs)

        with patch.object(type(Payment.objects.all()), "first", patched_qs_first):
            with patch(
                "payments.services.Payment.objects.create",
                side_effect=fail_create_via_real_db_constraint,
            ):
                reserved, created, needs_charge = _reserve_or_acquire_payment(
                    self.customer,
                    self.appointment.id,
                    "new-savepoint-key",
                )

        self.assertFalse(created)
        self.assertFalse(needs_charge)
        self.assertEqual(reserved.id, existing.id)

    def test_webhook_for_initiated_payment_uses_external_reference_and_never_regresses(
        self,
    ):
        payment = Payment.objects.create(
            user=self.customer,
            appointment=self.appointment,
            amount=self.service.price,
            status=Payment.Status.INITIATED,
            provider=Payment.Provider.INTERNAL,
            provider_payment_id="",
            idempotency_key="payment-initiated-race-key",
            charge_attempt_started_at=timezone.now(),
        )

        event, processed = process_payment_webhook(
            {
                "id": "evt-race-1",
                "provider_payment_id": "internal-race-999",
                "external_reference": str(payment.id),
                "status": "paid",
                "type": "payment",
                "action": "payment.updated",
            },
            provider=Payment.Provider.INTERNAL,
        )

        self.assertTrue(processed)
        self.assertIsNotNone(event.processed_at)
        payment.refresh_from_db()
        self.appointment.refresh_from_db()
        self.assertEqual(payment.status, Payment.Status.PAID)
        self.assertEqual(payment.provider_payment_id, "internal-race-999")
        self.assertEqual(self.appointment.status, Appointment.Status.CONFIRMED)

        # Late transaction 2 must NEVER regress PAID back to PENDING
        updated = apply_charge_result(
            payment,
            PixChargeResult(
                provider=Payment.Provider.INTERNAL,
                provider_payment_id="internal-race-999",
                status="pending",
                payment_method=Payment.Method.PIX,
                payment_code="late-pix-code",
                qr_code_base64="late-qr",
            ),
        )
        self.assertEqual(updated.status, Payment.Status.PAID)
        self.assertEqual(updated.payment_code, "late-pix-code")
        self.assertEqual(updated.qr_code_base64, "late-qr")


class PaymentConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.fake = FakeData()
        self.company = self.fake.company()
        self.customer = self.fake.user()
        self.barber = self.fake.barber(self.company)
        self.service = self.fake.service(self.company, price=Decimal("60.00"))
        self.fake.assignment(self.barber, self.service)
        self.appointment = self.fake.appointment(
            self.company,
            self.customer,
            self.barber,
            self.service,
        )

    def test_concurrent_create_calls_hit_gateway_only_once(self):
        gateway_calls = 0

        def fake_create_pix_charge(charge_request):
            nonlocal gateway_calls
            gateway_calls += 1
            return PixChargeResult(
                provider=Payment.Provider.INTERNAL,
                provider_payment_id=f"internal-{charge_request.payment_id}",
                status="pending",
                payment_method=Payment.Method.PIX,
                payment_code="concurrent-pix-code",
            )

        fake_gateway = MagicMock()
        fake_gateway.create_pix_charge.side_effect = fake_create_pix_charge

        def worker(_):
            try:
                return create_payment_for_appointment(
                    self.customer,
                    self.appointment.id,
                    None,
                )
            except ConflictError:
                return "conflict"
            finally:
                connections.close_all()

        with patch("payments.services.get_payment_gateway", return_value=fake_gateway):
            with ThreadPoolExecutor(max_workers=4) as executor:
                results = list(executor.map(worker, range(4)))

        self.assertEqual(Payment.objects.filter(appointment=self.appointment).count(), 1)
        self.assertEqual(gateway_calls, 1)
        created_count = sum(
            1 for item in results if isinstance(item, tuple) and item[1] is True
        )
        self.assertEqual(created_count, 1)

    def test_gateway_charge_runs_outside_atomic_transaction(self):
        in_atomic_flags = []

        def fake_create_pix_charge(charge_request):
            in_atomic_flags.append(connection.in_atomic_block)
            return PixChargeResult(
                provider=Payment.Provider.INTERNAL,
                provider_payment_id=f"internal-{charge_request.payment_id}",
                status="pending",
                payment_method=Payment.Method.PIX,
                payment_code="pix-code",
            )

        fake_gateway = MagicMock()
        fake_gateway.create_pix_charge.side_effect = fake_create_pix_charge

        with patch("payments.services.get_payment_gateway", return_value=fake_gateway):
            payment, created = create_payment_for_appointment(
                self.customer,
                self.appointment.id,
                "payment-outside-tx-key",
            )

        self.assertTrue(created)
        self.assertEqual(payment.status, Payment.Status.PENDING)
        self.assertEqual(in_atomic_flags, [False])
