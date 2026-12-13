from rest_framework.request import Request

from apps.core.exceptions import DomainError


class IdempotencyKeyInvalid(DomainError):
    code = "IDEMPOTENCY_KEY_INVALID"
    message = "Send an Idempotency-Key header with 8 to 64 characters."
    http_status = 400


def get_idempotency_key(request: Request) -> str:
    key = request.headers.get("Idempotency-Key", "").strip()
    if not 8 <= len(key) <= 64:
        raise IdempotencyKeyInvalid
    return key
