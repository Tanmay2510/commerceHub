import pytest

from apps.catalog.models import Category, Product
from apps.catalog.tests.conftest import make_product
from apps.inventory.models import InventoryItem


@pytest.fixture
def category(db: None) -> Category:
    return Category.objects.create(name="Lighting", slug="lighting")


@pytest.fixture
def lamp(category: Category) -> Product:
    """10 on hand, nothing reserved."""
    return make_stocked_product(category, "LAMP-1", on_hand=10, name="Table Lamp")


def make_stocked_product(category: Category, sku: str, on_hand: int, reserved: int = 0, **fields) -> Product:
    product = make_product(category, sku=sku, **fields)
    InventoryItem.objects.filter(product=product).update(on_hand=on_hand, reserved=reserved)
    return product


def stock_of(product: Product) -> tuple[int, int]:
    """(on_hand, reserved), read fresh from the database."""
    return InventoryItem.objects.values_list("on_hand", "reserved").get(product=product)
