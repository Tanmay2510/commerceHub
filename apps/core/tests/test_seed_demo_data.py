import pytest
from django.core.management import CommandError, call_command

from apps.accounts.models import Role, User
from apps.catalog.models import Product
from apps.conftest import PASSWORD
from apps.inventory.models import InventoryItem

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def demo_environment(settings, monkeypatch: pytest.MonkeyPatch) -> None:
    """Like the deployed demo: DEBUG off, simulator on."""
    settings.DEBUG = False
    settings.ENABLE_PAYMENT_SIMULATOR = True
    monkeypatch.setenv("DEMO_USER_PASSWORD", PASSWORD)


def test_creates_a_shop_that_can_be_used_at_once() -> None:
    call_command("seed_demo_data")

    assert sorted(User.objects.values_list("role", flat=True)) == [Role.ADMIN, Role.CUSTOMER]
    assert all(user.check_password(PASSWORD) for user in User.objects.all())
    assert Product.objects.visible().count() == 60
    assert InventoryItem.objects.filter(on_hand__gt=0).exists()


def test_running_it_again_changes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    call_command("seed_demo_data")
    monkeypatch.setenv("DEMO_USER_PASSWORD", "another-test-only-password")
    call_command("seed_demo_data")

    assert (User.objects.count(), Product.objects.count()) == (2, 60)
    assert all(user.check_password(PASSWORD) for user in User.objects.all())


def test_refuses_to_run_in_a_real_shop(settings) -> None:
    settings.ENABLE_PAYMENT_SIMULATOR = False

    with pytest.raises(CommandError, match="only runs"):
        call_command("seed_demo_data")
    assert not User.objects.exists()


@pytest.mark.parametrize("password", ["", "password123", "replace-me"])
def test_needs_a_strong_password(monkeypatch: pytest.MonkeyPatch, password: str) -> None:
    monkeypatch.setenv("DEMO_USER_PASSWORD", password)

    with pytest.raises(CommandError, match="DEMO_USER_PASSWORD"):
        call_command("seed_demo_data")
    assert not User.objects.exists() and not Product.objects.exists()
