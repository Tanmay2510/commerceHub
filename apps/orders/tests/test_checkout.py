import re
from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import Address, User
from apps.cart.models import CouponRedemption
from apps.cart.tests.conftest import make_coupon
from apps.catalog.models import Product
from apps.inventory.models import MovementType, StockMovement
from apps.inventory.tests.conftest import stock_of
from apps.orders import services
from apps.orders.models import Order, OrderItem, OrderStatus, OrderStatusHistory
from apps.orders.tests.conftest import fill_cart, make_address, post_checkout

pytestmark = pytest.mark.django_db


@pytest.fixture
def client(api_as, customer: User) -> APIClient:
    return api_as(customer)


# --- The happy path ---


def test_checkout_creates_an_order_with_correct_totals(
    client: APIClient, customer: User, address: Address, lamp: Product, bulb: Product
) -> None:
    fill_cart(customer, (lamp, 2), (bulb, 1))

    response = post_checkout(client, address)

    assert response.status_code == 201
    assert response.data["status"] == "PENDING"
    assert response.data["items"] == [
        {
            "product_id": lamp.pk,
            "product_name": "Table Lamp",
            "sku": "LAMP-1",
            "unit_price": "200.00",
            "quantity": 2,
            "line_total": "400.00",
        },
        {
            "product_id": bulb.pk,
            "product_name": "Bulb",
            "sku": "BULB-1",
            "unit_price": "49.99",
            "quantity": 1,
            "line_total": "49.99",
        },
    ]
    totals = ("subtotal", "discount_total", "tax_total", "shipping_total", "grand_total")
    assert [response.data[name] for name in totals] == ["449.99", "0.00", "81.00", "50.00", "580.99"]


def test_order_stores_snapshots(client: APIClient, customer: User, address: Address, lamp: Product) -> None:
    office = make_address(customer, label="Office", line1="5 Park Street", city="Kolkata")
    fill_cart(customer, (lamp, 1))

    post_checkout(client, address, billing_address_id=office.pk)

    order = Order.objects.get()
    assert order.shipping_address == {
        "label": "Home",
        "line1": "12 MG Road",
        "line2": "",
        "city": "Pune",
        "state": "Maharashtra",
        "postal_code": "411001",
        "country": "India",
        "phone": "+91 98765 43210",
    }
    assert (order.billing_address["line1"], order.billing_address["city"]) == ("5 Park Street", "Kolkata")
    item = order.items.get()
    assert (item.product_name, item.sku, item.unit_price) == ("Table Lamp", "LAMP-1", Decimal("200.00"))


def test_billing_address_defaults_to_shipping(
    client: APIClient, customer: User, address: Address, lamp: Product
) -> None:
    fill_cart(customer, (lamp, 1))

    response = post_checkout(client, address)

    assert response.data["billing_address"] == response.data["shipping_address"]


def test_stock_is_reserved_but_not_sold(client: APIClient, customer: User, address: Address, lamp: Product) -> None:
    fill_cart(customer, (lamp, 3))

    order_id = post_checkout(client, address).data["id"]

    assert stock_of(lamp) == (10, 3)
    movement = StockMovement.objects.get()
    assert (movement.movement_type, movement.reference) == (MovementType.RESERVE, f"order:{order_id}")


def test_checkout_clears_the_cart(client: APIClient, customer: User, address: Address, lamp: Product) -> None:
    fill_cart(customer, (lamp, 1), coupon=make_coupon())

    post_checkout(client, address)

    cart = client.get("/api/cart/").data
    assert (cart["items"], cart["coupon_code"]) == ([], None)


def test_first_history_row_is_written(client: APIClient, customer: User, address: Address, lamp: Product) -> None:
    fill_cart(customer, (lamp, 1))

    response = post_checkout(client, address)

    row = OrderStatusHistory.objects.get()
    assert (row.from_status, row.to_status, row.actor, row.reason) == (None, "PENDING", customer, "Order placed")
    assert [entry["reason"] for entry in response.data["history"]] == ["Order placed"]


def test_prices_sent_by_the_client_are_ignored(
    client: APIClient, customer: User, address: Address, lamp: Product
) -> None:
    fill_cart(customer, (lamp, 1))

    response = post_checkout(client, address, grand_total="1.00", items=[{"product_id": lamp.pk, "unit_price": "1.00"}])

    assert response.data["grand_total"] == "286.00"


# --- Idempotency ---


def test_same_key_returns_the_same_order_and_reserves_once(
    client: APIClient, customer: User, address: Address, lamp: Product
) -> None:
    fill_cart(customer, (lamp, 2))

    first = post_checkout(client, address)
    second = post_checkout(client, address)

    assert (first.status_code, second.status_code) == (201, 200)
    assert second.data == first.data
    assert Order.objects.count() == 1
    assert stock_of(lamp) == (10, 2)


