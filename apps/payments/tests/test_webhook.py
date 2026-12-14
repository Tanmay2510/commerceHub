"""POST /api/payments/webhook/: signature, exactly-once, late events and lock order."""

import json
from threading import Barrier

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.accounts.models import User
from apps.catalog.models import Product
from apps.inventory.models import StockMovement
from apps.inventory.tests.conftest import stock_of
from apps.inventory.tests.test_concurrency import run_together
from apps.orders.models import Order, OrderStatus
from apps.orders.state_machine import transition
from apps.orders.tests.conftest import place_order, set_status
from apps.orders.tests.test_checkout_scenarios import wait_after
from apps.payments import gateway, services
from apps.payments.models import Payment, WebhookEvent
from apps.payments.tests.conftest import pay, send_event, states

pytestmark = pytest.mark.django_db


def releases(order: Order) -> int:
    return StockMovement.objects.filter(reference=f"order:{order.pk}", movement_type="RELEASE").count()


def changed(payment: Payment, **changes) -> bytes:
    """A success event with some fields replaced."""
    return json.dumps(json.loads(gateway.build_event(payment, "success")) | changes).encode()


# --- What an event does ---


def test_success_confirms_the_order_and_keeps_the_reservation(payment: Payment, order: Order, lamp: Product) -> None:
    response = pay(payment)

    assert (response.status_code, response.data) == (200, {"status": "processed"})
    assert states(payment) == ("CONFIRMED", "SUCCEEDED", "NONE")
    assert stock_of(lamp) == (10, 2)
    last = order.history.last()
    assert (last.to_status, last.actor, last.reason) == ("CONFIRMED", None, "Payment received")
    event = WebhookEvent.objects.get()
    assert event.result == "processed"
    assert event.processed_at is not None


def test_payment_failure_after_reservation_releases_stock_exactly_once(
    payment: Payment, order: Order, other_customer: User, lamp: Product
) -> None:
    """The second event has another id, so only the payment's status can stop it."""
    place_order(other_customer, (lamp, 3))  # A second release would take these units.

    first, second = pay(payment, "failure"), pay(payment, "failure")

    assert (first.data["status"], second.data["status"]) == ("processed", "ignored")
    assert states(payment) == ("PAYMENT_FAILED", "FAILED", "NONE")
    payment.refresh_from_db()
    assert payment.failure_reason == "Declined by the simulator"
    assert stock_of(lamp) == (10, 3)
    assert releases(order) == 1


def test_a_finished_payment_never_changes_again(payment: Payment) -> None:
    pay(payment)

    assert pay(payment, "failure").data["status"] == "ignored"
    assert states(payment) == ("CONFIRMED", "SUCCEEDED", "NONE")


def test_late_success_after_cancellation_is_marked_for_refund(
    payment: Payment, order: Order, customer: User, lamp: Product
) -> None:
    transition(order, OrderStatus.CANCELLED, customer, "Changed my mind")

    response = pay(payment)

    assert response.data == {"status": "refund_pending"}
    assert states(payment) == ("CANCELLED", "SUCCEEDED", "REFUND_PENDING")
    assert stock_of(lamp) == (10, 0)
    assert releases(order) == 1


def test_late_failure_after_cancellation_only_closes_the_payment(
    payment: Payment, order: Order, customer: User, lamp: Product
) -> None:
    transition(order, OrderStatus.CANCELLED, customer, "Changed my mind")

    assert pay(payment, "failure").status_code == 200

    assert states(payment) == ("CANCELLED", "FAILED", "NONE")
    assert releases(order) == 1


# --- Events that must not be believed ---


