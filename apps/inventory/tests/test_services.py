from datetime import timedelta
from importlib import import_module

import pytest
from django.apps import apps
from django.db import IntegrityError
from django.utils import timezone

from apps.accounts.models import User
from apps.catalog.models import Category, Product
from apps.catalog.services import create_product
from apps.inventory import services
from apps.inventory.exceptions import (
    InsufficientReservation,
    InsufficientStock,
    InvalidQuantity,
    InventoryNotFound,
    StockMovementAlreadyRecorded,
)
from apps.inventory.models import InventoryItem, MovementType, StockMovement, available_expression
from apps.inventory.services import StockLine
from apps.inventory.tests.conftest import make_stocked_product, stock_of

pytestmark = pytest.mark.django_db


# --- The stock row ---


def test_creating_a_product_creates_its_stock_row(category: Category) -> None:
    product = create_product({"name": "Lamp", "sku": "L-1", "price": "10.00", "category": category})

    assert stock_of(product) == (0, 0)


def test_product_is_not_created_when_its_stock_row_fails(category: Category, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(product: Product) -> None:
        raise RuntimeError("no stock row")

    monkeypatch.setattr("apps.catalog.services.create_inventory_item", fail)

    with pytest.raises(RuntimeError):
        create_product({"name": "Lamp", "sku": "L-1", "price": "10.00", "category": category})
    assert not Product.objects.exists()


def test_migration_gives_older_products_a_stock_row(category: Category, lamp: Product) -> None:
    old = Product.objects.create(name="Old", slug="old", sku="OLD", price=1, category=category)

    import_module("apps.inventory.migrations.0002_create_missing_items").create_missing_items(apps, None)

    assert stock_of(old) == (0, 0)
    assert stock_of(lamp) == (10, 0)


def test_available_is_the_same_in_python_and_in_the_database(category: Category) -> None:
    product = make_stocked_product(category, "L-1", on_hand=10, reserved=4)

    assert InventoryItem.objects.get(product=product).available == 6
    assert InventoryItem.objects.annotate(left=available_expression()).get(product=product).left == 6
    assert Product.objects.annotate(left=available_expression("inventory__")).get().left == 6


# --- Adjustments ---


@pytest.mark.parametrize(
    ("delta", "movement_type", "on_hand"),
    [(5, MovementType.ADJUSTMENT_ADD, 15), (-3, MovementType.ADJUSTMENT_REMOVE, 7)],
)
def test_adjustment_records_who_why_when_and_how_many(
    lamp: Product, admin: User, delta: int, movement_type: str, on_hand: int
) -> None:
    services.adjust_stock(lamp.pk, delta, "Stock count", admin)

    movement = StockMovement.objects.get()
    assert stock_of(lamp) == (on_hand, 0)
    assert movement.movement_type == movement_type
    assert (movement.on_hand_change, movement.reserved_change) == (delta, 0)
    assert (movement.actor, movement.reason) == (admin, "Stock count")
    assert timezone.now() - movement.created_at < timedelta(minutes=1)


def test_adjustment_cannot_remove_reserved_stock(lamp: Product, admin: User) -> None:
    services.reserve(lamp.pk, 7, "order:1")

    with pytest.raises(InsufficientStock) as error:
        services.adjust_stock(lamp.pk, -4, "Damaged", admin)
    assert error.value.details == {"product_id": lamp.pk, "requested": 4, "available": 3}
    assert stock_of(lamp) == (10, 7)
    assert StockMovement.objects.count() == 1  # Only the reservation.

    services.adjust_stock(lamp.pk, -3, "Damaged", admin)  # Exactly what is available.
    assert stock_of(lamp) == (7, 7)


def test_zero_adjustment_is_rejected(lamp: Product, admin: User) -> None:
    with pytest.raises(InvalidQuantity):
        services.adjust_stock(lamp.pk, 0, "Nothing", admin)


# --- Reserve, release and sell ---


def test_reserve_then_release(lamp: Product) -> None:
    services.reserve(lamp.pk, 4, "order:1")
    assert stock_of(lamp) == (10, 4)

    services.release(lamp.pk, 4, "order:1")
    assert stock_of(lamp) == (10, 0)
    assert list(
        StockMovement.objects.order_by("id").values_list(
            "movement_type", "on_hand_change", "reserved_change", "reference"
        )
    ) == [("RESERVE", 0, 4, "order:1"), ("RELEASE", 0, -4, "order:1")]


def test_commit_sale_lowers_on_hand_and_reserved(lamp: Product) -> None:
    services.reserve(lamp.pk, 4, "order:1")
    services.commit_sale(lamp.pk, 4, "order:1")

    assert stock_of(lamp) == (6, 0)
    sale = StockMovement.objects.get(movement_type=MovementType.SALE)
    assert (sale.on_hand_change, sale.reserved_change) == (-4, -4)


def test_reserve_fails_when_stock_is_insufficient(lamp: Product) -> None:
    services.reserve(lamp.pk, 8, "order:1")

    with pytest.raises(InsufficientStock) as error:
        services.reserve(lamp.pk, 3, "order:2")
    assert error.value.code == "INSUFFICIENT_STOCK"
    assert error.value.details == {"product_id": lamp.pk, "requested": 3, "available": 2}
    assert stock_of(lamp) == (10, 8)
    assert not StockMovement.objects.filter(reference="order:2").exists()


@pytest.mark.parametrize("action", [services.release, services.commit_sale])
def test_release_and_sale_cannot_exceed_what_is_reserved(lamp: Product, action) -> None:
    services.reserve(lamp.pk, 2, "order:1")

    with pytest.raises(InsufficientReservation):
        action(lamp.pk, 3, "order:1")
    assert stock_of(lamp) == (10, 2)


@pytest.mark.parametrize("action", [services.reserve, services.release, services.commit_sale])
def test_the_same_reference_changes_stock_only_once(lamp: Product, action) -> None:
    """Another order has units reserved, so the counters alone would allow the repeat."""
    services.reserve(lamp.pk, 6, "order:other")
    if action is not services.reserve:
        services.reserve(lamp.pk, 2, "order:1")
    action(lamp.pk, 2, "order:1")
    before = stock_of(lamp)

    with pytest.raises(StockMovementAlreadyRecorded):
        action(lamp.pk, 2, "order:1")
    assert stock_of(lamp) == before


@pytest.mark.parametrize("action", [services.reserve, services.release, services.commit_sale])
@pytest.mark.parametrize("qty", [0, -1])
def test_quantity_must_be_positive(lamp: Product, action, qty: int) -> None:
    with pytest.raises(InvalidQuantity):
        action(lamp.pk, qty, "order:1")
    assert stock_of(lamp) == (10, 0)


def test_unknown_product_is_not_found(admin: User) -> None:
    with pytest.raises(InventoryNotFound):
        services.reserve(999, 1, "order:1")
    with pytest.raises(InventoryNotFound):
        services.adjust_stock(999, 1, "Delivery", admin)


# --- reserve_many ---


def test_reserve_many_reserves_every_line_in_product_order(category: Category, lamp: Product) -> None:
    bulb = make_stocked_product(category, "BULB-1", on_hand=5)

    services.reserve_many([StockLine(bulb.pk, 2), StockLine(lamp.pk, 1), StockLine(bulb.pk, 1)], "order:1")

    assert (stock_of(lamp), stock_of(bulb)) == ((10, 1), (5, 3))
    movements = StockMovement.objects.order_by("id").values_list("inventory_item__product_id", "reserved_change")
    assert list(movements) == [(lamp.pk, 1), (bulb.pk, 3)]


def test_reserve_many_is_all_or_nothing(category: Category, lamp: Product) -> None:
    """The lamp comes first and succeeds. The bulb fails, so the lamp must be undone."""
    bulb = make_stocked_product(category, "BULB-1", on_hand=1)

    with pytest.raises(InsufficientStock) as error:
        services.reserve_many([StockLine(lamp.pk, 2), StockLine(bulb.pk, 2)], "order:1")

    assert error.value.details["product_id"] == bulb.pk
    assert (stock_of(lamp), stock_of(bulb)) == ((10, 0), (1, 0))
    assert not StockMovement.objects.exists()


# --- The last line of defence ---


@pytest.mark.parametrize(
    ("values", "constraint"),
    [
        ({"on_hand": -1}, "inventory_on_hand_not_negative"),
        ({"reserved": -1}, "inventory_reserved_not_negative"),
        ({"reserved": 11}, "inventory_reserved_within_on_hand"),
    ],
)
def test_database_blocks_impossible_stock(lamp: Product, values: dict, constraint: str) -> None:
    with pytest.raises(IntegrityError, match=constraint):
        InventoryItem.objects.filter(product=lamp).update(**values)


def test_movements_cannot_be_changed_or_deleted(lamp: Product) -> None:
    services.reserve(lamp.pk, 1, "order:1")
    movement = StockMovement.objects.get()

    movement.reserved_change = 5
    with pytest.raises(TypeError):
        movement.save()
    with pytest.raises(TypeError):
        movement.delete()
    assert StockMovement.objects.get().reserved_change == 1
