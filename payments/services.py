import logging
from datetime import timedelta
from uuid import UUID, uuid4

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from app.exceptions import ConflictError
from notifications.tasks import send_appointment_confirmation_email
from payments.gateways import get_payment_gateway
from payments.gateways.base import (
    PaymentGatewayDefinitiveError,
    PaymentGatewayTransientError,
    PixChargeRequest,
)
from payments.models import Payment, PaymentWebhookEvent
from scheduling.models import Appointment

logger = logging.getLogger(__name__)

PAYMENT_CHARGE_LEASE_SECONDS = 25


def build_payment_idempotency_key():
    return f"payment-create-{uuid4()}"


def build_payment_notification_url():
    if not settings.PAYMENT_WEBHOOK_BASE_URL:
        return ""
    return (
        f"{settings.PAYMENT_WEBHOOK_BASE_URL.rstrip('/')}{reverse('payment-webhook')}"
    )


def _parse_uuid(value):
    if not value:
        return None
    try:
        return UUID(str(value))
    except (TypeError, ValueError):
        return None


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


def get_existing_payment_for_idempotency_key(user, appointment_id, idempotency_key):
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
    if str(payment.appointment_id) != str(appointment_id):
        logger.warning(
            "Payment idempotency_key rejected due to appointment mismatch: "
            "user_id=%s payment_id=%s expected_appointment_id=%s received_appointment_id=%s",
            user.id,
            payment.id,
            payment.appointment_id,
            appointment_id,
        )
        raise ValidationError(
            {
                "idempotency_key": (
                    "Chave de idempotencia nao corresponde ao agendamento informado."
                )
            }
        )
    return payment


def _try_acquire_charge_lease(payment_id):
    now = timezone.now()
    lease_expiry = now - timedelta(seconds=PAYMENT_CHARGE_LEASE_SECONDS)
    updated = Payment.objects.filter(
        id=payment_id,
        status=Payment.Status.INITIATED,
    ).filter(
        Q(charge_attempt_started_at__isnull=True)
        | Q(charge_attempt_started_at__lt=lease_expiry)
    ).update(
        charge_attempt_started_at=now,
        updated_at=now,
    )
    return updated == 1


def _handle_existing_active_payment(payment, appointment_id, log_message):
    if payment.status == Payment.Status.PENDING and payment.provider_payment_id:
        logger.info(
            "%s: payment_id=%s appointment_id=%s",
            log_message,
            payment.id,
            appointment_id,
        )
        return payment, False, False

    if payment.status == Payment.Status.INITIATED:
        if not _try_acquire_charge_lease(payment.id):
            logger.info(
                "Payment charge already in progress: payment_id=%s appointment_id=%s",
                payment.id,
                appointment_id,
            )
            raise ConflictError(
                "Pagamento ja esta em processamento para este agendamento."
            )
        payment.refresh_from_db()
        logger.info(
            "Payment charge lease acquired for retry: payment_id=%s appointment_id=%s",
            payment.id,
            appointment_id,
        )
        return payment, False, True

    return payment, False, not bool(payment.provider_payment_id)


def _reserve_or_acquire_payment(user, appointment_id, idempotency_key=None):
    with transaction.atomic():
        payment = get_existing_payment_for_idempotency_key(
            user, appointment_id, idempotency_key
        )
        if payment:
            logger.info(
                "Payment creation idempotent hit: payment_id=%s appointment_id=%s user_id=%s",
                payment.id,
                payment.appointment_id,
                user.id,
            )
            if payment.status == Payment.Status.INITIATED:
                if not _try_acquire_charge_lease(payment.id):
                    raise ConflictError(
                        "Pagamento ja esta em processamento para este agendamento."
                    )
                payment.refresh_from_db()
                return payment, False, True
            return payment, False, False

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

        existing_active_payment = (
            Payment.objects.select_for_update()
            .filter(
                appointment=appointment,
                status__in=Payment.ACTIVE_STATUSES,
            )
            .select_related(
                "appointment", "appointment__service", "appointment__company"
            )
            .first()
        )
        if existing_active_payment:
            return _handle_existing_active_payment(
                existing_active_payment,
                appointment.id,
                "Payment creation reused existing active payment",
            )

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
            with transaction.atomic():
                payment = Payment.objects.create(
                    user=user,
                    appointment=appointment,
                    amount=appointment.service.price,
                    status=Payment.Status.INITIATED,
                    charge_attempt_started_at=timezone.now(),
                    idempotency_key=idempotency_key or build_payment_idempotency_key(),
                )
            return payment, True, True
        except IntegrityError:
            payment = (
                Payment.objects.filter(
                    appointment=appointment,
                    status__in=Payment.ACTIVE_STATUSES,
                )
                .select_related(
                    "appointment", "appointment__service", "appointment__company"
                )
                .first()
            )
            if payment:
                return _handle_existing_active_payment(
                    payment,
                    appointment.id,
                    "Payment creation hit IntegrityError; reusing active payment",
                )
            logger.exception(
                "Payment creation failed with IntegrityError: appointment_id=%s",
                appointment.id,
            )
            raise


