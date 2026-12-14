"""Input checking and output shape only. The numbers come from services.py."""

from typing import Any

from rest_framework import serializers

from apps.accounts.models import User
from apps.cart.serializers import MoneyField
from apps.inventory.serializers import InventoryItemSerializer
from apps.orders.serializers import AdminOrderSummarySerializer, OrderItemSerializer, OrderSummarySerializer
from apps.payments.serializers import AdminPaymentSerializer

# --- Query parameters ---


class DateRangeSerializer(serializers.Serializer):
    """?date_from=2026-12-01&date_to=2026-12-31. Both are optional, and a view may set another default."""

    date_from = serializers.DateField(default=None, allow_null=True)
    date_to = serializers.DateField(default=None, allow_null=True)

    def validate(self, data: dict[str, Any]) -> dict[str, Any]:
        if data["date_from"] and data["date_to"] and data["date_from"] > data["date_to"]:
            raise serializers.ValidationError({"date_to": [f"Must not be before date_from ({data['date_from']})."]})
        return data


class TopListSerializer(DateRangeSerializer):
    limit = serializers.IntegerField(default=10, min_value=1, max_value=100)


# --- Dashboard ---


class TotalsSerializer(serializers.Serializer):
    customers = serializers.IntegerField()
    active_products = serializers.IntegerField()
    orders = serializers.IntegerField()
    pending_orders = serializers.IntegerField()
    cancelled_orders = serializers.IntegerField()
    revenue = MoneyField()
    low_stock_products = serializers.IntegerField()


class DashboardSerializer(serializers.Serializer):
    totals = TotalsSerializer()
    low_stock = InventoryItemSerializer(many=True)
    recent_orders = AdminOrderSummarySerializer(many=True)
    recent_payments = AdminPaymentSerializer(many=True)


# --- Report rows ---


class DailySalesSerializer(serializers.Serializer):
    date = serializers.DateField(source="period")
    orders = serializers.IntegerField()
    revenue = MoneyField()


class MonthlyRevenueSerializer(serializers.Serializer):
    month = serializers.DateField(source="period", format="%Y-%m")
    orders = serializers.IntegerField()
    revenue = MoneyField()


class BestSellerSerializer(serializers.Serializer):
    product_id = serializers.IntegerField()
    name = serializers.CharField(source="product__name")
    sku = serializers.CharField(source="product__sku")
    units_sold = serializers.IntegerField()
    sales = MoneyField()


class TopCategorySerializer(serializers.Serializer):
    category_id = serializers.IntegerField(source="product__category_id")
    name = serializers.CharField(source="product__category__name")
    parent_name = serializers.CharField(source="product__category__parent__name")
    units_sold = serializers.IntegerField()
    sales = MoneyField()


class StatusCountSerializer(serializers.Serializer):
    status = serializers.CharField()
    orders = serializers.IntegerField()


class CustomerSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "email", "first_name", "last_name"]


class CustomerTotalsSerializer(serializers.Serializer):
    paid_orders = serializers.IntegerField()
    total_spent = MoneyField()


class PurchaseSerializer(OrderSummarySerializer):
    items = OrderItemSerializer(many=True)

    class Meta(OrderSummarySerializer.Meta):
        fields = [*OrderSummarySerializer.Meta.fields, "items"]


class PurchasePageSerializer(serializers.Serializer):
    """Documentation only: what the paginator returns."""

    count = serializers.IntegerField()
    next = serializers.URLField(allow_null=True)
    previous = serializers.URLField(allow_null=True)
    results = PurchaseSerializer(many=True)


class CustomerPurchasesSerializer(serializers.Serializer):
    customer = CustomerSerializer()
    totals = CustomerTotalsSerializer()
    orders = PurchasePageSerializer()
