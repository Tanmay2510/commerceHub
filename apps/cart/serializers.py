"""Input checking and output shape only. Rules live in services.py and pricing.py."""

from rest_framework import serializers

from apps.cart.models import Coupon


class MoneyField(serializers.DecimalField):
    """Read-only output such as "499.00". Amounts are already rounded."""

    def __init__(self, **kwargs) -> None:
        super().__init__(max_digits=None, decimal_places=2, read_only=True, **kwargs)


# --- Input. A price or total sent by the client is not a field here, so it is dropped. ---


class AddItemSerializer(serializers.Serializer):
    product_id = serializers.IntegerField()
    quantity = serializers.IntegerField(min_value=1, default=1)


class ChangeQuantitySerializer(serializers.Serializer):
    quantity = serializers.IntegerField(min_value=1)


class ApplyCouponSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=50)


# --- Output. These read the dataclasses in pricing.py. ---


class CartLineSerializer(serializers.Serializer):
    id = serializers.IntegerField(source="item_id")
    product_id = serializers.IntegerField()
    name = serializers.CharField()
    sku = serializers.CharField()
    unit_price = MoneyField()
    quantity = serializers.IntegerField()
    line_total = MoneyField()
    available = serializers.IntegerField()


class CartWarningSerializer(serializers.Serializer):
    code = serializers.CharField()
    message = serializers.CharField()
    item_id = serializers.IntegerField()


class CartSerializer(serializers.Serializer):
    items = CartLineSerializer(source="lines", many=True)
    coupon_code = serializers.CharField()
    subtotal = MoneyField()
    discount = MoneyField()
    tax = MoneyField()
    shipping = MoneyField()
    total = MoneyField()
    warnings = CartWarningSerializer(many=True)


# --- Admin ---


class AdminCouponSerializer(serializers.ModelSerializer):
    class Meta:
        model = Coupon
        fields = [
            "id",
            "code",
            "discount_type",
            "value",
            "max_discount",
            "min_order_value",
            "valid_from",
            "valid_to",
            "usage_limit",
            "per_user_limit",
            "is_active",
            "times_used",
        ]
        read_only_fields = ["is_active", "times_used"]
