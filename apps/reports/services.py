"""Numbers for admins. Read only, and calculated by the database: no function here loops over rows (D24)."""

from datetime import date, time
from decimal import Decimal
from typing import Any

from django.db.models import Count, DateField, Exists, F, OuterRef, Q, QuerySet, Sum
from django.db.models.functions import TruncDate, TruncMonth

from apps.accounts.models import Role, User
from apps.catalog.models import Product
from apps.core.dates import business_time, business_zone
from apps.inventory.models import InventoryItem, available_expression
from apps.orders.models import Order, OrderItem, OrderStatus
from apps.payments.models import Payment, PaymentStatus

DASHBOARD_ROWS = 10
ZERO = Decimal("0")  # Sum() of no rows is NULL in SQL. This is returned instead.


def revenue_orders() -> QuerySet[Order]:
    """The only definition of revenue (A28): paid, and neither cancelled nor refunded.

    A refunded order keeps its SUCCEEDED payment, so checking the payment alone is not enough.
    EXISTS instead of a JOIN, so an order can never be counted once per payment.
    """
    succeeded = Payment.objects.filter(order=OuterRef("pk"), status=PaymentStatus.SUCCEEDED)
    return Order.objects.filter(Exists(succeeded)).exclude(
        status__in=[OrderStatus.CANCELLED, OrderStatus.REFUNDED]
    )


def placed_between(orders: QuerySet[Order], date_from: date | None, date_to: date | None) -> QuerySet[Order]:
    """By the day the order was placed, in India (A29, A30). Both days are included. None means no limit."""
    if date_from:
        orders = orders.filter(created_at__gte=business_time(date_from, time.min))
    if date_to:
        orders = orders.filter(created_at__lte=business_time(date_to, time.max))
    return orders


# --- Dashboard ---


def dashboard_totals() -> dict[str, Any]:
    # One query with three counts, each with its own condition.
    orders = Order.objects.aggregate(
        orders=Count("pk"),
        pending_orders=Count("pk", filter=Q(status=OrderStatus.PENDING)),
        cancelled_orders=Count("pk", filter=Q(status=OrderStatus.CANCELLED)),
    )
    return {
        "customers": User.objects.filter(role=Role.CUSTOMER).count(),
        "active_products": Product.objects.filter(is_active=True).count(),
        **orders,
        "revenue": revenue_orders().aggregate(total=Sum("grand_total", default=ZERO))["total"],
        "low_stock_products": low_stock_items().count(),
    }


def low_stock_items() -> QuerySet[InventoryItem]:
    """The same rule as ?low_stock=true on the inventory list (A14). Least available first."""
    return (
        InventoryItem.objects.select_related("product")
        .alias(available_now=available_expression())
        .filter(available_now__lte=F("low_stock_threshold"))
        .order_by("available_now", "product_id")
    )


def recent_orders() -> QuerySet[Order]:
    return Order.objects.select_related("user").order_by("-created_at", "-id")[:DASHBOARD_ROWS]


def recent_payments() -> QuerySet[Payment]:
    return Payment.objects.select_related("order__user").order_by("-created_at", "-id")[:DASHBOARD_ROWS]


# --- Reports. values(x).annotate(...) is GROUP BY x: each row is a dict and not a model object. ---


def daily_sales(date_from: date | None, date_to: date | None) -> QuerySet:
    # tzinfo decides where one day ends and the next begins.
    return _sales_by(TruncDate("created_at", tzinfo=business_zone()), date_from, date_to)


def monthly_revenue(date_from: date | None, date_to: date | None) -> QuerySet:
    return _sales_by(TruncMonth("created_at", tzinfo=business_zone(), output_field=DateField()), date_from, date_to)


def _sales_by(period: TruncDate | TruncMonth, date_from: date | None, date_to: date | None) -> QuerySet:
    return (
        placed_between(revenue_orders(), date_from, date_to)
        .values(period=period)
        .annotate(orders=Count("pk"), revenue=Sum("grand_total"))
        .order_by("period")
    )


def best_sellers(date_from: date | None, date_to: date | None, limit: int) -> QuerySet:
    """Grouped by product and not by the copied name, so renaming a product does not split it in two."""
    return (
        _sold_items(date_from, date_to)
        .values("product_id", "product__name", "product__sku")
        .annotate(units_sold=Sum("quantity"), sales=Sum("line_total"))
        .order_by("-units_sold", "product_id")[:limit]
    )


def top_categories(date_from: date | None, date_to: date | None, limit: int) -> QuerySet:
    return (
        _sold_items(date_from, date_to)
        .values("product__category_id", "product__category__name", "product__category__parent__name")
        .annotate(units_sold=Sum("quantity"), sales=Sum("line_total"))
        .order_by("-sales", "product__category_id")[:limit]
    )


def _sold_items(date_from: date | None, date_to: date | None) -> QuerySet[OrderItem]:
    return OrderItem.objects.filter(order__in=placed_between(revenue_orders(), date_from, date_to))


def order_status_distribution(date_from: date | None, date_to: date | None) -> list[dict[str, Any]]:
    """Every status, including those with no orders. The loop is over the eight statuses, not over orders."""
    orders = placed_between(Order.objects.all(), date_from, date_to)
    counts = dict(orders.values_list("status").annotate(Count("pk")).order_by())
    return [{"status": status, "orders": counts.get(status, 0)} for status in OrderStatus.values]


def customer_totals(customer: User, date_from: date | None, date_to: date | None) -> dict[str, Any]:
    paid = placed_between(revenue_orders().filter(user=customer), date_from, date_to)
    return paid.aggregate(paid_orders=Count("pk"), total_spent=Sum("grand_total", default=ZERO))


def customer_orders(customer: User, date_from: date | None, date_to: date | None) -> QuerySet[Order]:
    """All orders, also unpaid and cancelled ones. The items of all orders on a page come from one extra query."""
    orders = Order.objects.filter(user=customer).prefetch_related("items").order_by("-created_at", "-id")
    return placed_between(orders, date_from, date_to)
