"""All the money maths in one place.

No database, no clock and no request, so it is easy to test and to reuse at checkout.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from apps.cart.models import Coupon, DiscountType
from apps.core.money import round_money

ZERO = Decimal("0.00")


@dataclass(frozen=True)
class PricingSettings:
    tax_rate: Decimal  # 0.18 means 18%.
    shipping_fee: Decimal
    free_shipping_from: Decimal


@dataclass(frozen=True)
class CartLine:
    """What pricing needs to know about one cart item. `unit_price` is the product's price right now."""

    item_id: int
    product_id: int
    name: str
    sku: str
    unit_price: Decimal
    quantity: int
    available: int
    is_visible: bool

    @property
    def line_total(self) -> Decimal:
        return self.unit_price * self.quantity


@dataclass(frozen=True)
class CartWarning:
    """Something that would stop checkout, or a coupon that has no effect. The cart can still be shown."""

    code: str
    message: str
    item_id: int | None = None


@dataclass(frozen=True)
class PricedCart:
    lines: list[CartLine]
    coupon_code: str | None
    subtotal: Decimal
    discount: Decimal
    tax: Decimal
    shipping: Decimal
    total: Decimal
    warnings: list[CartWarning]


def price_cart(items: Iterable[CartLine], coupon: Coupon | None, settings: PricingSettings) -> PricedCart:
    """The order matters: subtotal, then discount, then tax and shipping on what is left (A2, A3).

    The caller has already checked that the coupon may be used, see services.check_coupon().
    """
    lines = list(items)
    subtotal = subtotal_of(lines)
    discount = _discount(subtotal, coupon) if coupon else ZERO
    after_discount = subtotal - discount

    tax = round_money(after_discount * settings.tax_rate)
    ships_free = not lines or after_discount >= settings.free_shipping_from
    shipping = ZERO if ships_free else settings.shipping_fee

    return PricedCart(
        lines=lines,
        coupon_code=coupon.code if coupon else None,
        subtotal=subtotal,
        discount=discount,
        tax=tax,
        shipping=shipping,
        total=after_discount + tax + shipping,
        warnings=[warning for line in lines if (warning := _warning_for(line))],
    )


def subtotal_of(lines: Iterable[CartLine]) -> Decimal:
    return sum((line.line_total for line in lines), start=ZERO)


def _discount(subtotal: Decimal, coupon: Coupon) -> Decimal:
    if coupon.discount_type == DiscountType.PERCENT:
        discount = round_money(subtotal * coupon.value / 100)
        if coupon.max_discount is not None:
            discount = min(discount, coupon.max_discount)
    else:
        discount = coupon.value
    # Never more than the subtotal, so no amount after this point can be negative (A5).
    return min(discount, subtotal)


def _warning_for(line: CartLine) -> CartWarning | None:
    if not line.is_visible:
        return CartWarning("PRODUCT_UNAVAILABLE", f"{line.name} is no longer available.", line.item_id)
    if line.quantity > line.available:
        return CartWarning("INSUFFICIENT_STOCK", f"Only {line.available} of {line.name} left.", line.item_id)
    return None
