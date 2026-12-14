"""Too many requests from one address get a 429. The limits are in config/settings/base.py."""

import pytest
from rest_framework.response import Response
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.conftest import PASSWORD

LOGIN = "/api/auth/login/"


def log_in(api: APIClient, password: str = "wrong-password", **headers: str) -> Response:
    return api.post(LOGIN, {"email": "asha@example.com", "password": password}, headers=headers)


def test_guessing_a_password_is_stopped(api: APIClient, customer: User) -> None:
    statuses = [log_in(api).status_code for _ in range(10)]
    refused = log_in(api, PASSWORD)

    assert statuses == [401] * 10
    assert refused.status_code == 429  # Even with the right password.
    assert refused.data["error"]["code"] == "THROTTLED"
    assert 0 < int(refused.headers["Retry-After"]) <= 60
    assert api.get("/api/products/").status_code == 200  # The rest of the shop still works.


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("url", "limit"),
    [("/api/auth/register/", 20), ("/api/auth/password-reset/", 10), ("/api/auth/password-reset/confirm/", 10)],
)
def test_other_public_forms_are_limited(api: APIClient, url: str, limit: int) -> None:
    statuses = [api.post(url, {}).status_code for _ in range(limit + 1)]

    assert statuses == [400] * limit + [429]


def test_a_made_up_address_does_not_help(api: APIClient, customer: User) -> None:
    statuses = [log_in(api, **{"X-Forwarded-For": f"10.0.0.{number}"}).status_code for number in range(11)]

    assert statuses == [401] * 10 + [429]


def test_behind_one_proxy_each_visitor_has_their_own_limit(api: APIClient, customer: User, settings) -> None:
    """The proxy adds the address it saw at the end. What comes before it was sent by the visitor, and is not trusted."""
    settings.REST_FRAMEWORK = {**settings.REST_FRAMEWORK, "NUM_PROXIES": 1}

    first = [log_in(api, **{"X-Forwarded-For": f"10.0.0.{number}, 203.0.113.1"}).status_code for number in range(11)]
    second = log_in(api, **{"X-Forwarded-For": "203.0.113.2"})

    assert first == [401] * 10 + [429]
    assert second.status_code == 401
