import csv
from datetime import UTC, datetime
from io import StringIO

import pytest
from django.http import StreamingHttpResponse
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.catalog.models import Product
from apps.orders.export import HEADER, order_csv_lines, safe_cell
from apps.orders.models import Order
from apps.orders.tests.conftest import place_order, set_status

pytestmark = pytest.mark.django_db

URL = "/api/admin/orders/export/"


@pytest.fixture
def client(api_as, admin: User) -> APIClient:
    return api_as(admin)


def rows(client: APIClient, **params) -> list[list[str]]:
    """The exported rows without the header, read back by a CSV parser."""
    response = client.get(URL, params)
    assert response.status_code == 200
    header, *lines = csv.reader(StringIO(response.getvalue().decode()))
    assert header == HEADER
    return lines


def test_csv_content(client: APIClient, customer: User, lamp: Product) -> None:
    order = place_order(customer, (lamp, 2))
    Order.objects.filter(pk=order.pk).update(
        created_at=datetime(2026, 12, 9, 18, 30, tzinfo=UTC), coupon_code="TEN, TWENTY"
    )

    assert rows(client) == [
        [
            order.order_number,
            "2026-12-10 00:00",  # In India.
            "asha@example.com",
            "PENDING",
            "400.00",
            "0.00",
            "72.00",
            "50.00",
            "522.00",
            "TEN, TWENTY",  # The comma did not split the cell.
        ]
    ]


def test_response_is_a_streamed_file(client: APIClient, customer: User, lamp: Product) -> None:
    response = client.get(URL)

    assert isinstance(response, StreamingHttpResponse)
    assert response["Content-Type"] == "text/csv; charset=utf-8"
    assert response["Content-Disposition"].startswith('attachment; filename="orders-')
    assert response.getvalue().decode() == ",".join(HEADER) + "\r\n"


def test_export_uses_the_same_search_filters_and_ordering_as_the_list(
    client: APIClient, customer: User, other_customer: User, lamp: Product
) -> None:
    buyers = ((customer, 1), (customer, 3), (other_customer, 2))
    small, large, ravis = (place_order(user, (lamp, quantity)) for user, quantity in buyers)
    set_status(ravis, "SHIPPED")

    def numbers(**params) -> list[str]:
        return [row[0] for row in rows(client, **params)]

    assert numbers(status="SHIPPED") == numbers(search="ravi@") == [ravis.order_number]
    assert numbers(ordering="grand_total") == [order.order_number for order in (small, ravis, large)]
    assert numbers(date_to="2020-01-01") == []
    assert len(numbers(page_size=1)) == 3  # Every match, not one page.
    assert client.get(URL, {"status": "LOST"}).status_code == 400


@pytest.mark.parametrize("text", ["=1+1", "+1", "-1", "@SUM(A1)", "\t=1+1", "\r=1+1"])
def test_formulas_are_neutralised(text: str) -> None:
    assert safe_cell(text) == f"'{text}"


def test_other_values_are_not_changed() -> None:
    for value in ("asha@example.com", "CH-20261210-ABC", "", -5):
        assert safe_cell(value) == value


def test_formula_in_a_customer_email_reaches_the_file_as_text(client: APIClient, lamp: Product) -> None:
    """This is a valid address, so anybody can register with it and wait for an admin to open the export."""
    email = "=1+1@example.com"
    registered = APIClient().post("/api/auth/register/", {"email": email, "password": "a-test-only-password"})
    assert registered.status_code == 201
    place_order(User.objects.get(email=email), (lamp, 1))

    assert rows(client)[0][2] == f"'{email}"


def test_lines_are_produced_one_at_a_time_with_one_query(
    customer: User, lamp: Product, django_assert_num_queries
) -> None:
    for _ in range(3):
        place_order(customer, (lamp, 1))

    with django_assert_num_queries(0):
        lines = order_csv_lines(Order.objects.order_by("id"))
        next(lines)  # The header does not need the database.
    with django_assert_num_queries(1):
        assert len(list(lines)) == 3
