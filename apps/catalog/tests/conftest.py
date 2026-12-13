import pytest

from apps.catalog.models import Category, Product
from apps.inventory.models import InventoryItem


@pytest.fixture
def electronics(db: None) -> Category:
    return Category.objects.create(name="Electronics", slug="electronics")


@pytest.fixture
def phones(electronics: Category) -> Category:
    return Category.objects.create(name="Phones", slug="phones", parent=electronics)


@pytest.fixture
def product(phones: Category) -> Product:
    return make_product(phones, sku="PH-1", name="Blue Phone", price="499.00")


def make_product(category: Category, sku: str, name: str = "Thing", price: str = "10.00", **fields) -> Product:
    product = Product.objects.create(category=category, sku=sku, slug=sku.lower(), name=name, price=price, **fields)
    InventoryItem.objects.create(product=product)  # Every real product has one, see catalog/services.py.
    return product
