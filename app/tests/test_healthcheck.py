from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient

from app.services import check_database_health, check_redis_health


class HealthCheckViewTests(SimpleTestCase):
    def setUp(self):
        self.client = APIClient()
        self.url = reverse("healthcheck")

    @patch("app.services.check_redis_health", return_value={"status": "ok"})
    @patch("app.services.check_database_health", return_value={"status": "ok"})
    def test_returns_200_when_all_dependencies_are_healthy(
        self, db_check_mock, redis_check_mock
    ):
        response = self.client.get(self.url, HTTP_X_REQUEST_ID="health-req-1")

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response["X-Request-ID"], "health-req-1")
        self.assertEqual(
            response.json(),
            {
                "status": "ok",
                "checks": {
                    "app": {"status": "ok"},
                    "database": {"status": "ok"},
                    "redis": {"status": "ok"},
                },
            },
        )
        db_check_mock.assert_called_once()
        redis_check_mock.assert_called_once()

    @patch("app.services.check_redis_health", return_value={"status": "ok"})
    @patch("app.services.check_database_health", return_value={"status": "error"})
    def test_returns_503_when_database_is_unavailable(
        self, db_check_mock, redis_check_mock
    ):
        with self.assertLogs("app.services", level="WARNING") as logs:
            response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(
            response.json(),
            {
                "status": "unhealthy",
                "checks": {
                    "app": {"status": "ok"},
                    "database": {"status": "error"},
                    "redis": {"status": "ok"},
                },
            },
        )
        self.assertTrue(any("Healthcheck degraded" in entry for entry in logs.output))

    @patch("app.services.check_redis_health", return_value={"status": "error"})
    @patch("app.services.check_database_health", return_value={"status": "ok"})
    def test_returns_503_when_redis_is_unavailable(
        self, db_check_mock, redis_check_mock
    ):
        with self.assertLogs("app.services", level="WARNING"):
            response = self.client.get(self.url)

        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE)
        self.assertEqual(response.json()["status"], "unhealthy")
        self.assertEqual(response.json()["checks"]["redis"], {"status": "error"})


class HealthCheckServicesTests(SimpleTestCase):
    @patch("app.services.connections")
    def test_check_database_health_ok(self, connections_mock):
        cursor_mock = MagicMock()
        connections_mock.__getitem__.return_value.cursor.return_value.__enter__.return_value = (
            cursor_mock
        )

        result = check_database_health()

        self.assertEqual(result, {"status": "ok"})
        cursor_mock.execute.assert_called_once_with("SELECT 1")

    @patch("app.services.connections")
    def test_check_database_health_handles_exception_without_leaking_details(
        self, connections_mock
    ):
        connections_mock.__getitem__.return_value.cursor.side_effect = RuntimeError(
            "postgres://user:secret_pass@db:5432/postgres"
        )

        with self.assertLogs("app.services", level="ERROR") as logs:
            result = check_database_health()

        self.assertEqual(result, {"status": "error"})
        self.assertTrue(
            any("Healthcheck database check failed" in entry for entry in logs.output)
        )

    @patch("app.services.redis.Redis.from_url")
    def test_check_redis_health_ok(self, from_url_mock):
        client_mock = MagicMock()
        client_mock.ping.return_value = True
        from_url_mock.return_value = client_mock

        result = check_redis_health()

        self.assertEqual(result, {"status": "ok"})
        client_mock.ping.assert_called_once()
        client_mock.close.assert_called_once()

    @patch("app.services.redis.Redis.from_url")
    def test_check_redis_health_error_on_exception(self, from_url_mock):
        from_url_mock.side_effect = ConnectionError("redis://:secret@redis:6379/0")

        with self.assertLogs("app.services", level="ERROR") as logs:
            result = check_redis_health()

        self.assertEqual(result, {"status": "error"})
        self.assertTrue(
            any("Healthcheck redis check failed" in entry for entry in logs.output)
        )

    @patch("app.services.redis.Redis.from_url")
    def test_check_redis_health_error_on_falsy_ping(self, from_url_mock):
        client_mock = MagicMock()
        client_mock.ping.return_value = False
        from_url_mock.return_value = client_mock

        with self.assertLogs("app.services", level="WARNING") as logs:
            result = check_redis_health()

        self.assertEqual(result, {"status": "error"})
        client_mock.close.assert_called_once()
        self.assertTrue(any("falsy response" in entry for entry in logs.output))
