import pytest
from rest_framework.test import APIClient

from apps.accounts.models import Role, User
from apps.conftest import PASSWORD

pytestmark = pytest.mark.django_db


def url(user: User) -> str:
    return f"/api/admin/users/{user.pk}/"


# --- Who gets in ---


def test_admin_endpoints_reject_customers_and_visitors(
    api: APIClient, api_as, customer: User, other_customer: User
) -> None:
    for client, status in ((api, 401), (api_as(customer), 403)):
        assert client.get("/api/admin/users/").status_code == status
        assert client.patch(url(other_customer), {"is_active": False}).status_code == status
    other_customer.refresh_from_db()
    assert other_customer.is_active


# --- List ---


def test_list_is_paginated_and_hides_passwords(api_as, admin: User, customer: User) -> None:
    response = api_as(admin).get("/api/admin/users/", {"page_size": 1})

    assert response.status_code == 200
    assert response.data["count"] == 2
    assert len(response.data["results"]) == 1
    assert "password" not in response.data["results"][0]


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ({"search": "ASHA"}, {"asha@example.com"}),
        ({"role": "ADMIN"}, {"admin@example.com"}),
        ({"is_active": "false"}, {"ravi@example.com"}),
        ({"role": "CUSTOMER", "is_active": "true"}, {"asha@example.com"}),
    ],
)
def test_list_search_and_filters(
    api_as, admin: User, customer: User, other_customer: User, query: dict[str, str], expected: set[str]
) -> None:
    User.objects.filter(pk=other_customer.pk).update(is_active=False)

    response = api_as(admin).get("/api/admin/users/", query)

    assert {row["email"] for row in response.data["results"]} == expected


def test_list_rejects_an_unknown_role_filter(api_as, admin: User) -> None:
    response = api_as(admin).get("/api/admin/users/", {"role": "OWNER"})

    assert response.status_code == 400
    assert response.data["error"]["code"] == "VALIDATION_ERROR"


# --- Update ---


def test_admin_deactivates_and_reactivates_a_customer(api_as, admin: User, customer: User) -> None:
    for is_active in (False, True):
        response = api_as(admin).patch(url(customer), {"is_active": is_active})

        assert response.status_code == 200
        customer.refresh_from_db()
        assert customer.is_active is is_active


@pytest.mark.parametrize("change", [{"is_active": False}, {"role": "CUSTOMER"}])
@pytest.mark.parametrize("who", ["admin", "super_admin"])
def test_nobody_can_remove_their_own_access(api_as, request, who: str, change: dict[str, object]) -> None:
    user = request.getfixturevalue(who)

    response = api_as(user).patch(url(user), change)

    assert response.status_code == 409
    assert response.data["error"]["code"] == "CANNOT_CHANGE_OWN_ACCESS"


def test_admin_cannot_change_roles(api_as, admin: User, customer: User) -> None:
    response = api_as(admin).patch(url(customer), {"role": "ADMIN"})

    assert response.status_code == 403
    assert response.data["error"]["code"] == "SUPER_ADMIN_REQUIRED"
    customer.refresh_from_db()
    assert customer.role == Role.CUSTOMER


@pytest.mark.parametrize("role", [Role.ADMIN, Role.SUPER_ADMIN])
def test_admin_cannot_touch_other_admins(api_as, admin: User, role: str) -> None:
    target = User.objects.create_user("target@example.com", PASSWORD, role=role)

    response = api_as(admin).patch(url(target), {"is_active": False})

    assert response.status_code == 403
    target.refresh_from_db()
    assert target.is_active


def test_super_admin_changes_roles_and_deactivates_admins(
    api_as, super_admin: User, admin: User, customer: User
) -> None:
    client = api_as(super_admin)

    assert client.patch(url(customer), {"role": "ADMIN"}).data["role"] == "ADMIN"
    assert client.patch(url(admin), {"is_active": False}).data["is_active"] is False


def test_other_fields_and_unchanged_values_are_ignored(api_as, admin: User, customer: User) -> None:
    response = api_as(admin).patch(
        url(customer), {"email": "hacked@example.com", "role": "CUSTOMER", "is_active": True}
    )

    assert response.status_code == 200
    customer.refresh_from_db()
    assert customer.email == "asha@example.com"


def test_update_rejects_an_unknown_role_and_an_unknown_user(api_as, super_admin: User, customer: User) -> None:
    client = api_as(super_admin)

    assert client.patch(url(customer), {"role": "OWNER"}).status_code == 400
    missing = client.patch("/api/admin/users/999999/", {"is_active": False})
    assert missing.status_code == 404
    assert missing.data["error"]["code"] == "NOT_FOUND"
