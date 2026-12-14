"""The product list must stay fast with a large catalogue (D26). The measured times are in docs/performance.md."""

import pytest
from django.core.management import call_command
from django.db import connection
from rest_framework.test import APIClient

from apps.catalog.models import Category, Product, ProductImage
from apps.catalog.tests.conftest import make_product

pytestmark = pytest.mark.django_db

URL = "/api/products/"


def test_query_count_is_constant_with_5000_products(api: APIClient, django_assert_max_num_queries) -> None:
    """Three queries: the count, the products with category and stock, and their images. Never one per product."""
    call_command("seed_products", count=5000)
    ProductImage.objects.bulk_create(
        ProductImage(product_id=product_id, image=f"products/{product_id}-{position}.png", position=position)
        for product_id in Product.objects.values_list("pk", flat=True)
        for position in range(2)
    )

    # A page size above the maximum is reduced to 100.
    for page_size, expected_rows in ((1, 1), (20, 20), (100, 100), (5000, 100)):
        for query in ({}, {"ordering": "price"}, {"search": "SEED-"}, {"min_price": 1}, {"page": 5}):
            with django_assert_max_num_queries(3):
                response = api.get(URL, {"page_size": page_size, **query})
            assert response.data["count"] == 5000
            assert len(response.data["results"]) == expected_rows

    category = Category.objects.filter(parent=None).first()
    with django_assert_max_num_queries(4):  # One more, to check that the category exists.
        api.get(URL, {"page_size": 100, "category": category.pk})


def test_list_has_only_the_first_image_and_detail_has_all(api: APIClient, phones: Category) -> None:
    first, second = (make_product(phones, sku=sku) for sku in ("PH-1", "PH-2"))
    make_product(phones, sku="PH-3")  # Without an image.
    for product in (first, second):
        for position in (2, 0, 1, 0):  # Two images share position 0: then the older one is first.
            product.images.create(image=f"{product.sku}-{position}.png", alt_text=str(position), position=position)

    listed = {row["sku"]: [image["id"] for image in row["images"]] for row in api.get(URL).data["results"]}
    opened = api.get(f"{URL}{first.pk}/").data["images"]

    assert listed == {
        "PH-1": [first.images.filter(position=0).earliest("id").pk],
        "PH-2": [second.images.filter(position=0).earliest("id").pk],
        "PH-3": [],
    }
    assert [image["position"] for image in opened] == [0, 0, 1, 2]


def test_search_can_use_the_trigram_indexes() -> None:
    """The index is on UPPER(name), and only helps while Django's own SQL for a search says UPPER(name) too."""
    with connection.cursor() as cursor:
        # The test table is tiny, so PostgreSQL would read it whole. This makes it use an index if one fits.
        cursor.execute("SET LOCAL enable_seqscan = off")

    for field in ("name", "sku", "description"):
        plan = Product.objects.filter(**{f"{field}__icontains": "lamp"}).explain()
        assert f"product_{field}_search" in plan
