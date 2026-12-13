from typing import Any

from django.core.exceptions import PermissionDenied
from django.http import Http404
from rest_framework import exceptions
from rest_framework.response import Response
from rest_framework.views import exception_handler

from apps.core.exceptions import DomainError


def error_body(code: str, message: str, details: dict[str, Any] | None = None) -> dict[str, Any]:
    """The one error format used by the whole API."""
    return {"error": {"code": code, "message": message, "details": details or {}}}


def api_exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    """Called by DRF for any exception raised inside a view."""
    if isinstance(exc, DomainError):
        return Response(error_body(exc.code, exc.message, exc.details), status=exc.http_status)

    # Django's own versions of these two have no error code, so swap in DRF's.
    if isinstance(exc, Http404):
        exc = exceptions.NotFound()
    elif isinstance(exc, PermissionDenied):
        exc = exceptions.PermissionDenied()

    # DRF picks the status code and headers. We only replace the body.
    response = exception_handler(exc, context)
    if response is None:
        # Not an API error but a bug. Django logs it and calls handler500.
        return None

    if isinstance(exc, exceptions.ValidationError):
        # Usually {"field": ["message"]}. A plain list means the error is not tied to a field.
        details = response.data if isinstance(response.data, dict) else {"non_field_errors": response.data}
        response.data = error_body("VALIDATION_ERROR", "The submitted data is not valid.", details)
    else:
        response.data = error_body(exc.default_code.upper(), str(response.data["detail"]))
    return response
