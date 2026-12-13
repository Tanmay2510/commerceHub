import pytest
from django.db import IntegrityError

from apps.accounts.models import Role, User

pytestmark = pytest.mark.django_db

PASSWORD = "a-test-only-password"


def test_create_user_is_an_active_customer_with_a_hashed_password() -> None:
    user = User.objects.create_user(" Asha@Example.com ", PASSWORD)

    assert user.email == "asha@example.com"
    assert user.role == Role.CUSTOMER
    assert user.is_active
    assert user.password != PASSWORD
    assert user.check_password(PASSWORD)


def test_create_superuser_has_the_super_admin_role() -> None:
    assert User.objects.create_superuser("root@example.com", PASSWORD).role == Role.SUPER_ADMIN


def test_email_is_required() -> None:
    with pytest.raises(ValueError):
        User.objects.create_user("", PASSWORD)


def test_database_rejects_the_same_email_in_a_different_case() -> None:
    User.objects.create_user("asha@example.com", PASSWORD)

    # .create() skips create_user(), so only the database can stop this one.
    with pytest.raises(IntegrityError, match="user_email_unique_ignoring_case"):
        User.objects.create(email="ASHA@example.com")


def test_database_rejects_an_unknown_role() -> None:
    with pytest.raises(IntegrityError, match="user_role_valid"):
        User.objects.create(email="asha@example.com", role="OWNER")
