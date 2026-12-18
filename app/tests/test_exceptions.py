from unittest.mock import patch

from django.core.exceptions import ValidationError as DjangoValidationError
from django.http import Http404
from django.test import SimpleTestCase
from rest_framework import status
from rest_framework.exceptions import NotAuthenticated, PermissionDenied, ValidationError
from rest_framework.test import APIRequestFactory
from rest_framework.views import APIView

from app.exceptions import ConflictError, custom_exception_handler


class _DummyView(APIView):
    pass


class CustomExceptionHandlerTests(SimpleTestCase):
    def setUp(self):
        self.factory = APIRequestFactory()
        self.request = self.factory.get("/api/v1/test/")
        self.context = {"request": self.request, "view": _DummyView()}

    def test_formats_drf_field_validation_error(self):
        exc = ValidationError({"email": ["Campo obrigatorio."]})
        response = custom_exception_handler(exc, self.context)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["error"]["code"], "validation_error")
        self.assertEqual(
            response.data["error"]["message"],
            "Erro de validacao nos dados enviados.",
        )
        self.assertIn("email", response.data["error"]["details"])

    def test_formats_drf_list_validation_error(self):
        exc = ValidationError(["Horario indisponivel."])
        response = custom_exception_handler(exc, self.context)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["error"]["code"], "validation_error")
        self.assertEqual(response.data["error"]["message"], "Horario indisponivel.")
        self.assertIn("non_field_errors", response.data["error"]["details"])

    def test_formats_django_validation_error_with_message_dict(self):
        exc = DjangoValidationError({"amount": ["Valor deve ser positivo."]})
        response = custom_exception_handler(exc, self.context)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["error"]["code"], "validation_error")
        self.assertIn("amount", response.data["error"]["details"])

    def test_formats_django_validation_error_with_messages_list(self):
        exc = DjangoValidationError("Dados invalidos.")
        response = custom_exception_handler(exc, self.context)

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(response.data["error"]["code"], "validation_error")
        self.assertEqual(response.data["error"]["message"], "Dados invalidos.")

    def test_formats_conflict_error(self):
        exc = ConflictError("This email is already in use")
        response = custom_exception_handler(exc, self.context)

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(
            response.data,
            {
                "error": {
                    "code": "conflict",
                    "message": "This email is already in use",
                    "details": None,
                }
            },
        )

    def test_formats_permission_denied_error(self):
        exc = PermissionDenied("Sem permissao.")
        response = custom_exception_handler(exc, self.context)

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.assertEqual(response.data["error"]["code"], "permission_denied")
        self.assertEqual(response.data["error"]["message"], "Sem permissao.")
        self.assertIsNone(response.data["error"]["details"])

    def test_formats_not_authenticated_error(self):
        exc = NotAuthenticated("Credenciais nao fornecidas.")
        response = custom_exception_handler(exc, self.context)

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)
        self.assertEqual(response.data["error"]["code"], "not_authenticated")
        self.assertEqual(
            response.data["error"]["message"], "Credenciais nao fornecidas."
        )

    def test_formats_http_404_error(self):
        exc = Http404("Nao encontrado")
        response = custom_exception_handler(exc, self.context)

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(response.data["error"]["code"], "not_found")

    @patch("app.exceptions.logger.exception")
    def test_handles_unexpected_exception_without_leaking_details(
        self, logger_exception_mock
    ):
        exc = RuntimeError("sensitive internal db connection string")
        response = custom_exception_handler(exc, self.context)

        self.assertEqual(
            response.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR
        )
        self.assertEqual(
            response.data,
            {
                "error": {
                    "code": "internal_server_error",
                    "message": "Ocorreu um erro interno inesperado.",
                    "details": None,
                }
            },
        )
        self.assertNotIn("sensitive", str(response.data))
        logger_exception_mock.assert_called_once()
