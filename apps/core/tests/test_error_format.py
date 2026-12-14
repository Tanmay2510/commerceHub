"""There are no real endpoints to fail yet, so these tests call small views that fail on purpose."""

from collections.abc import Callable

import pytest
from django.http import Http404
from django.test import Client
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory
from rest_framework.views import APIView

from apps.catalog.views import ProductViewSet
from apps.core.error_views import server_error
from apps.core.exceptions import DomainError


class OutOfStock(DomainError):
    code = "OUT_OF_STOCK"
    message = "Not enough stock."
    http_status = 409


class ItemSerializer(serializers.Serializer):
    quantity = serializers.IntegerField(min_value=1)


def call_view(action: Callable[[], None], permission: type = AllowAny) -> Response:
    """Run `action` inside a DRF view, so whatever it raises goes through our exception handler."""

    class FailingView(APIView):
        permission_classes = [permission]

        def post(self, request):
            action()

    return FailingView.as_view()(APIRequestFactory().post("/"))


def raise_error(error: Exception) -> Callable[[], None]:
    def action() -> None:
        raise error

    return action


def test_unknown_url_returns_404_in_error_format(client: Client) -> None:
    response = client.get("/api/does-not-exist/")

    assert response.status_code == 404
    assert response.json() == {"error": {"code": "NOT_FOUND", "message": "Not found.", "details": {}}}


def test_404_raised_in_a_view_uses_error_format() -> None:
    response = call_view(raise_error(Http404("No Order matches the given query.")))

    assert response.status_code == 404
    assert response.data == {"error": {"code": "NOT_FOUND", "message": "Not found.", "details": {}}}


def test_validation_error_lists_the_invalid_fields() -> None:
    response = call_view(lambda: ItemSerializer(data={"quantity": 0}).is_valid(raise_exception=True))

    assert response.status_code == 400
    assert response.data["error"]["code"] == "VALIDATION_ERROR"
    assert response.data["error"]["message"] == "The submitted data is not valid."
    assert list(response.data["error"]["details"]) == ["quantity"]


def test_validation_error_without_a_field_keeps_details_an_object() -> None:
    response = call_view(raise_error(serializers.ValidationError("Choose another address.")))

    assert response.status_code == 400
    assert response.data["error"]["details"] == {"non_field_errors": ["Choose another address."]}


def test_domain_error_sets_code_status_and_details() -> None:
    response = call_view(raise_error(OutOfStock(details={"available": 2})))

    assert response.status_code == 409
    assert response.data == {
        "error": {"code": "OUT_OF_STOCK", "message": "Not enough stock.", "details": {"available": 2}}
    }


def test_endpoints_require_login_by_default() -> None:
    default_permission = APIView.permission_classes[0]

    response = call_view(lambda: None, permission=default_permission)

    assert response.status_code == 401
    assert response.data["error"]["code"] == "NOT_AUTHENTICATED"


def test_unexpected_exception_is_not_turned_into_an_api_error() -> None:
    """Bugs must reach Django, which logs them and calls handler500."""
    with pytest.raises(RuntimeError):
        call_view(raise_error(RuntimeError("secret internal detail")))


def test_a_crash_in_a_real_endpoint_reveals_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """The whole way through Django, with DEBUG off as in production."""

    def crash(*args, **kwargs) -> None:
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(ProductViewSet, "list", crash)

    response = Client(raise_request_exception=False).get("/api/products/")

    assert response.status_code == 500
    assert response.json() == {
        "error": {"code": "SERVER_ERROR", "message": "Something went wrong on our side.", "details": {}}
    }


def test_server_error_response_reveals_nothing(rf) -> None:
    response = server_error(rf.get("/"))

    assert response.status_code == 500
    assert b"SERVER_ERROR" in response.content
