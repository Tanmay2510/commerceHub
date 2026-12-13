from threading import Barrier, Thread

import pytest
from django.db import IntegrityError, connection
from django.db.models import ProtectedError
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.catalog import services
from apps.catalog.exceptions import CategoryCycle, CategoryTooDeep
from apps.catalog.models import Category, Product

pytestmark = pytest.mark.django_db

URL = "/api/admin/categories/"


def test_admin_creates_a_category_and_a_subcategory(api_as, admin: User) -> None:
    client = api_as(admin)

    parent = client.post(URL, {"name": "Home & Kitchen"})
    child = client.post(URL, {"name": "Lighting", "parent": parent.data["id"]})

    assert parent.status_code == child.status_code == 201
    assert parent.data["slug"] == "home-kitchen"
    assert child.data["parent"] == parent.data["id"]


def test_category_slug_must_be_unique(api_as, admin: User, phones: Category) -> None:
    client = api_as(admin)

    created = client.post(URL, {"name": "Phones"})
    renamed = client.patch(f"{URL}{phones.pk}/", {"slug": "electronics"})

    for response in (created, renamed):
        assert response.status_code == 409
        assert response.data["error"]["code"] == "SLUG_ALREADY_EXISTS"
    assert client.post(URL, {"name": "Phones", "slug": "used-phones"}).status_code == 201


def test_category_whose_name_gives_no_slug_needs_one(api_as, admin: User) -> None:
    client = api_as(admin)

    response = client.post(URL, {"name": "कपड़े"})

    assert response.status_code == 400
    assert response.data["error"]["code"] == "SLUG_REQUIRED"
    assert client.post(URL, {"name": "कपड़े", "slug": "clothes"}).status_code == 201


def test_category_cannot_be_its_own_parent(api_as, admin: User, electronics: Category) -> None:
    response = api_as(admin).patch(f"{URL}{electronics.pk}/", {"parent": electronics.pk})

    assert response.status_code == 400
    assert response.data["error"]["code"] == "CATEGORY_CYCLE"


def test_category_cycle_is_rejected(api_as, admin: User, electronics: Category, phones: Category) -> None:
    """Phones is under Electronics, so Electronics cannot go under Phones."""
    response = api_as(admin).patch(f"{URL}{electronics.pk}/", {"parent": phones.pk})

    assert response.status_code == 400
    assert response.data["error"]["code"] == "CATEGORY_CYCLE"
    electronics.refresh_from_db()
    assert electronics.parent is None


def test_third_category_level_is_rejected(api_as, admin: User, electronics: Category, phones: Category) -> None:
    client = api_as(admin)
    fashion = Category.objects.create(name="Fashion", slug="fashion")

    under_a_subcategory = client.post(URL, {"name": "5G", "parent": phones.pk})
    moved_with_children = client.patch(f"{URL}{electronics.pk}/", {"parent": fashion.pk})

    for response in (under_a_subcategory, moved_with_children):
        assert response.status_code == 400
        assert response.data["error"]["code"] == "CATEGORY_TOO_DEEP"


def test_subcategory_can_move_to_another_parent_or_to_the_top(api_as, admin: User, phones: Category) -> None:
    client = api_as(admin)
    fashion = Category.objects.create(name="Fashion", slug="fashion")

    assert client.patch(f"{URL}{phones.pk}/", {"parent": fashion.pk}).data["parent"] == fashion.pk
    assert client.patch(f"{URL}{phones.pk}/", {"parent": None}, format="json").data["parent"] is None


def test_unknown_parent_is_rejected(api_as, admin: User) -> None:
    response = api_as(admin).post(URL, {"name": "Phones", "parent": 999})

    assert response.status_code == 400
    assert "parent" in response.data["error"]["details"]


def test_database_rejects_a_category_under_itself(electronics: Category) -> None:
    with pytest.raises(IntegrityError, match="category_not_its_own_parent"):
        Category.objects.filter(pk=electronics.pk).update(parent=electronics)


