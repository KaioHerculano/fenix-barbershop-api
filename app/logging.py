import logging
import re
from contextvars import ContextVar

_request_id_var: ContextVar[str] = ContextVar("request_id", default="-")

BEARER_TOKEN_PATTERN = re.compile(
    r"\b(Bearer|Basic)\s+[A-Za-z0-9._~+/=-]+",
    re.IGNORECASE,
)
SENSITIVE_KEY_VALUE_PATTERN = re.compile(
    r"(?i)"
    r"(\b(?:password|passwd|secret|secret_key|webhook_secret|token|access_token|"
    r"refresh_token|api_key|apikey|authorization|x[-_]signature|private_key)\b"
    r"[\"']?\s*[:=]\s*)"
    r"(?:\"[^\"]*\"|'[^']*'|[^\s,;\"'&}]+)"
)


def get_request_id() -> str:
    return _request_id_var.get()


def set_request_id(request_id: str):
    return _request_id_var.set(request_id)


def reset_request_id(token) -> None:
    _request_id_var.reset(token)


def sanitize_sensitive_text(text: str) -> str:
    sanitized = BEARER_TOKEN_PATTERN.sub(r"\1 [REDACTED]", text)
    sanitized = SENSITIVE_KEY_VALUE_PATTERN.sub(r"\1[REDACTED]", sanitized)
    return sanitized


class RequestIDLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if not hasattr(record, "request_id") or not record.request_id:
            record.request_id = get_request_id()
        return True


class SensitiveDataFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            message = str(record.msg)
        record.msg = sanitize_sensitive_text(message)
        record.args = None
        return True
