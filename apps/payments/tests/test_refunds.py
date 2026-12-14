import pytest
from rest_framework.response import Response
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.catalog.models import Product
from apps.inventory.tests.conftest import stock_of
from apps.inventory.tests.test_concurrency import run_together
from apps.orders.models import Order, OrderStatus
from apps.orders.state_machine import transition
from apps.orders.tests.conftest import set_status
from apps.payments.exceptions import PaymentNotRefundable
from apps.payments.models import Payment
from apps.payments.refunds import refund_payment
from apps.payments.tests.conftest import pay, states

pytestmark = pytest.mark.django_db


@pytest.fixture
def paid(payment: Payment) -> Payment:
    pay(payment)
    return payment


@pytest.fixture
def staff(api_as, admin: User) -> APIClient:
    return api_as(admin)


def refund(client: APIClient, payment: Payment, reason: str = "Arrived broken") -> Response:
    return client.post(f"/api/admin/payments/{payment.pk}/refund/", {"reason": reason})


def deliver(order: Order, admin: User) -> None:
    for status in (OrderStatus.PROCESSING, OrderStatus.SHIPPED, OrderStatus.DELIVERED):
        transition(order, status, admin, "Testing")


def test_refund_is_idempotent(paid: Payment, admin: User) -> None:
    first = refund_payment(paid, admin, "Testing")
    second = refund_payment(paid, admin, "Testing")

    assert (first.refund_status, first.refunded_amount) == ("REFUNDED", paid.amount)
    assert first.updated_at == second.updated_at  # The second call did not write anything.


def test_only_a_successful_payment_can_be_refunded(payment: Payment, admin: User) -> None:
    with pytest.raises(PaymentNotRefundable):
        refund_payment(payment, admin, "Testing")


def test_customer_cancelling_a_paid_order_gets_a_refund(
    api_as, customer: User, paid: Payment, order: Order, lamp: Product
) -> None:
    response = api_as(customer).post(f"/api/orders/{order.pk}/cancel/", {"reason": "Changed my mind"})

    assert response.status_code == 200
    assert states(paid) == ("CANCELLED", "SUCCEEDED", "REFUNDED")  # It was paid, and that stays true (D19).
    paid.refresh_from_db()
    assert paid.refunded_amount == paid.amount
    assert stock_of(lamp) == (10, 0)


def test_admin_cancelling_a_processing_order_refunds_it(staff: APIClient, paid: Payment, order: Order) -> None:
    for to_status in ("PROCESSING", "CANCELLED"):
        url = f"/api/admin/orders/{order.pk}/transition/"
        assert staff.post(url, {"to_status": to_status, "reason": "Testing"}).status_code == 200

    assert states(paid) == ("CANCELLED", "SUCCEEDED", "REFUNDED")


def test_refunding_a_delivered_order_twice(
    staff: APIClient, admin: User, paid: Payment, order: Order, lamp: Product
) -> None:
    deliver(order, admin)

    first, second = refund(staff, paid), refund(staff, paid)

    assert (first.status_code, second.status_code) == (200, 200)
    assert first.data == second.data
    assert (first.data["order_status"], first.data["refund_status"]) == ("REFUNDED", "REFUNDED")
    assert first.data["refunded_amount"] == "522.00"
    last = order.history.last()
    assert (last.to_status, last.actor, last.reason) == ("REFUNDED", admin, "Arrived broken")
    assert order.history.filter(to_status="REFUNDED").count() == 1
    assert stock_of(lamp) == (8, 0)  # Returned goods are not put back automatically (A23).


@pytest.mark.django_db(transaction=True)
def test_two_concurrent_refunds_change_the_order_once(
    api_as, admin: User, paid: Payment, order: Order
) -> None:
    deliver(order, admin)
    responses = []

    errors = run_together([lambda: responses.append(refund(api_as(admin), paid))] * 2)

    assert errors == []
    assert [response.status_code for response in responses] == [200, 200]
    assert order.history.filter(to_status="REFUNDED").count() == 1


def test_order_transition_to_refunded_also_refunds_the_payment(
    staff: APIClient, admin: User, paid: Payment, order: Order
) -> None:
    deliver(order, admin)

    url = f"/api/admin/orders/{order.pk}/transition/"
    assert staff.post(url, {"to_status": "REFUNDED", "reason": "Arrived broken"}).status_code == 200

    assert states(paid) == ("REFUNDED", "SUCCEEDED", "REFUNDED")


def test_admin_refunds_a_late_payment(staff: APIClient, customer: User, payment: Payment, order: Order) -> None:
    transition(order, OrderStatus.CANCELLED, customer, "Changed my mind")
    pay(payment)
    assert states(payment) == ("CANCELLED", "SUCCEEDED", "REFUND_PENDING")

    assert refund(staff, payment, "Paid too late").status_code == 200

    assert states(payment) == ("CANCELLED", "SUCCEEDED", "REFUNDED")


@pytest.mark.parametrize("order_status", ["CONFIRMED", "PROCESSING", "SHIPPED"])
def test_refund_is_refused_before_delivery(
    staff: APIClient, paid: Payment, order: Order, order_status: str
) -> None:
    set_status(order, order_status)

    response = refund(staff, paid)

    assert (response.status_code, response.data["error"]["code"]) == (409, "PAYMENT_NOT_REFUNDABLE")
    assert states(paid) == (order_status, "SUCCEEDED", "NONE")


def test_unpaid_and_failed_payments_cannot_be_refunded(staff: APIClient, payment: Payment) -> None:
    assert refund(staff, payment).status_code == 409
    pay(payment, "failure")
    assert refund(staff, payment).status_code == 409
    assert states(payment) == ("PAYMENT_FAILED", "FAILED", "NONE")


def test_refund_needs_a_reason_and_an_existing_payment(staff: APIClient, paid: Payment) -> None:
    assert refund(staff, paid, reason=" ").status_code == 400
    assert staff.post("/api/admin/payments/999999/refund/", {"reason": "Testing"}).status_code == 404
