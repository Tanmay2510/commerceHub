"""The inventory and order scenarios that the brief requires (sections 2.3 and 2.5), one named test each.

The concurrent tests use real threads and real commits. Where the order of events matters, a Barrier or a join inside
a patched step forces it, so the dangerous moment happens on every run and not only when we are unlucky.
"""

from collections.abc import Callable
from decimal import Decimal
from threading import Barrier, Thread

import pytest
from django.db import connection
from django.db.models import ProtectedError, Sum
from rest_framework.response import Response
from rest_framework.test import APIClient

from apps.accounts.models import Address, User
from apps.cart import services as cart_services
from apps.cart.models import Coupon, CouponRedemption
from apps.cart.tests.conftest import make_coupon
from apps.catalog.models import Product
from apps.inventory.exceptions import InsufficientStock
from apps.inventory.models import InventoryItem, StockMovement
from apps.inventory.services import adjust_stock
from apps.inventory.tests.conftest import stock_of
from apps.inventory.tests.test_concurrency import run_together
from apps.orders import services
from apps.orders.models import Order, OrderItem, OrderStatusHistory
from apps.orders.tests.conftest import KEY, fill_cart, make_address, post_checkout

pytestmark = pytest.mark.django_db


@pytest.fixture
def client(api_as, customer: User) -> APIClient:
    return api_as(customer)


def checkouts_at_once(actions: list[Callable[[], Response]]) -> list[Response]:
    """Run the checkouts in parallel threads. Any unexpected exception, such as a deadlock, fails the test."""
    responses: list[Response] = []
    errors = run_together([lambda action=action: responses.append(action()) for action in actions])
    assert errors == []
    return responses


def wait_after(function: Callable, barrier: Barrier) -> Callable:
    """The same function, but nobody continues until every thread has finished it."""

    def wrapped(*args, **kwargs):
        result = function(*args, **kwargs)
        barrier.wait(timeout=30)
        return result

    return wrapped


# --- 2.3 Inventory scenarios ---


