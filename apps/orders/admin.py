from django.contrib import admin
from django.db.models import QuerySet
from django.http import HttpRequest

from apps.core.admin import ReadOnlyMixin
from apps.orders.models import Order, OrderItem, OrderStatusHistory


class OrderItemInline(ReadOnlyMixin, admin.TabularInline):
    model = OrderItem
    fields = ["product_name", "sku", "unit_price", "quantity", "line_total"]


class OrderStatusHistoryInline(ReadOnlyMixin, admin.TabularInline):
    model = OrderStatusHistory
    fields = ["created_at", "from_status", "to_status", "actor", "reason"]
    readonly_fields = ["created_at"]  # Django refuses a form with an automatic field unless it is listed here.

    def get_queryset(self, request: HttpRequest) -> QuerySet[OrderStatusHistory]:
        return super().get_queryset(request).select_related("actor")  # Otherwise one query per line.


@admin.register(Order)
class OrderAdmin(ReadOnlyMixin, admin.ModelAdmin):
    """Read only: a status changed here would skip the state machine, and with it the stock and the refund (D18)."""

    list_display = ["order_number", "user", "status", "grand_total", "created_at"]
    list_filter = ["status", "created_at"]
    list_select_related = ["user"]
    search_fields = ["order_number", "user__email"]
    ordering = ["-created_at", "-id"]
    exclude = ["idempotency_key", "request_fingerprint"]
    inlines = [OrderItemInline, OrderStatusHistoryInline]
