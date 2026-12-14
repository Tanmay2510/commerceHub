from typing import Any

from django.conf import settings
from django.db import models
from django.db.models import Q


class OrderStatus(models.TextChoices):
    PENDING = "PENDING", "Pending"
    CONFIRMED = "CONFIRMED", "Confirmed"
    PROCESSING = "PROCESSING", "Processing"
    SHIPPED = "SHIPPED", "Shipped"
    DELIVERED = "DELIVERED", "Delivered"
    CANCELLED = "CANCELLED", "Cancelled"
    PAYMENT_FAILED = "PAYMENT_FAILED", "Payment failed"
    REFUNDED = "REFUNDED", "Refunded"


class Order(models.Model):
    """Everything here is a copy made at checkout, so later price or address changes never alter an order (D6)."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="orders",
        db_index=False,  # The (user, created_at) index below already covers it.
    )
    order_number = models.CharField(max_length=20)
    status = models.CharField(max_length=20, choices=OrderStatus.choices, default=OrderStatus.PENDING)

    # The two fields behind safe retries, see docs/idempotency.md.
    idempotency_key = models.CharField(max_length=64)
    request_fingerprint = models.CharField(max_length=64)

    shipping_address = models.JSONField()
    billing_address = models.JSONField()

    subtotal = models.DecimalField(max_digits=12, decimal_places=2)
    discount_total = models.DecimalField(max_digits=12, decimal_places=2)
    tax_total = models.DecimalField(max_digits=12, decimal_places=2)
    shipping_total = models.DecimalField(max_digits=12, decimal_places=2)
    grand_total = models.DecimalField(max_digits=12, decimal_places=2)

    coupon_code = models.CharField(max_length=50, blank=True)  # The snapshot. The link below may become empty.
    coupon = models.ForeignKey("cart.Coupon", on_delete=models.SET_NULL, null=True, blank=True, related_name="orders")

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "created_at"], name="order_user_created"),
            models.Index(fields=["status", "created_at"], name="order_status_created"),
            # Reports over a period, and all orders newest first. Measured in docs/indexes.md.
            models.Index(fields=["created_at", "id"], name="order_created"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["order_number"], name="order_number_unique"),
            models.UniqueConstraint(fields=["user", "idempotency_key"], name="order_once_per_idempotency_key"),
            models.CheckConstraint(
                condition=Q(
                    subtotal__gte=0, discount_total__gte=0, tax_total__gte=0, shipping_total__gte=0, grand_total__gte=0
                ),
                name="order_totals_not_negative",
            ),
        ]

    def __str__(self) -> str:
        return self.order_number


class OrderItem(models.Model):
    """`product` is only a link for reports. What the customer sees comes from the copied fields."""

    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="items")
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT, related_name="order_items")
    product_name = models.CharField(max_length=200)
    sku = models.CharField(max_length=50)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    quantity = models.IntegerField()
    line_total = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(condition=Q(quantity__gt=0), name="order_item_quantity_positive"),
            models.CheckConstraint(condition=Q(unit_price__gte=0), name="order_item_price_not_negative"),
        ]

    def __str__(self) -> str:
        return f"{self.quantity} x {self.product_name}"


class OrderStatusHistory(models.Model):
    """Who changed the status, when and why. Rows are added and never changed."""

    order = models.ForeignKey(
        Order, on_delete=models.PROTECT, related_name="history", db_index=False  # Covered by the index below.
    )
    from_status = models.CharField(max_length=20, choices=OrderStatus.choices, null=True, blank=True)
    to_status = models.CharField(max_length=20, choices=OrderStatus.choices)
    # Empty when the system did it, for example a payment webhook.
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    reason = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        indexes = [models.Index(fields=["order", "created_at"], name="order_history_created")]

    def __str__(self) -> str:
        return f"{self.from_status} -> {self.to_status}"

    def save(self, *args: Any, **kwargs: Any) -> None:
        if not self._state.adding:
            raise TypeError("Order history cannot be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args: Any, **kwargs: Any) -> None:
        raise TypeError("Order history cannot be deleted.")