def create_payment_for_appointment(user, appointment_id, idempotency_key=None):
    payment, created, needs_charge = _reserve_or_acquire_payment(
        user, appointment_id, idempotency_key
    )
    if needs_charge:
        payment = ensure_payment_charge(payment)
    if created:
        logger.info(
            "Payment created: payment_id=%s appointment_id=%s provider=%s status=%s",
            payment.id,
            payment.appointment_id,
            payment.provider,
            payment.status,
        )
    return payment, created


def _mark_payment_failed(payment_id):
    with transaction.atomic():
        payment = Payment.objects.select_for_update().filter(id=payment_id).first()
        if not payment or payment.status != Payment.Status.INITIATED:
            return
        payment.status = Payment.Status.FAILED
        payment.charge_attempt_started_at = None
        payment.save(update_fields=["status", "charge_attempt_started_at", "updated_at"])


def ensure_payment_charge(payment):
    if payment.provider_payment_id and payment.status != Payment.Status.INITIATED:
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
    except PaymentGatewayDefinitiveError:
        logger.warning(
            "Payment gateway definitively rejected charge creation: payment_id=%s appointment_id=%s",
            payment.id,
            payment.appointment_id,
        )
        _mark_payment_failed(payment.id)
        raise
    except PaymentGatewayTransientError:
        logger.warning(
            "Payment gateway transient failure; keeping INITIATED status for safe retry: "
            "payment_id=%s appointment_id=%s",
            payment.id,
            payment.appointment_id,
        )
        raise
    except Exception:
        logger.exception(
            "Payment gateway charge creation failed: payment_id=%s appointment_id=%s",
            payment.id,
            payment.appointment_id,
        )
        raise

    payment = apply_charge_result(payment, charge_result)
    logger.info(
        "Payment gateway charge created: payment_id=%s provider=%s provider_payment_id=%s",
        payment.id,
        payment.provider,
        payment.provider_payment_id,
    )
    return payment


def apply_charge_result(payment, charge_result):
    with transaction.atomic():
        locked_payment = Payment.objects.select_for_update().get(id=payment.id)
        update_fields = ["charge_attempt_started_at", "updated_at"]
        locked_payment.charge_attempt_started_at = None

        if not locked_payment.provider_payment_id:
            locked_payment.provider = charge_result.provider
            locked_payment.provider_payment_id = charge_result.provider_payment_id
            update_fields.extend(["provider", "provider_payment_id"])

        if not locked_payment.payment_method:
            locked_payment.payment_method = charge_result.payment_method
            update_fields.append("payment_method")
        if not locked_payment.checkout_url and charge_result.checkout_url:
            locked_payment.checkout_url = charge_result.checkout_url
            update_fields.append("checkout_url")
        if not locked_payment.payment_code and charge_result.payment_code:
            locked_payment.payment_code = charge_result.payment_code
            update_fields.append("payment_code")
        if not locked_payment.qr_code_base64 and charge_result.qr_code_base64:
            locked_payment.qr_code_base64 = charge_result.qr_code_base64
            update_fields.append("qr_code_base64")
        if locked_payment.expires_at is None and charge_result.expires_at is not None:
            locked_payment.expires_at = charge_result.expires_at
            update_fields.append("expires_at")

        if locked_payment.status == Payment.Status.INITIATED:
            locked_payment.status = Payment.Status.PENDING
            locked_payment.provider_payload = charge_result.provider_payload
            update_fields.extend(["status", "provider_payload"])
        elif locked_payment.status != Payment.Status.PAID:
            locked_payment.provider_payload = charge_result.provider_payload
            update_fields.append("provider_payload")

        locked_payment.save(update_fields=update_fields)
        return locked_payment


def _find_payment_for_webhook(webhook_result):
    payment = (
        Payment.objects.select_for_update()
        .filter(
            provider=webhook_result.provider,
            provider_payment_id=webhook_result.provider_payment_id,
        )
        .first()
    )
    if payment:
        return payment

    external_ref_uuid = _parse_uuid(webhook_result.external_reference)
    if external_ref_uuid:
        return (
            Payment.objects.select_for_update()
            .filter(id=external_ref_uuid)
            .first()
        )
    return None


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

        payment = _find_payment_for_webhook(webhook_result)
        if not payment:
            logger.warning(
                "Payment webhook references unknown payment: provider=%s event_id=%s provider_payment_id=%s",
                webhook_result.provider,
                webhook_result.provider_event_id,
                webhook_result.provider_payment_id,
            )
            raise Http404("No Payment matches the given query.")

        if webhook_result.paid and payment.status in Payment.ACTIVE_STATUSES:
            payment.provider = webhook_result.provider
            payment.provider_payment_id = (
                payment.provider_payment_id or webhook_result.provider_payment_id
            )
            payment.status = Payment.Status.PAID
            payment.paid_at = webhook_result.paid_at or timezone.now()
            payment.provider_payload = webhook_result.raw_payload
            payment.charge_attempt_started_at = None
            payment.save(
                update_fields=[
                    "provider",
                    "provider_payment_id",
                    "status",
                    "paid_at",
                    "provider_payload",
                    "charge_attempt_started_at",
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
        status__in=Payment.ACTIVE_STATUSES,
    ).update(
        status=Payment.Status.CANCELLED,
        charge_attempt_started_at=None,
        updated_at=timezone.now(),
    )
