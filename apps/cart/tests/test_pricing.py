"""Pure maths: these tests never touch the database."""

from decimal import Decimal

import pytest

from apps.cart.models import Coupon, DiscountType
from apps.cart.pricing import CartLine, PricedCart, PricingSettings, price_cart
from apps.cart.tests.conftest import build_coupon
from apps.core.money import round_money

SETTINGS = PricingSettings(
    tax_rate=Decimal("0.18"), shipping_fee=Decimal("50.00"), free_shipping_from=Decimal("1000.00")
)


def line(price: str, quantity: int = 1, available: int = 100, is_visible: bool = True) -> CartLine:
    return CartLine(
        item_id=1,
        product_id=1,
        name="Lamp",
        sku="L-1",
        unit_price=Decimal(price),
        quantity=quantity,
        available=available,
        is_visible=is_visible,
    )


def price(*lines: CartLine, coupon: Coupon | None = None) -> PricedCart:
    return price_cart(lines, coupon, SETTINGS)


def percent(value: str, **fields) -> Coupon:
    return build_coupon(value=Decimal(value), **fields)


def fixed(value: str) -> Coupon:
    return build_coupon(discount_type=DiscountType.FIXED, value=Decimal(value))


@pytest.mark.parametrize(
    ("amount", "expected"),
    [("0.125", "0.13"), ("0.135", "0.14"), ("0.124", "0.12"), ("2.675", "2.68"), ("5", "5.00")],
)
def test_money_is_rounded_half_up(amount: str, expected: str) -> None:
    assert str(round_money(Decimal(amount))) == expected


def test_cart_without_coupon() -> None:
    cart = price(line("200.00", 2), line("49.99"))

    assert [row.line_total for row in cart.lines] == [Decimal("400.00"), Decimal("49.99")]
    assert cart.subtotal == Decimal("449.99")
    assert cart.discount == 0
    assert cart.tax == Decimal("81.00")  # 80.9982
    assert cart.shipping == Decimal("50.00")
    assert cart.total == Decimal("580.99")
    assert (cart.coupon_code, cart.warnings) == (None, [])


def test_empty_cart_costs_nothing() -> None:
    cart = price()

    assert (cart.subtotal, cart.discount, cart.tax, cart.shipping, cart.total) == (0, 0, 0, 0, 0)


def test_percent_coupon_is_applied_before_tax() -> None:
    cart = price(line("500.00"), coupon=percent("10"))

    assert cart.discount == Decimal("50.00")
    assert cart.tax == Decimal("81.00")  # 18% of 450, not of 500.
    assert cart.total == Decimal("581.00")
    assert cart.coupon_code == "TEN"


def test_fixed_coupon() -> None:
    cart = price(line("500.00"), coupon=fixed("75.50"))

    assert cart.discount == Decimal("75.50")
    assert cart.total == Decimal("424.50") + Decimal("76.41") + Decimal("50.00")


def test_percent_coupon_stops_at_its_cap() -> None:
    coupon = percent("50", max_discount=Decimal("100.00"))

    assert price(line("500.00"), coupon=coupon).discount == Decimal("100.00")
    assert price(line("150.00"), coupon=coupon).discount == Decimal("75.00")


def test_fixed_discount_never_exceeds_the_subtotal() -> None:
    cart = price(line("30.00"), coupon=fixed("500.00"))

    assert cart.discount == Decimal("30.00")
    assert cart.tax == 0
    assert cart.total == cart.shipping == Decimal("50.00")


@pytest.mark.parametrize(
    ("value", "subtotal", "discount"),
    [
        ("33.33", "10.01", "3.34"),  # 3.336333
        ("50", "0.01", "0.01"),  # 0.005 goes up.
        ("12.5", "1.00", "0.13"),  # 0.125 goes up; round() would give 0.12.
        ("0.01", "1.00", "0.00"),  # 0.0001
        ("100", "10.01", "10.01"),
    ],
)
def test_percent_discount_rounding(value: str, subtotal: str, discount: str) -> None:
    assert price(line(subtotal), coupon=percent(value)).discount == Decimal(discount)


def test_tax_rounding() -> None:
    assert price(line("0.25")).tax == Decimal("0.05")  # 0.045 goes up.


@pytest.mark.parametrize(("subtotal", "shipping"), [("999.99", "50.00"), ("1000.00", "0.00")])
def test_shipping_is_free_from_the_threshold(subtotal: str, shipping: str) -> None:
    assert price(line(subtotal)).shipping == Decimal(shipping)


def test_shipping_threshold_looks_at_the_price_after_discount() -> None:
    assert price(line("1050.00"), coupon=percent("10")).shipping == Decimal("50.00")


def test_total_is_the_sum_of_the_amounts_shown() -> None:
    cart = price(line("33.33", 3), line("0.07", 7), coupon=percent("7.77"))

    assert cart.total == cart.subtotal - cart.discount + cart.tax + cart.shipping


def test_lines_that_cannot_be_bought_get_a_warning() -> None:
    cart = price(line("10.00", 3, available=2), line("10.00", is_visible=False), line("10.00"))

    assert [warning.code for warning in cart.warnings] == ["INSUFFICIENT_STOCK", "PRODUCT_UNAVAILABLE"]
