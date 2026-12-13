from decimal import Decimal

import pytest
from django.db import IntegrityError, transaction
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.cart import services
from apps.cart.models import Cart, CartItem
from apps.catalog.models import Category, Product
from apps.inventory.models import InventoryItem
from apps.inventory.tests.conftest import make_stocked_product
from apps.inventory.tests.test_concurrency import run_together

pytestmark = pytest.mark.django_db

CART = "/api/cart/"
ITEMS = "/api/cart/items/"


@pytest.fixture
def client(api_as, customer: User) -> APIClient:
    return api_as(customer)


def test_new_customer_has_an_empty_cart(client: APIClient) -> None:
    response = client.get(CART)

    assert response.status_code == 200
    assert response.data == {
        "items": [],
        "coupon_code": None,
        "subtotal": "0.00",
        "discount": "0.00",
        "tax": "0.00",
        "shipping": "0.00",
        "total": "0.00",
        "warnings": [],
    }


def test_add_item_returns_the_priced_cart(client: APIClient, lamp: Product) -> None:
    response = client.post(ITEMS, {"product_id": lamp.pk, "quantity": 2})

    assert response.status_code == 201
    assert response.data["items"] == [
        {
            "id": CartItem.objects.get().pk,
            "product_id": lamp.pk,
            "name": "Table Lamp",
            "sku": "LAMP-1",
            "unit_price": "200.00",
            "quantity": 2,
            "line_total": "400.00",
            "available": 10,
        }
    ]
    amounts = {name: response.data[name] for name in ("subtotal", "discount", "tax", "shipping", "total")}
    assert amounts == {
        "subtotal": "400.00",
        "discount": "0.00",
        "tax": "72.00",
        "shipping": "50.00",
        "total": "522.00",
    }
    assert client.get(CART).data == response.data


def test_adding_the_same_product_again_raises_the_quantity(client: APIClient, lamp: Product) -> None:
    client.post(ITEMS, {"product_id": lamp.pk, "quantity": 2})
    response = client.post(ITEMS, {"product_id": lamp.pk})  # The default is 1.

    assert [item["quantity"] for item in response.data["items"]] == [3]


def test_change_and_remove_items(client: APIClient, lamp: Product) -> None:
    item_id = client.post(ITEMS, {"product_id": lamp.pk, "quantity": 2}).data["items"][0]["id"]

    changed = client.patch(f"{ITEMS}{item_id}/", {"quantity": 5})
    removed = client.delete(f"{ITEMS}{item_id}/")

    assert (changed.status_code, changed.data["subtotal"]) == (200, "1000.00")
    assert (removed.status_code, removed.data["items"]) == (200, [])
    assert client.delete(f"{ITEMS}{item_id}/").status_code == 404


def test_clear_cart_keeps_the_cart_row(client: APIClient, customer: User, lamp: Product) -> None:
    client.post(ITEMS, {"product_id": lamp.pk})
    cart_id = customer.cart.pk

    response = client.delete(CART)

    assert (response.status_code, response.data["items"], response.data["total"]) == (200, [], "0.00")
    assert Cart.objects.get().pk == cart_id


def test_client_sent_price_and_total_are_ignored(client: APIClient, lamp: Product) -> None:
    fake = {"price": "0.01", "unit_price": "0.01", "line_total": "0.01", "total": "0.01", "discount": "399.00"}

    added = client.post(ITEMS, {"product_id": lamp.pk, "quantity": 2, **fake}, format="json")
    item_id = added.data["items"][0]["id"]
    changed = client.patch(f"{ITEMS}{item_id}/", {"quantity": 1, **fake}, format="json")

    assert (added.data["items"][0]["unit_price"], added.data["total"]) == ("200.00", "522.00")
    assert (changed.data["items"][0]["unit_price"], changed.data["total"]) == ("200.00", "286.00")
    lamp.refresh_from_db()
    assert lamp.price == Decimal("200.00")


def test_price_change_shows_in_the_next_cart_get(client: APIClient, lamp: Product) -> None:
    client.post(ITEMS, {"product_id": lamp.pk, "quantity": 2})
    Product.objects.filter(pk=lamp.pk).update(price=Decimal("150.00"))

    cart = client.get(CART).data

    assert (cart["items"][0]["unit_price"], cart["subtotal"]) == ("150.00", "300.00")


# --- Stock and product status ---


def test_quantity_above_stock_is_a_409(client: APIClient, lamp: Product) -> None:
    InventoryItem.objects.filter(product=lamp).update(reserved=4)
    item_id = client.post(ITEMS, {"product_id": lamp.pk, "quantity": 5}).data["items"][0]["id"]

    more = client.post(ITEMS, {"product_id": lamp.pk, "quantity": 2})  # 5 + 2 is more than 6.
    changed = client.patch(f"{ITEMS}{item_id}/", {"quantity": 7})

    for response in (more, changed):
        assert response.status_code == 409
        assert response.data["error"]["code"] == "INSUFFICIENT_STOCK"
        assert response.data["error"]["details"] == {"product_id": lamp.pk, "requested": 7, "available": 6}
    assert CartItem.objects.get().quantity == 5