def test_bad_signature_is_rejected_with_no_side_effects(payment: Payment, lamp: Product) -> None:
    body = gateway.build_event(payment, "success")
    tampered = body.replace(b"522.00", b"1.00")

    for raw_body, signature in (
        (body, ""),
        (body, "0" * 64),
        (body, "é" * 64),  # compare_digest raises on non-ASCII strings. That must not become a 500.
        (tampered, gateway.sign(body)),
        (body + b" ", gateway.sign(body)),  # Same JSON, different bytes.
    ):
        response = send_event(raw_body, signature)
        assert response.status_code == 400
        assert response.data["error"]["code"] == "INVALID_SIGNATURE"

    assert states(payment) == ("PENDING", "INITIATED", "NONE")
    assert stock_of(lamp) == (10, 2)
    assert not WebhookEvent.objects.exists()


def test_signature_made_with_another_secret_is_rejected(payment: Payment, settings) -> None:
    body = gateway.build_event(payment, "success")
    settings.PAYMENT_WEBHOOK_SECRET = "somebody-else"
    signature = gateway.sign(body)
    settings.PAYMENT_WEBHOOK_SECRET = "a-test-only-secret"

    assert send_event(body, signature).status_code == 400


@pytest.mark.parametrize("body", [b"", b"not json", b"\xff", b"[]", b"5", b"{}"])
def test_signed_but_unreadable_body_is_a_400(db: None, body: bytes) -> None:
    assert send_event(body).status_code == 400
    assert not WebhookEvent.objects.exists()


@pytest.mark.parametrize("changes", [{"amount": "1.00"}, {"currency": "USD"}])
def test_wrong_amount_is_recorded_but_does_not_confirm(payment: Payment, changes: dict) -> None:
    response = send_event(changed(payment, **changes))

    assert (response.status_code, response.data) == (200, {"status": "amount_mismatch"})
    assert states(payment) == ("PENDING", "INITIATED", "NONE")
    assert WebhookEvent.objects.get().result == "amount_mismatch"


def test_unknown_transaction_is_not_recorded_so_a_retry_can_work(payment: Payment) -> None:
    """The event may arrive before we have saved the payment. An error makes the provider send it again."""
    body = gateway.build_event(payment, "success")
    Payment.objects.filter(pk=payment.pk).update(transaction_ref="not-yet")

    response = send_event(body)

    assert (response.status_code, response.data["error"]["code"]) == (404, "UNKNOWN_TRANSACTION")
    assert not WebhookEvent.objects.exists()

    Payment.objects.filter(pk=payment.pk).update(transaction_ref=payment.transaction_ref)
    assert send_event(body).data == {"status": "processed"}


