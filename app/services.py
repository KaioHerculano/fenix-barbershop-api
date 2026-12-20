import logging

import redis
from django.conf import settings
from django.db import connections

logger = logging.getLogger(__name__)

REDIS_HEALTHCHECK_TIMEOUT_SECONDS = 2


def check_database_health() -> dict:
    try:
        connection = connections["default"]
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        return {"status": "ok"}
    except Exception:
        logger.exception("Healthcheck database check failed")
        return {"status": "error"}


def check_redis_health() -> dict:
    client = None
    try:
        client = redis.Redis.from_url(
            settings.CELERY_BROKER_URL,
            socket_connect_timeout=REDIS_HEALTHCHECK_TIMEOUT_SECONDS,
            socket_timeout=REDIS_HEALTHCHECK_TIMEOUT_SECONDS,
        )
        if client.ping():
            return {"status": "ok"}
        logger.warning("Healthcheck redis ping returned falsy response")
        return {"status": "error"}
    except Exception:
        logger.exception("Healthcheck redis check failed")
        return {"status": "error"}
    finally:
        if client is not None:
            try:
                client.close()
            except Exception:
                pass


def get_health_status() -> tuple[dict, bool]:
    checks = {
        "app": {"status": "ok"},
        "database": check_database_health(),
        "redis": check_redis_health(),
    }
    is_healthy = all(check["status"] == "ok" for check in checks.values())
    payload = {
        "status": "ok" if is_healthy else "unhealthy",
        "checks": checks,
    }
    if not is_healthy:
        logger.warning(
            "Healthcheck degraded: app=%s database=%s redis=%s",
            checks["app"]["status"],
            checks["database"]["status"],
            checks["redis"]["status"],
        )
    return payload, is_healthy
