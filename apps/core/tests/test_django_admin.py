"""Django admin: who gets in, what they can change, and what they can never see."""

from collections.abc import Callable
from decimal import Decimal

import pytest
from django.contrib import admin as django_admin
from django.test import Client
from django.urls import reverse

from apps.accounts.models import User
from apps.accounts.services import login
from apps.cart.models import Coupon
from apps.cart.tests.conftest import make_coupon
from apps.catalog.models import Category, Product
from apps.conftest import PASSWORD
from apps.inventory.models import InventoryItem
from apps.inventory.tests.conftest import make_stocked_product, stock_of
from apps.orders.models import Order
from apps.orders.tests.conftest import place_order
from apps.payments.models import Payment
from apps.payments.tests.conftest import payment_settings, start_payment  # noqa: F401 (a fixture)

pytestmark = pytest.mark.django_db


@pytest.fixture
def category(db: None) -> Category:
    return Category.objects.create(name="Lighting", slug="lighting")


@pytest.fixture
def lamp(category: Category) -> Product:
    return make_stocked_product(category, "LAMP-1", on_hand=10, name="Table Lamp", price="200.00")


@pytest.fixture
def site(admin: User) -> Client:
    """A browser with a logged-in ADMIN."""
    return log_in(admin)


def log_in(user: User) -> Client:
    client = Client()
    client.force_login(user)
    return client


def page(model: type, name: str = "changelist", *args: int) -> str:
    return reverse(f"admin:{model._meta.app_label}_{model._meta.model_name}_{name}", args=args)


# --- Access ---


def test_only_admins_get_in(customer: User, admin: User, super_admin: User) -> None:
    for user, expected in ((customer, 302), (admin, 200), (super_admin, 200)):  # 302 goes to the login page.
        assert log_in(user).get("/admin/").status_code == expected


def test_login_form_works_with_an_email(customer: User, admin: User) -> None:
    for user, expected in ((admin, 302), (customer, 200)):  # 302 means logged in, 200 shows the form again.
        response = Client().post("/admin/login/?next=/admin/", {"username": user.email, "password": PASSWORD})
        assert response.status_code == expected


def test_a_session_cookie_does_not_open_the_api(site: Client) -> None:
    assert site.get("/api/admin/dashboard/").status_code == 401


def test_refresh_tokens_are_not_shown(site: Client, super_admin: User) -> None:
    """With a super admin's refresh token, an admin could become one."""
    login(super_admin.email, PASSWORD)

    assert not [model for model in django_admin.site._registry if model._meta.app_label == "token_blacklist"]
    assert site.get("/admin/token_blacklist/outstandingtoken/").status_code == 404


def test_password_hashes_are_not_shown(site: Client, customer: User) -> None:
    content = site.get(page(User, "change", customer.pk)).content.decode()

    assert customer.email in content
    assert customer.password not in content


# --- Read-only models ---


def test_every_page_opens(site: Client, customer: User, lamp: Product) -> None:
    """Catches a misspelled field in an admin.py. Searching also runs the search_fields."""
    make_coupon()
    start_payment(place_order(customer, (lamp, 1)))

    for model in django_admin.site._registry:
        assert site.get(page(model), {"q": "x"}).status_code == 200, model
        row = model.objects.first()
        if row:
            assert site.get(page(model, "change", row.pk)).status_code == 200, model


def test_only_four_models_can_be_changed_and_none_deleted(rf, admin: User) -> None:
    request = rf.get("/admin/")
    request.user = admin
    pages = django_admin.site._registry

    assert {model.__name__ for model in pages if pages[model].has_change_permission(request)} == {
        "Category",
        "Product",
        "InventoryItem",
        "Coupon",
    }
    assert not [model for model in pages if pages[model].has_delete_permission(request)]


