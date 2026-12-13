"""The transition table, and the stock effect and history row that go with each move."""

import pytest

from apps.accounts.models import User
from apps.catalog.models import Product
from apps.inventory.exceptions import StockMovementAlreadyRecorded
from apps.inventory.models import StockMovement
from apps.inventory.tests.conftest import stock_of
from apps.orders import state_machine
from apps.orders.exceptions import InvalidTransition
from apps.orders.models import Order, OrderStatus, OrderStatusHistory
from apps.orders.state_machine import transition
from apps.orders.tests.conftest import place_order, set_status

pytestmark = pytest.mark.django_db

# Written out again on purpose. Importing the table from the code would only compare it with itself.
ALLOWED = {
    ("PENDING", "CONFIRMED"),
    ("PENDING", "CANCELLED"),
    ("PENDING", "PAYMENT_FAILED"),
    ("CONFIRMED", "PROCESSING"),
    ("CONFIRMED", "CANCELLED"),
    ("PROCESSING", "SHIPPED"),
    ("PROCESSING", "CANCELLED"),
    ("SHIPPED", "DELIVERED"),
    ("DELIVERED", "REFUNDED"),
}
ADMIN_ONLY = {
    ("CONFIRMED", "PROCESSING"),
    ("PROCESSING", "SHIPPED"),
    ("PROCESSING", "CANCELLED"),
    ("SHIPPED", "DELIVERED"),
    ("DELIVERED", "REFUNDED"),
}


@pytest.fixture
def order(customer: User, lamp: Product, bulb: Product) -> Order:
    """PENDING, with 2 lamps (of 10) and 1 bulb (of 5) reserved."""
    return place_order(customer, (lamp, 2), (bulb, 1))


def movements(order: Order, movement_type: str) -> list[tuple[int, int, int]]:
    """(product id, on_hand change, reserved change) of the order's ledger lines of this type."""
    lines = StockMovement.objects.filter(reference=f"order:{order.pk}", movement_type=movement_type)
    return list(
        lines.order_by("id").values_list("inventory_item__product_id", "on_hand_change", "reserved_change")
    )


@pytest.mark.parametrize("to_status", OrderStatus)
@pytest.mark.parametrize("from_status", OrderStatus)
def test_every_status_pair(order: Order, admin: User, from_status: OrderStatus, to_status: OrderStatus) -> None:
    set_status(order, from_status)

    if (from_status, to_status) in ALLOWED:
        assert transition(order, to_status, admin, "Testing").status == to_status
        order.refresh_from_db()
        assert order.status == to_status
    else:
        with pytest.raises(InvalidTransition) as error:
            transition(order, to_status, admin, "Testing")
        assert (error.value.code, error.value.http_status) == ("INVALID_TRANSITION", 409)
        assert error.value.details == {"from_status": from_status, "to_status": to_status}
        order.refresh_from_db()
        assert order.status == from_status
        assert order.history.count() == 1  # Only the row from checkout.


@pytest.mark.parametrize("who", ["customer", "system"])
@pytest.mark.parametrize(("from_status", "to_status"), sorted(ALLOWED))
def test_moves_that_need_an_admin(
    order: Order, customer: User, who: str, from_status: str, to_status: str
) -> None:
    set_status(order, from_status)
    actor = customer if who == "customer" else None

    if (from_status, to_status) in ADMIN_ONLY:
        with pytest.raises(InvalidTransition, match="Only an admin"):
            transition(order, OrderStatus(to_status), actor, "Testing")
    else:
        assert transition(order, OrderStatus(to_status), actor, "Testing").status == to_status


def test_super_admin_may_do_what_an_admin_may(order: Order, super_admin: User) -> None:
    set_status(order, "CONFIRMED")

    assert transition(order, OrderStatus.PROCESSING, super_admin, "Picking").status == "PROCESSING"


