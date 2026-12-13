from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.cart.models import Coupon, DiscountType
from apps.catalog.models import Category, Product
from apps.inventory.tests.conftest import make_stocked_product


@pytest.fixture
def category(db: None) -> Category:
    return Category.objects.create(name="Lighting", slug="lighting")


@pytest.fixture
def lamp(category: Category) -> Product:
    """₹200, 10 in stock."""
    return make_stocked_product(category, "LAMP-1", on_hand=10, name="Table Lamp", price="200.00")


def build_coupon(**fields) -> Coupon:
    """A valid 10% coupon that is not saved. Pass fields to change it."""
    now = timezone.now()
    defaults = {
        "code": "TEN",
        "discount_type": DiscountType.PERCENT,
        "value": Decimal("10"),
        "valid_from": now - timedelta(days=1),
        "valid_to": now + timedelta(days=1),
    }
    return Coupon(**{**defaults, **fields})


def make_coupon(**fields) -> Coupon:
    coupon = build_coupon(**fields)
    coupon.save()
    return coupon
