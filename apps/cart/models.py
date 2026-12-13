from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator, RegexValidator
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower

ONE_PAISA = MinValueValidator(Decimal("0.01"))


class DiscountType(models.TextChoices):
    PERCENT = "PERCENT", "Percent of the subtotal"
    FIXED = "FIXED", "Fixed amount"


class Coupon(models.Model):
    code = models.CharField(
        max_length=50,
        validators=[
            RegexValidator(r"^[A-Za-z0-9][A-Za-z0-9_-]*\Z", "Use letters, digits, hyphens and underscores only.")
        ],
    )
    discount_type = models.CharField(max_length=10, choices=DiscountType.choices)
    value = models.DecimalField(max_digits=12, decimal_places=2, validators=[ONE_PAISA])  # 10 means 10% or ₹10.
    # The most a PERCENT coupon can take off. Empty means no cap.
    max_discount = models.DecimalField(
        max_digits=12, decimal_places=2, null=True, blank=True, validators=[ONE_PAISA]
    )
    min_order_value = models.DecimalField(
        max_digits=12, decimal_places=2, default=Decimal("0"), validators=[MinValueValidator(Decimal("0"))]
    )
    valid_from = models.DateTimeField()
    valid_to = models.DateTimeField()
    # Empty means unlimited.
    usage_limit = models.PositiveIntegerField(null=True, blank=True, validators=[MinValueValidator(1)])
    per_user_limit = models.PositiveIntegerField(null=True, blank=True, validators=[MinValueValidator(1)])
    is_active = models.BooleanField(default=True)
    times_used = models.PositiveIntegerField(default=0)  # Raised by checkout only (D17).

    class Meta:
        constraints = [
            models.UniqueConstraint(Lower("code"), name="coupon_code_unique_ignoring_case"),
            models.CheckConstraint(condition=Q(value__gt=0), name="coupon_value_positive"),
            models.CheckConstraint(
                condition=~Q(discount_type="PERCENT") | Q(value__lte=100), name="coupon_percent_at_most_100"
            ),
            models.CheckConstraint(condition=Q(valid_from__lt=F("valid_to")), name="coupon_dates_in_order"),
        ]

    def __str__(self) -> str:
        return self.code


class CouponRedemption(models.Model):
    """One use of a coupon, written by checkout. Counted for the per-user limit."""

    coupon = models.ForeignKey(
        Coupon, on_delete=models.PROTECT, related_name="redemptions", db_index=False  # Covered by the index below.
    )
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="coupon_redemptions")
    # One-to-one, so an order can use a coupon only once.
    order = models.OneToOneField(
        "orders.Order", on_delete=models.PROTECT, null=True, blank=True, related_name="coupon_redemption"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [models.Index(fields=["coupon", "user"], name="redemption_coupon_user")]

    def __str__(self) -> str:
        return f"coupon {self.coupon_id} by user {self.user_id}"


class Cart(models.Model):
    """One per user, emptied and reused. Checkout therefore always has a row to lock (D15)."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="cart")
    coupon = models.ForeignKey(Coupon, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self) -> str:
        return f"cart of user {self.user_id}"


class CartItem(models.Model):
    """No price here on purpose: the cart always shows the product's current price."""

    # db_index=False because the (cart, product) unique constraint already covers lookups by cart.
    cart = models.ForeignKey(Cart, on_delete=models.CASCADE, related_name="items", db_index=False)
    product = models.ForeignKey("catalog.Product", on_delete=models.PROTECT, related_name="+")
    quantity = models.IntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["cart", "product"], name="cart_item_once_per_product"),
            models.CheckConstraint(condition=Q(quantity__gte=1), name="cart_item_quantity_at_least_1"),
        ]

    def __str__(self) -> str:
        return f"{self.quantity} x product {self.product_id}"
