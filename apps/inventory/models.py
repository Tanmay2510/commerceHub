from typing import Any

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.expressions import CombinedExpression


def available_expression(prefix: str = "") -> CombinedExpression:
    """`on_hand - reserved` calculated by the database, for annotate() and filter().

    The prefix follows a relation: available_expression("inventory__") works on Product.
    """
    return F(f"{prefix}on_hand") - F(f"{prefix}reserved")


class InventoryItem(models.Model):
    """The current stock of one product. Only services.py changes the two counters."""

    product = models.OneToOneField("catalog.Product", on_delete=models.PROTECT, related_name="inventory")
    on_hand = models.IntegerField(default=0)  # Physically in the warehouse.
    reserved = models.IntegerField(default=0)  # Promised to orders that have not shipped yet.
    low_stock_threshold = models.PositiveIntegerField(default=5)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(on_hand__gte=0), name="inventory_on_hand_not_negative"),
            models.CheckConstraint(condition=Q(reserved__gte=0), name="inventory_reserved_not_negative"),
            models.CheckConstraint(condition=Q(reserved__lte=F("on_hand")), name="inventory_reserved_within_on_hand"),
        ]

    def __str__(self) -> str:
        return f"{self.product_id}: {self.on_hand} on hand, {self.reserved} reserved"

    @property
    def available(self) -> int:
        """The same rule as available_expression(), for an item that is already loaded."""
        return self.on_hand - self.reserved


class MovementType(models.TextChoices):
    ADJUSTMENT_ADD = "ADJUSTMENT_ADD", "Adjustment: added"
    ADJUSTMENT_REMOVE = "ADJUSTMENT_REMOVE", "Adjustment: removed"
    RESERVE = "RESERVE", "Reserved"
    RELEASE = "RELEASE", "Released"
    SALE = "SALE", "Sold"


class StockMovement(models.Model):
    """One line in the stock ledger. Lines are added and never changed (D13)."""

    inventory_item = models.ForeignKey(
        InventoryItem,
        on_delete=models.PROTECT,
        related_name="movements",
        db_index=False,  # The (inventory_item, created_at) index below already covers it.
    )
    movement_type = models.CharField(max_length=20, choices=MovementType.choices)
    on_hand_change = models.IntegerField()  # Signed: -3 means three fewer.
    reserved_change = models.IntegerField()
    # Empty when the system did it, for example when a reservation expires.
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    reason = models.CharField(max_length=255, blank=True)
    reference = models.CharField(max_length=100, blank=True)  # For example "order:12".
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["inventory_item", "created_at"], name="movement_item_created")]
        constraints = [
            # An order reserves, releases and sells each product at most once. Adjustments may repeat.
            models.UniqueConstraint(
                fields=["inventory_item", "movement_type", "reference"],
                condition=Q(movement_type__in=["RESERVE", "RELEASE", "SALE"]),
                name="movement_once_per_reference",
            ),
        ]

    def __str__(self) -> str:
        return f"{self.movement_type} {self.reference}".strip()

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise TypeError("Stock movements cannot be changed. Record a new one instead.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> None:
        raise TypeError("Stock movements cannot be deleted.")
