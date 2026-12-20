import logging

from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import Http404
from rest_framework import status
from rest_framework.exceptions import (
    APIException,
    NotFound,
    PermissionDenied,
    ValidationError,
)
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

from app.logging import get_request_id

logger = logging.getLogger(__name__)


class ConflictError(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = "The requested resource already exists or is in conflict."
    default_code = "conflict"


def _normalize_django_validation_error(exc):
    if hasattr(exc, "message_dict"):
        return ValidationError(detail=exc.message_dict)
    return ValidationError(detail=exc.messages)


def _resolve_error_code(exc):
    if isinstance(exc, ValidationError):
        return "validation_error"
    if isinstance(exc, (Http404, NotFound)):
        return "not_found"
    if isinstance(exc, PermissionDenied):
        return "permission_denied"
    if hasattr(exc, "get_codes"):
        codes = exc.get_codes()
        if isinstance(codes, str):
            return codes
    return getattr(exc, "default_code", "api_error")


def _extract_error_message_and_details(data):
    if isinstance(data, dict):
        if "detail" in data:
            message = str(data["detail"])
            extra = {
                key: value
                for key, value in data.items()
                if key not in {"detail", "code"}
            }
            return message, extra or None
        return "Erro de validacao nos dados enviados.", data

    if isinstance(data, list):
        message = str(data[0]) if data else "Erro na requisicao."
        return message, {"non_field_errors": data}

    return str(data), None


def custom_exception_handler(exc, context):
    if isinstance(exc, DjangoValidationError):
        exc = _normalize_django_validation_error(exc)

    response = drf_exception_handler(exc, context)
    if response is None:
        request = context.get("request")
        view = context.get("view")
        request_id = getattr(request, "request_id", None) or get_request_id()
        view_name = view.__class__.__name__ if view is not None else None
        method = getattr(request, "method", None)
        path = getattr(request, "path", None)
        logger.exception(
            "Unhandled exception in API view: view=%s method=%s path=%s request_id=%s",
            view_name,
            method,
            path,
            request_id,
            extra={
                "view": view_name,
                "method": method,
                "path": path,
                "request_id": request_id,
            },
        )
        return Response(
            {
                "error": {
                    "code": "internal_server_error",
                    "message": "Ocorreu um erro interno inesperado.",
                    "details": None,
                }
            },
            status=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )

    code = _resolve_error_code(exc)
    message, details = _extract_error_message_and_details(response.data)
    response.data = {
        "error": {
            "code": code,
            "message": message,
            "details": details,
        }
    }
    return response
