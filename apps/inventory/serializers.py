"""Input checking and output shape only. Rules live in services.py."""

from rest_framework import serializers

from apps.inventory.models import InventoryItem, StockMovement

MAX_ADJUSTMENT = 1_000_000  # Stops a typing mistake from overflowing the integer column.


class InventoryItemSerializer(serializers.ModelSerializer):
    product_name = serializers.CharField(source="product.name", read_only=True)
    sku = serializers.CharField(source="product.sku", read_only=True)
    available = serializers.IntegerField(read_only=True)  # The model property.

    class Meta:
        model = InventoryItem
        fields = ["product_id", "product_name", "sku", "on_hand", "reserved", "available", "low_stock_threshold"]


class StockMovementSerializer(serializers.ModelSerializer):
    actor = serializers.EmailField(source="actor.email", default=None, read_only=True)

    class Meta:
        model = StockMovement
        fields = [
            "id",
            "movement_type",
            "on_hand_change",
            "reserved_change",
            "actor",
            "reason",
            "reference",
            "created_at",
        ]


class AdjustStockSerializer(serializers.Serializer):
    delta = serializers.IntegerField(min_value=-MAX_ADJUSTMENT, max_value=MAX_ADJUSTMENT)
    reason = serializers.CharField(max_length=255)
