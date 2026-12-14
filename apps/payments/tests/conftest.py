from datetime import timedelta
from uuid import uuid4

import pytest
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.catalog.models import Category, Product
from apps.inventory.tests.conftest import make_stocked_product
from apps.orders.models import Order
from apps.orders.tests.conftest import place_order
from apps.payments import gateway
from apps.payments.models import Payment
from apps.payments.services import initiate_payment

KEY = "payment-key-1"


@pytest.fixture(autouse=True)
def payment_settings(settings) -> None:
    """The tests must not depend on what is in .env."""
    settings.PAYMENT_WEBHOOK_SECRET = "a-test-only-secret"
    settings.ENABLE_PAYMENT_SIMULATOR = True
    settings.RESERVATION_TTL_MINUTES = 30


@pytest.fixture
def category(db: None) -> Category:
    return Category.objects.create(name="Lighting", slug="lighting")


@pytest.fixture
def lamp(category: Category) -> Product:
    """₹200, 10 in stock."""
    return make_stocked_product(category, "LAMP-1", on_hand=10, name="Table Lamp", price="200.00")


@pytest.fixture
def order(customer: User, lamp: Product) -> Order:
    """PENDING, with 2 of 10 lamps reserved. 400 + 72 tax + 50 shipping = ₹522."""
    return place_order(customer, (lamp, 2))


@pytest.fixture
def payment(order: Order) -> Payment:
    """INITIATED."""
    return start_payment(order)


def start_payment(order: Order) -> Payment:
    payment, _ = initiate_payment(order.user, order.pk, f"key-{uuid4()}")
    return payment


def send_event(raw_body: bytes, signature: str | None = None) -> Response:
    """Deliver a webhook the way the provider does: no login, only a signature. Correctly signed unless told otherwise."""
    signature = gateway.sign(raw_body) if signature is None else signature
    return APIClient().post(
        "/api/payments/webhook/", raw_body, content_type="application/json", headers={"X-Signature": signature}
    )


def pay(payment: Payment, outcome: str = gateway.SUCCESS) -> Response:
    """The provider reports a result, as a new event."""
    return send_event(gateway.build_event(payment, outcome))


def make_old(order: Order, minutes: int = 31) -> None:
    Order.objects.filter(pk=order.pk).update(created_at=timezone.now() - timedelta(minutes=minutes))


def states(payment: Payment) -> tuple[str, str, str]:
    """(order status, payment status, refund status), read fresh from the database."""
    return Payment.objects.values_list("order__status", "status", "refund_status").get(pk=payment.pk)
