"""Unpaid orders give their stock back after RESERVATION_TTL_MINUTES."""

from threading import Barrier

import pytest
from django.core.management import call_command
from django.db import transaction

from apps.accounts.models import User
from apps.catalog.models import Product
from apps.inventory.exceptions import InsufficientReservation
from apps.inventory.models import InventoryItem, StockMovement
from apps.inventory.tests.conftest import make_stocked_product, stock_of
from apps.inventory.tests.test_concurrency import run_together
from apps.orders.models import Order
from apps.orders.tests.conftest import place_order, set_status
from apps.orders.tests.test_checkout_scenarios import wait_after
from apps.payments import services
from apps.payments.models import Payment
from apps.payments.services import expire_reservations
from apps.payments.tests.conftest import make_old, pay, states

pytestmark = pytest.mark.django_db


def status_of(order: Order) -> str:
    return Order.objects.values_list("status", flat=True).get(pk=order.pk)


def test_expiry_releases_once_and_is_safe_to_run_twice(
    order: Order, other_customer: User, lamp: Product, capsys: pytest.CaptureFixture
) -> None:
    fresh = place_order(other_customer, (lamp, 3))  # Too young to expire. A second release would take its units.
    make_old(order)

    call_command("expire_reservations")
    call_command("expire_reservations")

    assert capsys.readouterr().out.splitlines() == ["Expired orders: 1", "Expired orders: 0"]
    assert (status_of(order), status_of(fresh)) == ("CANCELLED", "PENDING")
    last = order.history.last()
    assert (last.to_status, last.actor, last.reason) == ("CANCELLED", None, "Reservation expired")
    assert stock_of(lamp) == (10, 3)
    assert StockMovement.objects.filter(movement_type="RELEASE").count() == 1


@pytest.mark.django_db(transaction=True)
def test_two_expiry_runs_at_the_same_moment(
    order: Order, other_customer: User, lamp: Product, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Both runs have the order on their list before either cancels it."""
    place_order(other_customer, (lamp, 3))
    make_old(order)
    monkeypatch.setattr(services, "_overdue_order_ids", wait_after(services._overdue_order_ids, Barrier(2)))
    counts = []

    errors = run_together([lambda: counts.append(expire_reservations())] * 2)

    assert errors == []
    assert sorted(counts) == [0, 1]
    assert stock_of(lamp) == (10, 3)
    assert order.history.filter(to_status="CANCELLED").count() == 1


@pytest.mark.django_db(transaction=True)
def test_an_order_that_is_being_worked_on_is_skipped(order: Order) -> None:
    """Here the test holds the lock, as a webhook would. Without skip_locked the command would wait for it."""
    make_old(order)
    counts = []

    def expire_without_waiting() -> None:
        with transaction.atomic(), transaction.get_connection().cursor() as cursor:
            cursor.execute("SET LOCAL lock_timeout = '3s'")  # Waiting becomes an error instead of a hanging test.
            counts.append(expire_reservations())

    with transaction.atomic():
        Order.objects.select_for_update().get(pk=order.pk)
        errors = run_together([expire_without_waiting])

    assert (errors, counts) == ([], [0])
    assert expire_reservations() == 1


def test_an_order_paid_after_the_list_was_made_is_not_cancelled(
    order: Order, payment: Payment, lamp: Product, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CONFIRMED -> CANCELLED is an allowed move, so the state machine would not stop this. The second look does."""
    make_old(order)
    list_orders = services._overdue_order_ids

    def list_then_customer_pays() -> list[int]:
        order_ids = list_orders()
        pay(payment)
        return order_ids

    monkeypatch.setattr(services, "_overdue_order_ids", list_then_customer_pays)

    assert expire_reservations() == 0

    assert states(payment) == ("CONFIRMED", "SUCCEEDED", "NONE")
    assert stock_of(lamp) == (10, 2)


def test_ttl_setting_decides_what_is_old(order: Order, settings) -> None:
    make_old(order, minutes=31)
    settings.RESERVATION_TTL_MINUTES = 32
    assert expire_reservations() == 0

    settings.RESERVATION_TTL_MINUTES = 30
    assert expire_reservations() == 1


@pytest.mark.parametrize("status", ["CONFIRMED", "PROCESSING", "SHIPPED", "CANCELLED"])
def test_only_pending_orders_expire(order: Order, status: str) -> None:
    set_status(order, status)
    make_old(order)

    assert expire_reservations() == 0


def test_an_order_with_a_successful_payment_is_never_expired(order: Order, payment: Payment) -> None:
    """PENDING and paid should not exist. If a bug makes one, the customer must not lose the order."""
    make_old(order)
    Payment.objects.filter(pk=payment.pk).update(status="SUCCEEDED")

    assert expire_reservations() == 0


def test_payment_that_succeeds_after_expiry_is_marked_for_refund(
    order: Order, payment: Payment, lamp: Product
) -> None:
    make_old(order)
    assert expire_reservations() == 1

    assert pay(payment).data == {"status": "refund_pending"}

    assert states(payment) == ("CANCELLED", "SUCCEEDED", "REFUND_PENDING")
    assert stock_of(lamp) == (10, 0)


def test_one_broken_order_does_not_stop_the_others(
    order: Order, customer: User, category, caplog: pytest.LogCaptureFixture
) -> None:
    bulb = make_stocked_product(category, "BULB-1", on_hand=5)
    second = place_order(customer, (bulb, 1))
    for old in (order, second):
        make_old(old)
    InventoryItem.objects.exclude(product=bulb).update(reserved=0)  # The first order's reservation is gone.

    assert expire_reservations() == 1

    assert (status_of(order), status_of(second)) == ("PENDING", "CANCELLED")
    assert caplog.records[-1].exc_info[0] is InsufficientReservation
