"""Input checking and output shape only. Rules live in services.py."""

from rest_framework import serializers

from apps.orders.models import Order, OrderItem, OrderStatusHistory
from apps.orders.state_machine import ADMIN_TARGETS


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


class CancelOrderSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=255)


# --- Admin ---


class AdminTransitionSerializer(serializers.Serializer):
    to_status = serializers.ChoiceField(choices=ADMIN_TARGETS)
    reason = serializers.CharField(max_length=255)  # The customer sees this too (A60).


class AdminOrderSummarySerializer(OrderSummarySerializer):
    customer_email = serializers.EmailField(source="user.email")

    class Meta(OrderSummarySerializer.Meta):
        fields = [*OrderSummarySerializer.Meta.fields, "customer_email"]


class AdminOrderHistorySerializer(OrderHistorySerializer):
    """With the actor. Null means the system did it."""

    actor = serializers.EmailField(source="actor.email", default=None)

    class Meta(OrderHistorySerializer.Meta):
        fields = [*OrderHistorySerializer.Meta.fields, "actor"]


class AdminOrderDetailSerializer(OrderDetailSerializer):
    customer_id = serializers.IntegerField(source="user_id")
    customer_email = serializers.EmailField(source="user.email")
    history = AdminOrderHistorySerializer(many=True)

    class Meta(OrderDetailSerializer.Meta):
        fields = [*OrderDetailSerializer.Meta.fields, "customer_id", "customer_email"]
