import re

import pytest
from django.core import mail
from rest_framework.test import APIClient

from apps.accounts import services
from apps.accounts.models import Role, User
from apps.conftest import PASSWORD

pytestmark = pytest.mark.django_db

NEW_PASSWORD = "another-test-only-password"


def can_log_in(api: APIClient, password: str) -> bool:
    response = api.post("/api/auth/login/", {"email": "asha@example.com", "password": password})
    return response.status_code == 200


# --- Profile ---


def test_profile_requires_login(api: APIClient) -> None:
    assert api.get("/api/auth/me/").status_code == 401
    assert api.patch("/api/auth/me/", {"first_name": "X"}).status_code == 401


def test_customer_reads_and_updates_only_their_own_profile(api_as, customer: User, other_customer: User) -> None:
    client = api_as(customer)

    assert client.get("/api/auth/me/").data["id"] == customer.pk
    # Sending another user's id does not redirect the update to them.
    response = client.patch("/api/auth/me/", {"id": other_customer.pk, "first_name": "Changed"})

    assert response.status_code == 200
    assert response.data["id"] == customer.pk
    assert response.data["first_name"] == "Changed"
    other_customer.refresh_from_db()
    assert other_customer.first_name == "Ravi"


def test_profile_update_cannot_change_role_email_or_status(api_as, customer: User) -> None:
    api_as(customer).patch("/api/auth/me/", {"role": "ADMIN", "email": "new@example.com", "is_active": False})

    customer.refresh_from_db()
    assert customer.role == Role.CUSTOMER
    assert customer.email == "asha@example.com"
    assert customer.is_active


def test_profile_update_does_not_undo_a_deactivation_made_at_the_same_time(customer: User) -> None:
    # `customer` was loaded while active. An admin deactivates the row before the profile is saved.
    User.objects.filter(pk=customer.pk).update(is_active=False)

    services.update_profile(customer, {"first_name": "Changed"})

    customer.refresh_from_db()
    assert customer.first_name == "Changed"
    assert not customer.is_active


# --- Password change ---


def test_change_password(api: APIClient, api_as, customer: User) -> None:
    response = api_as(customer).post(
        "/api/auth/change-password/", {"current_password": PASSWORD, "new_password": NEW_PASSWORD}
    )

    assert response.status_code == 204
    assert not can_log_in(api, PASSWORD)
    assert can_log_in(api, NEW_PASSWORD)


@pytest.mark.parametrize(
    ("current", "new", "code"),
    [("wrong-password", NEW_PASSWORD, "INCORRECT_PASSWORD"), (PASSWORD, "password123", "WEAK_PASSWORD")],
)
def test_change_password_is_refused(api: APIClient, api_as, customer: User, current: str, new: str, code: str) -> None:
    response = api_as(customer).post(
        "/api/auth/change-password/", {"current_password": current, "new_password": new}
    )

    assert response.status_code == 400
    assert response.data["error"]["code"] == code
    assert can_log_in(api, PASSWORD)


def test_change_password_requires_login(api: APIClient) -> None:
    assert api.post("/api/auth/change-password/", {}).status_code == 401


def test_changing_the_password_ends_only_that_users_sessions(api: APIClient, customer: User, other_customer: User) -> None:
    mine = services.login("asha@example.com", PASSWORD)
    theirs = services.login("ravi@example.com", PASSWORD)

    services.change_password(customer, PASSWORD, NEW_PASSWORD)

    assert api.post("/api/auth/token/refresh/", {"refresh": mine.refresh}).status_code == 401
    assert api.post("/api/auth/token/refresh/", {"refresh": theirs.refresh}).status_code == 200


# --- Password reset ---


def request_reset(api: APIClient, email: str = "asha@example.com") -> dict[str, str]:
    """Ask for a reset and read user_id and token from the email, as the user would."""
    assert api.post("/api/auth/password-reset/", {"email": email}).status_code == 200
    body = mail.outbox[-1].body
    return dict(re.findall(r"^(user_id|token): (\S+)$", body, flags=re.MULTILINE))


def confirm_reset(api: APIClient, reset: dict[str, str], password: str = NEW_PASSWORD):
    return api.post("/api/auth/password-reset/confirm/", {**reset, "new_password": password})


def test_password_reset_flow(api: APIClient, customer: User) -> None:
    session = services.login("asha@example.com", PASSWORD)

    response = confirm_reset(api, request_reset(api))

    assert response.status_code == 204
    assert mail.outbox[0].to == ["asha@example.com"]
    assert api.post("/api/auth/token/refresh/", {"refresh": session.refresh}).status_code == 401
    assert not can_log_in(api, PASSWORD)
    assert can_log_in(api, NEW_PASSWORD)


def test_password_reset_works_when_the_email_is_typed_in_a_different_case(api: APIClient, customer: User) -> None:
    assert confirm_reset(api, request_reset(api, email="ASHA@Example.COM")).status_code == 204


def test_password_reset_never_reveals_whether_an_email_exists(
    api: APIClient, customer: User, other_customer: User
) -> None:
    User.objects.filter(pk=other_customer.pk).update(is_active=False)

    known, unknown, inactive = (
        api.post("/api/auth/password-reset/", {"email": email})
        for email in ("asha@example.com", "nobody@example.com", "ravi@example.com")
    )

    assert known.status_code == unknown.status_code == inactive.status_code == 200
    assert known.data == unknown.data == inactive.data
    assert [message.to for message in mail.outbox] == [["asha@example.com"]]


def test_reset_token_works_only_once(api: APIClient, customer: User) -> None:
    reset = request_reset(api)
    assert confirm_reset(api, reset).status_code == 204

    response = confirm_reset(api, reset, password="a-third-test-only-password")

    assert response.status_code == 400
    assert response.data["error"]["code"] == "INVALID_RESET_TOKEN"


def test_reset_token_expires(api: APIClient, customer: User, settings) -> None:
    reset = request_reset(api)
    settings.PASSWORD_RESET_TIMEOUT = -1

    assert confirm_reset(api, reset).status_code == 400


def test_reset_token_of_one_user_does_not_work_for_another(
    api: APIClient, customer: User, other_customer: User
) -> None:
    reset = {**request_reset(api), "user_id": other_customer.pk}

    assert confirm_reset(api, reset).status_code == 400


@pytest.mark.parametrize("user_id", [0, 999_999, 10**30])
def test_reset_with_an_unknown_user_is_refused(api: APIClient, customer: User, user_id: int) -> None:
    response = confirm_reset(api, {"user_id": user_id, "token": "x"})

    assert response.data["error"]["code"] == "INVALID_RESET_TOKEN"


def test_weak_password_does_not_use_up_the_reset_token(api: APIClient, customer: User) -> None:
    reset = request_reset(api)

    assert confirm_reset(api, reset, password="password123").data["error"]["code"] == "WEAK_PASSWORD"
    assert confirm_reset(api, reset).status_code == 204
