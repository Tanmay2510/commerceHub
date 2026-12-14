"""Separate from services.py, because the order state machine needs refunds and services.py needs the state machine."""

import logging

from django.db import transaction

from apps.accounts.models import User
from apps.orders.models import Order
from apps.payments.exceptions import PaymentNotRefundable
from apps.payments.models import Payment, PaymentStatus, RefundStatus

logger = logging.getLogger(__name__)


@transaction.atomic
def refund_payment(payment: Payment, actor: User | None, reason: str) -> Payment:
    """Give the whole amount back (simulated, A20). Calling it again changes nothing.

    It does not check the order's status. That is the job of the callers: the state machine and refund_by_admin.
    """
    # Order first, then payment (D34). Our callers hold both locks or the order's already; taking one again is harmless.
    Order.objects.select_for_update().get(pk=payment.order_id)
    payment = Payment.objects.select_for_update().get(pk=payment.pk)
    if payment.refund_status == RefundStatus.REFUNDED:
        return payment
    if payment.status != PaymentStatus.SUCCEEDED:
        raise PaymentNotRefundable("Only a successful payment can be refunded.")

    payment.refund_status = RefundStatus.REFUNDED
    payment.refunded_amount = payment.amount
    payment.save(update_fields=["refund_status", "refunded_amount", "updated_at"])
    logger.info("Payment %s refunded by %s: %s", payment.pk, f"user {actor.pk}" if actor else "the system", reason)
    return payment


def refund_order(order: Order, actor: User | None, reason: str) -> None:
    """Refund the order's successful payment, if it has one. The caller holds the order lock."""
    payment = order.payments.filter(status=PaymentStatus.SUCCEEDED).first()
    if payment:
        refund_payment(payment, actor, reason)