@pytest.mark.parametrize(
    ("from_status", "to_status"),
    [
        ("PENDING", "CANCELLED"),
        ("CONFIRMED", "CANCELLED"),
        ("PROCESSING", "CANCELLED"),
        ("PENDING", "PAYMENT_FAILED"),
    ],
)
def test_cancelled_and_payment_failed_release_the_stock(
    order: Order, admin: User, lamp: Product, bulb: Product, from_status: str, to_status: str
) -> None:
    set_status(order, from_status)

    transition(order, OrderStatus(to_status), admin, "Testing")

    assert (stock_of(lamp), stock_of(bulb)) == ((10, 0), (5, 0))
    assert movements(order, "RELEASE") == [(lamp.pk, 0, -2), (bulb.pk, 0, -1)]
    assert movements(order, "SALE") == []


def test_shipped_commits_the_sale(order: Order, admin: User, lamp: Product, bulb: Product) -> None:
    """Stock is held until the parcel leaves, then both counters drop. Nothing after that touches stock."""
    for to_status in (OrderStatus.CONFIRMED, OrderStatus.PROCESSING):
        transition(order, to_status, admin, "Testing")
        assert (stock_of(lamp), stock_of(bulb)) == ((10, 2), (5, 1))

    for to_status in (OrderStatus.SHIPPED, OrderStatus.DELIVERED, OrderStatus.REFUNDED):
        transition(order, to_status, admin, "Testing")
        assert (stock_of(lamp), stock_of(bulb)) == ((8, 0), (4, 0))

    assert movements(order, "SALE") == [(lamp.pk, -2, -2), (bulb.pk, -1, -1)]
    assert movements(order, "RELEASE") == []


def test_history_rows_carry_actor_and_reason(order: Order, customer: User, admin: User) -> None:
    transition(order, OrderStatus.CONFIRMED, None, "Payment received")
    transition(order, OrderStatus.PROCESSING, admin, "Picking")

    rows = order.history.values_list("from_status", "to_status", "actor", "reason")
    assert list(rows) == [
        (None, "PENDING", customer.pk, "Order placed"),
        ("PENDING", "CONFIRMED", None, "Payment received"),
        ("CONFIRMED", "PROCESSING", admin.pk, "Picking"),
    ]
    assert all(row.created_at for row in order.history.all())


def test_database_refuses_a_second_release_even_without_the_status_guard(
    order: Order, customer: User, other_customer: User, lamp: Product, bulb: Product
) -> None:
    """Pretend a bug put the order back to PENDING. The other order's reserved units must stay reserved."""
    place_order(other_customer, (lamp, 3), (bulb, 1))
    transition(order, OrderStatus.CANCELLED, customer, "First")
    set_status(order, "PENDING")

    with pytest.raises(StockMovementAlreadyRecorded):
        transition(order, OrderStatus.CANCELLED, customer, "Second")

    assert (stock_of(lamp), stock_of(bulb)) == ((10, 3), (5, 1))
    order.refresh_from_db()
    assert order.status == "PENDING"  # The status and the history row were rolled back too.
    assert not OrderStatusHistory.objects.filter(reason="Second").exists()


def test_status_stays_when_the_stock_change_fails(
    order: Order, customer: User, lamp: Product, bulb: Product, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The second of two items breaks, so the first one's release must be undone as well."""
    release = state_machine.inventory_services.release

    def release_lamp_only(product_id: int, qty: int, reference: str) -> None:
        if product_id == bulb.pk:
            raise RuntimeError("the server broke")
        release(product_id, qty, reference)

    monkeypatch.setattr(state_machine.inventory_services, "release", release_lamp_only)

    with pytest.raises(RuntimeError):
        transition(order, OrderStatus.CANCELLED, customer, "Testing")

    order.refresh_from_db()
    assert (order.status, order.history.count()) == ("PENDING", 1)
    assert (stock_of(lamp), stock_of(bulb)) == ((10, 2), (5, 1))
    assert movements(order, "RELEASE") == []