@pytest.mark.django_db(transaction=True)
def test_two_simultaneous_purchases_for_last_unit(
    api_as, customer: User, other_customer: User, lamp: Product, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Both buyers pass the friendly stock check before either reserves, so only the UPDATE can stop the second one."""
    InventoryItem.objects.filter(product=lamp).update(on_hand=1)
    buyers = [(api_as(user), make_address(user)) for user in (customer, other_customer)]
    for user in (customer, other_customer):
        fill_cart(user, (lamp, 1))
    monkeypatch.setattr(
        services, "_check_lines_can_be_bought", wait_after(services._check_lines_can_be_bought, Barrier(2))
    )

    responses = checkouts_at_once(
        [
            lambda client=client, address=address, n=n: post_checkout(client, address, key=f"buyer-key-{n}")
            for n, (client, address) in enumerate(buyers)
        ]
    )

    won, lost = sorted(responses, key=lambda response: response.status_code)
    assert (won.status_code, lost.status_code) == (201, 409)
    assert lost.data["error"]["code"] == "INSUFFICIENT_STOCK"
    assert lost.data["error"]["details"]["items"][0]["available"] == 0
    assert Order.objects.get().pk == won.data["id"]
    assert stock_of(lamp) == (1, 1)
    assert StockMovement.objects.count() == 1


def test_cart_quantity_exceeds_stock_at_checkout(
    client: APIClient, customer: User, admin: User, address: Address, lamp: Product, bulb: Product
) -> None:
    client.post("/api/cart/items/", {"product_id": lamp.pk, "quantity": 5})
    client.post("/api/cart/items/", {"product_id": bulb.pk, "quantity": 1})
    adjust_stock(lamp.pk, -7, "Damaged", admin)  # 3 left, but 5 in the cart.

    response = post_checkout(client, address)

    assert response.status_code == 409
    assert response.data["error"]["code"] == "INSUFFICIENT_STOCK"
    assert response.data["error"]["details"]["items"] == [
        {"product_id": lamp.pk, "name": "Table Lamp", "reason": "INSUFFICIENT_STOCK", "requested": 5, "available": 3}
    ]
    assert not Order.objects.exists()
    assert (stock_of(lamp), stock_of(bulb)) == ((3, 0), (5, 0))


@pytest.mark.django_db(transaction=True)
def test_admin_adjust_during_checkout(
    api_as, customer: User, other_customer: User, admin: User, lamp: Product
) -> None:
    """10 units. Two customers want 4 each while an admin removes 3 twice. That is 14, so somebody is refused."""
    buyers = [(api_as(user), make_address(user)) for user in (customer, other_customer)]
    for user in (customer, other_customer):
        fill_cart(user, (lamp, 4))
    responses: list[Response] = []
    checkouts = [
        lambda client=client, address=address: responses.append(post_checkout(client, address))
        for client, address in buyers
    ]

    admin_errors = run_together(checkouts + [lambda: adjust_stock(lamp.pk, -3, "Damaged", admin)] * 2)

    assert {type(error) for error in admin_errors} <= {InsufficientStock}
    refused = [response for response in responses if response.status_code != 201]
    assert all(response.data["error"]["code"] == "INSUFFICIENT_STOCK" for response in refused)
    assert admin_errors or refused

    on_hand, reserved = stock_of(lamp)
    assert 0 <= reserved <= on_hand
    assert reserved == 4 * Order.objects.count()
    ledger = StockMovement.objects.aggregate(on_hand=Sum("on_hand_change"), reserved=Sum("reserved_change"))
    assert (on_hand, reserved) == (10 + (ledger["on_hand"] or 0), ledger["reserved"] or 0)


@pytest.mark.django_db(transaction=True)
def test_admin_removes_stock_between_the_check_and_the_reservation(
    client: APIClient, customer: User, admin: User, address: Address, lamp: Product, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The worst moment for an adjustment, forced: checkout has seen 10 units and then 8 of them disappear."""
    fill_cart(customer, (lamp, 4))
    check = services._check_lines_can_be_bought

    def check_then_lose_stock(priced) -> None:
        check(priced)
        assert run_together([lambda: adjust_stock(lamp.pk, -8, "Damaged", admin)]) == []

    monkeypatch.setattr(services, "_check_lines_can_be_bought", check_then_lose_stock)

    response = post_checkout(client, address)

    assert response.status_code == 409
    assert response.data["error"]["code"] == "INSUFFICIENT_STOCK"
    assert stock_of(lamp) == (2, 0)
    assert not Order.objects.exists()


@pytest.mark.django_db(transaction=True)
def test_admin_removes_stock_after_the_reservation_but_before_commit(
    client: APIClient, customer: User, admin: User, address: Address, lamp: Product, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The admin cannot see the uncommitted reservation, but must wait for its row lock and is then refused."""
    fill_cart(customer, (lamp, 4))
    reserve_stock = services._reserve_stock
    admin_errors: list[Exception] = []

    def remove_stock() -> None:
        try:
            adjust_stock(lamp.pk, -8, "Damaged", admin)
        except InsufficientStock as exc:
            admin_errors.append(exc)
        finally:
            connection.close()

    admin_thread = Thread(target=remove_stock)

    def reserve_then_start_admin(*args) -> None:
        reserve_stock(*args)
        admin_thread.start()

    monkeypatch.setattr(services, "_reserve_stock", reserve_then_start_admin)

    response = post_checkout(client, address)
    admin_thread.join()

    assert response.status_code == 201
    assert [error.details["available"] for error in admin_errors] == [6]
    assert stock_of(lamp) == (10, 4)


# --- 2.5 Order scenarios ---


@pytest.mark.django_db(transaction=True)
def test_duplicate_checkout_concurrently(api_as, customer: User, address: Address, lamp: Product) -> None:
    coupon = make_coupon(usage_limit=10)
    fill_cart(customer, (lamp, 2), coupon=coupon)

    responses = checkouts_at_once([lambda: post_checkout(api_as(customer), address)] * 5)

    assert sorted(response.status_code for response in responses) == [200, 200, 200, 200, 201]
    assert {response.data["id"] for response in responses} == {Order.objects.get().pk}
    assert stock_of(lamp) == (10, 2)
    assert StockMovement.objects.count() == 1
    coupon.refresh_from_db()
    assert coupon.times_used == 1


@pytest.mark.parametrize("problem", ["inactive", "out of stock"])
def test_one_item_unavailable(
    client: APIClient, customer: User, address: Address, lamp: Product, bulb: Product, problem: str
) -> None:
    cart = fill_cart(customer, (lamp, 2), (bulb, 1))
    if problem == "inactive":
        Product.objects.filter(pk=bulb.pk).update(is_active=False)
        code, reason, available = "ITEMS_UNAVAILABLE", "PRODUCT_UNAVAILABLE", 5
    else:
        InventoryItem.objects.filter(product=bulb).update(on_hand=0)
        code, reason, available = "INSUFFICIENT_STOCK", "INSUFFICIENT_STOCK", 0

    response = post_checkout(client, address)

    assert response.status_code == 409
    assert response.data["error"]["code"] == code
    assert response.data["error"]["details"]["items"] == [
        {"product_id": bulb.pk, "name": "Bulb", "reason": reason, "requested": 1, "available": available}
    ]
    assert not Order.objects.exists()
    assert stock_of(lamp) == (10, 0)
    assert not StockMovement.objects.exists()
    assert list(cart.items.order_by("id").values_list("product_id", "quantity")) == [(lamp.pk, 2), (bulb.pk, 1)]


def test_price_change_after_purchase(
    client: APIClient, api_as, customer: User, admin: User, address: Address, lamp: Product
) -> None:
    fill_cart(customer, (lamp, 2))
    ordered = post_checkout(client, address).data

    changed = api_as(admin).patch(f"/api/admin/products/{lamp.pk}/", {"price": "999.00", "name": "Luxury Lamp"})
    assert changed.status_code == 200

    order = client.get(f"/api/orders/{ordered['id']}/").data
    assert order == ordered
    assert (order["items"][0]["product_name"], order["items"][0]["unit_price"]) == ("Table Lamp", "200.00")
    assert order["grand_total"] == "522.00"

    new_cart = client.post("/api/cart/items/", {"product_id": lamp.pk, "quantity": 1}).data
    assert (new_cart["items"][0]["name"], new_cart["items"][0]["unit_price"]) == ("Luxury Lamp", "999.00")


def test_address_edit_after_purchase(client: APIClient, customer: User, address: Address, lamp: Product) -> None:
    fill_cart(customer, (lamp, 1))
    ordered = post_checkout(client, address).data

    assert client.patch(f"/api/addresses/{address.pk}/", {"line1": "99 New Street"}).status_code == 200

    order = client.get(f"/api/orders/{ordered['id']}/").data
    assert order["shipping_address"]["line1"] == order["billing_address"]["line1"] == "12 MG Road"


def test_order_survives_product_deactivation(
    client: APIClient, api_as, customer: User, admin: User, address: Address, lamp: Product
) -> None:
    """Section 2.2. A real delete is refused by the database as well (PROTECT)."""
    fill_cart(customer, (lamp, 1))
    ordered = post_checkout(client, address).data

    assert api_as(admin).post(f"/api/admin/products/{lamp.pk}/deactivate/").status_code == 200

    assert client.get(f"/api/orders/{ordered['id']}/").data == ordered
    with pytest.raises(ProtectedError):
        lamp.delete()


def fail(*args, **kwargs) -> None:
    raise RuntimeError("the server broke")


@pytest.mark.parametrize(
    ("target", "name"),
    [(OrderItem.objects, "bulk_create"), (OrderStatusHistory.objects, "create"), (cart_services, "clear_cart")],
    ids=["writing the items", "writing the history", "clearing the cart"],
)
def test_server_error_midway_rolls_back(
    client: APIClient, customer: User, address: Address, lamp: Product, monkeypatch, target, name: str
) -> None:
    """The history and the cart come after the reservation and the coupon, so everything before them must be undone."""
    coupon = make_coupon(usage_limit=5)
    cart = fill_cart(customer, (lamp, 2), coupon=coupon)
    client.raise_request_exception = False  # Answer with a 500, as a real server does.

    with monkeypatch.context() as patch:
        patch.setattr(target, name, fail)
        response = post_checkout(client, address)

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "SERVER_ERROR"
    assert "broke" not in response.content.decode()
    for model in (Order, OrderItem, OrderStatusHistory, CouponRedemption, StockMovement):
        assert not model.objects.exists()
    assert stock_of(lamp) == (10, 0)
    cart.refresh_from_db()
    coupon.refresh_from_db()
    assert (cart.items.get().quantity, cart.coupon, coupon.times_used) == (2, coupon, 0)

    assert post_checkout(client, address, key=KEY).status_code == 201  # The same key works once the fault is gone.


@pytest.mark.django_db(transaction=True)
def test_coupon_usage_limit_under_concurrency(
    api_as, customer: User, other_customer: User, lamp: Product, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Both customers are told the coupon is fine before either uses it, so only the UPDATE can enforce the limit."""
    coupon = make_coupon(code="FIRST", usage_limit=1)
    buyers = [(api_as(user), make_address(user)) for user in (customer, other_customer)]
    for user in (customer, other_customer):
        fill_cart(user, (lamp, 1), coupon=coupon)
    monkeypatch.setattr(cart_services, "check_coupon", wait_after(cart_services.check_coupon, Barrier(2)))

    responses = checkouts_at_once(
        [lambda client=client, address=address: post_checkout(client, address) for client, address in buyers]
    )

    won, lost = sorted(responses, key=lambda response: response.status_code)
    assert (won.status_code, lost.status_code) == (201, 409)
    assert won.data["discount_total"] == "20.00"
    assert lost.data["error"]["code"] == "COUPON_USAGE_LIMIT_REACHED"
    assert Coupon.objects.get().times_used == CouponRedemption.objects.count() == Order.objects.count() == 1
    assert Order.objects.get().discount_total == Decimal("20.00")
    assert stock_of(lamp) == (10, 1)  # The refused customer reserved nothing.
