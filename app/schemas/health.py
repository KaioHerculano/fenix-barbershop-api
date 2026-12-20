from drf_spectacular.utils import OpenApiResponse, extend_schema

from app.serializers import HealthCheckSerializer

healthcheck_schema = extend_schema(
    tags=["Sistema"],
    summary="Verificar saude da aplicacao",
    description=(
        "Valida a disponibilidade da aplicacao, conectividade com PostgreSQL "
        "e conectividade com Redis."
    ),
    auth=[],
    responses={
        200: OpenApiResponse(
            response=HealthCheckSerializer,
            description="Aplicacao e dependencias saudaveis.",
        ),
        503: OpenApiResponse(
            response=HealthCheckSerializer,
            description="Uma ou mais dependencias indisponiveis.",
        ),
    },
)
