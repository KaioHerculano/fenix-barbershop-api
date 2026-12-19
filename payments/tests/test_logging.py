from unittest.mock import patch

from django.http import Http404
from django.test import TestCase, override_settings
from rest_framework.exceptions import ValidationError

from payments.gateways.mercado_pago import MercadoPagoPaymentGateway
from payments.services import create_payment_for_appointment, process_payment_webhook
from payments.tests.factories import FakeData
from scheduling.models import Appointment


@override_settings(PAYMENT_GATEWAY="internal")
class PaymentLoggingTests(TestCase):
    def setUp(self):
        self.fake = FakeData()
        self.company = self.fake.company()
        self.customer = self.fake.user()
        self.barber = self.fake.barber(self.company)
        self.service = self.fake.service(self.company)
        self.fake.assignment(self.barber, self.service)
        self.appointment = self.fake.appointment(
            self.company,
            self.customer,
            self.barber,
            self.service,
            status=Appointment.Status.PENDING,
        )

    def test_payment_creation_and_idempotency_emit_safe_logs(self):
        with self.assertLogs("payments.services", level="INFO") as logs:
            payment, created = create_payment_for_appointment(
                self.customer,
                self.appointment.id,
                idempotency_key="idem-log-test",
            )
            reused, created_again = create_payment_for_appointment(
                self.customer,
                self.appointment.id,
                idempotency_key="idem-log-test",
            )

        self.assertTrue(created)
        self.assertFalse(created_again)
        self.assertEqual(payment.id, reused.id)
        output = "\n".join(logs.output)
        self.assertIn("Payment created", output)
        self.assertIn("Payment creation idempotent hit", output)
        self.assertNotIn(self.customer.email, output)

    @patch("payments.services.send_appointment_confirmation_email.delay")
    def test_webhook_confirmation_and_duplicate_event_are_logged(
        self, email_delay_mock
    ):
        payment, _ = create_payment_for_appointment(self.customer, self.appointment.id)
        payload = {
            "id": "evt-log-1",
            "provider_payment_id": payment.provider_payment_id,
            "status": "paid",
            "action": "payment.updated",
        }

        with self.assertLogs("payments.services", level="INFO") as logs:
            _, processed_first = process_payment_webhook(payload)
            _, processed_second = process_payment_webhook(payload)

        self.assertTrue(processed_first)
        self.assertFalse(processed_second)
        output = "\n".join(logs.output)
        self.assertIn("Payment webhook received", output)
        self.assertIn("Payment confirmed via webhook", output)
        self.assertIn("Payment webhook ignored as duplicate", output)
        self.assertIn("Appointment confirmed after payment", output)

    def test_unknown_payment_webhook_logs_warning_and_raises_404(self):
        payload = {
            "id": "evt-unknown-1",
            "provider_payment_id": "internal-does-not-exist",
            "status": "paid",
        }

        with self.assertLogs("payments.services", level="WARNING") as logs:
            with self.assertRaises(Http404):
                process_payment_webhook(payload)

        self.assertTrue(
            any(
                "Payment webhook references unknown payment" in entry
                for entry in logs.output
            )
        )

    @override_settings(DEBUG=False)
    def test_mercado_pago_invalid_signature_logs_warning_without_secret(self):
        gateway = MercadoPagoPaymentGateway(
            access_token="mp-secret-token",
            webhook_secret="mp-super-secret",
        )

        with self.assertLogs("payments.gateways.mercado_pago", level="WARNING") as logs:
            with self.assertRaises(ValidationError):
                gateway.validate_signature(
                    {
                        "x-signature": "ts=1700000000,v1=invalid-sig-value",
                        "x-request-id": "req-1",
                    },
                    "12345",
                )

        output = "\n".join(logs.output)
        self.assertIn("signature mismatch", output)
        self.assertNotIn("mp-super-secret", output)
        self.assertNotIn("mp-secret-token", output)
        self.assertNotIn("invalid-sig-value", output)
