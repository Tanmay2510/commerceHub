"""Cart and coupon rules. The amounts come from pricing.py. Checkout (apps/orders/services.py) uses both."""

from dataclasses import replace
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Exists, F, OuterRef, Q
from django.utils import timezone

from apps.accounts.models import User
from apps.cart.exceptions import (
    CartItemNotFound,
    CouponCodeAlreadyExists,
    CouponExpired,
    CouponInactive,
    CouponMinimumNotMet,
    CouponNotApplicable,
    CouponNotFound,
    CouponNotYetValid,
    CouponUsageLimitReached,
    CouponUserLimitReached,
    InvalidCouponRules,
    ProductUnavailable,
)
from apps.cart.models import Cart, CartItem, Coupon, CouponRedemption, DiscountType
from apps.cart.pricing import CartLine, CartWarning, PricedCart, PricingSettings, price_cart, subtotal_of
from apps.catalog.models import Product
from apps.inventory.exceptions import InsufficientStock
from apps.inventory.models import available_expression

# --- Reading the cart ---


def get_priced_cart(user: User) -> PricedCart:
    """The cart with today's prices. A coupon that stopped working gives a warning instead of an error."""
    cart, _ = Cart.objects.select_related("coupon").get_or_create(user=user)
    lines = cart_lines(cart)
    pricing = pricing_settings()
    if cart.coupon is None:
        return price_cart(lines, None, pricing)

    try:
        check_coupon(cart.coupon, user, subtotal_of(lines))
    except CouponNotApplicable as exc:
        priced = price_cart(lines, None, pricing)
        # Still show the code, so the customer can see which coupon to remove.
        return replace(
            priced, coupon_code=cart.coupon.code, warnings=[*priced.warnings, CartWarning(exc.code, exc.message)]
        )
    return price_cart(lines, cart.coupon, pricing)


def cart_lines(cart: Cart) -> list[CartLine]:
    """One query for everything: current price, current stock, and whether the product is still on sale."""
    items = (
        cart.items.select_related("product")
        .annotate(
            available=available_expression("product__inventory__"),
            is_visible=Exists(Product.objects.visible().filter(pk=OuterRef("product_id"))),
        )
        .order_by("id")
    )
    return [
        CartLine(
            item_id=item.pk,
            product_id=item.product_id,
            name=item.product.name,
            sku=item.product.sku,
            unit_price=item.product.price,
            quantity=item.quantity,
            available=item.available,
            is_visible=item.is_visible,
        )
        for item in items
    ]


def pricing_settings() -> PricingSettings:
    return PricingSettings(
        tax_rate=settings.TAX_RATE,
        shipping_fee=settings.SHIPPING_FEE,
        free_shipping_from=settings.FREE_SHIPPING_FROM,
    )


# --- Changing the cart ---


@transaction.atomic
def add_item(user: User, product_id: int, quantity: int) -> None:
    """Adding a product that is already in the cart raises its quantity."""
    cart = lock_cart(user)
    item = cart.items.filter(product_id=product_id).first()
    new_quantity = quantity + (item.quantity if item else 0)
    _check_can_buy(product_id, new_quantity)
    if item:
        _set_quantity(item, new_quantity)
    else:
        CartItem.objects.create(cart=cart, product_id=product_id, quantity=new_quantity)


@transaction.atomic
def change_quantity(user: User, item_id: int, quantity: int) -> None:
    item = _get_item(lock_cart(user), item_id)
    _check_can_buy(item.product_id, quantity)
    _set_quantity(item, quantity)


@transaction.atomic
def remove_item(user: User, item_id: int) -> None:
    _get_item(lock_cart(user), item_id).delete()


@transaction.atomic
def clear_cart(user: User) -> None:
    cart = lock_cart(user)
    cart.items.all().delete()
    _set_coupon(cart, None)


@transaction.atomic
def apply_coupon(user: User, code: str) -> None:
    cart = lock_cart(user)
    coupon = Coupon.objects.filter(code__iexact=code).first()
    if coupon is None:
        raise CouponNotFound
    check_coupon(coupon, user, subtotal_of(cart_lines(cart)))
    _set_coupon(cart, coupon)


@transaction.atomic
def remove_coupon(user: User) -> None:
    _set_coupon(lock_cart(user), None)