def test_naming_the_default_billing_address_is_the_same_request(
    client: APIClient, customer: User, address: Address, lamp: Product
) -> None:
    fill_cart(customer, (lamp, 1))

    post_checkout(client, address)

    assert post_checkout(client, address, billing_address_id=address.pk).status_code == 200


def test_replay_ignores_a_refilled_cart(client: APIClient, customer: User, address: Address, lamp: Product) -> None:
    """An old key always returns its old order (D35). The new cart is left alone."""
    fill_cart(customer, (lamp, 1))
    first = post_checkout(client, address)
    fill_cart(customer, (lamp, 4))

    assert post_checkout(client, address).data["id"] == first.data["id"]
    assert customer.cart.items.get().quantity == 4
    assert post_checkout(client, address, key="checkout-key-2").status_code == 201
    assert Order.objects.count() == 2


def test_same_key_with_a_different_address_is_a_422(
    client: APIClient, customer: User, address: Address, lamp: Product
) -> None:
    fill_cart(customer, (lamp, 1))
    post_checkout(client, address)

    response = post_checkout(client, make_address(customer, city="Delhi"))

    assert response.status_code == 422
    assert response.data["error"]["code"] == "IDEMPOTENCY_KEY_REUSED"
    assert Order.objects.count() == 1


def test_two_customers_may_use_the_same_key(
    client: APIClient, api_as, customer: User, other_customer: User, address: Address, lamp: Product
) -> None:
    fill_cart(customer, (lamp, 1))
    fill_cart(other_customer, (lamp, 1))

    assert post_checkout(client, address).status_code == 201
    assert post_checkout(api_as(other_customer), make_address(other_customer)).status_code == 201


def test_a_failed_checkout_does_not_use_up_the_key(
    client: APIClient, customer: User, address: Address, lamp: Product
) -> None:
    assert post_checkout(client, address).status_code == 400  # Empty cart.
    fill_cart(customer, (lamp, 1))

    assert post_checkout(client, address).status_code == 201


@pytest.mark.parametrize("headers", [{}, {"Idempotency-Key": "short"}, {"Idempotency-Key": "x" * 65}])
def test_missing_or_invalid_key_is_a_400(
    client: APIClient, customer: User, address: Address, lamp: Product, headers: dict
) -> None:
    fill_cart(customer, (lamp, 1))

    response = client.post("/api/checkout/", {"shipping_address_id": address.pk}, headers=headers)

    assert response.status_code == 400
    assert response.data["error"]["code"] == "IDEMPOTENCY_KEY_INVALID"
    assert not Order.objects.exists()


# --- Refusals ---


def test_empty_cart_is_a_400(client: APIClient, address: Address) -> None:
    response = post_checkout(client, address)

    assert response.status_code == 400
    assert response.data["error"]["code"] == "EMPTY_CART"


@pytest.mark.parametrize("field", ["shipping_address_id", "billing_address_id"])
def test_another_users_address_is_rejected(
    client: APIClient, customer: User, other_customer: User, address: Address, lamp: Product, field: str
) -> None:
    fill_cart(customer, (lamp, 1))

    response = post_checkout(client, address, **{field: make_address(other_customer).pk})

    assert response.status_code == 404
    assert response.data["error"]["code"] == "ADDRESS_NOT_FOUND"
    assert not Order.objects.exists()
    assert stock_of(lamp) == (10, 0)


def test_every_problem_item_is_listed(
    client: APIClient, customer: User, address: Address, lamp: Product, bulb: Product
) -> None:
    fill_cart(customer, (lamp, 11), (bulb, 6))

    short = post_checkout(client, address)
    assert short.status_code == 409
    assert short.data["error"]["code"] == "INSUFFICIENT_STOCK"
    assert [row["product_id"] for row in short.data["error"]["details"]["items"]] == [lamp.pk, bulb.pk]

    Product.objects.filter(pk=bulb.pk).update(is_active=False)
    mixed = post_checkout(client, address)
    assert mixed.status_code == 409
    assert mixed.data["error"]["code"] == "ITEMS_UNAVAILABLE"
    assert mixed.data["error"]["details"]["items"] == [
        {
            "product_id": lamp.pk,
            "name": "Table Lamp",
            "reason": "INSUFFICIENT_STOCK",
            "requested": 11,
            "available": 10,
        },
        {"product_id": bulb.pk, "name": "Bulb", "reason": "PRODUCT_UNAVAILABLE", "requested": 6, "available": 5},
    ]


