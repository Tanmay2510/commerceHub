"""Starting and reading payments, the simulator, and who may see what."""

import pytest
from django.db import IntegrityError, transaction
from rest_framework.response import Response
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.catalog.models import Product
from apps.inventory.tests.conftest import stock_of
from apps.inventory.tests.test_concurrency import run_together
from apps.orders.models import Order
from apps.orders.tests.conftest import place_order, set_status
from apps.payments.models import Payment, WebhookEvent
from apps.payments.tests.conftest import KEY, pay, start_payment, states

pytestmark = pytest.mark.django_db

URL = "/api/payments/"


@pytest.fixture
def client(api_as, customer: User) -> APIClient:
    return api_as(customer)


def initiate(client: APIClient, order: Order, key: str = KEY, **body) -> Response:
    return client.post(URL, {"order_id": order.pk, **body}, headers={"Idempotency-Key": key})


def simulate_url(payment: Payment) -> str:
    return f"{URL}simulate/{payment.transaction_ref}/"


# --- Initiation ---


def test_initiate_takes_the_amount_from_the_order(client: APIClient, order: Order) -> None:
    response = initiate(client, order, amount="1.00", status="SUCCEEDED")

    assert response.status_code == 201
    assert (response.data["amount"], response.data["currency"]) == ("522.00", "INR")
    assert (response.data["status"], response.data["refund_status"]) == ("INITIATED", "NONE")
    assert response.data["transaction_ref"].startswith("SIM-")
    assert response.data["order_number"] == order.order_number
    order.refresh_from_db()
    assert order.status == "PENDING"


def test_initiation_replay_returns_the_same_payment(client: APIClient, order: Order) -> None:
    first, second = initiate(client, order), initiate(client, order)

    assert (first.status_code, second.status_code) == (201, 200)
    assert first.data == second.data
    assert Payment.objects.count() == 1


def test_initiation_replay_still_works_after_the_order_is_paid(client: APIClient, order: Order) -> None:
    first = initiate(client, order)
    pay(Payment.objects.get())

    second = initiate(client, order)

    assert (second.status_code, second.data["id"], second.data["status"]) == (200, first.data["id"], "SUCCEEDED")


@pytest.mark.django_db(transaction=True)
def test_same_initiation_from_concurrent_threads_creates_one_payment(api_as, customer: User, order: Order) -> None:
    responses = []

    errors = run_together([lambda: responses.append(initiate(api_as(customer), order))] * 5)

    assert errors == []
    assert sorted(response.status_code for response in responses) == [200, 200, 200, 200, 201]
    assert Payment.objects.count() == 1


def test_second_open_payment_is_refused(client: APIClient, order: Order) -> None:
    first = initiate(client, order)

    response = initiate(client, order, key="another-key")

    assert response.status_code == 409
    assert response.data["error"]["code"] == "PAYMENT_IN_PROGRESS"
    assert response.data["error"]["details"] == {"payment_id": first.data["id"]}


@pytest.mark.parametrize("status", ["CONFIRMED", "SHIPPED", "CANCELLED", "PAYMENT_FAILED", "REFUNDED"])
def test_only_a_pending_order_can_be_paid(client: APIClient, order: Order, status: str) -> None:
    set_status(order, status)

    response = initiate(client, order)

    assert response.status_code == 409
    assert response.data["error"]["code"] == "ORDER_NOT_PAYABLE"
    assert not Payment.objects.exists()


def test_initiation_needs_an_idempotency_key_and_an_order(client: APIClient) -> None:
    assert client.post(URL, {"order_id": 1}).data["error"]["code"] == "IDEMPOTENCY_KEY_INVALID"
    assert client.post(URL, {}, headers={"Idempotency-Key": KEY}).data["error"]["code"] == "VALIDATION_ERROR"


# --- Other people's payments ---


def test_customers_cannot_touch_another_customers_payment(
    client: APIClient, api_as, other_customer: User, order: Order, payment: Payment, lamp: Product
) -> None:
    stranger = api_as(other_customer)

    assert initiate(stranger, order).status_code == 404
    assert stranger.get(f"{URL}{payment.pk}/").status_code == 404
    assert stranger.get(URL).data["results"] == []
    assert stranger.post(simulate_url(payment), {"outcome": "failure"}).status_code == 404

    assert states(payment) == ("PENDING", "INITIATED", "NONE")
    assert stock_of(lamp) == (10, 2)
    # The owner does find it.
    assert client.get(f"{URL}{payment.pk}/").data["id"] == payment.pk
    assert [row["id"] for row in client.get(URL).data["results"]] == [payment.pk]