@pytest.mark.django_db(transaction=True)
def test_two_categories_moved_under_each_other_at_the_same_time() -> None:
    first = Category.objects.create(name="First", slug="first")
    second = Category.objects.create(name="Second", slug="second")
    barrier = Barrier(2)
    errors: list[Exception] = []

    def move(category_id: int, parent_id: int) -> None:
        try:
            category, parent = Category.objects.get(pk=category_id), Category.objects.get(pk=parent_id)
            barrier.wait(timeout=10)  # Both threads have now read the old state.
            services.update_category(category, {"parent": parent})
        except Exception as exc:  # Checked below; a thread cannot fail the test itself.
            errors.append(exc)
        finally:
            connection.close()

    threads = [Thread(target=move, args=ids) for ids in [(first.pk, second.pk), (second.pk, first.pk)]]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert [type(error) for error in errors] == [CategoryCycle]
    assert Category.objects.filter(parent=None).count() == 1


def test_create_category_checks_the_parents_current_state(electronics: Category) -> None:
    """The parent object was loaded before somebody else moved it under Fashion."""
    fashion = Category.objects.create(name="Fashion", slug="fashion")
    Category.objects.filter(pk=electronics.pk).update(parent=fashion)
    assert electronics.parent_id is None

    with pytest.raises(CategoryTooDeep):
        services.create_category({"name": "Phones", "parent": electronics})


def test_public_tree_shows_only_active_categories(api: APIClient, electronics: Category, phones: Category) -> None:
    Category.objects.create(name="Cameras", slug="cameras", parent=electronics)
    Category.objects.create(name="Radios", slug="radios", parent=electronics, is_active=False)
    hidden = Category.objects.create(name="Hidden", slug="hidden", is_active=False)
    Category.objects.create(name="Child of hidden", slug="child-of-hidden", parent=hidden)

    response = api.get("/api/categories/")

    assert response.status_code == 200
    assert [(row["name"], [child["name"] for child in row["children"]]) for row in response.data] == [
        ("Electronics", ["Cameras", "Phones"])
    ]


def test_category_tree_query_count_does_not_grow(api: APIClient, django_assert_max_num_queries) -> None:
    for number in range(5):
        parent = Category.objects.create(name=f"P{number}", slug=f"p{number}")
        Category.objects.create(name=f"C{number}", slug=f"c{number}", parent=parent)

    with django_assert_max_num_queries(2):
        assert len(api.get("/api/categories/").data) == 5


def test_admin_list_filters_by_parent_and_status(api_as, admin: User, electronics: Category, phones: Category) -> None:
    Category.objects.create(name="Radios", slug="radios", parent=electronics, is_active=False)
    client = api_as(admin)

    def names(query: dict) -> list[str]:
        return [row["name"] for row in client.get(URL, query).data["results"]]

    assert names({}) == ["Electronics", "Phones", "Radios"]
    assert names({"parent": electronics.pk}) == ["Phones", "Radios"]
    assert names({"is_active": "false"}) == ["Radios"]
    assert names({"search": "pho"}) == ["Phones"]


def test_deactivating_a_category_hides_its_products_until_reactivated(
    api: APIClient, api_as, admin: User, electronics: Category, product: Product
) -> None:
    """The product is in Phones. Deactivating the parent, Electronics, is enough to hide it."""
    client = api_as(admin)
    product_url = f"/api/products/{product.pk}/"
    assert api.get(product_url).status_code == 200

    assert client.post(f"{URL}{electronics.pk}/deactivate/").data["is_active"] is False
    assert api.get(product_url).status_code == 404
    assert api.get("/api/categories/").data == []
    product.refresh_from_db()
    assert product.is_active

    assert client.post(f"{URL}{electronics.pk}/reactivate/").data["is_active"] is True
    assert api.get(product_url).status_code == 200


def test_categories_are_never_deleted(api_as, admin: User, phones: Category, product: Product) -> None:
    assert api_as(admin).delete(f"{URL}{phones.pk}/").status_code == 405
    with pytest.raises(ProtectedError):
        phones.delete()
