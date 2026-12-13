import pytest
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.catalog.models import Category, Product
from apps.inventory import services
from apps.inventory.models import InventoryItem, StockMovement
from apps.inventory.tests.conftest import make_stocked_product, stock_of

pytestmark = pytest.mark.django_db

URL = "/api/admin/inventory/"


def test_admin_lists_stock(api_as, admin: User, category: Category) -> None:
    product = make_stocked_product(category, "L-1", on_hand=10, reserved=4, name="Lamp")

    response = api_as(admin).get(URL)

    assert response.status_code == 200
    assert response.data["count"] == 1
    assert dict(response.data["results"][0]) == {
        "product_id": product.pk,
        "product_name": "Lamp",
        "sku": "L-1",
        "on_hand": 10,
        "reserved": 4,
        "available": 6,
        "low_stock_threshold": 5,
    }


def test_low_stock_filter_uses_available_and_each_products_threshold(
    api_as, admin: User, category: Category
) -> None:
    make_stocked_product(category, "PLENTY", on_hand=6)
    make_stocked_product(category, "AT-LIMIT", on_hand=5)
    make_stocked_product(category, "MOSTLY-RESERVED", on_hand=50, reserved=47)
    high_limit = make_stocked_product(category, "HIGH-LIMIT", on_hand=20)
    InventoryItem.objects.filter(product=high_limit).update(low_stock_threshold=30)
    client = api_as(admin)

    def skus(query: dict) -> list[str]:
        return [row["sku"] for row in client.get(URL, query).data["results"]]

    assert skus({"low_stock": "true"}) == ["AT-LIMIT", "MOSTLY-RESERVED", "HIGH-LIMIT"]
    assert skus({"low_stock": "false"}) == ["PLENTY"]
    assert len(skus({})) == 4


def test_inventory_search_and_pagination(api_as, admin: User, category: Category) -> None:
    for number in range(3):
        make_stocked_product(category, f"BULB-{number}", on_hand=1, name="Bulb")
    make_stocked_product(category, "L-1", on_hand=1, name="Lamp")
    client = api_as(admin)

    assert client.get(URL, {"search": "lamp"}).data["count"] == 1
    assert client.get(URL, {"search": "bulb-2"}).data["count"] == 1
    page = client.get(URL, {"search": "bulb", "page_size": 2}).data
    assert (page["count"], len(page["results"])) == (3, 2)


def test_inventory_list_query_count_does_not_grow(
    api_as, admin: User, category: Category, django_assert_max_num_queries
) -> None:
    for number in range(15):
        make_stocked_product(category, f"S-{number}", on_hand=1)
    client = api_as(admin)

    with django_assert_max_num_queries(2):  # Count, and items with their product.
        assert len(client.get(URL).data["results"]) == 15


def test_admin_adjusts_stock(api_as, admin: User, lamp: Product) -> None:
    response = api_as(admin).post(f"{URL}{lamp.pk}/adjust/", {"delta": -3, "reason": "Damaged in storage"})

    assert response.status_code == 200
    assert (response.data["on_hand"], response.data["available"]) == (7, 7)
    movement = StockMovement.objects.get()
    assert (movement.actor, movement.reason, movement.on_hand_change) == (admin, "Damaged in storage", -3)


def test_adjusting_below_the_reserved_stock_is_a_409(api_as, admin: User, lamp: Product) -> None:
    services.reserve(lamp.pk, 8, "order:1")

    response = api_as(admin).post(f"{URL}{lamp.pk}/adjust/", {"delta": -3, "reason": "Damaged"})

    assert response.status_code == 409
    assert response.data["error"]["code"] == "INSUFFICIENT_STOCK"
    assert response.data["error"]["details"] == {"product_id": lamp.pk, "requested": 3, "available": 2}
    assert stock_of(lamp) == (10, 8)


@pytest.mark.parametrize(
    "body",
    [
        {"reason": "No delta"},
        {"delta": 5},
        {"delta": 5, "reason": "  "},
        {"delta": "many", "reason": "x"},
        {"delta": 2_000_000, "reason": "x"},
        {"delta": 0, "reason": "x"},
    ],
)
def test_invalid_adjustments_are_a_400(api_as, admin: User, lamp: Product, body: dict) -> None:
    assert api_as(admin).post(f"{URL}{lamp.pk}/adjust/", body).status_code == 400
    assert stock_of(lamp) == (10, 0)
    assert not StockMovement.objects.exists()


def test_movement_history_is_newest_first_and_only_for_that_product(
    api_as, admin: User, category: Category, lamp: Product
) -> None:
    other = make_stocked_product(category, "OTHER", on_hand=5)
    services.reserve(other.pk, 1, "order:9")
    services.adjust_stock(lamp.pk, 5, "Delivery", admin)
    services.reserve(lamp.pk, 2, "order:1")

    response = api_as(admin).get(f"{URL}{lamp.pk}/movements/")

    assert response.status_code == 200
    rows = response.data["results"]
    assert [(row["movement_type"], row["on_hand_change"], row["reserved_change"]) for row in rows] == [
        ("RESERVE", 0, 2),
        ("ADJUSTMENT_ADD", 5, 0),
    ]
    assert (rows[0]["actor"], rows[0]["reference"]) == (None, "order:1")
    assert (rows[1]["actor"], rows[1]["reason"]) == (admin.email, "Delivery")
    assert rows[0]["created_at"]


def test_movement_history_is_read_only(api_as, admin: User, lamp: Product) -> None:
    client = api_as(admin)

    for method in (client.post, client.put, client.patch, client.delete):
        assert method(f"{URL}{lamp.pk}/movements/").status_code == 405


def test_unknown_product_is_a_404(api_as, admin: User) -> None:
    client = api_as(admin)

    assert client.get(f"{URL}999/movements/").status_code == 404
    assert client.post(f"{URL}999/adjust/", {"delta": 1, "reason": "x"}).status_code == 404


def test_only_admins_reach_inventory(api: APIClient, api_as, customer: User, lamp: Product) -> None:
    for client, expected in ((api, 401), (api_as(customer), 403)):
        assert client.get(URL).status_code == expected
        assert client.get(f"{URL}{lamp.pk}/movements/").status_code == expected
        assert client.post(f"{URL}{lamp.pk}/adjust/", {"delta": 1, "reason": "x"}).status_code == expected
    assert stock_of(lamp) == (10, 0)


def test_public_products_show_available_stock_only(api: APIClient, lamp: Product) -> None:
    services.reserve(lamp.pk, 4, "order:1")

    listed = api.get("/api/products/").data["results"][0]
    opened = api.get(f"/api/products/{lamp.pk}/").data

    assert listed["available"] == opened["available"] == 6
    assert not {"on_hand", "reserved", "low_stock_threshold"} & set(opened)
