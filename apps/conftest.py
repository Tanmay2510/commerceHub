"""Fixtures shared by every app's tests. pytest passes them to a test by argument name."""

from collections.abc import Callable

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts.models import Role, User

PASSWORD = "a-test-only-password"


@pytest.fixture(autouse=True)
def fresh_throttle_counts() -> None:
    """Request counts live in the cache, which is not rolled back. Without this, tests would use up each other's logins."""
    cache.clear()


@pytest.fixture
def customer(db: None) -> User:
    return User.objects.create_user("asha@example.com", PASSWORD, first_name="Asha")


@pytest.fixture
def other_customer(db: None) -> User:
    return User.objects.create_user("ravi@example.com", PASSWORD, first_name="Ravi")


@pytest.fixture
def admin(db: None) -> User:
    return User.objects.create_user("admin@example.com", PASSWORD, role=Role.ADMIN)


@pytest.fixture
def super_admin(db: None) -> User:
    return User.objects.create_user("root@example.com", PASSWORD, role=Role.SUPER_ADMIN)


@pytest.fixture
def api() -> APIClient:
    """A client that is not logged in."""
    return APIClient()


@pytest.fixture
def api_as() -> Callable[[User], APIClient]:
    """api_as(user) gives a client logged in as that user, without going through the login endpoint."""

    def make_client(user: User) -> APIClient:
        client = APIClient()
        client.force_authenticate(user)
        return client

    return make_client