def lock_cart(user: User) -> Cart:
    """Two changes to the same cart take turns, so "add 1" twice at the same moment gives 2.

    Checkout takes the same lock (D15).
    """
    Cart.objects.get_or_create(user=user)
    cart = Cart.objects.select_for_update().get(user=user)
    cart.save(update_fields=["updated_at"])
    return cart


def _get_item(cart: Cart, item_id: int) -> CartItem:
    # Searched inside the user's own cart, so another customer's item is a 404 (D27).
    item = cart.items.filter(pk=item_id).first()
    if item is None:
        raise CartItemNotFound
    return item


def _set_quantity(item: CartItem, quantity: int) -> None:
    item.quantity = quantity
    item.save(update_fields=["quantity"])


def _set_coupon(cart: Cart, coupon: Coupon | None) -> None:
    cart.coupon = coupon
    cart.save(update_fields=["coupon"])


def _check_can_buy(product_id: int, quantity: int) -> None:
    """An early warning only: nothing is reserved here. Checkout checks again with a conditional UPDATE (D11)."""
    product = (
        Product.objects.visible()
        .annotate(available=available_expression("inventory__"))
        .filter(pk=product_id)
        .first()
    )
    if product is None:
        raise ProductUnavailable(details={"product_id": product_id})
    if quantity > product.available:
        raise InsufficientStock(
            details={"product_id": product_id, "requested": quantity, "available": product.available}
        )


# --- Coupons ---


def check_coupon(coupon: Coupon, user: User, subtotal: Decimal) -> None:
    """Raise the reason why this user cannot use this coupon now. Passing does not use it up."""
    now = timezone.now()
    if not coupon.is_active:
        raise CouponInactive
    if now < coupon.valid_from:
        raise CouponNotYetValid
    if now >= coupon.valid_to:
        raise CouponExpired
    if coupon.usage_limit is not None and coupon.times_used >= coupon.usage_limit:
        raise CouponUsageLimitReached
    if coupon.per_user_limit is not None:
        used = CouponRedemption.objects.filter(coupon=coupon, user=user).count()
        if used >= coupon.per_user_limit:
            raise CouponUserLimitReached
    if subtotal < coupon.min_order_value:
        raise CouponMinimumNotMet(details={"min_order_value": str(coupon.min_order_value), "subtotal": str(subtotal)})


def count_coupon_use(coupon: Coupon) -> None:
    """One conditional UPDATE, like reserving stock, so two checkouts cannot both take the last use (D17)."""
    updated = Coupon.objects.filter(
        Q(usage_limit=None) | Q(times_used__lt=F("usage_limit")), pk=coupon.pk
    ).update(times_used=F("times_used") + 1)
    if updated == 0:
        raise CouponUsageLimitReached


def create_coupon(data: dict[str, Any]) -> Coupon:
    coupon = Coupon(**data)
    _save_coupon(coupon)
    return coupon


@transaction.atomic
def update_coupon(coupon_id: int, changes: dict[str, Any]) -> Coupon:
    # Locked, because the rules compare several fields: two edits at once could each look fine and be wrong together.
    coupon = Coupon.objects.select_for_update().get(pk=coupon_id)
    for field, value in changes.items():
        setattr(coupon, field, value)
    _save_coupon(coupon, update_fields=list(changes))
    return coupon


def _save_coupon(coupon: Coupon, update_fields: list[str] | None = None) -> None:
    check_coupon_rules(coupon)
    try:
        with transaction.atomic():  # A savepoint, so a failed write does not break the outer transaction (D37).
            coupon.save(update_fields=update_fields)
    except IntegrityError as exc:
        if exc.__cause__.diag.constraint_name != "coupon_code_unique_ignoring_case":
            raise
        raise CouponCodeAlreadyExists from exc


def check_coupon_rules(coupon: Coupon) -> None:
    """Rules that compare two fields. Single fields are checked by the serializer or the admin form."""
    is_percent = coupon.discount_type == DiscountType.PERCENT
    problems = {}
    if is_percent and coupon.value > 100:
        problems["value"] = ["A percentage cannot be more than 100."]
    if not is_percent and coupon.max_discount is not None:
        problems["max_discount"] = ["A maximum discount only makes sense for a percentage coupon."]
    if coupon.valid_from >= coupon.valid_to:
        problems["valid_to"] = ["The end must be after the start."]
    if problems:
        raise InvalidCouponRules(details=problems)
