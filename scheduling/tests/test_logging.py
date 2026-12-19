from datetime import time
from unittest.mock import patch

from django.test import TestCase
from rest_framework.exceptions import ValidationError

from scheduling.models import Appointment
from scheduling.services import (
    cancel_appointment,
    create_appointment,
    reschedule_appointment,
)
from scheduling.tests.factories import FakeData


class SchedulingLoggingTests(TestCase):
    def setUp(self):
        self.fake = FakeData()
        self.company = self.fake.company()
        self.customer = self.fake.user()
        self.barber = self.fake.barber(self.company)
        self.service = self.fake.service(self.company, duration_minutes=30)
        self.fake.assignment(self.barber, self.service)
        self.appointment_date = self.fake.future_date(days_ahead=2)
        self.fake.working_hour(
            self.company,
            appointment_date=self.appointment_date,
            start_time=time(9, 0),
            end_time=time(12, 0),
        )

    def test_conflict_detection_logs_warning_without_customer_pii(self):
        self.fake.appointment(
            self.company,
            self.customer,
            self.barber,
            self.service,
            self.appointment_date,
            start_time=time(9, 0),
            status=Appointment.Status.PENDING,
        )

        with self.assertLogs("scheduling.selectors", level="WARNING") as logs:
            with self.assertRaises(ValidationError):
                create_appointment(
                    self.company.slug,
                    self.customer,
                    {
                        "barber_id": self.barber.id,
                        "service_id": self.service.id,
                        "appointment_date": self.appointment_date,
                        "start_time": time(9, 15),
                    },
                )

        output = "\n".join(logs.output)
        self.assertIn("Scheduling conflict detected", output)
        self.assertIn(self.company.slug, output)
        self.assertNotIn(self.customer.email, output)

    @patch("scheduling.services.send_appointment_cancelled_email.delay")
    def test_cancel_and_reschedule_emit_operational_logs(self, cancel_email_mock):
        appointment = self.fake.appointment(
            self.company,
            self.customer,
            self.barber,
            self.service,
            self.appointment_date,
            start_time=time(9, 0),
            status=Appointment.Status.PENDING,
        )

        with self.assertLogs("scheduling.services", level="INFO") as logs:
            reschedule_appointment(
                appointment,
                {
                    "appointment_date": self.appointment_date,
                    "start_time": time(10, 0),
                },
            )
            cancel_appointment(appointment)

        output = "\n".join(logs.output)
        self.assertIn("Appointment rescheduled", output)
        self.assertIn("Appointment cancelled", output)
        cancel_email_mock.assert_called_once()
