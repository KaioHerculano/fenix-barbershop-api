import logging

from celery import shared_task

from accounts.models import User
from company.models import StaffInvitation
from notifications import emails
from notifications.services import send_email
from scheduling.models import Appointment

logger = logging.getLogger(__name__)


def _execute_notification_task(task, resource_name, resource_id, build_message):
    task_id = getattr(getattr(task, "request", None), "id", None)
    logger.info(
        "Notification task started: task=%s task_id=%s %s=%s",
        task.name,
        task_id,
        resource_name,
        resource_id,
    )
    try:
        result = send_email(build_message())
    except Exception:
        logger.exception(
            "Notification task failed: task=%s task_id=%s %s=%s",
            task.name,
            task_id,
            resource_name,
            resource_id,
        )
        raise

    if isinstance(result, dict) and result.get("sent") is False:
        logger.warning(
            "Notification task finished without delivery: task=%s task_id=%s %s=%s reason=%s",
            task.name,
            task_id,
            resource_name,
            resource_id,
            result.get("reason"),
        )
    else:
        logger.info(
            "Notification task completed: task=%s task_id=%s %s=%s",
            task.name,
            task_id,
            resource_name,
            resource_id,
        )
    return result


@shared_task(bind=True, max_retries=3)
def send_welcome_email(self, user_id):
    return _execute_notification_task(
        self,
        "user_id",
        user_id,
        lambda: emails.welcome_email(User.objects.get(id=user_id)),
    )


@shared_task(bind=True, max_retries=3)
def send_password_reset_email(self, user_id, uid, token):
    return _execute_notification_task(
        self,
        "user_id",
        user_id,
        lambda: emails.password_reset_email(User.objects.get(id=user_id), uid, token),
    )


@shared_task(bind=True, max_retries=3)
def send_appointment_confirmation_email(self, appointment_id):
    return _execute_notification_task(
        self,
        "appointment_id",
        appointment_id,
        lambda: emails.appointment_confirmation_email(
            Appointment.objects.select_related(
                "customer", "barber__user", "service", "company"
            ).get(id=appointment_id)
        ),
    )


@shared_task(bind=True, max_retries=3)
def send_appointment_cancelled_email(self, appointment_id):
    return _execute_notification_task(
        self,
        "appointment_id",
        appointment_id,
        lambda: emails.appointment_cancelled_email(
            Appointment.objects.select_related(
                "customer", "barber__user", "service", "company"
            ).get(id=appointment_id)
        ),
    )


@shared_task(bind=True, max_retries=3)
def send_staff_invitation_email(self, invitation_id, token):
    return _execute_notification_task(
        self,
        "invitation_id",
        invitation_id,
        lambda: emails.staff_invitation_email(
            StaffInvitation.objects.select_related("company", "invited_by").get(
                id=invitation_id
            ),
            token,
        ),
    )
