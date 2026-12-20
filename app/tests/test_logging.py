import logging
from unittest.mock import patch

from django.conf import settings
from django.http import HttpResponse
from django.test import SimpleTestCase
from rest_framework import status
from rest_framework.test import APIRequestFactory
from rest_framework.views import APIView

from app.exceptions import custom_exception_handler
from app.logging import (
    RequestIDLogFilter,
    SensitiveDataFilter,
    get_request_id,
    reset_request_id,
    sanitize_sensitive_text,
    set_request_id,
)
from app.middleware import RequestIDMiddleware, resolve_request_id


class _DummyView(APIView):
    pass


class LoggingConfigAndFiltersTests(SimpleTestCase):
    def test_django_logging_configuration_contains_expected_loggers_and_filters(self):
        self.assertIn("request_id", settings.LOGGING["filters"])
        self.assertIn("sensitive_data", settings.LOGGING["filters"])
        self.assertIn("console", settings.LOGGING["handlers"])
        for logger_name in ("app", "payments", "scheduling", "notifications", "celery"):
            self.assertIn(logger_name, settings.LOGGING["loggers"])

    def test_request_id_log_filter_injects_context_request_id(self):
        log_filter = RequestIDLogFilter()
        record = logging.LogRecord(
            name="app.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="hello",
            args=(),
            exc_info=None,
        )

        token = set_request_id("req-12345")
        try:
            self.assertTrue(log_filter.filter(record))
            self.assertEqual(record.request_id, "req-12345")
        finally:
            reset_request_id(token)

    def test_sensitive_data_filter_redacts_secrets_and_tokens(self):
        log_filter = SensitiveDataFilter()
        record = logging.LogRecord(
            name="app.test",
            level=logging.WARNING,
            pathname=__file__,
            lineno=1,
            msg="auth=%s token=%s password=%s api_key=%s x-signature=%s payment_id=%s",
            args=(
                "Bearer super-secret-jwt",
                "invite-token-999",
                "MyPass123!",
                "re_secret_key",
                "v1-sig-hash",
                "pay-42",
            ),
            exc_info=None,
        )

        self.assertTrue(log_filter.filter(record))
        message = record.getMessage()
        self.assertNotIn("super-secret-jwt", message)
        self.assertNotIn("invite-token-999", message)
        self.assertNotIn("MyPass123!", message)
        self.assertNotIn("re_secret_key", message)
        self.assertNotIn("v1-sig-hash", message)
        self.assertIn("Bearer [REDACTED]", message)
        self.assertIn("payment_id=pay-42", message)

    def test_sanitize_sensitive_text_redacts_query_string_tokens(self):
        raw = "https://example.com/reset-password?uid=abc&token=secret-token-123&next=/home"
        sanitized = sanitize_sensitive_text(raw)
        self.assertNotIn("secret-token-123", sanitized)
        self.assertIn("token=[REDACTED]", sanitized)
        self.assertIn("next=/home", sanitized)


class RequestIDMiddlewareTests(SimpleTestCase):
    def setUp(self):
        self.factory = APIRequestFactory()

    def test_preserves_valid_incoming_request_id_and_resets_context(self):
        captured = {}

        def get_response(request):
            captured["request_attr"] = request.request_id
            captured["context_var"] = get_request_id()
            return HttpResponse("ok")

        middleware = RequestIDMiddleware(get_response)
        request = self.factory.get("/api/v1/health/", HTTP_X_REQUEST_ID="trace-abc_123")
        response = middleware(request)

        self.assertEqual(captured["request_attr"], "trace-abc_123")
        self.assertEqual(captured["context_var"], "trace-abc_123")
        self.assertEqual(response["X-Request-ID"], "trace-abc_123")
        self.assertEqual(get_request_id(), "-")

    def test_generates_request_id_when_missing_or_invalid(self):
        self.assertEqual(len(resolve_request_id(None)), 32)
        self.assertEqual(len(resolve_request_id("bad header with spaces\n")), 32)

        middleware = RequestIDMiddleware(lambda request: HttpResponse("ok"))
        request = self.factory.get("/api/v1/health/")
        response = middleware(request)

        self.assertTrue(response["X-Request-ID"])
        self.assertEqual(response["X-Request-ID"], request.request_id)

    @patch("app.exceptions.logger.exception")
    def test_exception_handler_logs_request_id_for_unhandled_error(
        self, logger_exception_mock
    ):
        request = self.factory.get("/api/v1/broken/")
        request.request_id = "req-trace-500"
        response = custom_exception_handler(
            RuntimeError("unexpected crash"),
            {"request": request, "view": _DummyView()},
        )

        self.assertEqual(response.status_code, status.HTTP_500_INTERNAL_SERVER_ERROR)
        logger_exception_mock.assert_called_once()
        _, kwargs = logger_exception_mock.call_args
        self.assertEqual(kwargs["extra"]["request_id"], "req-trace-500")