def test_crash_while_processing_leaves_nothing_behind_and_the_retry_works(
    payment: Payment, lamp: Product, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = gateway.build_event(payment, "success")

    def crash(*args) -> None:
        raise RuntimeError("the server broke")

    with monkeypatch.context() as patch:
        patch.setattr(services, "transition", crash)
        with pytest.raises(RuntimeError):
            send_event(body)

    assert states(payment) == ("PENDING", "INITIATED", "NONE")
    assert not WebhookEvent.objects.exists()
    assert send_event(body).data == {"status": "processed"}


# --- The same event more than once ---


@pytest.mark.parametrize(("outcome", "released"), [("success", 0), ("failure", 1)])
def test_same_webhook_delivered_twice(
    payment: Payment, order: Order, other_customer: User, lamp: Product, outcome: str, released: int
) -> None:
    place_order(other_customer, (lamp, 3))
    body = gateway.build_event(payment, outcome)

    first, second = send_event(body), send_event(body)

    assert (first.status_code, first.data) == (200, {"status": "processed"})
    assert (second.status_code, second.data) == (200, {"status": "duplicate"})
    assert WebhookEvent.objects.count() == 1
    assert order.history.count() == 2  # Placed, then one change.
    assert releases(order) == released
    assert stock_of(lamp) == (10, 3 if released else 5)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize(("outcome", "released"), [("success", 0), ("failure", 1)])
def test_same_webhook_from_concurrent_threads(
    payment: Payment,
    order: Order,
    other_customer: User,
    lamp: Product,
    monkeypatch: pytest.MonkeyPatch,
    outcome: str,
    released: int,
) -> None:
    """All five have checked the signature before any of them writes, so the unique event_id has to decide."""
    place_order(other_customer, (lamp, 3))
    body = gateway.build_event(payment, outcome)
    monkeypatch.setattr(gateway, "read_event", wait_after(gateway.read_event, Barrier(5)))
    responses = []

    errors = run_together([lambda: responses.append(send_event(body))] * 5)

    assert errors == []
    assert [response.status_code for response in responses] == [200] * 5
    assert sorted(response.data["status"] for response in responses) == ["duplicate"] * 4 + ["processed"]
    assert WebhookEvent.objects.count() == 1
    assert order.history.count() == 2
    assert releases(order) == released
    assert stock_of(lamp) == (10, 3 if released else 5)


@pytest.mark.django_db(transaction=True)
def test_success_and_failure_events_at_the_same_moment(
    payment: Payment, order: Order, lamp: Product, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two different events, so the event_id does not help. The lock lets one win and the other sees the result."""
    monkeypatch.setattr(services, "_find_order_id", wait_after(services._find_order_id, Barrier(2)))
    responses = []

    errors = run_together(
        [lambda outcome=outcome: responses.append(pay(payment, outcome)) for outcome in ("success", "failure")]
    )

    assert errors == []
    assert sorted(response.data["status"] for response in responses) == ["ignored", "processed"]
    assert (states(payment), stock_of(lamp)) in [
        (("CONFIRMED", "SUCCEEDED", "NONE"), (10, 2)),
        (("PAYMENT_FAILED", "FAILED", "NONE"), (10, 0)),
    ]
    assert order.history.count() == 2


# --- Together with cancellation ---


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("already_paid", [False, True])
def test_cancel_and_success_webhook_at_the_same_moment(
    api_as, customer: User, payment: Payment, order: Order, lamp: Product, already_paid: bool
) -> None:
    """Whoever is first, the order ends cancelled, the stock is released once and the money goes back.

    With `already_paid`, both sides lock the order and the payment, which is where a wrong lock order would deadlock.
    """
    if already_paid:
        pay(payment)
    cancel_url = f"/api/orders/{order.pk}/cancel/"
    responses = []

    errors = run_together(
        [
            lambda: responses.append(api_as(customer).post(cancel_url, {"reason": "Changed my mind"})),
            lambda: responses.append(pay(payment)),
        ]
    )

    assert errors == []
    assert [response.status_code for response in responses] == [200, 200]
    order_status, payment_status, refund_status = states(payment)
    assert (order_status, payment_status) == ("CANCELLED", "SUCCEEDED")
    assert refund_status in (["REFUNDED"] if already_paid else ["REFUNDED", "REFUND_PENDING"])
    assert stock_of(lamp) == (10, 0)
    assert releases(order) == 1


@pytest.mark.parametrize("path", ["webhook", "cancel", "refund_delivered", "refund_late"])
def test_every_path_locks_the_order_before_the_payment(
    api_as, admin: User, customer: User, payment: Payment, order: Order, path: str
) -> None:
    """D34. A deadlock only shows up with unlucky timing, so this reads the order of the locks from the SQL."""
    if path == "refund_late":
        transition(order, OrderStatus.CANCELLED, customer, "Changed my mind")
    if path != "webhook":
        pay(payment)
    if path == "refund_delivered":
        set_status(order, "DELIVERED")

    with CaptureQueriesContext(connection) as queries:
        if path == "webhook":
            response = pay(payment)
        elif path == "cancel":
            response = api_as(customer).post(f"/api/orders/{order.pk}/cancel/", {"reason": "Testing"})
        else:
            response = api_as(admin).post(f"/api/admin/payments/{payment.pk}/refund/", {"reason": "Testing"})
    assert response.status_code == 200

    locks = [query["sql"] for query in queries if "FOR UPDATE" in query["sql"]]
    tables = ["payment" if 'FROM "payments_payment"' in sql else "order" for sql in locks]
    assert tables[0] == "order"
    assert "payment" in tables
