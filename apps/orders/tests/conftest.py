from uuid import uuid4

import pytest
from rest_framework.response import Response
from rest_framework.test import APIClient

from apps.accounts.models import Address, User
from apps.cart.models import Cart, CartItem, Coupon
from apps.catalog.models import Category, Product
from apps.inventory.tests.conftest import make_stocked_product
from apps.orders.models import Order
from apps.orders.services import checkout

KEY = "checkout-key-1"


@pytest.fixture
def category(db: None) -> Category:
    return Category.objects.create(name="Lighting", slug="lighting")


@pytest.fixture
def lamp(category: Category) -> Product:
    """₹200, 10 in stock."""
    return make_stocked_product(category, "LAMP-1", on_hand=10, name="Table Lamp", price="200.00")


@pytest.fixture
def bulb(category: Category) -> Product:
    """₹49.99, 5 in stock."""
    return make_stocked_product(category, "BULB-1", on_hand=5, name="Bulb", price="49.99")


@pytest.fixture
def address(customer: User) -> Address:
    return make_address(customer)


def make_address(user: User, **fields) -> Address:
    defaults = {
        "label": "Home",
        "line1": "12 MG Road",
        "city": "Pune",
        "state": "Maharashtra",
        "postal_code": "411001",
        "country": "India",
        "phone": "+91 98765 43210",
    }
    return Address.objects.create(user=user, **{**defaults, **fields})


def fill_cart(user: User, *lines: tuple[Product, int], coupon: Coupon | None = None) -> Cart:
    """fill_cart(customer, (lamp, 2), (bulb, 1))"""
    cart, _ = Cart.objects.get_or_create(user=user)
    cart.coupon = coupon
    cart.save()
    for product, quantity in lines:
        CartItem.objects.create(cart=cart, product=product, quantity=quantity)
    return cart


def post_checkout(client: APIClient, address: Address, key: str = KEY, **body) -> Response:
    return client.post(
        "/api/checkout/",
        {"shipping_address_id": address.pk, **body},
        format="json",
        headers={"Idempotency-Key": key},
    )


def place_order(user: User, *lines: tuple[Product, int]) -> Order:
    """A PENDING order with its stock reserved: place_order(customer, (lamp, 2))"""
    fill_cart(user, *lines)
    order, _ = checkout(user, f"key-{uuid4()}", make_address(user).pk)
    return order


def set_status(order: Order, status: str) -> None:
    """Test setup only: skips the state machine, so nothing happens to the stock or the history."""
    Order.objects.filter(pk=order.pk).update(status=status)