def test_stock_lost_after_the_check_still_stops_the_order(
    client: APIClient, customer: User, address: Address, lamp: Product, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Switching the friendly check off is the same as losing the stock right after it. The UPDATE must hold."""
    monkeypatch.setattr(services, "_check_lines_can_be_bought", lambda priced: None)
    coupon = make_coupon(usage_limit=5)
    cart = fill_cart(customer, (lamp, 11), coupon=coupon)

    response = post_checkout(client, address)

    assert response.status_code == 409
    assert response.data["error"]["details"]["items"] == [
        {
            "product_id": lamp.pk,
            "requested": 11,
            "available": 10,
            "name": "Table Lamp",
            "reason": "INSUFFICIENT_STOCK",
        }
    ]
    coupon.refresh_from_db()
    assert coupon.times_used == 0
    assert not Order.objects.exists()
    assert cart.items.count() == 1


def test_checkout_is_for_customers_only(api: APIClient, api_as, admin: User, address: Address) -> None:
    assert post_checkout(api, address).status_code == 401
    assert post_checkout(api_as(admin), address).status_code == 403


# --- Coupons ---


def test_coupon_is_applied_and_counted_once(
    client: APIClient, customer: User, address: Address, lamp: Product
) -> None:
    coupon = make_coupon(code="TEN", usage_limit=5)
    fill_cart(customer, (lamp, 2), coupon=coupon)

    response = post_checkout(client, address)
    post_checkout(client, address)

    assert (response.data["coupon_code"], response.data["discount_total"]) == ("TEN", "40.00")
    assert response.data["grand_total"] == "474.80"
    coupon.refresh_from_db()
    assert coupon.times_used == 1
    redemption = CouponRedemption.objects.get()
    assert (redemption.coupon, redemption.user, redemption.order_id) == (coupon, customer, response.data["id"])


def test_coupon_that_stopped_working_stops_checkout(
    client: APIClient, customer: User, address: Address, lamp: Product
) -> None:
    coupon = make_coupon(valid_to=timezone.now())
    fill_cart(customer, (lamp, 1), coupon=coupon)

    response = post_checkout(client, address)

    assert response.status_code == 409
    assert response.data["error"]["code"] == "COUPON_EXPIRED"
    assert not Order.objects.exists()


def test_per_user_limit_counts_earlier_orders(
    client: APIClient, customer: User, address: Address, lamp: Product
) -> None:
    coupon = make_coupon(per_user_limit=1)
    fill_cart(customer, (lamp, 1), coupon=coupon)
    post_checkout(client, address)
    fill_cart(customer, (lamp, 1), coupon=coupon)

    response = post_checkout(client, address, key="checkout-key-2")

    assert response.data["error"]["code"] == "COUPON_USER_LIMIT_REACHED"


# --- Order numbers and the database ---


def test_order_number_format() -> None:
    assert re.fullmatch(r"CH-\d{8}-[A-HJKMNP-Z2-9]{6}", services._new_order_number())


def test_order_number_collision_is_retried(
    client: APIClient, customer: User, address: Address, lamp: Product, monkeypatch: pytest.MonkeyPatch
) -> None:
    numbers = iter(["CH-20261214-AAAAAA", "CH-20261214-AAAAAA", "CH-20261214-BBBBBB"])
    monkeypatch.setattr(services, "_new_order_number", lambda: next(numbers))
    fill_cart(customer, (lamp, 1))
    post_checkout(client, address)
    fill_cart(customer, (lamp, 1))

    response = post_checkout(client, address, key="checkout-key-2")

    assert response.status_code == 201
    assert response.data["order_number"] == "CH-20261214-BBBBBB"


def test_database_protects_orders(client: APIClient, customer: User, address: Address, lamp: Product) -> None:
    fill_cart(customer, (lamp, 1))
    post_checkout(client, address)
    order = Order.objects.get()

    for queryset, values, constraint in [
        (Order.objects, {"grand_total": Decimal("-1")}, "order_totals_not_negative"),
        (OrderItem.objects, {"quantity": 0}, "order_item_quantity_positive"),
        (OrderItem.objects, {"unit_price": Decimal("-1")}, "order_item_price_not_negative"),
    ]:
        with pytest.raises(IntegrityError, match=constraint), transaction.atomic():
            queryset.update(**values)

    order.pk = None  # Saving without an id inserts a copy.
    order.order_number = "CH-20261214-CCCCCC"
    with pytest.raises(IntegrityError, match="order_once_per_idempotency_key"), transaction.atomic():
        order.save()


def test_history_cannot_be_changed_or_deleted(customer: User, lamp: Product, address: Address) -> None:
    fill_cart(customer, (lamp, 1))
    order, _ = services.checkout(customer, "checkout-key-1", address.pk)
    row = order.history.get()

    row.to_status = OrderStatus.SHIPPED
    with pytest.raises(TypeError):
        row.save()
    with pytest.raises(TypeError):
        row.delete()
