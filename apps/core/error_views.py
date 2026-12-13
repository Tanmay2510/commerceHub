"""Error responses for failures outside a DRF view. Connected in config/urls.py."""

from django.http import HttpRequest, JsonResponse

from apps.core.error_handler import error_body


def bad_request(request: HttpRequest, exception: Exception) -> JsonResponse:
    return JsonResponse(error_body("BAD_REQUEST", "The request is not valid."), status=400)


def not_found(request: HttpRequest, exception: Exception) -> JsonResponse:
    return JsonResponse(error_body("NOT_FOUND", "Not found."), status=404)


def server_error(request: HttpRequest) -> JsonResponse:
    return JsonResponse(error_body("SERVER_ERROR", "Something went wrong on our side."), status=500)
