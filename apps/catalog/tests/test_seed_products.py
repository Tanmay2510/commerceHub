import pytest
from django.core.management import CommandError, call_command
from django.db.models import Sum

from apps.catalog.models import Category, Product
from apps.inventory.models import InventoryItem, StockMovement

pytestmark = pytest.mark.django_db


def test_seed_products_creates_visible_products_in_subcategories() -> None:
    call_command("seed_products", count=30)

    assert Product.objects.visible().count() == 30
    assert not Product.objects.filter(category__parent=None).exists()
    assert not Product.objects.filter(price__lte=0).exists()


def test_seed_products_can_run_again_to_add_more() -> None:
    call_command("seed_products", count=10)
    categories = Category.objects.count()
    call_command("seed_products", count=5)

    assert Product.objects.count() == 15
    assert Category.objects.count() == categories


def test_seed_products_rejects_a_count_below_one() -> None:
    with pytest.raises(CommandError, match="1 or more"):
        call_command("seed_products", count=0)


def test_seeded_products_have_stock_that_matches_the_ledger() -> None:
    call_command("seed_products", count=30)

    on_hand = InventoryItem.objects.aggregate(total=Sum("on_hand"))["total"]
    assert InventoryItem.objects.count() == 30
    assert on_hand == StockMovement.objects.aggregate(total=Sum("on_hand_change"))["total"] > 0
