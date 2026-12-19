import re
from uuid import uuid4

from app.logging import reset_request_id, set_request_id

REQUEST_ID_HEADER = "HTTP_X_REQUEST_ID"
RESPONSE_REQUEST_ID_HEADER = "X-Request-ID"
SAFE_REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def resolve_request_id(raw_value: str | None) -> str:
    if raw_value:
        candidate = raw_value.strip()
        if SAFE_REQUEST_ID_PATTERN.match(candidate):
            return candidate
    return uuid4().hex


class RequestIDMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request_id = resolve_request_id(request.META.get(REQUEST_ID_HEADER))
        request.request_id = request_id
        token = set_request_id(request_id)
        try:
            response = self.get_response(request)
        finally:
            reset_request_id(token)

        response[RESPONSE_REQUEST_ID_HEADER] = request_id
        return response
