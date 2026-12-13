from decimal import Decimal

import pytest
from django.db import IntegrityError
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.catalog.models import Category, Product
from apps.catalog.tests.conftest import make_product

pytestmark = pytest.mark.django_db

URL = "/api/admin/products/"


@pytest.fixture
def payload(phones: Category) -> dict:
    return {"name": "Red Phone", "sku": "PH-2", "description": "A red one.", "price": "1299.50", "category": phones.pk}


def test_admin_creates_a_product(api_as, admin: User, payload: dict) -> None:
    response = api_as(admin).post(URL, payload)

    assert response.status_code == 201
    assert response.data["slug"] == "red-phone-ph-2"
    assert response.data["price"] == "1299.50"
    assert response.data["is_active"] is True
    assert Product.objects.get().price == Decimal("1299.50")


def test_admin_updates_a_product_and_the_slug_stays(api_as, admin: User, product: Product) -> None:
    response = api_as(admin).patch(f"{URL}{product.pk}/", {"name": "Navy Phone", "price": "450.00"})

    assert response.status_code == 200
    assert (response.data["name"], response.data["price"]) == ("Navy Phone", "450.00")
    assert response.data["slug"] == product.slug


@pytest.mark.parametrize("sku", ["PH-1", "ph-1", " Ph-1 "])
def test_duplicate_sku_is_rejected_ignoring_case(
    api_as, admin: User, product: Product, payload: dict, sku: str
) -> None:
    client = api_as(admin)
    other = make_product(product.category, sku="OTHER")

    created = client.post(URL, {**payload, "sku": sku})
    updated = client.patch(f"{URL}{other.pk}/", {"sku": sku})

    for response in (created, updated):
        assert response.status_code == 409
        assert response.data["error"]["code"] == "SKU_ALREADY_EXISTS"
    assert Product.objects.count() == 2


def test_database_rejects_a_duplicate_sku_ignoring_case(product: Product) -> None:
    with pytest.raises(IntegrityError, match="product_sku_unique_ignoring_case"):
        Product.objects.create(name="Copy", slug="copy", sku="ph-1", price=1, category=product.category)


def test_a_product_can_change_the_case_of_its_own_sku(api_as, admin: User, product: Product) -> None:
    assert api_as(admin).patch(f"{URL}{product.pk}/", {"sku": "ph-1"}).data["sku"] == "ph-1"


def test_duplicate_product_slug_is_rejected(api_as, admin: User, product: Product, payload: dict) -> None:
    response = api_as(admin).post(URL, {**payload, "slug": product.slug})

    assert response.status_code == 409
    assert response.data["error"]["code"] == "SLUG_ALREADY_EXISTS"


def test_long_name_that_expands_in_the_slug_still_fits(api_as, admin: User, payload: dict) -> None:
    """One "㎯" becomes the five letters "rads2" in a slug."""
    response = api_as(admin).post(URL, {**payload, "name": "㎯" * 200})

    assert response.status_code == 201
    assert len(response.data["slug"]) == 255


@pytest.mark.parametrize("price", ["-0.01", "1.999", "free", "NaN", "10000000000.00", ""])
def test_invalid_price_is_rejected(api_as, admin: User, product: Product, payload: dict, price: str) -> None:
    client = api_as(admin)

    for response in (
        client.post(URL, {**payload, "price": price}),
        client.patch(f"{URL}{product.pk}/", {"price": price}),
    ):
        assert response.status_code == 400
        assert set(response.data["error"]["details"]) == {"price"}


def test_database_rejects_a_negative_price(product: Product) -> None:
    with pytest.raises(IntegrityError, match="product_price_not_negative"):
        Product.objects.filter(pk=product.pk).update(price=Decimal("-0.01"))


def test_zero_price_is_allowed(api_as, admin: User, payload: dict) -> None:
    assert api_as(admin).post(URL, {**payload, "price": "0"}).status_code == 201


def test_product_input_is_validated(api_as, admin: User, payload: dict) -> None:
    response = api_as(admin).post(URL, {**payload, "name": "", "sku": "has space", "category": 999})

    assert response.status_code == 400
    assert set(response.data["error"]["details"]) == {"name", "sku", "category"}


def test_deactivate_and_reactivate(api: APIClient, api_as, admin: User, product: Product) -> None:
    client = api_as(admin)
    public_url = f"/api/products/{product.pk}/"

    for _ in range(2):  # Repeating it is harmless.
        assert client.post(f"{URL}{product.pk}/deactivate/").data["is_active"] is False
    assert api.get(public_url).status_code == 404
    assert api.get("/api/products/").data["count"] == 0
    assert client.get(f"{URL}{product.pk}/").status_code == 200
    assert client.get(URL).data["count"] == 1

    assert client.post(f"{URL}{product.pk}/reactivate/").data["is_active"] is True
    assert api.get(public_url).status_code == 200


def test_deactivating_a_product_keeps_existing_rows_intact(api_as, admin: User, product: Product) -> None:
    product.images.create(image="products/1/a.png", alt_text="Front")
    before = Product.objects.values("id", "name", "slug", "sku", "description", "price", "category", "created_at").get()

    api_as(admin).post(f"{URL}{product.pk}/deactivate/")

    assert Product.objects.filter(is_active=False).values(*before).get() == before
    assert product.images.get().alt_text == "Front"


def test_is_active_cannot_be_changed_by_an_ordinary_update(api_as, admin: User, product: Product) -> None:
    response = api_as(admin).patch(f"{URL}{product.pk}/", {"is_active": False}, format="json")

    assert response.data["is_active"] is True


def test_products_cannot_be_deleted_through_the_api(api_as, admin: User, product: Product) -> None:
    response = api_as(admin).delete(f"{URL}{product.pk}/")

    assert response.status_code == 405
    assert response.data["error"]["code"] == "METHOD_NOT_ALLOWED"
    assert Product.objects.filter(pk=product.pk).exists()


def test_admin_can_filter_by_status(api_as, admin: User, product: Product) -> None:
    hidden = make_product(product.category, sku="HIDDEN", is_active=False)
    client = api_as(admin)

    def ids(query: dict) -> set[int]:
        return {row["id"] for row in client.get(URL, query).data["results"]}

    assert ids({}) == {product.pk, hidden.pk}
    assert ids({"is_active": "true"}) == {product.pk}
    assert ids({"is_active": "false"}) == {hidden.pk}


def test_super_admin_can_manage_products(api_as, super_admin: User, payload: dict) -> None:
    assert api_as(super_admin).post(URL, payload).status_code == 201


ADMIN_ACTIONS = [
    ("get", ""),
    ("post", ""),
    ("get", "{id}/"),
    ("patch", "{id}/"),
    ("post", "{id}/deactivate/"),
    ("post", "{id}/reactivate/"),
]


@pytest.mark.parametrize(
    ("resource", "method", "path"),
    [(resource, *row) for resource in ("products", "categories") for row in ADMIN_ACTIONS]
    + [("products", "post", "{id}/images/")],
)
def test_only_admins_reach_the_admin_endpoints(
    api: APIClient, api_as, customer: User, product: Product, resource: str, method: str, path: str
) -> None:
    row_id = product.pk if resource == "products" else product.category_id
    url = f"/api/admin/{resource}/{path.format(id=row_id)}"

    assert getattr(api, method)(url).status_code == 401
    assert getattr(api_as(customer), method)(url).status_code == 403
