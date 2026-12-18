from drf_spectacular.utils import OpenApiExample, OpenApiParameter, extend_schema

from app.schemas.errors import error_response
from loyalty.serializers import (
    LoyaltyRedeemSerializer,
    LoyaltySummarySerializer,
    LoyaltyTransactionSerializer,
)

company_slug_query_parameter = OpenApiParameter(
    name="company_slug",
    description="Filtra o saldo ou historico por barbearia.",
    required=False,
    type=str,
    location=OpenApiParameter.QUERY,
)

loyalty_me_schema = extend_schema(
    tags=["Fidelidade"],
    summary="Consultar meu cartao fidelidade",
    description="Retorna saldo total e cartoes fidelidade do usuario autenticado.",
    parameters=[company_slug_query_parameter],
    responses={
        200: LoyaltySummarySerializer,
        401: error_response("Usuario nao autenticado."),
    },
)

loyalty_transactions_schema = extend_schema(
    tags=["Fidelidade"],
    summary="Listar meu historico de pontos",
    description="Lista ganhos, resgates e ajustes do usuario autenticado.",
    parameters=[company_slug_query_parameter],
    responses={
        200: LoyaltyTransactionSerializer(many=True),
        401: error_response("Usuario nao autenticado."),
    },
)

loyalty_redeem_schema = extend_schema(
    tags=["Fidelidade"],
    summary="Resgatar pontos",
    description="Registra um resgate de pontos quando o usuario possui saldo suficiente.",
    request=LoyaltyRedeemSerializer,
    responses={
        201: LoyaltyTransactionSerializer,
        400: error_response("Saldo insuficiente ou dados invalidos."),
        401: error_response("Usuario nao autenticado."),
        404: error_response("Empresa nao encontrada."),
    },
    examples=[
        OpenApiExample(
            "Resgate",
            value={
                "company_slug": "fenix-barbershop",
                "points": 3,
                "description": "Resgate de beneficio no balcao",
            },
            request_only=True,
        )
    ],
)
