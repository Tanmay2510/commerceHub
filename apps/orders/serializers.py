"""Input checking and output shape only. Rules live in services.py."""

from rest_framework import serializers

from apps.orders.models import Order, OrderItem, OrderStatusHistory


class CheckoutSerializer(serializers.Serializer):
    """Prices, totals or items sent by the client are not fields here, so they are dropped."""

    shipping_address_id = serializers.IntegerField(min_value=1)
    billing_address_id = serializers.IntegerField(min_value=1, required=False, allow_null=True)


class OrderSummarySerializer(serializers.ModelSerializer):
    class Meta:
        model = Order
        fields = ["id", "order_number", "status", "grand_total", "created_at"]


class OrderItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = OrderItem
        fields = ["product_id", "product_name", "sku", "unit_price", "quantity", "line_total"]


class OrderHistorySerializer(serializers.ModelSerializer):
    """Without the actor: a customer does not need to know which admin did it."""

    class Meta:
        model = OrderStatusHistory
        fields = ["from_status", "to_status", "reason", "created_at"]


class OrderDetailSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True)
    history = OrderHistorySerializer(many=True)

    class Meta:
        model = Order
        fields = [
            "id",
            "order_number",
            "status",
            "items",
            "subtotal",
            "discount_total",
            "tax_total",
            "shipping_total",
            "grand_total",
            "coupon_code",
            "shipping_address",
            "billing_address",
            "history",
            "created_at",
        ]
