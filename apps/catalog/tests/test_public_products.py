import pytest
from rest_framework.test import APIClient

from apps.catalog.models import Category, Product
from apps.catalog.tests.conftest import make_product

pytestmark = pytest.mark.django_db

URL = "/api/products/"


@pytest.fixture
def catalogue(electronics: Category, phones: Category) -> None:
    home = Category.objects.create(name="Home", slug="home")
    make_product(electronics, sku="EL-1", name="Adapter", price="100.00", description="Charges a laptop")
    make_product(phones, sku="PH-1", name="Blue Phone", price="500.00")
    make_product(phones, sku="PH-2", name="Red Phone", price="900.00")
    make_product(home, sku="HM-1", name="Lamp", price="300.00")


def skus(api: APIClient, **query) -> list[str]:
    response = api.get(URL, query)
    assert response.status_code == 200, response.data
    return [row["sku"] for row in response.data["results"]]


def test_anyone_can_list_and_open_products(api: APIClient, product: Product) -> None:
    listed = api.get(URL)
    opened = api.get(f"{URL}{product.pk}/")

    assert listed.status_code == opened.status_code == 200
    assert listed.data["results"] == [opened.data]
    assert opened.data["price"] == "499.00"
    assert opened.data["category"]["name"] == "Phones"
    assert "is_active" not in opened.data


def test_an_invalid_token_does_not_block_browsing(api: APIClient, product: Product) -> None:
    api.credentials(HTTP_AUTHORIZATION="Bearer expired")

    assert api.get(URL).status_code == 200
    assert api.get("/api/categories/").status_code == 200


def test_public_endpoints_are_read_only(api: APIClient, product: Product) -> None:
    assert api.post(URL, {}).status_code == 405
    assert api.patch(f"{URL}{product.pk}/", {}).status_code == 405
    assert api.delete(f"{URL}{product.pk}/").status_code == 405


def test_hidden_products_are_not_public(api: APIClient, electronics: Category, product: Product) -> None:
    closed = Category.objects.create(name="Closed", slug="closed", is_active=False)
    child_of_closed = Category.objects.create(name="Child", slug="child", parent=closed)
    hidden = [
        make_product(electronics, sku="INACTIVE", is_active=False),
        make_product(closed, sku="IN-CLOSED"),
        make_product(child_of_closed, sku="UNDER-CLOSED"),
    ]

    assert skus(api) == ["PH-1"]
    assert skus(api, is_active="false") == ["PH-1"]  # Not a public filter, so it is ignored.
    for row in hidden:
        response = api.get(f"{URL}{row.pk}/")
        assert response.status_code == 404
        assert response.data["error"]["code"] == "NOT_FOUND"


@pytest.mark.parametrize(
    ("term", "expected"),
    [("phone", ["PH-1", "PH-2"]), ("hm-1", ["HM-1"]), ("LAPTOP", ["EL-1"]), ("red phone", ["PH-2"]), ("zzz", [])],
)
def test_search_covers_name_sku_and_description(
    api: APIClient, catalogue: None, term: str, expected: list[str]
) -> None:
    assert skus(api, search=term, ordering="price") == expected


def test_category_filter_includes_subcategories(
    api: APIClient, catalogue: None, electronics: Category, phones: Category
) -> None:
    assert skus(api, category=electronics.pk, ordering="price") == ["EL-1", "PH-1", "PH-2"]
    assert skus(api, category=phones.pk, ordering="price") == ["PH-1", "PH-2"]


def test_price_filters_include_both_ends(api: APIClient, catalogue: None) -> None:
    assert skus(api, min_price="300", ordering="price") == ["HM-1", "PH-1", "PH-2"]
    assert skus(api, max_price="300", ordering="price") == ["EL-1", "HM-1"]
    assert skus(api, min_price="300", max_price="500", ordering="price") == ["HM-1", "PH-1"]


def test_filters_and_search_combine(api: APIClient, catalogue: None, electronics: Category) -> None:
    assert skus(api, category=electronics.pk, search="phone", max_price="600") == ["PH-1"]


@pytest.mark.parametrize("query", [{"min_price": "cheap"}, {"category": "abc"}, {"category": 999}])
def test_invalid_filter_value_is_a_400(api: APIClient, catalogue: None, query: dict) -> None:
    response = api.get(URL, query)

    assert response.status_code == 400
    assert set(response.data["error"]["details"]) == set(query)


@pytest.mark.parametrize(
    ("ordering", "expected"),
    [
        ("price", ["EL-1", "HM-1", "PH-1", "PH-2"]),
        ("-price", ["PH-2", "PH-1", "HM-1", "EL-1"]),
        ("name", ["EL-1", "PH-1", "HM-1", "PH-2"]),
        ("created_at", ["EL-1", "PH-1", "PH-2", "HM-1"]),
        ("", ["HM-1", "PH-2", "PH-1", "EL-1"]),  # Newest first by default.
        ("category__is_active", ["HM-1", "PH-2", "PH-1", "EL-1"]),  # Not allowed, so the default is used.
    ],
)
def test_ordering(api: APIClient, catalogue: None, ordering: str, expected: list[str]) -> None:
    assert skus(api, ordering=ordering) == expected


def test_pages_never_repeat_or_skip_products_with_equal_prices(api: APIClient, electronics: Category) -> None:
    expected = {make_product(electronics, sku=f"S-{number}").sku for number in range(25)}

    pages = [skus(api, ordering="price", page=page, page_size=10) for page in (1, 2, 3)]

    assert [len(page) for page in pages] == [10, 10, 5]
    assert set().union(*pages) == expected
    assert api.get(URL).data["count"] == 25
    assert api.get(URL, {"page": 99}).status_code == 404


def test_product_list_query_count_does_not_grow(
    api: APIClient, phones: Category, django_assert_max_num_queries
) -> None:
    for number in range(20):
        make_product(phones, sku=f"S-{number}").images.create(image=f"products/{number}.png")

    with django_assert_max_num_queries(3):  # Count, products with their category, images.
        assert len(skus(api)) == 20
