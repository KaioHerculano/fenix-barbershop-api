from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from app.schemas.health import healthcheck_schema
from app.serializers import HealthCheckSerializer
from app.services import get_health_status


class HealthCheckView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    @healthcheck_schema
    def get(self, request):
        payload, is_healthy = get_health_status()
        response_status = (
            status.HTTP_200_OK if is_healthy else status.HTTP_503_SERVICE_UNAVAILABLE
        )
        return Response(HealthCheckSerializer(payload).data, status=response_status)
