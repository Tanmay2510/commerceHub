from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.catalog.models import Category, Product
from apps.inventory.tests.conftest import make_stocked_product
from apps.orders.models import Order
from apps.orders.state_machine import transition
from apps.orders.tests.conftest import place_order
from apps.payments import gateway
from apps.payments.tests.conftest import pay, payment_settings, start_payment  # noqa: F401 (a fixture)


@dataclass
class Shop:
    """One order per situation. Totals are goods + 18% tax + 50 shipping."""

    lamp: Product
    bulb: Product
    shirt: Product
    paid: Order  # Asha, 2 lamps: 400 + 72 + 50 = 522
    paid_mixed: Order  # Asha, 1 shirt and 1 bulb: 600 + 108 + 50 = 758
    unpaid: Order  # Ravi, 1 shirt, still PENDING
    failed: Order  # Ravi, 1 lamp, payment failed
    cancelled: Order  # Ravi, 3 lamps, paid and then cancelled
    paid_too_late: Order  # Ravi, 1 lamp, cancelled before the payment succeeded
    refunded: Order  # Ravi, 5 bulbs, paid, delivered and then refunded


@pytest.fixture
def client(api_as: Callable[[User], APIClient], admin: User) -> APIClient:
    return api_as(admin)


@pytest.fixture
def lamp(db: None) -> Product:
    home = Category.objects.create(name="Home", slug="home")
    lighting = Category.objects.create(name="Lighting", slug="lighting", parent=home)
    return make_stocked_product(lighting, "LAMP-1", on_hand=100, name="Table Lamp", price="200.00")


@pytest.fixture
def shop(customer: User, other_customer: User, admin: User, lamp: Product) -> Shop:
    """The orders go through the real services, so the statuses and payments are combinations that really occur."""
    bulb = make_stocked_product(lamp.category, "BULB-1", on_hand=100, name="Bulb", price="100.00")
    fashion = Category.objects.create(name="Fashion", slug="fashion")
    shirt = make_stocked_product(fashion, "SHIRT-1", on_hand=100, name="Shirt", price="500.00")

    cancelled = paid_order(other_customer, (lamp, 3))
    transition(cancelled, "CANCELLED", other_customer, "Changed my mind")

    failed = place_order(other_customer, (lamp, 1))
    pay(start_payment(failed), gateway.FAILURE)

    paid_too_late = place_order(other_customer, (lamp, 1))
    late_payment = start_payment(paid_too_late)
    transition(paid_too_late, "CANCELLED", other_customer, "Too slow")
    pay(late_payment)

    refunded = paid_order(other_customer, (bulb, 5))
    for status in ("PROCESSING", "SHIPPED", "DELIVERED", "REFUNDED"):
        transition(refunded, status, admin, "Testing")

    return Shop(
        lamp=lamp,
        bulb=bulb,
        shirt=shirt,
        paid=paid_order(customer, (lamp, 2)),
        paid_mixed=paid_order(customer, (shirt, 1), (bulb, 1)),
        unpaid=place_order(other_customer, (shirt, 1)),
        failed=failed,
        cancelled=cancelled,
        paid_too_late=paid_too_late,
        refunded=refunded,
    )


def paid_order(user: User, *lines: tuple[Product, int]) -> Order:
    order = place_order(user, *lines)
    assert pay(start_payment(order)).data == {"status": "processed"}
    return order


def placed_at(order: Order, when: datetime) -> None:
    Order.objects.filter(pk=order.pk).update(created_at=when)
