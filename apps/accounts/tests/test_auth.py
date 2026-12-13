"""Registration, login, tokens and logout. These use real tokens, not force_authenticate."""

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.conftest import PASSWORD

pytestmark = pytest.mark.django_db

NEW_USER = {"email": "Meera@Example.com", "password": PASSWORD, "first_name": "Meera", "last_name": "Shah"}


def log_in(api: APIClient, email: str = "asha@example.com", password: str = PASSWORD) -> dict[str, str]:
    response = api.post("/api/auth/login/", {"email": email, "password": password})
    assert response.status_code == 200, response.data
    return response.data


def get_me(api: APIClient, access: str):
    return api.get("/api/auth/me/", headers={"Authorization": f"Bearer {access}"})


# --- Registration ---


def test_register_creates_a_customer_and_never_returns_the_password(api: APIClient) -> None:
    response = api.post("/api/auth/register/", NEW_USER)

    assert response.status_code == 201
    assert set(response.data) == {"id", "email", "first_name", "last_name", "role", "created_at"}
    user = User.objects.get()
    assert user.email == "meera@example.com"
    assert user.role == Role.CUSTOMER
    assert user.check_password(PASSWORD)


def test_role_cannot_be_set_at_registration(api: APIClient) -> None:
    response = api.post("/api/auth/register/", {**NEW_USER, "role": "SUPER_ADMIN", "is_active": False})

    assert response.status_code == 201
    assert response.data["role"] == "CUSTOMER"
    user = User.objects.get()
    assert user.role == Role.CUSTOMER
    assert user.is_active


def test_duplicate_email_in_a_different_case_is_rejected(api: APIClient, customer: User) -> None:
    response = api.post("/api/auth/register/", {**NEW_USER, "email": "ASHA@example.com"})

    assert response.status_code == 409
    assert response.data["error"]["code"] == "EMAIL_ALREADY_REGISTERED"
    assert User.objects.count() == 1


@pytest.mark.parametrize("password", ["short1", "password123", "8273645546372819", "meera@example.com"])
def test_register_rejects_weak_passwords(api: APIClient, password: str) -> None:
    response = api.post("/api/auth/register/", {**NEW_USER, "password": password})

    assert response.status_code == 400
    assert response.data["error"]["code"] == "WEAK_PASSWORD"
    assert response.data["error"]["details"]["password"]
    assert not User.objects.exists()


def test_register_reports_missing_and_invalid_fields(api: APIClient) -> None:
    response = api.post("/api/auth/register/", {"email": "not-an-email"})

    assert response.status_code == 400
    assert set(response.data["error"]["details"]) == {"email", "password"}


# --- Login ---


def test_login_returns_tokens_that_work(api: APIClient, customer: User) -> None:
    tokens = log_in(api)

    assert set(tokens) == {"access", "refresh"}
    assert get_me(api, tokens["access"]).data["email"] == "asha@example.com"
    customer.refresh_from_db()
    assert customer.last_login is not None


def test_login_works_when_the_email_is_typed_in_a_different_case(api: APIClient, customer: User) -> None:
    assert log_in(api, email="ASHA@Example.COM")["access"]


def test_wrong_password_and_unknown_email_get_the_same_answer(api: APIClient, customer: User) -> None:
    wrong = api.post("/api/auth/login/", {"email": "asha@example.com", "password": "wrong-password"})
    unknown = api.post("/api/auth/login/", {"email": "nobody@example.com", "password": PASSWORD})

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.data == unknown.data
    assert wrong.data["error"]["code"] == "INVALID_CREDENTIALS"


def test_inactive_user_cannot_log_in(api: APIClient, customer: User) -> None:
    User.objects.update(is_active=False)

    response = api.post("/api/auth/login/", {"email": "asha@example.com", "password": PASSWORD})

    assert response.status_code == 403
    assert response.data["error"]["code"] == "ACCOUNT_INACTIVE"
    assert "deactivated" in response.data["error"]["message"]


def test_inactive_status_is_not_revealed_without_the_right_password(api: APIClient, customer: User) -> None:
    User.objects.update(is_active=False)

    response = api.post("/api/auth/login/", {"email": "asha@example.com", "password": "wrong-password"})

    assert response.data["error"]["code"] == "INVALID_CREDENTIALS"


def test_login_ignores_a_stale_token_in_the_header(api: APIClient, customer: User) -> None:
    api.credentials(HTTP_AUTHORIZATION="Bearer expired-or-broken")

    assert log_in(api)["access"]


# --- Tokens and logout ---


def test_refresh_returns_a_new_access_token(api: APIClient, customer: User) -> None:
    response = api.post("/api/auth/token/refresh/", {"refresh": log_in(api)["refresh"]})

    assert response.status_code == 200
    assert get_me(api, response.data["access"]).status_code == 200


def test_logout_blacklists_the_refresh_token(api: APIClient, customer: User) -> None:
    refresh = log_in(api)["refresh"]

    assert api.post("/api/auth/logout/", {"refresh": refresh}).status_code == 200

    # Logging out again and refreshing both fail.
    for url in ("/api/auth/logout/", "/api/auth/token/refresh/"):
        response = api.post(url, {"refresh": refresh})
        assert response.status_code == 401
        assert response.data["error"]["code"] == "TOKEN_NOT_VALID"


def test_invalid_access_token_uses_the_error_format(api: APIClient) -> None:
    response = get_me(api, "broken")

    assert response.status_code == 401
    assert response.data["error"]["code"] == "TOKEN_NOT_VALID"


def test_deactivation_takes_effect_on_existing_tokens(api: APIClient, customer: User) -> None:
    tokens = log_in(api)
    User.objects.update(is_active=False)

    assert get_me(api, tokens["access"]).status_code == 401
    assert api.post("/api/auth/token/refresh/", {"refresh": tokens["refresh"]}).status_code == 401
