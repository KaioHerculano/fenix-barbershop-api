from unittest.mock import MagicMock, patch

from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from payments.gateways.base import PaymentGatewayTransientError
from payments.models import Payment, PaymentWebhookEvent
from payments.services import create_payment_for_appointment
from payments.tests.factories import FakeData
from scheduling.models import Appointment


class PaymentAPITests(APITestCase):
    def setUp(self):
        self.fake = FakeData()
        self.company = self.fake.company()
        self.customer = self.fake.user()
        self.other_customer = self.fake.user()
        self.barber = self.fake.barber(self.company)
        self.service = self.fake.service(self.company)
        self.fake.assignment(self.barber, self.service)
        self.appointment = self.fake.appointment(
            self.company,
            self.customer,
            self.barber,
            self.service,
        )

    def create_url(self):
        return reverse("payment-create")

    def detail_url(self, payment):
        return reverse("payment-detail", kwargs={"payment_id": payment.id})

    def test_requires_authentication_to_create_payment(self):
        response = self.client.post(self.create_url(), {}, format="json")

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_authenticated_user_creates_payment(self):
        self.client.force_authenticate(user=self.customer)

        response = self.client.post(
            self.create_url(),
            {"appointment_id": str(self.appointment.id)},
            HTTP_IDEMPOTENCY_KEY="api-payment-key",
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["appointment_id"], str(self.appointment.id))
        self.assertEqual(response.data["amount"], "50.00")
        self.assertEqual(response.data["status"], Payment.Status.PENDING)
        self.assertEqual(response.data["payment_method"], Payment.Method.PIX)
        self.assertTrue(response.data["payment_code"])

    def test_repeated_create_returns_existing_payment(self):
        self.client.force_authenticate(user=self.customer)
        payload = {"appointment_id": str(self.appointment.id)}

        first_response = self.client.post(
            self.create_url(),
            payload,
            HTTP_IDEMPOTENCY_KEY="api-repeat-key",
            format="json",
        )
        second_response = self.client.post(
            self.create_url(),
            payload,
            HTTP_IDEMPOTENCY_KEY="api-repeat-key",
            format="json",
        )

        self.assertEqual(first_response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(second_response.status_code, status.HTTP_200_OK)
        self.assertEqual(second_response.data["id"], first_response.data["id"])

    def test_user_retrieves_own_payment(self):
        payment, _ = create_payment_for_appointment(
            self.customer,
            self.appointment.id,
            "api-detail-key",
        )
        self.client.force_authenticate(user=self.customer)

        response = self.client.get(self.detail_url(payment))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["id"], str(payment.id))

    def test_user_cannot_retrieve_other_customer_payment(self):
        payment, _ = create_payment_for_appointment(
            self.customer,
            self.appointment.id,
            "api-other-detail-key",
        )
        self.client.force_authenticate(user=self.other_customer)

        response = self.client.get(self.detail_url(payment))

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_public_webhook_confirms_payment(self):
        payment, _ = create_payment_for_appointment(
            self.customer,
            self.appointment.id,
            "api-webhook-key",
        )

        response = self.client.post(
            reverse("payment-webhook"),
            {
                "id": "api-event-1",
                "provider_payment_id": payment.provider_payment_id,
                "status": "paid",
                "type": "payment",
                "action": "payment.updated",
            },
            format="json",
        )

        payment.refresh_from_db()
        self.appointment.refresh_from_db()
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(payment.status, Payment.Status.PAID)
        self.assertEqual(self.appointment.status, Appointment.Status.CONFIRMED)

    def test_create_payment_rejects_cancelled_appointment_with_standard_error(self):
        self.appointment.status = Appointment.Status.CANCELLED
        self.appointment.save(update_fields=["status", "updated_at"])
        self.client.force_authenticate(user=self.customer)

        response = self.client.post(
            reverse("payment-create"),
            {"appointment_id": str(self.appointment.id)},
            HTTP_IDEMPOTENCY_KEY="api-cancelled-key",
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["error"]["code"], "validation_error")

    def test_repeated_public_webhook_is_idempotent(self):
        payment, _ = create_payment_for_appointment(
            self.customer,
            self.appointment.id,
            "api-webhook-repeat-key",
        )
        payload = {
            "id": "api-event-repeat-1",
            "provider_payment_id": payment.provider_payment_id,
            "status": "paid",
            "type": "payment",
            "action": "payment.updated",
        }

        first_response = self.client.post(
            reverse("payment-webhook"), payload, format="json"
        )
        second_response = self.client.post(
            reverse("payment-webhook"), payload, format="json"
        )

        self.assertEqual(first_response.status_code, status.HTTP_200_OK)
        self.assertEqual(second_response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            PaymentWebhookEvent.objects.filter(
                provider_event_id="api-event-repeat-1"
            ).count(),
            1,
        )

    def test_create_payment_returns_409_when_charge_is_already_in_progress(self):
        Payment.objects.create(
            user=self.customer,
            appointment=self.appointment,
            amount=self.service.price,
            status=Payment.Status.INITIATED,
            idempotency_key="api-in-progress-key",
            charge_attempt_started_at=timezone.now(),
        )
        self.client.force_authenticate(user=self.customer)

        response = self.client.post(
            reverse("payment-create"),
            {"appointment_id": str(self.appointment.id)},
            HTTP_IDEMPOTENCY_KEY="api-in-progress-key",
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(response.data["error"]["code"], "conflict")

    def test_create_payment_returns_502_on_transient_gateway_error(self):
        failing_gateway = MagicMock()
        failing_gateway.create_pix_charge.side_effect = PaymentGatewayTransientError()
        self.client.force_authenticate(user=self.customer)

        with patch(
            "payments.services.get_payment_gateway", return_value=failing_gateway
        ):
            response = self.client.post(
                reverse("payment-create"),
                {"appointment_id": str(self.appointment.id)},
                HTTP_IDEMPOTENCY_KEY="api-transient-502-key",
                format="json",
            )

        self.assertEqual(response.status_code, status.HTTP_502_BAD_GATEWAY)
        self.assertEqual(
            response.data["error"]["code"], "payment_gateway_unavailable"
        )
