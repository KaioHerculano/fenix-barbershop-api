from unittest.mock import patch

from django.test import TestCase

from notifications.tasks import (
    send_appointment_cancelled_email,
    send_appointment_confirmation_email,
    send_password_reset_email,
    send_staff_invitation_email,
    send_welcome_email,
)
from notifications.tests.factories import FakeData


class NotificationTaskTests(TestCase):
    def setUp(self):
        self.fake = FakeData()

    @patch("notifications.tasks.send_email")
    def test_send_welcome_email_task(self, send_email_mock):
        user = self.fake.user()

        send_welcome_email.run(str(user.id))

        send_email_mock.assert_called_once()

    @patch("notifications.tasks.send_email")
    def test_send_password_reset_email_task(self, send_email_mock):
        user = self.fake.user()

        send_password_reset_email.run(str(user.id), "uid", "token")

        send_email_mock.assert_called_once()

    @patch("notifications.tasks.send_email")
    def test_send_appointment_confirmation_task(self, send_email_mock):
        appointment = self.fake.appointment()

        send_appointment_confirmation_email.run(str(appointment.id))

        send_email_mock.assert_called_once()

    @patch("notifications.tasks.send_email")
    def test_send_appointment_cancelled_task(self, send_email_mock):
        appointment = self.fake.appointment()

        send_appointment_cancelled_email.run(str(appointment.id))

        send_email_mock.assert_called_once()

    @patch("notifications.tasks.send_email")
    def test_send_staff_invitation_task(self, send_email_mock):
        invitation, token = self.fake.invitation()

        send_staff_invitation_email.run(str(invitation.id), token)

        send_email_mock.assert_called_once()

    @patch("notifications.tasks.send_email", return_value={"id": "email-123"})
    def test_password_reset_task_logs_without_exposing_uid_or_token(
        self, send_email_mock
    ):
        user = self.fake.user()

        with self.assertLogs("notifications.tasks", level="INFO") as logs:
            send_password_reset_email.run(
                str(user.id), "secret-uid-value", "secret-reset-token"
            )

        output = "\n".join(logs.output)
        self.assertIn("Notification task started", output)
        self.assertIn("Notification task completed", output)
        self.assertNotIn("secret-uid-value", output)
        self.assertNotIn("secret-reset-token", output)
        send_email_mock.assert_called_once()

    @patch(
        "notifications.tasks.send_email",
        return_value={"sent": False, "reason": "missing_api_key"},
    )
    def test_task_logs_warning_when_delivery_does_not_happen(self, send_email_mock):
        user = self.fake.user()

        with self.assertLogs("notifications.tasks", level="WARNING") as logs:
            result = send_welcome_email.run(str(user.id))

        self.assertEqual(result["reason"], "missing_api_key")
        self.assertTrue(
            any(
                "Notification task finished without delivery" in entry
                for entry in logs.output
            )
        )

    @patch("notifications.tasks.send_email", side_effect=RuntimeError("smtp crash"))
    def test_task_logs_exception_and_reraises_on_unexpected_failure(
        self, send_email_mock
    ):
        user = self.fake.user()

        with self.assertLogs("notifications.tasks", level="ERROR") as logs:
            with self.assertRaises(RuntimeError):
                send_welcome_email.run(str(user.id))

        self.assertTrue(
            any("Notification task failed" in entry for entry in logs.output)
        )
