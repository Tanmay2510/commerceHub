"""Checkout: turns a cart into an order in one transaction. Either all of it happens or none of it (D16)."""

import hashlib
import json
import secrets
from typing import Any
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import IntegrityError, transaction
from django.forms import model_to_dict
from django.utils import timezone

from apps.accounts.models import Address, User
from apps.cart import services as cart_services
from apps.cart.models import CouponRedemption
from apps.cart.pricing import PricedCart, price_cart, subtotal_of
from apps.inventory.exceptions import InsufficientStock
from apps.inventory.services import StockLine, reserve_many
from apps.orders.exceptions import AddressNotFound, EmptyCart, IdempotencyKeyReused, ItemsUnavailable
from apps.orders.models import Order, OrderItem, OrderStatus, OrderStatusHistory

ORDER_NUMBER_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # Without 0, O, 1, I and L, which look alike.
ORDER_NUMBER_ATTEMPTS = 5
ADDRESS_FIELDS = ["label", "line1", "line2", "city", "state", "postal_code", "country", "phone"]


@transaction.atomic
def checkout(
    user: User, idempotency_key: str, shipping_address_id: int, billing_address_id: int | None = None
) -> tuple[Order, bool]:
    """Returns (order, created). `created` is False when this key already made the order."""
    billing_address_id = billing_address_id or shipping_address_id  # Before the fingerprint, so both forms match.
    fingerprint = _fingerprint(shipping_address_id, billing_address_id)

    # 1. A second request from the same user waits here until the first one has finished.
    cart = cart_services.lock_cart(user)

    # 2. Then it finds the order the first one made.
    existing = Order.objects.filter(user=user, idempotency_key=idempotency_key).first()
    if existing:
        if existing.request_fingerprint != fingerprint:
            raise IdempotencyKeyReused
        return existing, False

    # 3 and 4. Current products, prices and stock. The numbers the customer saw in the cart are not used.
    lines = cart_services.cart_lines(cart)
    if not lines:
        raise EmptyCart
    shipping_address = _address_snapshot(user, shipping_address_id)
    billing_address = _address_snapshot(user, billing_address_id)
    coupon = cart.coupon
    priced = price_cart(lines, coupon, cart_services.pricing_settings())
    _check_lines_can_be_bought(priced)

    # 5. The coupon may have expired or been used up since it was added to the cart.
    if coupon:
        cart_services.check_coupon(coupon, user, subtotal_of(lines))
        cart_services.count_coupon_use(coupon)

    # 6. The order comes before the reservation, because the stock ledger refers to its id.
    order = _create_order(
        user=user,
        idempotency_key=idempotency_key,
        request_fingerprint=fingerprint,
        shipping_address=shipping_address,
        billing_address=billing_address,
        subtotal=priced.subtotal,
        discount_total=priced.discount,
        tax_total=priced.tax,
        shipping_total=priced.shipping,
        grand_total=priced.total,
        coupon_code=priced.coupon_code or "",
        coupon=coupon,
    )
    if coupon:
        CouponRedemption.objects.create(coupon=coupon, user=user, order=order)
    OrderItem.objects.bulk_create(
        OrderItem(
            order=order,
            product_id=line.product_id,
            product_name=line.name,
            sku=line.sku,
            unit_price=line.unit_price,
            quantity=line.quantity,
            line_total=line.line_total,
        )
        for line in lines
    )
    _reserve_stock(order, priced)

    # 7.
    OrderStatusHistory.objects.create(order=order, to_status=OrderStatus.PENDING, actor=user, reason="Order placed")
    cart_services.clear_cart(user)
    return order, True


def _fingerprint(shipping_address_id: int, billing_address_id: int) -> str:
    """Only what the client sent. The cart is left out, because a successful checkout empties it (D35)."""
    payload = json.dumps({"shipping": shipping_address_id, "billing": billing_address_id}, sort_keys=True)
    return hashlib.sha256(payload.encode()).hexdigest()


def _address_snapshot(user: User, address_id: int) -> dict[str, str]:
    # Searched among the user's own addresses, so another customer's address looks like a missing one (D27).
    address = Address.objects.filter(user=user, pk=address_id).first()
    if address is None:
        raise AddressNotFound(details={"address_id": address_id})
    return model_to_dict(address, fields=ADDRESS_FIELDS)


def _check_lines_can_be_bought(priced: PricedCart) -> None:
    """Report every problem item at once (A11). This gives a good message; reserve_many gives the guarantee."""
    reasons = {warning.item_id: warning.code for warning in priced.warnings}
    problems = [
        {
            "product_id": line.product_id,
            "name": line.name,
            "reason": reasons[line.item_id],
            "requested": line.quantity,
            "available": line.available,
        }
        for line in priced.lines
        if line.item_id in reasons
    ]
    if "PRODUCT_UNAVAILABLE" in reasons.values():
        raise ItemsUnavailable(details={"items": problems})
    if problems:
        raise InsufficientStock(details={"items": problems})


def _reserve_stock(order: Order, priced: PricedCart) -> None:
    try:
        reserve_many([StockLine(line.product_id, line.quantity) for line in priced.lines], f"order:{order.pk}")
    except InsufficientStock as exc:
        # Somebody bought the stock after our check. Same shape as _check_lines_can_be_bought, for the client's sake.
        name = next(line.name for line in priced.lines if line.product_id == exc.details["product_id"])
        raise InsufficientStock(
            details={"items": [{**exc.details, "name": name, "reason": InsufficientStock.code}]}
        ) from exc


def _create_order(**fields: Any) -> Order:
    """Try again with a new number if the random one is taken. Each try is a savepoint (D37)."""
    for _ in range(ORDER_NUMBER_ATTEMPTS):
        try:
            with transaction.atomic():
                return Order.objects.create(order_number=_new_order_number(), **fields)
        except IntegrityError as exc:
            if exc.__cause__.diag.constraint_name != "order_number_unique":
                raise
    raise RuntimeError("Could not find a free order number.")


def _new_order_number() -> str:
    today = timezone.localdate(timezone=ZoneInfo(settings.BUSINESS_TIME_ZONE))
    suffix = "".join(secrets.choice(ORDER_NUMBER_ALPHABET) for _ in range(6))
    return f"CH-{today:%Y%m%d}-{suffix}"
