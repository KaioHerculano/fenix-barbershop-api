from drf_spectacular.utils import OpenApiExample, OpenApiParameter, extend_schema

from app.schemas.errors import error_response
from payments.serializers import (
    PaymentCreateSerializer,
    PaymentSerializer,
    PaymentWebhookSerializer,
)

idempotency_key_header = OpenApiParameter(
    name="Idempotency-Key",
    description="Chave opcional para repetir a mesma criacao sem duplicar pagamento.",
    required=False,
    type=str,
    location=OpenApiParameter.HEADER,
)

payment_id_parameter = OpenApiParameter(
    name="payment_id",
    description="Identificador do pagamento.",
    required=True,
    type=str,
    location=OpenApiParameter.PATH,
)

payment_create_schema = extend_schema(
    tags=["Pagamentos"],
    summary="Criar pagamento do agendamento",
    description=(
        "Cria ou retorna o pagamento pendente de um agendamento do usuario autenticado. "
        "Quando PAYMENT_GATEWAY=mercado_pago, cria a cobranca Pix no adapter Mercado Pago. "
        "Agendamentos cancelados, concluidos, expirados ou ja pagos nao podem gerar novo pagamento."
    ),
    parameters=[idempotency_key_header],
    request=PaymentCreateSerializer,
    responses={
        201: PaymentSerializer,
        200: PaymentSerializer,
        400: error_response("Agendamento invalido ou pagamento nao permitido."),
        401: error_response("Usuario nao autenticado."),
        404: error_response("Agendamento nao encontrado."),
        409: error_response("Pagamento ja em processamento para este agendamento."),
        502: error_response("Falha temporaria ao comunicar com o gateway de pagamento."),
    },
    examples=[
        OpenApiExample(
            "Pagamento",
            value={"appointment_id": "00000000-0000-0000-0000-000000000000"},
            request_only=True,
        )
    ],
)

payment_detail_schema = extend_schema(
    tags=["Pagamentos"],
    summary="Consultar pagamento",
    description="Retorna os dados de um pagamento do usuario autenticado.",
    parameters=[payment_id_parameter],
    responses={
        200: PaymentSerializer,
        401: error_response("Usuario nao autenticado."),
        404: error_response("Pagamento nao encontrado."),
    },
)

payment_webhook_schema = extend_schema(
    tags=["Pagamentos"],
    summary="Receber webhook de pagamento",
    description=(
        "Recebe eventos do gateway configurado. Para Mercado Pago, valida assinatura "
        "quando MERCADO_PAGO_WEBHOOK_SECRET esta configurado, busca o pagamento no provider "
        "e processa o evento com idempotencia. Eventos de pagamento aprovado confirmam apenas "
        "agendamentos pendentes."
    ),
    request=PaymentWebhookSerializer,
    auth=[],
    responses={
        200: None,
        400: error_response("Payload ou assinatura de webhook invalida."),
        404: error_response("Pagamento nao encontrado."),
    },
)
