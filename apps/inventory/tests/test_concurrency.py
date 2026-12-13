"""Real threads on real PostgreSQL connections. transaction=True is needed so each thread sees committed rows."""

from collections.abc import Callable
from threading import Barrier, Thread

import pytest
from django.db import connection
from django.db.models import Sum

from apps.accounts.models import User
from apps.catalog.models import Category, Product
from apps.inventory import services
from apps.inventory.exceptions import InsufficientStock
from apps.inventory.models import StockMovement
from apps.inventory.services import StockLine
from apps.inventory.tests.conftest import make_stocked_product, stock_of

pytestmark = pytest.mark.django_db(transaction=True)


def run_together(actions: list[Callable[[], None]]) -> list[Exception]:
    """Run every action in its own thread, all released at the same moment. Returns what they raised."""
    barrier = Barrier(len(actions))
    errors: list[Exception] = []

    def run(action: Callable[[], None]) -> None:
        try:
            connection.ensure_connection()  # Connect first, so slow connecting does not spread the threads out.
            barrier.wait(timeout=30)
            action()
        except Exception as exc:  # Checked by the test; a thread cannot fail the test itself.
            errors.append(exc)
        finally:
            connection.close()

    threads = [Thread(target=run, args=(action,)) for action in actions]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return errors


def test_ten_buyers_one_last_unit(category: Category) -> None:
    product = make_stocked_product(category, "LAST-1", on_hand=1)

    errors = run_together(
        [lambda number=number: services.reserve(product.pk, 1, f"order:{number}") for number in range(10)]
    )

    assert [type(error) for error in errors] == [InsufficientStock] * 9
    assert stock_of(product) == (1, 1)
    assert StockMovement.objects.count() == 1


def test_admin_removes_stock_while_customers_reserve(category: Category, admin: User) -> None:
    """20 units. Customers want 12 and the admin wants to remove 12, so somebody must be refused."""
    product = make_stocked_product(category, "BUSY-1", on_hand=20)
    reservations = [lambda n=n: services.reserve(product.pk, 2, f"order:{n}") for n in range(6)]
    removals = [lambda: services.adjust_stock(product.pk, -4, "Damaged", admin) for _ in range(3)]

    errors = run_together(reservations + removals)

    assert errors
    assert {type(error) for error in errors} == {InsufficientStock}
    on_hand, reserved = stock_of(product)
    assert 0 <= reserved <= on_hand
    # Nothing was lost: the counters equal the starting stock plus every ledger line.
    ledger = StockMovement.objects.aggregate(on_hand=Sum("on_hand_change"), reserved=Sum("reserved_change"))
    assert (on_hand, reserved) == (20 + ledger["on_hand"], ledger["reserved"])


def test_carts_with_the_same_items_in_opposite_order_do_not_deadlock(category: Category, lamp: Product) -> None:
    bulb = make_stocked_product(category, "BULB-1", on_hand=10)
    lines = [StockLine(lamp.pk, 1), StockLine(bulb.pk, 1)]

    errors = run_together(
        [
            lambda n=n: services.reserve_many(lines if n % 2 else lines[::-1], f"order:{n}")
            for n in range(10)
        ]
    )

    assert errors == []
    assert stock_of(lamp) == stock_of(bulb) == (10, 10)


def test_the_same_release_twice_at_once_happens_once(lamp: Product) -> None:
    services.reserve(lamp.pk, 3, "order:1")
    services.reserve(lamp.pk, 3, "order:2")

    errors = run_together([lambda: services.release(lamp.pk, 3, "order:1")] * 2)

    assert len(errors) == 1
    assert stock_of(lamp) == (10, 3)  # order:2 still has its units.
