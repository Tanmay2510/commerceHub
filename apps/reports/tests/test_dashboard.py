import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.catalog.models import Product
from apps.inventory.models import InventoryItem
from apps.reports.tests.conftest import Shop, paid_order

pytestmark = pytest.mark.django_db

URL = "/api/admin/dashboard/"


def test_an_empty_shop_shows_zeros(client: APIClient) -> None:
    response = client.get(URL)

    assert response.status_code == 200
    assert response.json() == {
        "totals": {
            "customers": 0,
            "active_products": 0,
            "orders": 0,
            "pending_orders": 0,
            "cancelled_orders": 0,
            "revenue": "0.00",
            "low_stock_products": 0,
        },
        "low_stock": [],
        "recent_orders": [],
        "recent_payments": [],
    }


def test_totals_match_the_database(client: APIClient, shop: Shop) -> None:
    Product.objects.filter(pk=shop.shirt.pk).update(is_active=False)
    InventoryItem.objects.filter(product=shop.bulb).update(low_stock_threshold=1000)

    assert client.get(URL).json()["totals"] == {
        "customers": 2,  # Not the admin.
        "active_products": 2,
        "orders": 7,
        "pending_orders": 1,
        "cancelled_orders": 2,
        "revenue": "1280.00",  # 522 + 758
        "low_stock_products": 1,
    }


def test_revenue_excludes_unpaid_cancelled_and_refunded_orders(client: APIClient, shop: Shop) -> None:
    """Three orders with a SUCCEEDED payment do not count: cancelled, paid too late, and refunded."""
    not_counted = [shop.unpaid, shop.failed, shop.cancelled, shop.paid_too_late, shop.refunded]
    paid_anyway = [order for order in not_counted if order.payments.filter(status="SUCCEEDED").exists()]
    assert paid_anyway == [shop.cancelled, shop.paid_too_late, shop.refunded]

    assert client.get(URL).json()["totals"]["revenue"] == "1280.00"


def test_low_stock_is_the_same_as_in_the_inventory_list(client: APIClient, shop: Shop) -> None:
    """Exactly at the threshold counts as low (A14). Reserved units are not available."""
    for product, on_hand, reserved, threshold in (
        (shop.lamp, 10, 5, 5),  # 5 available, so low.
        (shop.bulb, 10, 4, 5),  # 6 available.
        (shop.shirt, 2, 1, 5),  # 1 available, so low, and the lowest.
    ):
        InventoryItem.objects.filter(product=product).update(
            on_hand=on_hand, reserved=reserved, low_stock_threshold=threshold
        )

    dashboard = client.get(URL).json()
    inventory = client.get("/api/admin/inventory/", {"low_stock": "true"}).json()["results"]

    assert [row["sku"] for row in dashboard["low_stock"]] == ["SHIRT-1", "LAMP-1"]
    assert sorted(dashboard["low_stock"], key=lambda row: row["product_id"]) == inventory
    assert dashboard["totals"]["low_stock_products"] == 2


def test_recent_orders_and_payments_are_the_newest_ten(client: APIClient, customer: User, lamp: Product) -> None:
    orders = [paid_order(customer, (lamp, 1)) for _ in range(11)]
    newest_first = [order.order_number for order in reversed(orders[1:])]

    data = client.get(URL).json()

    assert [row["order_number"] for row in data["recent_orders"]] == newest_first
    assert [row["order_number"] for row in data["recent_payments"]] == newest_first
    assert data["recent_orders"][0]["customer_email"] == "asha@example.com"
    assert data["recent_payments"][0]["status"] == "SUCCEEDED"


def test_dashboard_query_count_does_not_grow(
    client: APIClient, customer: User, lamp: Product, django_assert_num_queries
) -> None:
    paid_order(customer, (lamp, 1))
    # Customers, products, orders, revenue, low-stock count; then the three lists.
    with django_assert_num_queries(8):
        client.get(URL)

    for _ in range(5):
        paid_order(customer, (lamp, 1))
    with django_assert_num_queries(8):
        client.get(URL)
