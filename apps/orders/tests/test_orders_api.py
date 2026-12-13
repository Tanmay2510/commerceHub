import pytest
from rest_framework.test import APIClient

from apps.accounts.models import Address, User
from apps.catalog.models import Product
from apps.orders.models import Order
from apps.orders.tests.conftest import fill_cart, make_address, post_checkout

pytestmark = pytest.mark.django_db

URL = "/api/orders/"


@pytest.fixture
def client(api_as, customer: User) -> APIClient:
    return api_as(customer)


@pytest.fixture
def orders(client: APIClient, customer: User, address: Address, lamp: Product) -> list[dict]:
    """Three orders, oldest first."""
    created = []
    for number in range(3):
        fill_cart(customer, (lamp, 1))
        created.append(post_checkout(client, address, key=f"checkout-key-{number}").data)
    return created


def test_customer_lists_own_orders_newest_first(client: APIClient, orders: list[dict]) -> None:
    response = client.get(URL, {"page_size": 2})

    assert response.status_code == 200
    assert response.data["count"] == 3
    assert [row["id"] for row in response.data["results"]] == [orders[2]["id"], orders[1]["id"]]
    assert set(response.data["results"][0]) == {"id", "order_number", "status", "grand_total", "created_at"}


def test_filter_by_status(client: APIClient, orders: list[dict]) -> None:
    Order.objects.filter(pk=orders[0]["id"]).update(status="CANCELLED")

    assert [row["id"] for row in client.get(URL, {"status": "CANCELLED"}).data["results"]] == [orders[0]["id"]]
    assert client.get(URL, {"status": "PENDING"}).data["count"] == 2
    assert client.get(URL, {"status": "LOST"}).status_code == 400


def test_order_detail_is_the_checkout_response(client: APIClient, orders: list[dict]) -> None:
    response = client.get(f"{URL}{orders[0]['id']}/")

    assert response.status_code == 200
    assert response.data == orders[0]


def test_another_customers_order_is_invisible(api_as, other_customer: User, orders: list[dict]) -> None:
    other = api_as(other_customer)

    assert other.get(URL).data["count"] == 0
    response = other.get(f"{URL}{orders[0]['id']}/")
    assert response.status_code == 404
    assert response.data["error"]["code"] == "NOT_FOUND"


def test_orders_are_read_only_and_for_customers(
    api: APIClient, api_as, client: APIClient, admin: User, orders: list[dict]
) -> None:
    url = f"{URL}{orders[0]['id']}/"

    assert client.patch(url, {"status": "SHIPPED"}).status_code == 405
    assert client.delete(url).status_code == 405
    assert client.post(URL, {}).status_code == 405
    assert api.get(URL).status_code == 401
    assert api_as(admin).get(URL).status_code == 403


def test_query_counts_do_not_grow(client: APIClient, orders: list[dict], django_assert_max_num_queries) -> None:
    with django_assert_max_num_queries(2):  # Count and orders.
        client.get(URL)
    with django_assert_max_num_queries(3):  # The order, its items, its history.
        client.get(f"{URL}{orders[0]['id']}/")


def test_replay_works_after_the_address_was_deleted(
    client: APIClient, customer: User, address: Address, lamp: Product
) -> None:
    address_id = make_address(customer).pk
    fill_cart(customer, (lamp, 1))
    body = {"shipping_address_id": address_id}
    headers = {"Idempotency-Key": "checkout-key-9"}
    first = client.post("/api/checkout/", body, headers=headers)
    client.delete(f"/api/addresses/{address_id}/")

    second = client.post("/api/checkout/", body, headers=headers)

    assert (second.status_code, second.data["id"]) == (200, first.data["id"])