def test_adding_to_the_cart_reserves_nothing(client: APIClient, lamp: Product) -> None:
    client.post(ITEMS, {"product_id": lamp.pk, "quantity": 5})

    assert InventoryItem.objects.get(product=lamp).reserved == 0


def test_unavailable_products_cannot_be_added(client: APIClient, category: Category) -> None:
    closed = Category.objects.create(name="Closed", slug="closed", is_active=False)
    inactive = make_stocked_product(category, "INACTIVE", on_hand=5, is_active=False)
    in_closed_category = make_stocked_product(closed, "CLOSED", on_hand=5)

    for product_id in (inactive.pk, in_closed_category.pk, 999):
        response = client.post(ITEMS, {"product_id": product_id})
        assert response.status_code == 409
        assert response.data["error"]["code"] == "PRODUCT_UNAVAILABLE"
    assert not CartItem.objects.exists()


def test_items_that_became_unavailable_stay_with_a_warning(
    client: APIClient, category: Category, lamp: Product
) -> None:
    bulb = make_stocked_product(category, "BULB-1", on_hand=5, name="Bulb")
    client.post(ITEMS, {"product_id": lamp.pk, "quantity": 5})
    items = client.post(ITEMS, {"product_id": bulb.pk}).data["items"]
    InventoryItem.objects.filter(product=lamp).update(on_hand=3)
    Product.objects.filter(pk=bulb.pk).update(is_active=False)

    cart = client.get(CART).data

    assert len(cart["items"]) == 2
    assert [(row["code"], row["item_id"]) for row in cart["warnings"]] == [
        ("INSUFFICIENT_STOCK", items[0]["id"]),
        ("PRODUCT_UNAVAILABLE", items[1]["id"]),
    ]
    blocked = client.patch(f"{ITEMS}{items[1]['id']}/", {"quantity": 2})
    assert blocked.data["error"]["code"] == "PRODUCT_UNAVAILABLE"
    assert client.delete(f"{ITEMS}{items[1]['id']}/").status_code == 200


@pytest.mark.parametrize("body", [{}, {"product_id": "abc"}, {"product_id": 1, "quantity": 0}, {"quantity": -2}])
def test_invalid_input_is_a_400(client: APIClient, body: dict) -> None:
    assert client.post(ITEMS, body).status_code == 400


# --- Who may use it ---


def test_customers_only_reach_their_own_cart(
    client: APIClient, api_as, other_customer: User, lamp: Product
) -> None:
    item_id = client.post(ITEMS, {"product_id": lamp.pk, "quantity": 2}).data["items"][0]["id"]
    other = api_as(other_customer)

    assert other.get(CART).data["items"] == []
    for response in (other.patch(f"{ITEMS}{item_id}/", {"quantity": 1}), other.delete(f"{ITEMS}{item_id}/")):
        assert response.status_code == 404
        assert response.data["error"]["code"] == "NOT_FOUND"
    other.delete(CART)
    assert client.get(CART).data["items"][0]["quantity"] == 2


def test_cart_is_for_logged_in_customers_only(api: APIClient, api_as, admin: User) -> None:
    for client, expected in ((api, 401), (api_as(admin), 403)):
        assert client.get(CART).status_code == expected
        assert client.delete(CART).status_code == expected
        assert client.post(ITEMS, {}).status_code == expected
        assert client.patch(f"{ITEMS}1/", {}).status_code == expected
        assert client.post("/api/cart/coupon/", {}).status_code == expected


# --- Database and speed ---


def test_database_protects_the_cart(customer: User, lamp: Product) -> None:
    cart = Cart.objects.create(user=customer)
    item = CartItem.objects.create(cart=cart, product=lamp, quantity=1)

    with pytest.raises(IntegrityError, match="cart_item_quantity_at_least_1"):
        with transaction.atomic():
            CartItem.objects.filter(pk=item.pk).update(quantity=0)
    with pytest.raises(IntegrityError, match="cart_item_once_per_product"):
        with transaction.atomic():
            CartItem.objects.create(cart=cart, product=lamp, quantity=1)
    with pytest.raises(IntegrityError, match="user_id"):
        with transaction.atomic():
            Cart.objects.create(user=customer)


def test_cart_query_count_does_not_grow(
    client: APIClient, customer: User, category: Category, django_assert_max_num_queries
) -> None:
    cart = Cart.objects.create(user=customer)
    for number in range(10):
        product = make_stocked_product(category, f"S-{number}", on_hand=5)
        CartItem.objects.create(cart=cart, product=product, quantity=1)

    with django_assert_max_num_queries(2):  # The cart, and its items with product and stock.
        assert len(client.get(CART).data["items"]) == 10


@pytest.mark.django_db(transaction=True)
def test_adding_the_same_product_at_the_same_time_loses_nothing(customer: User, lamp: Product) -> None:
    """The customer has no cart yet, so the threads also race to create it."""
    errors = run_together([lambda: services.add_item(customer, lamp.pk, 1)] * 5)

    assert errors == []
    assert CartItem.objects.get().quantity == 5
