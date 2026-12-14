"""Who may call what: every URL and method of the API, for every role.

A new endpoint makes test_every_endpoint_is_in_the_matrix fail until it has a row here.

Requests have no body. So a 400 means "let in, and then the empty body was refused": the role has access.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass

import pytest
from django.urls import get_resolver, resolve
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from apps.accounts.models import Role, User
from apps.cart.models import CartItem
from apps.cart.tests.conftest import make_coupon
from apps.catalog.models import Category
from apps.inventory.tests.conftest import make_stocked_product
from apps.orders.tests.conftest import fill_cart, place_order
from apps.payments.tests.conftest import payment_settings, start_payment  # noqa: F401 (a fixture)

# The order of the numbers in each row. "other" is a customer who does not own the address, order, payment and cart item.
ROLES = ("anonymous", "other", "customer", "admin", "super_admin")

# Rows that many endpoints share.
PUBLIC = (200, 200, 200, 200, 200)
PUBLIC_FORM = (400, 400, 400, 400, 400)
LOGGED_IN = (401, 200, 200, 200, 200)
CUSTOMER = (401, 200, 200, 403, 403)
CUSTOMER_FORM = (401, 400, 400, 403, 403)
OWNER = (401, 404, 200, 403, 403)
OWNER_FORM = (401, 404, 400, 403, 403)
ADMIN = (401, 403, 403, 200, 200)
ADMIN_FORM = (401, 403, 403, 400, 400)

MATRIX = {
    ("GET", "/health/"): PUBLIC,
    # Documentation
    ("GET", "/api/schema/"): PUBLIC,
    ("GET", "/api/docs/"): PUBLIC,
    ("GET", "/api/redoc/"): PUBLIC,
    # Accounts
    ("POST", "/api/auth/register/"): PUBLIC_FORM,
    ("POST", "/api/auth/login/"): PUBLIC_FORM,
    ("POST", "/api/auth/logout/"): PUBLIC_FORM,  # The refresh token in the body is the proof.
    ("POST", "/api/auth/token/refresh/"): PUBLIC_FORM,
    ("POST", "/api/auth/password-reset/"): PUBLIC_FORM,
    ("POST", "/api/auth/password-reset/confirm/"): PUBLIC_FORM,
    ("GET", "/api/auth/me/"): LOGGED_IN,
    ("PATCH", "/api/auth/me/"): LOGGED_IN,
    ("POST", "/api/auth/change-password/"): (401, 400, 400, 400, 400),
    ("GET", "/api/addresses/"): CUSTOMER,
    ("POST", "/api/addresses/"): CUSTOMER_FORM,
    ("GET", "/api/addresses/{address}/"): OWNER,
    ("PATCH", "/api/addresses/{address}/"): OWNER,
    ("DELETE", "/api/addresses/{address}/"): (401, 404, 204, 403, 403),
    ("GET", "/api/admin/users/"): ADMIN,
    ("PATCH", "/api/admin/users/{user}/"): ADMIN,
    # Catalogue
    ("GET", "/api/categories/"): PUBLIC,
    ("GET", "/api/products/"): PUBLIC,
    ("GET", "/api/products/{product}/"): PUBLIC,
    ("GET", "/api/admin/products/"): ADMIN,
    ("POST", "/api/admin/products/"): ADMIN_FORM,
    ("GET", "/api/admin/products/{product}/"): ADMIN,
    ("PATCH", "/api/admin/products/{product}/"): ADMIN,
    ("POST", "/api/admin/products/{product}/deactivate/"): ADMIN,
    ("POST", "/api/admin/products/{product}/reactivate/"): ADMIN,
    ("POST", "/api/admin/products/{product}/images/"): ADMIN_FORM,
    ("GET", "/api/admin/categories/"): ADMIN,
    ("POST", "/api/admin/categories/"): ADMIN_FORM,
    ("GET", "/api/admin/categories/{category}/"): ADMIN,
    ("PATCH", "/api/admin/categories/{category}/"): ADMIN,
    ("POST", "/api/admin/categories/{category}/deactivate/"): ADMIN,
    ("POST", "/api/admin/categories/{category}/reactivate/"): ADMIN,
    # Inventory
    ("GET", "/api/admin/inventory/"): ADMIN,
    ("GET", "/api/admin/inventory/{product}/movements/"): ADMIN,
    ("POST", "/api/admin/inventory/{product}/adjust/"): ADMIN_FORM,
    # Cart and checkout. There is no id in the cart's URL: everybody only has their own.
    ("GET", "/api/cart/"): CUSTOMER,
    ("DELETE", "/api/cart/"): CUSTOMER,
    ("POST", "/api/cart/items/"): CUSTOMER_FORM,
    ("PATCH", "/api/cart/items/{cart_item}/"): CUSTOMER_FORM,  # With a valid body, see the test at the bottom.
    ("DELETE", "/api/cart/items/{cart_item}/"): OWNER,
    ("POST", "/api/cart/coupon/"): CUSTOMER_FORM,
    ("DELETE", "/api/cart/coupon/"): CUSTOMER,
    ("POST", "/api/checkout/"): CUSTOMER_FORM,
    ("GET", "/api/admin/coupons/"): ADMIN,
    ("POST", "/api/admin/coupons/"): ADMIN_FORM,
    ("GET", "/api/admin/coupons/{coupon}/"): ADMIN,
    ("PATCH", "/api/admin/coupons/{coupon}/"): ADMIN,
    ("POST", "/api/admin/coupons/{coupon}/deactivate/"): ADMIN,
    ("POST", "/api/admin/coupons/{coupon}/reactivate/"): ADMIN,
    # Orders
    ("GET", "/api/orders/"): CUSTOMER,
    ("GET", "/api/orders/{order}/"): OWNER,
    ("POST", "/api/orders/{order}/cancel/"): OWNER_FORM,
    ("GET", "/api/admin/orders/"): ADMIN,
    ("GET", "/api/admin/orders/export/"): ADMIN,
    ("GET", "/api/admin/orders/{order}/"): ADMIN,
    ("POST", "/api/admin/orders/{order}/transition/"): ADMIN_FORM,
    # Payments
    ("GET", "/api/payments/"): CUSTOMER,
    ("POST", "/api/payments/"): CUSTOMER_FORM,
    ("GET", "/api/payments/{payment}/"): OWNER,
    ("POST", "/api/payments/simulate/{transaction_ref}/"): OWNER_FORM,
    ("POST", "/api/payments/webhook/"): PUBLIC_FORM,  # Refused because there is no signature.
    ("GET", "/api/admin/payments/"): ADMIN,
    ("POST", "/api/admin/payments/{payment}/refund/"): ADMIN_FORM,
    # Dashboard and reports
    ("GET", "/api/admin/dashboard/"): ADMIN,
    ("GET", "/api/admin/reports/daily-sales/"): ADMIN,
    ("GET", "/api/admin/reports/monthly-revenue/"): ADMIN,
    ("GET", "/api/admin/reports/best-sellers/"): ADMIN,
    ("GET", "/api/admin/reports/top-categories/"): ADMIN,
    ("GET", "/api/admin/reports/order-status/"): ADMIN,
    ("GET", "/api/admin/reports/customers/{user}/purchases/"): ADMIN,
}

# Django's own pages, not part of the API. Who gets into Django admin is tested in test_django_admin.py. Uploaded images are
# public, and only served by Django in development.
NOT_THE_API = ("admin/", "media/")


@dataclass
class World:
    """One of everything, so that every URL points to something that exists."""

    users: dict[str, User]
    ids: dict[str, int | str]  # What to fill in for {address}, {order} and so on.


@pytest.fixture
def world(db: None) -> World:
    # No passwords: hashing them takes most of the time of a test, and here nobody logs in with one.
    users = {
        "other": User.objects.create_user("ravi@example.com"),
        "customer": User.objects.create_user("asha@example.com"),
        "admin": User.objects.create_user("admin@example.com", role=Role.ADMIN),
        "super_admin": User.objects.create_user("root@example.com", role=Role.SUPER_ADMIN),
    }
    owner = users["customer"]
    category = Category.objects.create(name="Lighting", slug="lighting")
    lamp = make_stocked_product(category, "LAMP-1", on_hand=10)
    order = place_order(owner, (lamp, 1))  # Empties the cart, so fill it again afterwards.
    payment = start_payment(order)
    fill_cart(owner, (lamp, 1))
    ids = {
        "user": owner.pk,
        "address": owner.addresses.get().pk,
        "category": category.pk,
        "product": lamp.pk,
        "cart_item": CartItem.objects.get().pk,
        "coupon": make_coupon().pk,
        "order": order.pk,
        "payment": payment.pk,
        "transaction_ref": payment.transaction_ref,
    }
    return World(users, ids)


def client_for(world: World, role: str) -> APIClient:
    """With a real token, so the authentication itself is tested too."""
    client = APIClient()
    if role != "anonymous":
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(world.users[role])}")
    return client


@pytest.mark.parametrize(
    ("method", "url", "role", "expected"),
    [
        pytest.param(method, url, role, status, id=f"{method} {url} as {role}")
        for (method, url), statuses in MATRIX.items()
        for role, status in zip(ROLES, statuses, strict=True)
    ],
)
def test_access(world: World, method: str, url: str, role: str, expected: int) -> None:
    response = client_for(world, role).generic(method, url.format(**world.ids))

    assert response.status_code == expected, getattr(response, "data", None)


def api_routes(patterns: list, prefix: str = "") -> Iterator[tuple[str, str]]:
    """Every ("GET", "api/orders/...") that the project answers to, read from urls.py itself."""
    for pattern in patterns:
        route = prefix + str(pattern.pattern).removeprefix("^")  # Django removes it too when it joins the parts.
        if route.startswith(NOT_THE_API):
            continue
        if hasattr(pattern, "url_patterns"):  # An include().
            yield from api_routes(pattern.url_patterns, route)
            continue
        view_class = pattern.callback.cls
        # A router says which methods a URL has: {"get": "list"}. For an APIView they are simply the methods of the class.
        actions = getattr(pattern.callback, "actions", None)
        for method in ("get", "post", "put", "patch", "delete"):
            exists = method in actions if actions else hasattr(view_class, method)
            if exists and method in view_class.http_method_names:
                yield method.upper(), route


def test_every_endpoint_is_in_the_matrix() -> None:
    # resolve() finds the line in urls.py that belongs to a URL. Any id will do, so every {placeholder} becomes 1.
    in_matrix = {(method, resolve(re.sub(r"{\w+}", "1", url)).route) for method, url in MATRIX}
    in_project = set(api_routes(get_resolver().url_patterns))

    assert in_project - in_matrix == set(), "These endpoints need a row in MATRIX."
    assert in_matrix - in_project == set(), "These rows have no endpoint any more."


def test_another_customers_cart_item_cannot_be_changed(world: World) -> None:
    """The matrix sends no body, and for this endpoint the body is checked before the owner."""
    url = f"/api/cart/items/{world.ids['cart_item']}/"

    for role, expected in (("other", 404), ("customer", 200)):
        assert client_for(world, role).patch(url, {"quantity": 2}).status_code == expected
