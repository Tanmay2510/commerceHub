"""Starting payments, handling the provider's webhooks, admin refunds and expiring unpaid orders.

Every function locks the order first, then the payment, then (inside the state machine) the stock (D34).
"""

import logging
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import QuerySet
from django.utils import timezone

from apps.accounts.models import User
from apps.core.exceptions import DomainError
from apps.orders.models import Order, OrderStatus
from apps.orders.state_machine import transition
from apps.payments import gateway
from apps.payments.exceptions import (
    OrderNotFound,
    OrderNotPayable,
    PaymentInProgress,
    PaymentNotRefundable,
    UnknownTransaction,
)
from apps.payments.gateway import GatewayEvent
from apps.payments.models import Payment, PaymentStatus, RefundStatus, WebhookEvent, WebhookResult
from apps.payments.refunds import refund_payment

logger = logging.getLogger(__name__)


@transaction.atomic
def initiate_payment(user: User, order_id: int, idempotency_key: str) -> tuple[Payment, bool]:
    """Returns (payment, created). `created` is False when this key already started the payment."""
    # Searched among the user's own orders (D27). A second request for the same order waits here.
    order = Order.objects.select_for_update().filter(user=user, pk=order_id).first()
    if order is None:
        raise OrderNotFound

    # Before the status check, so a retry still gets its answer after the order was paid.
    existing = order.payments.filter(idempotency_key=idempotency_key).first()
    if existing:
        return existing, False

    if order.status != OrderStatus.PENDING:
        raise OrderNotPayable(details={"status": order.status})
    open_payment = order.payments.filter(status=PaymentStatus.INITIATED).first()
    if open_payment:
        raise PaymentInProgress(details={"payment_id": open_payment.pk})  # D36

    payment = Payment(order=order, amount=order.grand_total, idempotency_key=idempotency_key)
    payment.transaction_ref = gateway.initiate(payment)
    payment.save()
    return payment, True


# --- Webhook ---


def handle_webhook(raw_body: bytes, signature: str) -> WebhookResult:
    """Safe to call any number of times with the same event. A bad signature raises before the database is touched."""
    event = gateway.read_event(raw_body, signature)

    # If anything below fails, the event row disappears too, so the provider's next retry gets a fresh chance.
    with transaction.atomic():
        record = _record_event(event)
        if record is None:
            return WebhookResult.DUPLICATE
        result = _apply_event(event)
        record.result = result
        record.processed_at = timezone.now()
        record.save(update_fields=["result", "processed_at"])
    return result


def _record_event(event: GatewayEvent) -> WebhookEvent | None:
    """None if we already have this event. If another request is inserting it right now, the insert waits for it."""
    try:
        with transaction.atomic():  # A savepoint, so the outer transaction survives the failed insert (D37).
            return WebhookEvent.objects.create(event_id=event.event_id, payload=event.payload)
    except IntegrityError as exc:
        if exc.__cause__.diag.constraint_name != "webhook_event_once":
            raise
        return None


def _apply_event(event: GatewayEvent) -> WebhookResult:
    order = Order.objects.select_for_update().get(pk=_find_order_id(event.transaction_ref))
    payment = Payment.objects.select_for_update().get(transaction_ref=event.transaction_ref)

    if payment.status != PaymentStatus.INITIATED:
        logger.warning("Event %s ignored: payment %s is already %s", event.event_id, payment.pk, payment.status)
        return WebhookResult.IGNORED
    if (event.amount, event.currency) != (payment.amount, payment.currency):
        logger.error("Event %s has the wrong amount for payment %s. Check it by hand.", event.event_id, payment.pk)
        return WebhookResult.AMOUNT_MISMATCH
    if event.outcome == gateway.SUCCESS:
        return _payment_succeeded(order, payment)
    return _payment_failed(order, payment, event.failure_reason)


def _find_order_id(transaction_ref: str) -> int:
    """Read without a lock. It only tells us which order to lock first, and a payment never moves to another order."""
    order_id = Payment.objects.filter(transaction_ref=transaction_ref).values_list("order_id", flat=True).first()
    if order_id is None:
        raise UnknownTransaction
    return order_id


def _payment_succeeded(order: Order, payment: Payment) -> WebhookResult:
    payment.status = PaymentStatus.SUCCEEDED
    if order.status != OrderStatus.PENDING:
        # Cancelled or expired in the meantime. Its stock may be sold already, so it is not revived (D22).
        payment.refund_status = RefundStatus.REFUND_PENDING
        payment.save(update_fields=["status", "refund_status", "updated_at"])
        return WebhookResult.REFUND_PENDING

    payment.save(update_fields=["status", "updated_at"])
    transition(order, OrderStatus.CONFIRMED, None, "Payment received")
    return WebhookResult.PROCESSED


def _payment_failed(order: Order, payment: Payment, reason: str) -> WebhookResult:
    payment.status = PaymentStatus.FAILED
    payment.failure_reason = reason
    payment.save(update_fields=["status", "failure_reason", "updated_at"])
    if order.status == OrderStatus.PENDING:  # Otherwise it was cancelled, which released the stock already.
        transition(order, OrderStatus.PAYMENT_FAILED, None, "Payment failed")
    return WebhookResult.PROCESSED


# --- Admin refund ---


@transaction.atomic
def refund_by_admin(payment: Payment, actor: User, reason: str) -> Payment:
    """Refund a delivered order, or a payment that arrived too late. Repeating it returns the refunded payment."""
    order = Order.objects.select_for_update().get(pk=payment.order_id)
    payment = Payment.objects.select_for_update().get(pk=payment.pk)

    if order.status == OrderStatus.DELIVERED and payment.status == PaymentStatus.SUCCEEDED:
        transition(order, OrderStatus.REFUNDED, actor, reason)  # This also refunds the payment.
        payment.refresh_from_db()
        return payment
    if payment.refund_status == RefundStatus.NONE:
        raise PaymentNotRefundable(details={"order_status": order.status, "payment_status": payment.status})
    return refund_payment(payment, actor, reason)


# --- Reservation expiry ---


def expire_reservations() -> int:
    """Cancel unpaid orders that are too old, which releases their stock. Returns how many were cancelled."""
    expired = 0
    for order_id in _overdue_order_ids():
        try:
            with transaction.atomic():  # One transaction per order: short locks, and one bad order stops no others.
                # Asked again under the lock, because it may have been paid since. An order that somebody is working
                # on right now is skipped. If it is still unpaid afterwards, the next run takes it.
                order = _overdue_orders().select_for_update(skip_locked=True).filter(pk=order_id).first()
                if order is None:
                    continue
                transition(order, OrderStatus.CANCELLED, None, "Reservation expired")
        except DomainError:
            logger.exception("Order %s could not be expired", order_id)
        else:
            expired += 1
    return expired


def _overdue_order_ids() -> list[int]:
    return list(_overdue_orders().order_by("pk").values_list("pk", flat=True))


def _overdue_orders() -> QuerySet[Order]:
    cutoff = timezone.now() - timedelta(minutes=settings.RESERVATION_TTL_MINUTES)
    return Order.objects.filter(status=OrderStatus.PENDING, created_at__lt=cutoff).exclude(
        payments__status=PaymentStatus.SUCCEEDED
    )
