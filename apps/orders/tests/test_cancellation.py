"""POST /api/orders/{id}/cancel/, including the brief's "exactly once" and "after dispatch" scenarios."""

from threading import Barrier

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.catalog.models import Product
from apps.inventory.models import StockMovement
from apps.inventory.tests.conftest import stock_of
from apps.inventory.tests.test_concurrency import run_together
from apps.orders.models import Order
from apps.orders.tests.conftest import place_order, set_status
from apps.orders.tests.test_checkout_scenarios import wait_after
from apps.orders.views import AdminOrderViewSet, OrderViewSet

pytestmark = pytest.mark.django_db

REASON = {"reason": "Ordered by mistake"}


@pytest.fixture
def client(api_as, customer: User) -> APIClient:
    return api_as(customer)


@pytest.fixture
def order(customer: User, lamp: Product) -> Order:
    """PENDING, with 2 of 10 lamps reserved."""
    return place_order(customer, (lamp, 2))


def cancel_url(order: Order) -> str:
    return f"/api/orders/{order.pk}/cancel/"


@pytest.mark.parametrize("status", ["PENDING", "CONFIRMED"])
def test_customer_cancels_own_order(
    client: APIClient, customer: User, order: Order, lamp: Product, status: str
) -> None:
    set_status(order, status)

    response = client.post(cancel_url(order), REASON)

    assert response.status_code == 200
    assert response.data["status"] == "CANCELLED"
    last = response.data["history"][-1]
    assert (last["from_status"], last["to_status"], last["reason"]) == (status, "CANCELLED", "Ordered by mistake")
    assert order.history.last().actor == customer
    assert stock_of(lamp) == (10, 0)


@pytest.mark.parametrize("status", ["PROCESSING", "SHIPPED", "DELIVERED", "PAYMENT_FAILED", "REFUNDED"])
def test_customer_cannot_cancel_any_more(client: APIClient, order: Order, lamp: Product, status: str) -> None:
    set_status(order, status)

    response = client.post(cancel_url(order), REASON)

    assert response.status_code == 409
    assert response.data["error"]["code"] == "INVALID_TRANSITION"
    assert response.data["error"]["details"] == {"from_status": status, "to_status": "CANCELLED"}
    assert stock_of(lamp) == (10, 2)
    order.refresh_from_db()
    assert order.status == status


def test_cancellation_attempted_after_dispatch(
    client: APIClient, api_as, admin: User, order: Order, lamp: Product
) -> None:
    """Through the real steps. Neither the customer nor an admin can cancel once the parcel has left."""
    set_status(order, "CONFIRMED")
    staff = api_as(admin)
    transition_url = f"/api/admin/orders/{order.pk}/transition/"
    for to_status in ("PROCESSING", "SHIPPED"):
        assert staff.post(transition_url, {"to_status": to_status, "reason": "Packed"}).status_code == 200

    by_customer = client.post(cancel_url(order), REASON)
    by_admin = staff.post(transition_url, {"to_status": "CANCELLED", "reason": "Too late"})

    assert (by_customer.status_code, by_admin.status_code) == (409, 409)
    assert by_customer.data["error"]["message"] == 'An order that is "Shipped" cannot be changed to "Cancelled".'
    assert stock_of(lamp) == (8, 0)
    assert not StockMovement.objects.filter(movement_type="RELEASE").exists()


def test_cancelling_twice_releases_stock_once(
    client: APIClient, other_customer: User, order: Order, lamp: Product
) -> None:
    place_order(other_customer, (lamp, 3))  # A second release would take these units.

    first, second = client.post(cancel_url(order), REASON), client.post(cancel_url(order), REASON)

    assert (first.status_code, second.status_code) == (200, 409)
    assert second.data["error"]["code"] == "INVALID_TRANSITION"
    assert stock_of(lamp) == (10, 3)
    assert StockMovement.objects.filter(movement_type="RELEASE").count() == 1
    assert order.history.filter(to_status="CANCELLED").count() == 1


@pytest.mark.django_db(transaction=True)
def test_two_concurrent_cancels_release_stock_once(
    api_as, customer: User, other_customer: User, order: Order, lamp: Product, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Both requests have read the order as PENDING before either changes it, so only the lock can separate them."""
    place_order(other_customer, (lamp, 3))
    monkeypatch.setattr(OrderViewSet, "get_object", wait_after(OrderViewSet.get_object, Barrier(2)))

    responses = []

    errors = run_together([lambda: responses.append(api_as(customer).post(cancel_url(order), REASON))] * 2)

    assert errors == []
    won, lost = sorted(responses, key=lambda response: response.status_code)
    assert (won.status_code, lost.status_code) == (200, 409)
    assert lost.data["error"]["code"] == "INVALID_TRANSITION"  # The status guard, not the ledger constraint.
    assert stock_of(lamp) == (10, 3)
    assert StockMovement.objects.filter(movement_type="RELEASE").count() == 1
    assert order.history.filter(to_status="CANCELLED").count() == 1


@pytest.mark.django_db(transaction=True)
def test_cancel_and_ship_at_the_same_moment(
    api_as, admin: User, order: Order, lamp: Product, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two admins disagree. Whoever is first wins, and the units are either released or sold, never both."""
    set_status(order, "PROCESSING")
    monkeypatch.setattr(AdminOrderViewSet, "get_object", wait_after(AdminOrderViewSet.get_object, Barrier(2)))
    url = f"/api/admin/orders/{order.pk}/transition/"
    responses = []

    errors = run_together(
        [
            lambda to_status=to_status: responses.append(
                api_as(admin).post(url, {"to_status": to_status, "reason": "Testing"})
            )
            for to_status in ("CANCELLED", "SHIPPED")
        ]
    )

    assert errors == []
    won, lost = sorted(responses, key=lambda response: response.status_code)
    assert (won.status_code, lost.status_code) == (200, 409)
    assert lost.data["error"]["code"] == "INVALID_TRANSITION"
    order.refresh_from_db()
    assert order.status == won.data["status"]
    assert stock_of(lamp) == {"CANCELLED": (10, 0), "SHIPPED": (8, 0)}[order.status]


@pytest.mark.parametrize("body", [{}, {"reason": "  "}, {"reason": "x" * 256}])
def test_cancel_needs_a_reason(client: APIClient, order: Order, body: dict) -> None:
    response = client.post(cancel_url(order), body)

    assert response.status_code == 400
    assert "reason" in response.data["error"]["details"]
    order.refresh_from_db()
    assert order.status == "PENDING"


def test_only_the_owner_can_cancel(
    api: APIClient, api_as, other_customer: User, admin: User, order: Order, lamp: Product
) -> None:
    assert api.post(cancel_url(order), REASON).status_code == 401
    assert api_as(other_customer).post(cancel_url(order), REASON).status_code == 404
    assert api_as(admin).post(cancel_url(order), REASON).status_code == 403  # Admins have their own endpoint.
    assert stock_of(lamp) == (10, 2)
