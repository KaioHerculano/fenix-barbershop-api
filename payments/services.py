import logging
from uuid import uuid4

from django.conf import settings
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from notifications.tasks import send_appointment_confirmation_email
from payments.gateways import get_payment_gateway
from payments.gateways.base import PixChargeRequest
from payments.models import Payment, PaymentWebhookEvent
from scheduling.models import Appointment

logger = logging.getLogger(__name__)


def build_payment_idempotency_key():
    return f"payment-create-{uuid4()}"


def build_payment_notification_url():
    if not settings.PAYMENT_WEBHOOK_BASE_URL:
        return ""
    return (
        f"{settings.PAYMENT_WEBHOOK_BASE_URL.rstrip('/')}{reverse('payment-webhook')}"
    )


def validate_appointment_payable(appointment):
    if appointment.status == Appointment.Status.CANCELLED:
        logger.warning(
            "Payment creation rejected for cancelled appointment: appointment_id=%s",
            appointment.id,
        )
        raise ValidationError(
            {"appointment": "Agendamento cancelado nao pode ser pago."}
        )
    if appointment.status == Appointment.Status.COMPLETED:
        logger.warning(
            "Payment creation rejected for completed appointment: appointment_id=%s",
            appointment.id,
        )
        raise ValidationError(
            {"appointment": "Agendamento concluido nao pode ser pago."}
        )
    if appointment.status == Appointment.Status.EXPIRED:
        logger.warning(
            "Payment creation rejected for expired appointment: appointment_id=%s",
            appointment.id,
        )
        raise ValidationError(
            {"appointment": "Agendamento expirado nao pode ser pago."}
        )


def get_existing_payment_for_idempotency_key(user, idempotency_key):
    if not idempotency_key:
        return None

    payment = (
        Payment.objects.filter(idempotency_key=idempotency_key)
        .select_related("appointment", "appointment__service", "appointment__company")
        .first()
    )
    if not payment:
        return None
    if payment.user_id != user.id:
        logger.warning(
            "Payment idempotency_key rejected due to owner mismatch: user_id=%s payment_id=%s",
            user.id,
            payment.id,
        )
        raise ValidationError({"idempotency_key": "Chave de idempotencia invalida."})
    return payment


def create_payment_for_appointment(user, appointment_id, idempotency_key=None):
    with transaction.atomic():
        payment = get_existing_payment_for_idempotency_key(user, idempotency_key)
        if payment:
            logger.info(
                "Payment creation idempotent hit: payment_id=%s appointment_id=%s user_id=%s",
                payment.id,
                payment.appointment_id,
                user.id,
            )
            return payment, False

        appointment = get_object_or_404(
            Appointment.objects.select_for_update().select_related(
                "company",
                "service",
                "customer",
            ),
            id=appointment_id,
            customer=user,
            company__is_active=True,
        )
        validate_appointment_payable(appointment)

        existing_pending_payment = (
            Payment.objects.select_for_update()
            .filter(
                appointment=appointment,
                status=Payment.Status.PENDING,
            )
            .select_related(
                "appointment", "appointment__service", "appointment__company"
            )
            .first()
        )
        if existing_pending_payment:
            logger.info(
                "Payment creation reused existing pending payment: payment_id=%s appointment_id=%s",
                existing_pending_payment.id,
                appointment.id,
            )
            ensure_payment_charge(existing_pending_payment)
            return existing_pending_payment, False

        if Payment.objects.filter(
            appointment=appointment,
            status=Payment.Status.PAID,
        ).exists():
            logger.warning(
                "Payment creation rejected because appointment is already paid: appointment_id=%s",
                appointment.id,
            )
            raise ValidationError(
                {"appointment": "Agendamento ja possui pagamento pago."}
            )

        try:
            payment = Payment.objects.create(
                user=user,
                appointment=appointment,
                amount=appointment.service.price,
                idempotency_key=idempotency_key or build_payment_idempotency_key(),
            )
            ensure_payment_charge(payment)
            logger.info(
                "Payment created: payment_id=%s appointment_id=%s provider=%s status=%s",
                payment.id,
                appointment.id,
                payment.provider,
                payment.status,
            )
            return payment, True
        except IntegrityError:
            payment = (
                Payment.objects.filter(
                    appointment=appointment,
                    status=Payment.Status.PENDING,
                )
                .select_related(
                    "appointment", "appointment__service", "appointment__company"
                )
                .first()
            )
            if payment:
                logger.warning(
                    "Payment creation hit IntegrityError; reusing pending payment: payment_id=%s appointment_id=%s",
                    payment.id,
                    appointment.id,
                )
                ensure_payment_charge(payment)
                return payment, False
            logger.exception(
                "Payment creation failed with IntegrityError: appointment_id=%s",
                appointment.id,
            )
            raise


def ensure_payment_charge(payment):
    if payment.provider_payment_id:
        return payment

    try:
        charge_result = get_payment_gateway().create_pix_charge(
            PixChargeRequest(
                payment_id=str(payment.id),
                idempotency_key=payment.idempotency_key,
                amount=payment.amount,
                description=payment.appointment.service.name,
                payer_email=payment.user.email,
                notification_url=build_payment_notification_url(),
            )
        )
    except Exception:
        logger.exception(
            "Payment gateway charge creation failed: payment_id=%s appointment_id=%s",
            payment.id,
            payment.appointment_id,
        )
        raise

    apply_charge_result(payment, charge_result)
    logger.info(
        "Payment gateway charge created: payment_id=%s provider=%s provider_payment_id=%s",
        payment.id,
        payment.provider,
        payment.provider_payment_id,
    )
    return payment


