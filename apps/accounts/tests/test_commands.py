import pytest
from django.core.management import CommandError, call_command

from apps.accounts.models import Role, User
from apps.conftest import PASSWORD

pytestmark = pytest.mark.django_db


@pytest.fixture
def superadmin_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPERADMIN_EMAIL", "Root@Example.com")
    monkeypatch.setenv("SUPERADMIN_PASSWORD", PASSWORD)


def test_create_superadmin_is_safe_to_run_twice(superadmin_env: None) -> None:
    call_command("create_superadmin")
    call_command("create_superadmin")

    user = User.objects.get()
    assert user.email == "root@example.com"
    assert user.role == Role.SUPER_ADMIN
    assert user.check_password(PASSWORD)


def test_create_superadmin_never_promotes_an_existing_user(superadmin_env: None) -> None:
    User.objects.create_user("root@example.com", PASSWORD)

    with pytest.raises(CommandError, match="already exists"):
        call_command("create_superadmin")
    assert User.objects.get().role == Role.CUSTOMER


@pytest.mark.parametrize("password", ["", "password123"])
def test_create_superadmin_needs_a_strong_password(
    superadmin_env: None, monkeypatch: pytest.MonkeyPatch, password: str
) -> None:
    monkeypatch.setenv("SUPERADMIN_PASSWORD", password)

    with pytest.raises(CommandError):
        call_command("create_superadmin")
    assert not User.objects.exists()


def test_seed_demo_users_creates_one_user_per_role(settings, monkeypatch: pytest.MonkeyPatch) -> None:
    settings.DEBUG = True
    monkeypatch.setenv("DEMO_USER_PASSWORD", PASSWORD)

    call_command("seed_demo_users")
    call_command("seed_demo_users")

    assert sorted(User.objects.values_list("role", flat=True)) == sorted(Role.values)


def test_seed_demo_users_refuses_to_run_outside_development(settings, monkeypatch: pytest.MonkeyPatch) -> None:
    settings.DEBUG = False
    monkeypatch.setenv("DEMO_USER_PASSWORD", PASSWORD)

    with pytest.raises(CommandError, match="development"):
        call_command("seed_demo_users")
    assert not User.objects.exists()
