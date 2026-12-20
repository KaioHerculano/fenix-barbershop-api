import logging

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from accounts.models import User
from company.models import CompanyEmployee
from notifications.tasks import send_appointment_cancelled_email
from scheduling.models import Appointment
from scheduling.selectors import (
    get_active_barber,
    get_active_company,
    get_active_service,
    validate_available_slot,
)

logger = logging.getLogger(__name__)


def create_appointment(company_slug, customer, data):
    with transaction.atomic():
        company = get_active_company(company_slug)
        service = get_active_service(company, data["service_id"])
        barber = CompanyEmployee.objects.select_for_update().get(
            id=get_active_barber(company, data["barber_id"]).id
        )
        end_time = validate_available_slot(
            company,
            barber,
            service,
            data["appointment_date"],
            data["start_time"],
        )
        appointment = Appointment.objects.create(
            company=company,
            customer=customer,
            barber=barber,
            service=service,
            appointment_date=data["appointment_date"],
            start_time=data["start_time"],
            end_time=end_time,
            status=Appointment.Status.PENDING,
            notes=data.get("notes", ""),
        )
        logger.info(
            "Appointment created: appointment_id=%s company_slug=%s barber_id=%s service_id=%s date=%s start_time=%s",
            appointment.id,
            company.slug,
            barber.id,
            service.id,
            appointment.appointment_date,
            appointment.start_time,
        )
        return appointment


def cancel_appointment(appointment):
    if appointment.status == Appointment.Status.CANCELLED:
        logger.warning(
            "Appointment cancellation rejected: appointment_id=%s status=%s",
            appointment.id,
            appointment.status,
        )
        raise ValidationError({"status": "Agendamento já está cancelado."})
    if appointment.status == Appointment.Status.COMPLETED:
        logger.warning(
            "Appointment cancellation rejected: appointment_id=%s status=%s",
            appointment.id,
            appointment.status,
        )
        raise ValidationError(
            {"status": "Agendamento concluído não pode ser cancelado."}
        )
    if appointment.status == Appointment.Status.EXPIRED:
        logger.warning(
            "Appointment cancellation rejected: appointment_id=%s status=%s",
            appointment.id,
            appointment.status,
        )
        raise ValidationError(
            {"status": "Agendamento expirado não pode ser cancelado."}
        )

    appointment.status = Appointment.Status.CANCELLED
    appointment.cancelled_at = timezone.now()
    appointment.save(update_fields=["status", "cancelled_at", "updated_at"])

    from payments.services import cancel_pending_payments_for_appointment

    cancelled_payments = cancel_pending_payments_for_appointment(appointment)
    logger.info(
        "Appointment cancelled: appointment_id=%s company_slug=%s cancelled_payments=%s",
        appointment.id,
        appointment.company.slug,
        cancelled_payments,
    )
    send_appointment_cancelled_email.delay(str(appointment.id))
    return appointment


def reschedule_appointment(appointment, data):
    if appointment.status == Appointment.Status.CANCELLED:
        logger.warning(
            "Appointment reschedule rejected: appointment_id=%s status=%s",
            appointment.id,
            appointment.status,
        )
        raise ValidationError(
            {"status": "Agendamento cancelado não pode ser reagendado."}
        )
    if appointment.status == Appointment.Status.COMPLETED:
        logger.warning(
            "Appointment reschedule rejected: appointment_id=%s status=%s",
            appointment.id,
            appointment.status,
        )
        raise ValidationError(
            {"status": "Agendamento concluído não pode ser reagendado."}
        )
    if appointment.status == Appointment.Status.EXPIRED:
        logger.warning(
            "Appointment reschedule rejected: appointment_id=%s status=%s",
            appointment.id,
            appointment.status,
        )
        raise ValidationError(
            {"status": "Agendamento expirado não pode ser reagendado."}
        )

    with transaction.atomic():
        barber = CompanyEmployee.objects.select_for_update().get(
            id=appointment.barber_id
        )
        Appointment.objects.select_for_update().filter(id=appointment.id).exists()
        original_status = appointment.status
        appointment.status = Appointment.Status.CANCELLED
        appointment.save(update_fields=["status", "updated_at"])
        try:
            end_time = validate_available_slot(
                appointment.company,
                barber,
                appointment.service,
                data["appointment_date"],
                data["start_time"],
            )
        except Exception:
            appointment.status = original_status
            appointment.save(update_fields=["status", "updated_at"])
            logger.warning(
                "Appointment reschedule failed: appointment_id=%s company_slug=%s date=%s start_time=%s",
                appointment.id,
                appointment.company.slug,
                data["appointment_date"],
                data["start_time"],
            )
            raise

        appointment.appointment_date = data["appointment_date"]
        appointment.start_time = data["start_time"]
        appointment.end_time = end_time
        appointment.status = original_status
        appointment.save(
            update_fields=[
                "appointment_date",
                "start_time",
                "end_time",
                "status",
                "updated_at",
            ]
        )
        logger.info(
            "Appointment rescheduled: appointment_id=%s company_slug=%s date=%s start_time=%s end_time=%s",
            appointment.id,
            appointment.company.slug,
            appointment.appointment_date,
            appointment.start_time,
            appointment.end_time,
        )
        return appointment


def user_can_complete_appointment(user, appointment):
    return (
        CompanyEmployee.objects.filter(
            user=user,
            company=appointment.company,
            is_active=True,
        )
        .filter(
            role=User.Role.OWNER,
        )
        .exists()
        or CompanyEmployee.objects.filter(
            user=user,
            id=appointment.barber_id,
            company=appointment.company,
            role=User.Role.BARBER,
            is_active=True,
        ).exists()
    )


def complete_appointment(company_slug, appointment_id, user):
    with transaction.atomic():
        appointment = get_object_or_404(
            Appointment.objects.select_for_update().select_related(
                "company", "customer", "service", "barber__user"
            ),
            id=appointment_id,
            company__slug=company_slug,
            company__is_active=True,
        )

        if not user_can_complete_appointment(user, appointment):
            logger.warning(
                "Appointment completion denied: appointment_id=%s company_slug=%s user_id=%s",
                appointment.id,
                company_slug,
                user.id,
            )
            raise PermissionDenied("Usuario nao pode concluir este agendamento.")
        return complete_appointment_record(appointment)


def complete_appointment_record(appointment):
    if appointment.status == Appointment.Status.COMPLETED:
        logger.warning(
            "Appointment completion rejected: appointment_id=%s status=%s",
            appointment.id,
            appointment.status,
        )
        raise ValidationError({"status": "Agendamento ja esta concluido."})
    if appointment.status == Appointment.Status.CANCELLED:
        logger.warning(
            "Appointment completion rejected: appointment_id=%s status=%s",
            appointment.id,
            appointment.status,
        )
        raise ValidationError(
            {"status": "Agendamento cancelado nao pode ser concluido."}
        )
    if appointment.status == Appointment.Status.EXPIRED:
        logger.warning(
            "Appointment completion rejected: appointment_id=%s status=%s",
            appointment.id,
            appointment.status,
        )
        raise ValidationError(
            {"status": "Agendamento expirado nao pode ser concluido."}
        )

    appointment.status = Appointment.Status.COMPLETED
    appointment.completed_at = timezone.now()
    appointment.save(update_fields=["status", "completed_at", "updated_at"])

    from loyalty.services import award_points_for_completed_appointment

    award_points_for_completed_appointment(appointment)
    logger.info(
        "Appointment completed: appointment_id=%s company_slug=%s",
        appointment.id,
        appointment.company.slug,
    )
    return appointment