def apply_charge_result(payment, charge_result):
    payment.provider = charge_result.provider
    payment.provider_payment_id = charge_result.provider_payment_id
    payment.payment_method = charge_result.payment_method
    payment.checkout_url = charge_result.checkout_url
    payment.payment_code = charge_result.payment_code
    payment.qr_code_base64 = charge_result.qr_code_base64
    payment.provider_payload = charge_result.provider_payload
    payment.expires_at = charge_result.expires_at
    payment.save(
        update_fields=[
            "provider",
            "provider_payment_id",
            "payment_method",
            "checkout_url",
            "payment_code",
            "qr_code_base64",
            "provider_payload",
            "expires_at",
            "updated_at",
        ]
    )


def process_payment_webhook(payload, headers=None, query_params=None, provider=None):
    headers = headers or {}
    query_params = query_params or {}
    resolved_provider = provider or settings.PAYMENT_GATEWAY
    try:
        webhook_result = get_payment_gateway(provider).parse_webhook(
            payload,
            headers,
            query_params,
        )
    except ValidationError:
        logger.warning(
            "Payment webhook rejected during validation: provider=%s",
            resolved_provider,
        )
        raise
    except Exception:
        logger.exception(
            "Unexpected error parsing payment webhook: provider=%s",
            resolved_provider,
        )
        raise

    logger.info(
        "Payment webhook received: provider=%s event_id=%s provider_payment_id=%s event_type=%s action=%s paid=%s",
        webhook_result.provider,
        webhook_result.provider_event_id,
        webhook_result.provider_payment_id,
        webhook_result.event_type,
        webhook_result.action,
        webhook_result.paid,
    )
    with transaction.atomic():
        event, created = PaymentWebhookEvent.objects.get_or_create(
            provider=webhook_result.provider,
            provider_event_id=webhook_result.provider_event_id,
            defaults={
                "provider_payment_id": webhook_result.provider_payment_id,
                "event_type": webhook_result.event_type,
                "action": webhook_result.action,
                "raw_payload": webhook_result.raw_payload,
            },
        )
        if not created and event.processed_at:
            logger.info(
                "Payment webhook ignored as duplicate: provider=%s event_id=%s provider_payment_id=%s",
                webhook_result.provider,
                webhook_result.provider_event_id,
                webhook_result.provider_payment_id,
            )
            return event, False

        payment = (
            Payment.objects.select_for_update()
            .filter(
                provider=webhook_result.provider,
                provider_payment_id=webhook_result.provider_payment_id,
            )
            .first()
        )
        if not payment:
            logger.warning(
                "Payment webhook references unknown payment: provider=%s event_id=%s provider_payment_id=%s",
                webhook_result.provider,
                webhook_result.provider_event_id,
                webhook_result.provider_payment_id,
            )
            raise Http404("No Payment matches the given query.")

        if webhook_result.paid and payment.status == Payment.Status.PENDING:
            payment.status = Payment.Status.PAID
            payment.paid_at = webhook_result.paid_at or timezone.now()
            payment.provider_payload = webhook_result.raw_payload
            payment.save(
                update_fields=[
                    "status",
                    "paid_at",
                    "provider_payload",
                    "updated_at",
                ]
            )
            logger.info(
                "Payment confirmed via webhook: payment_id=%s appointment_id=%s provider=%s event_id=%s",
                payment.id,
                payment.appointment_id,
                webhook_result.provider,
                webhook_result.provider_event_id,
            )
            confirm_paid_appointment(payment.appointment)
        elif webhook_result.paid and payment.status == Payment.Status.PAID:
            payment.provider_payload = webhook_result.raw_payload
            payment.save(update_fields=["provider_payload", "updated_at"])
            logger.info(
                "Payment webhook received for already paid payment: payment_id=%s provider=%s event_id=%s",
                payment.id,
                webhook_result.provider,
                webhook_result.provider_event_id,
            )

        event.provider_payment_id = webhook_result.provider_payment_id
        event.event_type = webhook_result.event_type
        event.action = webhook_result.action
        event.raw_payload = webhook_result.raw_payload
        event.processed_at = timezone.now()
        event.save(
            update_fields=[
                "provider_payment_id",
                "event_type",
                "action",
                "raw_payload",
                "processed_at",
            ]
        )
        return event, True


def confirm_paid_appointment(appointment):
    if appointment.status == Appointment.Status.CONFIRMED:
        return appointment
    if appointment.status != Appointment.Status.PENDING:
        logger.warning(
            "Paid appointment could not be confirmed: appointment_id=%s status=%s",
            appointment.id,
            appointment.status,
        )
        raise ValidationError({"appointment": "Agendamento nao pode ser confirmado."})

    appointment.status = Appointment.Status.CONFIRMED
    appointment.save(update_fields=["status", "updated_at"])
    logger.info(
        "Appointment confirmed after payment: appointment_id=%s",
        appointment.id,
    )
    transaction.on_commit(
        lambda: send_appointment_confirmation_email.delay(str(appointment.id))
    )
    return appointment


def cancel_pending_payments_for_appointment(appointment):
    return Payment.objects.filter(
        appointment=appointment,
        status=Payment.Status.PENDING,
    ).update(status=Payment.Status.CANCELLED, updated_at=timezone.now())