def test_orders_and_payments_cannot_be_edited(site: Client, customer: User, lamp: Product) -> None:
    order = place_order(customer, (lamp, 1))
    payment = start_payment(order)

    assert site.post(page(Order, "change", order.pk), {"status": "DELIVERED"}).status_code == 403
    assert site.post(page(Payment, "change", payment.pk), {"status": "SUCCEEDED"}).status_code == 403
    order.refresh_from_db()
    assert order.status == "PENDING"


# --- Editable models ---


def product_form(category: Category, **fields) -> dict:
    return {"name": "Bulb", "slug": "bulb", "sku": "BULB-1", "price": "50", "category": category.pk, **fields}


def test_new_product_gets_a_stock_row(site: Client, category: Category) -> None:
    assert site.post(page(Product, "add"), product_form(category, is_active="on")).status_code == 302

    assert stock_of(Product.objects.get(sku="BULB-1")) == (0, 0)


def test_duplicate_sku_is_a_form_error(site: Client, lamp: Product, category: Category) -> None:
    response = site.post(page(Product, "add"), product_form(category, sku="lamp-1"))

    assert response.status_code == 200  # The form again, with the error.
    assert Product.objects.count() == 1


def test_stock_quantities_cannot_be_edited(site: Client, lamp: Product) -> None:
    item = lamp.inventory

    response = site.post(
        page(InventoryItem, "change", item.pk), {"low_stock_threshold": 8, "on_hand": 999, "reserved": 5}
    )

    assert response.status_code == 302
    item.refresh_from_db()
    assert (item.low_stock_threshold, item.on_hand, item.reserved) == (8, 10, 0)


def test_saving_a_threshold_does_not_undo_a_reservation(
    site: Client, lamp: Product, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A checkout reserves stock after Django admin has read the row and before it saves the form."""
    item = lamp.inventory
    run_before_save(monkeypatch, InventoryItem, lambda: InventoryItem.objects.filter(pk=item.pk).update(reserved=4))

    site.post(page(InventoryItem, "change", item.pk), {"low_stock_threshold": 8})

    item.refresh_from_db()
    assert (item.low_stock_threshold, item.reserved) == (8, 4)


def run_before_save(monkeypatch: pytest.MonkeyPatch, model: type, action: Callable[[], object]) -> None:
    page_class = type(django_admin.site._registry[model])
    original = page_class.save_model

    def save_model(self, *args) -> None:
        action()
        original(self, *args)

    monkeypatch.setattr(page_class, "save_model", save_model)


def test_category_rules_apply(site: Client, category: Category) -> None:
    child = Category.objects.create(name="Lamps", slug="lamps", parent=category)

    too_deep = site.post(page(Category, "add"), {"name": "Desk", "slug": "desk", "parent": child.pk})
    cycle = site.post(
        page(Category, "change", category.pk), {"name": "Lighting", "slug": "lighting", "parent": child.pk}
    )

    assert (too_deep.status_code, cycle.status_code) == (200, 200)  # The form again, with the error.
    assert too_deep.context["errors"] and cycle.context["errors"]
    category.refresh_from_db()
    assert category.parent is None
    assert Category.objects.count() == 2


def test_coupon_rules_apply(site: Client) -> None:
    coupon = make_coupon(times_used=3)
    form = {
        "code": "TEN",
        "discount_type": "FIXED",
        "value": "20",
        "min_order_value": "0",
        "valid_from_0": "2026-01-01",
        "valid_from_1": "00:00",
        "valid_to_0": "2027-01-01",
        "valid_to_1": "00:00",
        "is_active": "on",
    }

    refused = site.post(page(Coupon, "change", coupon.pk), {**form, "max_discount": "5"})
    assert refused.status_code == 200
    assert "max_discount" in refused.context["adminform"].form.errors

    accepted = site.post(page(Coupon, "change", coupon.pk), {**form, "times_used": "0"})
    assert accepted.status_code == 302
    coupon.refresh_from_db()
    assert (coupon.value, coupon.times_used) == (Decimal("20.00"), 3)
