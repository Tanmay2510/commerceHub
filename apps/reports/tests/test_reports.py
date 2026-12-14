from datetime import UTC, datetime, timedelta

import pytest
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.catalog.models import Product
from apps.core.dates import business_today
from apps.reports.tests.conftest import Shop, paid_order, placed_at

pytestmark = pytest.mark.django_db

REPORTS = "/api/admin/reports/"
EVERY_REPORT = ["daily-sales", "monthly-revenue", "best-sellers", "top-categories", "order-status"]


def results(client: APIClient, report: str, **params) -> list[dict]:
    response = client.get(f"{REPORTS}{report}/", params)
    assert response.status_code == 200, response.data
    return response.json()["results"]


# --- Sales per day and month ---


def test_daily_sales(client: APIClient, shop: Shop) -> None:
    """Days without sales are left out. The unpaid, cancelled and refunded orders of the fixture are not in today."""
    placed_at(shop.paid, timezone.now() - timedelta(days=2))

    assert results(client, "daily-sales") == [
        {"date": str(business_today() - timedelta(days=2)), "orders": 1, "revenue": "522.00"},
        {"date": str(business_today()), "orders": 1, "revenue": "758.00"},
    ]


def test_orders_on_one_day_are_added_up(client: APIClient, shop: Shop) -> None:
    assert results(client, "daily-sales") == [{"date": str(business_today()), "orders": 2, "revenue": "1280.00"}]


def test_days_and_months_start_at_midnight_in_india(client: APIClient, shop: Shop) -> None:
    """18:30 UTC on 30 November is the first moment of 1 December in India (A29)."""
    placed_at(shop.paid, datetime(2026, 11, 30, 18, 29, 59, tzinfo=UTC))
    placed_at(shop.paid_mixed, datetime(2026, 11, 30, 18, 30, tzinfo=UTC))
    november, december = "2026-11-30", "2026-12-01"

    both = {"date_from": november, "date_to": december}
    assert [row["date"] for row in results(client, "daily-sales", **both)] == [november, december]
    assert results(client, "monthly-revenue", **both) == [
        {"month": "2026-11", "orders": 1, "revenue": "522.00"},
        {"month": "2026-12", "orders": 1, "revenue": "758.00"},
    ]

    only_november = results(client, "daily-sales", date_from=november, date_to=november)
    assert only_november == [{"date": november, "orders": 1, "revenue": "522.00"}]


def test_default_periods(client: APIClient, shop: Shop) -> None:
    today = business_today()
    placed_at(shop.paid, timezone.now() - timedelta(days=31))

    assert len(results(client, "daily-sales")) == 1
    assert sum(row["orders"] for row in results(client, "monthly-revenue")) == 2
    data = client.get(f"{REPORTS}daily-sales/").json()
    assert (data["date_from"], data["date_to"]) == (str(today - timedelta(days=29)), None)


# --- Products, categories and statuses ---


def test_best_sellers(client: APIClient, shop: Shop, customer: User) -> None:
    """The refunded order had 5 bulbs and the cancelled one 3 lamps. Neither counts as sold."""
    paid_order(customer, (shop.lamp, 1))

    assert results(client, "best-sellers") == [
        {"product_id": shop.lamp.pk, "name": "Table Lamp", "sku": "LAMP-1", "units_sold": 3, "sales": "600.00"},
        {"product_id": shop.bulb.pk, "name": "Bulb", "sku": "BULB-1", "units_sold": 1, "sales": "100.00"},
        {"product_id": shop.shirt.pk, "name": "Shirt", "sku": "SHIRT-1", "units_sold": 1, "sales": "500.00"},
    ]
    assert len(results(client, "best-sellers", limit=2)) == 2


def test_best_sellers_after_a_rename_and_a_price_change(client: APIClient, shop: Shop, customer: User) -> None:
    """Still one row, under the new name. The amounts are what was really paid, not the new price (D6)."""
    Product.objects.filter(pk=shop.lamp.pk).update(name="Desk Lamp", price="999.00")
    paid_order(customer, (shop.lamp, 1))

    lamps = [row for row in results(client, "best-sellers") if row["product_id"] == shop.lamp.pk]
    assert [(row["name"], row["units_sold"], row["sales"]) for row in lamps] == [("Desk Lamp", 3, "1399.00")]


def test_top_categories(client: APIClient, shop: Shop) -> None:
    """2 lamps and 1 bulb are both Lighting."""
    lighting, fashion = shop.lamp.category, shop.shirt.category

    assert results(client, "top-categories") == [
        {"category_id": lighting.pk, "name": "Lighting", "parent_name": "Home", "units_sold": 3, "sales": "500.00"},
        {"category_id": fashion.pk, "name": "Fashion", "parent_name": None, "units_sold": 1, "sales": "500.00"},
    ]


