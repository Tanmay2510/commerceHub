from django.db import models
from django.db.models import F, Q


class PaymentStatus(models.TextChoices):
    INITIATED = "INITIATED", "Initiated"
    SUCCEEDED = "SUCCEEDED", "Succeeded"
    FAILED = "FAILED", "Failed"


class RefundStatus(models.TextChoices):
    NONE = "NONE", "None"
    REFUND_PENDING = "REFUND_PENDING", "Refund pending"
    REFUNDED = "REFUNDED", "Refunded"


class Payment(models.Model):
    """One attempt to pay for an order. Its status and refund status are separate from the order's status (D19)."""

    order = models.ForeignKey("orders.Order", on_delete=models.PROTECT, related_name="payments")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3, default="INR")
    status = models.CharField(max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.INITIATED)
    refund_status = models.CharField(max_length=20, choices=RefundStatus.choices, default=RefundStatus.NONE)
    refunded_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    provider = models.CharField(max_length=20, default="simulated")
    transaction_ref = models.CharField(max_length=64)  # The provider's name for this payment.
    idempotency_key = models.CharField(max_length=64)
    failure_reason = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        # All payments newest first. Measured in docs/indexes.md.
        indexes = [models.Index(fields=["created_at", "id"], name="payment_created")]
        constraints = [
            models.UniqueConstraint(fields=["transaction_ref"], name="payment_transaction_ref_unique"),
            models.UniqueConstraint(fields=["order", "idempotency_key"], name="payment_once_per_idempotency_key"),
            # Partial: the rule only looks at rows with this status, so failed payments do not count.
            models.UniqueConstraint(
                fields=["order"], condition=Q(status="SUCCEEDED"), name="payment_one_succeeded_per_order"
            ),
            models.UniqueConstraint(
                fields=["order"], condition=Q(status="INITIATED"), name="payment_one_initiated_per_order"
            ),
            models.CheckConstraint(condition=Q(amount__gte=0), name="payment_amount_not_negative"),
            models.CheckConstraint(
                condition=Q(refunded_amount__gte=0, refunded_amount__lte=F("amount")),
                name="payment_refund_within_amount",
            ),
            models.CheckConstraint(
                condition=Q(refund_status="NONE") | Q(status="SUCCEEDED"), name="payment_refund_needs_success"
            ),
        ]

    def __str__(self) -> str:
        return self.transaction_ref


class WebhookResult(models.TextChoices):
    PROCESSED = "processed", "Processed"
    REFUND_PENDING = "refund_pending", "Paid too late, refund pending"
    AMOUNT_MISMATCH = "amount_mismatch", "Amount does not match"
    IGNORED = "ignored", "Payment was already finished"
    DUPLICATE = "duplicate", "Duplicate"  # Only an answer to the provider. A duplicate has no row of its own.


class WebhookEvent(models.Model):
    """Every event we have handled. The unique event_id is what makes a repeated delivery harmless (D21)."""

    event_id = models.CharField(max_length=64)
    payload = models.JSONField()
    received_at = models.DateTimeField(auto_now_add=True)
    processed_at = models.DateTimeField(null=True, blank=True)
    result = models.CharField(max_length=20, choices=WebhookResult.choices, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["event_id"], name="webhook_event_once")]

    def __str__(self) -> str:
        return self.event_id
