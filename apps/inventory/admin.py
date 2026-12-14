from django.contrib import admin
from django.http import HttpRequest

from apps.core.admin import EditableAdmin, ReadOnlyMixin
from apps.inventory.models import InventoryItem, StockMovement


@admin.register(InventoryItem)
class InventoryItemAdmin(EditableAdmin):
    """Only the threshold can be edited (A46). Quantities change through services.py, which also writes the ledger."""

    list_display = ["product", "on_hand", "reserved", "available", "low_stock_threshold"]
    list_select_related = ["product"]
    search_fields = ["product__name", "product__sku"]
    ordering = ["product_id"]
    fields = ["product", "on_hand", "reserved", "available", "low_stock_threshold"]
    readonly_fields = ["product", "on_hand", "reserved", "available"]

    def has_add_permission(self, request: HttpRequest) -> bool:
        return False  # Created together with the product.


@admin.register(StockMovement)
class StockMovementAdmin(ReadOnlyMixin, admin.ModelAdmin):
    list_display = [
        "created_at",
        "inventory_item",
        "movement_type",
        "on_hand_change",
        "reserved_change",
        "reference",
        "actor",
    ]
    list_filter = ["movement_type", "created_at"]
    list_select_related = ["inventory_item", "actor"]
    search_fields = ["inventory_item__product__name", "inventory_item__product__sku", "reference"]
    ordering = ["-id"]