def test_order_status_distribution(client: APIClient, shop: Shop) -> None:
    assert {row["status"]: row["orders"] for row in results(client, "order-status")} == {
        "PENDING": 1,
        "CONFIRMED": 2,
        "PROCESSING": 0,
        "SHIPPED": 0,
        "DELIVERED": 0,
        "CANCELLED": 2,
        "PAYMENT_FAILED": 1,
        "REFUNDED": 1,
    }


def test_the_date_range_works_for_products_categories_and_statuses(client: APIClient, shop: Shop) -> None:
    placed_at(shop.paid_mixed, datetime(2026, 1, 15, tzinfo=UTC))
    january = {"date_from": "2026-01-01", "date_to": "2026-01-31"}

    assert [row["sku"] for row in results(client, "best-sellers", **january)] == ["BULB-1", "SHIRT-1"]
    assert sum(row["units_sold"] for row in results(client, "top-categories", **january)) == 2
    assert sum(row["orders"] for row in results(client, "order-status", **january)) == 1


# --- One customer ---


def test_customer_purchase_history(client: APIClient, shop: Shop, customer: User, other_customer: User) -> None:
    data = client.get(f"{REPORTS}customers/{customer.pk}/purchases/").json()

    assert data["customer"] == {"id": customer.pk, "email": "asha@example.com", "first_name": "Asha", "last_name": ""}
    assert data["totals"] == {"paid_orders": 2, "total_spent": "1280.00"}
    assert [order["order_number"] for order in data["orders"]["results"]] == [
        shop.paid_mixed.order_number,
        shop.paid.order_number,
    ]
    assert [item["sku"] for item in data["orders"]["results"][1]["items"]] == ["LAMP-1"]

    # Ravi has five orders, but none of them was paid and kept.
    data = client.get(f"{REPORTS}customers/{other_customer.pk}/purchases/", {"page_size": 2}).json()
    assert data["totals"] == {"paid_orders": 0, "total_spent": "0.00"}
    assert (data["orders"]["count"], len(data["orders"]["results"])) == (5, 2)


def test_purchase_history_with_a_date_range(client: APIClient, shop: Shop, customer: User) -> None:
    placed_at(shop.paid, datetime(2026, 1, 15, tzinfo=UTC))

    url = f"{REPORTS}customers/{customer.pk}/purchases/"
    data = client.get(url, {"date_from": "2026-01-01", "date_to": "2026-01-31"}).json()

    assert data["totals"] == {"paid_orders": 1, "total_spent": "522.00"}
    assert data["orders"]["count"] == 1


def test_purchase_history_is_for_customers_only(client: APIClient, admin: User) -> None:
    assert client.get(f"{REPORTS}customers/{admin.pk}/purchases/").status_code == 404
    assert client.get(f"{REPORTS}customers/999999/purchases/").status_code == 404


# --- Input, access and query counts ---


@pytest.mark.parametrize("report", EVERY_REPORT)
def test_bad_dates_are_refused(client: APIClient, report: str) -> None:
    url = f"{REPORTS}{report}/"

    assert "date_from" in client.get(url, {"date_from": "yesterday"}).json()["error"]["details"]
    backwards = client.get(url, {"date_from": "2026-12-02", "date_to": "2026-12-01"})
    assert backwards.status_code == 400
    assert "date_to" in backwards.json()["error"]["details"]
    assert client.get(url, {"date_from": "0001-01-01", "date_to": "9999-12-31"}).status_code == 200


@pytest.mark.parametrize("limit", ["0", "101", "many"])
def test_bad_limits_are_refused(client: APIClient, limit: str) -> None:
    assert client.get(f"{REPORTS}best-sellers/", {"limit": limit}).status_code == 400
    assert client.get(f"{REPORTS}top-categories/", {"limit": limit}).status_code == 400


def test_customers_cannot_open_any_admin_report(
    api: APIClient, api_as, customer: User, super_admin: User
) -> None:
    """Not even the history of their own purchases."""
    urls = [
        "/api/admin/dashboard/",
        "/api/admin/orders/",
        "/api/admin/orders/export/",
        f"{REPORTS}customers/{customer.pk}/purchases/",
        *(f"{REPORTS}{report}/" for report in EVERY_REPORT),
    ]
    for url in urls:
        assert api.get(url).status_code == 401, url
        assert api_as(customer).get(url).status_code == 403, url
        assert api_as(super_admin).get(url).status_code == 200, url


def test_report_query_counts_do_not_grow(
    client: APIClient, customer: User, lamp: Product, django_assert_num_queries
) -> None:
    def check_query_counts() -> None:
        for report in EVERY_REPORT:
            with django_assert_num_queries(1):
                client.get(f"{REPORTS}{report}/")
        with django_assert_num_queries(5):  # The customer, the totals, the count, the orders, their items.
            client.get(f"{REPORTS}customers/{customer.pk}/purchases/")

    paid_order(customer, (lamp, 1))
    check_query_counts()
    for _ in range(5):
        paid_order(customer, (lamp, 1))
    check_query_counts()
