"""The only code that changes stock. Why it is safe with many buyers at once: docs/concurrency.md.

Every function changes the counters and writes the ledger line in one transaction, so the two always agree.
"""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from django.db import IntegrityError, transaction
from django.db.models import F

from apps.accounts.models import User
from apps.catalog.models import Product
from apps.inventory.exceptions import (
    InsufficientReservation,
    InsufficientStock,
    InvalidQuantity,
    InventoryNotFound,
    StockMovementAlreadyRecorded,
)
from apps.inventory.models import InventoryItem, MovementType, StockMovement


@dataclass(frozen=True)
class StockLine:
    product_id: int
    quantity: int


def create_inventory_item(product: Product) -> InventoryItem:
    """Every product has exactly one stock row, starting at zero. Called by the product service (D14)."""
    return InventoryItem.objects.create(product=product)


@transaction.atomic
def adjust_stock(product_id: int, delta: int, reason: str, actor: User | None) -> InventoryItem:
    """Add (delta > 0) or remove (delta < 0) physical stock. Stock reserved for orders can never be removed."""
    if delta == 0:
        raise InvalidQuantity("The change cannot be zero.")

    # In words: only if on_hand + delta would still cover what is reserved.
    updated = InventoryItem.objects.filter(
        product_id=product_id, on_hand__gte=F("reserved") - delta
    ).update(on_hand=F("on_hand") + delta)
    item = _get_item(product_id)
    if updated == 0:
        raise InsufficientStock(details=_shortage(item, -delta))

    movement_type = MovementType.ADJUSTMENT_ADD if delta > 0 else MovementType.ADJUSTMENT_REMOVE
    _record(item, movement_type, on_hand_change=delta, reason=reason, actor=actor)
    return item


@transaction.atomic
def reserve(product_id: int, qty: int, reference: str) -> None:
    """Promise `qty` units to an order. The check and the change are one SQL statement (D11)."""
    _check_quantity(qty)
    updated = InventoryItem.objects.filter(
        product_id=product_id, on_hand__gte=F("reserved") + qty
    ).update(reserved=F("reserved") + qty)
    item = _get_item(product_id)
    if updated == 0:
        raise InsufficientStock(details=_shortage(item, qty))
    _record(item, MovementType.RESERVE, reserved_change=qty, reference=reference)


@transaction.atomic
def reserve_many(items: Iterable[StockLine], reference: str) -> None:
    """Reserve every line or none. An error in any line rolls back the lines before it."""
    quantities: Counter[int] = Counter()
    for line in items:
        _check_quantity(line.quantity)
        quantities[line.product_id] += line.quantity  # The same product twice becomes one reservation.

    # Ascending product id: everyone takes the row locks in the same order, so there is no deadlock (D12).
    for product_id, qty in sorted(quantities.items()):
        reserve(product_id, qty, reference)


@transaction.atomic
def release(product_id: int, qty: int, reference: str) -> None:
    """Give reserved units back, for example when an order is cancelled."""
    _check_quantity(qty)
    updated = InventoryItem.objects.filter(
        product_id=product_id, reserved__gte=qty
    ).update(reserved=F("reserved") - qty)
    item = _get_item(product_id)
    if updated == 0:
        raise InsufficientReservation
    _record(item, MovementType.RELEASE, reserved_change=-qty, reference=reference)


@transaction.atomic
def commit_sale(product_id: int, qty: int, reference: str) -> None:
    """The units leave the warehouse: they are no longer on hand and no longer reserved."""
    _check_quantity(qty)
    # on_hand is at least `reserved` (database constraint), so it cannot go below zero here either.
    updated = InventoryItem.objects.filter(
        product_id=product_id, reserved__gte=qty
    ).update(on_hand=F("on_hand") - qty, reserved=F("reserved") - qty)
    item = _get_item(product_id)
    if updated == 0:
        raise InsufficientReservation
    _record(item, MovementType.SALE, on_hand_change=-qty, reserved_change=-qty, reference=reference)


def _check_quantity(qty: int) -> None:
    # A negative reservation would quietly be a release.
    if qty < 1:
        raise InvalidQuantity("The quantity must be 1 or more.")


def _get_item(product_id: int) -> InventoryItem:
    item = InventoryItem.objects.select_related("product").filter(product_id=product_id).first()
    if item is None:
        raise InventoryNotFound
    return item


def _shortage(item: InventoryItem, requested: int) -> dict[str, int]:
    return {"product_id": item.product_id, "requested": requested, "available": item.available}


def _record(
    item: InventoryItem,
    movement_type: MovementType,
    on_hand_change: int = 0,
    reserved_change: int = 0,
    reason: str = "",
    reference: str = "",
    actor: User | None = None,
) -> None:
    """Write the ledger line. A repeated reserve, release or sale raises, which also undoes the counter change."""
    try:
        with transaction.atomic():  # A savepoint, so the caller's transaction survives the failed insert (D37).
            StockMovement.objects.create(
                inventory_item=item,
                movement_type=movement_type,
                on_hand_change=on_hand_change,
                reserved_change=reserved_change,
                reason=reason,
                reference=reference,
                actor=actor,
            )
    except IntegrityError as exc:
        if exc.__cause__.diag.constraint_name != "movement_once_per_reference":
            raise
        raise StockMovementAlreadyRecorded from exc
