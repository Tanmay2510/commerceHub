from io import StringIO

import pytest
from django.core.management import call_command
from django.test import Client
from rest_framework.test import APIClient

# Nothing with one of these names may ever be in a response.
SECRET_FIELDS = {"password", "current_password", "new_password", "token", "idempotency_key", "payload", "signature"}


@pytest.fixture
def document(api: APIClient) -> dict:
    return api.get("/api/schema/?format=json").json()


def test_the_document_is_complete() -> None:
    """Fails on every warning, so a new view that drf-spectacular cannot understand has to be described."""
    call_command("spectacular", validate=True, fail_on_warn=True, stdout=StringIO())


@pytest.mark.parametrize("url", ["/api/docs/", "/api/redoc/"])
def test_the_pages_open_without_login(client: Client, url: str) -> None:
    response = client.get(url)

    assert response.status_code == 200
    assert b"/api/schema/" in response.content


def test_no_response_contains_a_secret_field(document: dict) -> None:
    """Request shapes have names ending in "Request". Everything else is something the API returns."""
    responses = {name: schema for name, schema in document["components"]["schemas"].items() if not name.endswith("Request")}
    assert {"Profile", "AdminUser", "Payment", "OrderDetail"} <= set(responses)

    leaks = {name: SECRET_FIELDS & set(schema.get("properties", {})) for name, schema in responses.items()}

    assert {name: fields for name, fields in leaks.items() if fields} == {}


def test_jwt_is_the_way_to_log_in(document: dict) -> None:
    paths = document["paths"]

    assert document["components"]["securitySchemes"]["jwtAuth"]["scheme"] == "bearer"
    assert paths["/api/orders/"]["get"]["security"] == [{"jwtAuth": []}]
    assert paths["/api/payments/webhook/"]["post"]["security"] == [{}]  # Public.


@pytest.mark.parametrize("path", ["/api/checkout/", "/api/payments/"])
def test_the_idempotency_key_is_a_required_header(document: dict, path: str) -> None:
    headers = [row for row in document["paths"][path]["post"]["parameters"] if row["in"] == "header"]

    assert [(row["name"], row["required"]) for row in headers] == [("Idempotency-Key", True)]


@pytest.mark.parametrize("path", ["/api/checkout/", "/api/payments/", "/api/payments/webhook/"])
def test_the_important_endpoints_have_examples(document: dict, path: str) -> None:
    operation = document["paths"][path]["post"]
    answers = [answer["content"]["application/json"] for answer in operation["responses"].values()]

    assert operation["requestBody"]["content"]["application/json"]["examples"]
    assert any("examples" in answer for answer in answers)


def test_every_endpoint_has_one_tag_and_the_error_format(document: dict) -> None:
    for path, operations in document["paths"].items():
        for operation in operations.values():
            error = operation["responses"]["default"]["content"]["application/json"]["schema"]
            assert error == {"$ref": "#/components/schemas/Error"}, path
            assert len(operation["tags"]) == 1, path

    assert set(document["components"]["schemas"]["ErrorBody"]["properties"]) == {"code", "message", "details"}
    assert document["paths"]["/api/admin/orders/"]["get"]["tags"] == ["admin: orders"]
    assert document["paths"]["/api/orders/"]["get"]["tags"] == ["orders"]