def test_customer_endpoints_need_a_customer(api: APIClient, api_as, admin: User, payment: Payment) -> None:
    for client, expected in ((api, 401), (api_as(admin), 403)):
        assert client.get(URL).status_code == expected
        assert client.get(f"{URL}{payment.pk}/").status_code == expected
        assert client.post(URL, {"order_id": payment.order_id}).status_code == expected
        assert client.post(simulate_url(payment), {"outcome": "success"}).status_code == expected


def test_payments_cannot_be_edited(client: APIClient, payment: Payment) -> None:
    for method in (client.put, client.patch, client.delete):
        assert method(f"{URL}{payment.pk}/", {"status": "SUCCEEDED"}).status_code == 405


# --- Simulator ---


def test_simulator_success_goes_through_the_webhook_handler(client: APIClient, payment: Payment) -> None:
    response = client.post(simulate_url(payment), {"outcome": "success"})

    assert response.status_code == 200
    assert (response.data["webhook_status"], response.data["payment"]["status"]) == ("processed", "SUCCEEDED")
    assert states(payment) == ("CONFIRMED", "SUCCEEDED", "NONE")
    assert WebhookEvent.objects.get().payload["transaction_ref"] == payment.transaction_ref


def test_simulator_failure(client: APIClient, payment: Payment) -> None:
    response = client.post(simulate_url(payment), {"outcome": "failure"})

    assert response.data["payment"]["failure_reason"] == "Declined by the simulator"
    assert states(payment) == ("PAYMENT_FAILED", "FAILED", "NONE")


def test_simulator_rejects_an_unknown_outcome(client: APIClient, payment: Payment) -> None:
    assert client.post(simulate_url(payment), {"outcome": "maybe"}).status_code == 400
    assert not WebhookEvent.objects.exists()


def test_simulator_does_not_exist_when_it_is_switched_off(client: APIClient, payment: Payment, settings) -> None:
    settings.ENABLE_PAYMENT_SIMULATOR = False

    assert client.post(simulate_url(payment), {"outcome": "success"}).status_code == 404
    assert states(payment) == ("PENDING", "INITIATED", "NONE")


# --- Admin list ---


def test_admin_lists_and_filters_payments(
    api_as, admin: User, other_customer: User, payment: Payment, lamp: Product, django_assert_max_num_queries
) -> None:
    other = start_payment(place_order(other_customer, (lamp, 1)))
    pay(other)
    client = api_as(admin)

    def found(**params) -> list[int]:
        return [row["id"] for row in client.get("/api/admin/payments/", params).data["results"]]

    with django_assert_max_num_queries(2):  # The count and the page, however many rows there are.
        assert found() == [other.pk, payment.pk]
    assert found(status="SUCCEEDED") == [other.pk]
    assert found(refund_status="REFUND_PENDING") == []
    assert found(search="asha@") == [payment.pk]
    assert found(search=other.transaction_ref) == [other.pk]
    assert found(ordering="amount") == [other.pk, payment.pk]


def test_admin_payment_endpoints_need_an_admin(api: APIClient, client: APIClient, payment: Payment) -> None:
    for caller, expected in ((api, 401), (client, 403)):
        assert caller.get("/api/admin/payments/").status_code == expected
        refund = caller.post(f"/api/admin/payments/{payment.pk}/refund/", {"reason": "Mine"})
        assert refund.status_code == expected


# --- The database as the last line of defence ---


@pytest.mark.parametrize("status", ["SUCCEEDED", "INITIATED"])
def test_database_rejects_a_second_payment_with_this_status(order: Order, status: str) -> None:
    Payment.objects.create(order=order, amount=522, status=status, transaction_ref="A", idempotency_key="a")

    with pytest.raises(IntegrityError, match=f"payment_one_{status.lower()}_per_order"), transaction.atomic():
        Payment.objects.create(order=order, amount=522, status=status, transaction_ref="B", idempotency_key="b")

    # Failed attempts do not count.
    for ref in ("C", "D"):
        Payment.objects.create(order=order, amount=522, status="FAILED", transaction_ref=ref, idempotency_key=ref)


@pytest.mark.parametrize(
    ("changes", "constraint"),
    [
        ({"refunded_amount": 523}, "payment_refund_within_amount"),
        ({"refund_status": "REFUNDED"}, "payment_refund_needs_success"),
        ({"amount": -1}, "payment_amount_not_negative|payment_refund_within_amount"),
    ],
)
def test_database_rejects_impossible_amounts_and_refunds(payment: Payment, changes: dict, constraint: str) -> None:
    with pytest.raises(IntegrityError, match=constraint), transaction.atomic():
        Payment.objects.filter(pk=payment.pk).update(**changes)
