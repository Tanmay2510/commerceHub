from datetime import UTC, datetime

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.catalog.models import Product
from apps.inventory.tests.conftest import stock_of
from apps.orders.models import Order
from apps.orders.tests.conftest import place_order, set_status

pytestmark = pytest.mark.django_db

URL = "/api/admin/orders/"


@pytest.fixture
def client(api_as, admin: User) -> APIClient:
    return api_as(admin)


@pytest.fixture
def orders(customer: User, other_customer: User, lamp: Product) -> list[Order]:
    """Oldest first: Asha 1 lamp, Asha 3 lamps, Ravi 2 lamps."""
    return [place_order(user, (lamp, n)) for user, n in ((customer, 1), (customer, 3), (other_customer, 2))]


def found(client: APIClient, **params) -> list[int]:
    response = client.get(URL, params)
    assert response.status_code == 200
    return [row["id"] for row in response.data["results"]]


def transition(client: APIClient, order: Order, to_status: str, reason: str = "Testing"):
    return client.post(f"{URL}{order.pk}/transition/", {"to_status": to_status, "reason": reason})


def test_admin_lists_every_order_newest_first(client: APIClient, orders: list[Order]) -> None:
    response = client.get(URL, {"page_size": 2})

    assert response.data["count"] == 3
    assert [row["id"] for row in response.data["results"]] == [orders[2].pk, orders[1].pk]
    assert response.data["results"][0]["customer_email"] == "ravi@example.com"


def test_search_by_order_number_or_email(client: APIClient, orders: list[Order]) -> None:
    assert found(client, search=orders[1].order_number) == [orders[1].pk]
    assert found(client, search="RAVI@example") == [orders[2].pk]
    assert found(client, search="nobody") == []


def test_filter_by_status(client: APIClient, orders: list[Order]) -> None:
    set_status(orders[0], "SHIPPED")

    assert found(client, status="SHIPPED") == [orders[0].pk]
    assert client.get(URL, {"status": "LOST"}).status_code == 400


def test_filter_by_date_uses_days_in_india(client: APIClient, orders: list[Order]) -> None:
    """India is 5:30 ahead, so 10 December there runs from 18:30 UTC on the 9th until 18:30 UTC on the 10th."""
    times = [
        datetime(2026, 12, 9, 18, 29, 59, tzinfo=UTC),  # Still the 9th.
        datetime(2026, 12, 9, 18, 30, tzinfo=UTC),  # The first moment of the 10th.
        datetime(2026, 12, 10, 18, 30, tzinfo=UTC),  # The first moment of the 11th.
    ]
    for order, time in zip(orders, times, strict=True):
        Order.objects.filter(pk=order.pk).update(created_at=time)

    assert found(client, date_from="2026-12-10", date_to="2026-12-10") == [orders[1].pk]
    assert found(client, date_from="2026-12-10") == [orders[2].pk, orders[1].pk]
    assert found(client, date_to="2026-12-10") == [orders[1].pk, orders[0].pk]
    assert len(found(client, date_from="0001-01-01", date_to="9999-12-31")) == 3
    assert client.get(URL, {"date_from": "yesterday"}).status_code == 400


def test_ordering(client: APIClient, orders: list[Order]) -> None:
    small, large, medium = (order.pk for order in orders)

    assert found(client, ordering="grand_total") == [small, medium, large]
    assert found(client, ordering="created_at") == [small, large, medium]


def test_detail_shows_customer_and_actor(client: APIClient, orders: list[Order], customer: User) -> None:
    transition(client, orders[0], "CANCELLED", "Customer phoned")

    response = client.get(f"{URL}{orders[0].pk}/")

    assert response.status_code == 200
    assert (response.data["customer_id"], response.data["customer_email"]) == (customer.pk, "asha@example.com")
    assert response.data["items"][0]["sku"] == "LAMP-1"
    assert [(row["actor"], row["reason"]) for row in response.data["history"]] == [
        ("asha@example.com", "Order placed"),
        ("admin@example.com", "Customer phoned"),
    ]
    assert client.get(f"{URL}999999/").status_code == 404


def test_history_made_by_the_system_has_no_actor(client: APIClient, orders: list[Order]) -> None:
    orders[0].history.create(to_status="CONFIRMED", reason="Payment received")

    assert client.get(f"{URL}{orders[0].pk}/").data["history"][-1]["actor"] is None


def test_customer_does_not_see_which_admin_did_it(client: APIClient, api_as, orders, customer: User) -> None:
    transition(client, orders[0], "CANCELLED", "Out of stock")

    last = api_as(customer).get(f"/api/orders/{orders[0].pk}/").data["history"][-1]
    assert last["reason"] == "Out of stock"
    assert "actor" not in last


def test_admin_moves_an_order_to_delivered(client: APIClient, orders: list[Order], lamp: Product) -> None:
    set_status(orders[0], "CONFIRMED")

    for to_status in ("PROCESSING", "SHIPPED", "DELIVERED"):
        response = transition(client, orders[0], to_status)
        assert (response.status_code, response.data["status"]) == (200, to_status)

    assert stock_of(lamp) == (9, 5)  # One sold; the other two orders still hold 5.


def test_admin_cancels_a_processing_order(client: APIClient, orders: list[Order], lamp: Product) -> None:
    set_status(orders[0], "PROCESSING")

    assert transition(client, orders[0], "CANCELLED").status_code == 200
    assert stock_of(lamp) == (10, 5)


def test_skipping_a_step_is_refused(client: APIClient, orders: list[Order]) -> None:
    response = transition(client, orders[0], "SHIPPED")

    assert response.status_code == 409
    assert response.data["error"]["code"] == "INVALID_TRANSITION"


@pytest.mark.parametrize("to_status", ["CONFIRMED", "PAYMENT_FAILED", "REFUNDED", "PENDING", "LOST", ""])
def test_statuses_the_endpoint_does_not_offer(client: APIClient, orders: list[Order], to_status: str) -> None:
    """CONFIRMED means paid (D38), so an admin cannot set it although the table allows PENDING -> CONFIRMED."""
    response = transition(client, orders[0], to_status)

    assert response.status_code == 400
    assert "to_status" in response.data["error"]["details"]
    orders[0].refresh_from_db()
    assert orders[0].status == "PENDING"


def test_transition_needs_a_reason(client: APIClient, orders: list[Order]) -> None:
    assert transition(client, orders[0], "CANCELLED", reason="").status_code == 400


def test_customers_cannot_use_admin_endpoints(
    api: APIClient, api_as, customer: User, orders: list[Order], lamp: Product
) -> None:
    """Not even for their own order."""
    for client, expected in ((api_as(customer), 403), (api, 401)):
        assert client.get(URL).status_code == expected
        assert client.get(f"{URL}{orders[0].pk}/").status_code == expected
        assert transition(client, orders[0], "CANCELLED").status_code == expected
    assert stock_of(lamp) == (10, 6)


def test_orders_cannot_be_edited_directly(client: APIClient, orders: list[Order]) -> None:
    url = f"{URL}{orders[0].pk}/"

    assert client.patch(url, {"status": "SHIPPED"}).status_code == 405
    assert client.delete(url).status_code == 405


def test_query_counts_do_not_grow(client: APIClient, orders, django_assert_max_num_queries) -> None:
    with django_assert_max_num_queries(2):  # Count, and orders joined with their users.
        client.get(URL)
    with django_assert_max_num_queries(4):  # The order, its items, its history, the actors.
        client.get(f"{URL}{orders[0].pk}/")
