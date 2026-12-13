from threading import Barrier, Thread

import pytest
from django.db import IntegrityError, connection
from rest_framework.test import APIClient

from apps.accounts import services
from apps.accounts.models import Address, User

pytestmark = pytest.mark.django_db

ADDRESS = {
    "label": "Home",
    "line1": "12 MG Road",
    "city": "Pune",
    "state": "Maharashtra",
    "postal_code": "411001",
    "country": "India",
    "phone": "+91 98765 43210",
}


@pytest.fixture
def address(customer: User) -> Address:
    return Address.objects.create(user=customer, **ADDRESS)


def test_customer_creates_lists_updates_and_deletes_an_address(api_as, customer: User) -> None:
    client = api_as(customer)

    created = client.post("/api/addresses/", ADDRESS)
    assert created.status_code == 201
    url = f"/api/addresses/{created.data['id']}/"

    assert [row["id"] for row in client.get("/api/addresses/").data["results"]] == [created.data["id"]]
    assert client.get(url).data["line1"] == "12 MG Road"
    assert client.patch(url, {"city": "Mumbai"}).data["city"] == "Mumbai"
    assert client.delete(url).status_code == 204
    assert not Address.objects.exists()


def test_customer_cannot_reach_another_customers_address(api_as, other_customer: User, address: Address) -> None:
    client = api_as(other_customer)
    url = f"/api/addresses/{address.pk}/"

    assert client.get("/api/addresses/").data["count"] == 0
    for response in (client.get(url), client.patch(url, {"city": "Delhi"}), client.delete(url)):
        assert response.status_code == 404
        assert response.data["error"]["code"] == "NOT_FOUND"
    address.refresh_from_db()
    assert address.city == "Pune"


def test_address_owner_cannot_be_set_by_the_client(api_as, customer: User, other_customer: User) -> None:
    response = api_as(customer).post("/api/addresses/", {**ADDRESS, "user": other_customer.pk})

    assert response.status_code == 201
    assert Address.objects.get().user == customer


def test_addresses_are_for_logged_in_customers_only(api: APIClient, api_as, admin: User) -> None:
    assert api.get("/api/addresses/").status_code == 401
    assert api_as(admin).get("/api/addresses/").status_code == 403


def test_address_validation(api_as, customer: User) -> None:
    response = api_as(customer).post("/api/addresses/", {**ADDRESS, "line1": "", "phone": "call me"})

    assert response.status_code == 400
    assert set(response.data["error"]["details"]) == {"line1", "phone"}


def test_a_new_default_replaces_the_old_one(api_as, customer: User, other_customer: User) -> None:
    others_default = Address.objects.create(user=other_customer, is_default=True, **ADDRESS)
    client = api_as(customer)

    first = client.post("/api/addresses/", {**ADDRESS, "is_default": True}).data["id"]
    second = client.post("/api/addresses/", {**ADDRESS, "is_default": True}).data["id"]
    assert customer.addresses.get(is_default=True).pk == second

    client.patch(f"/api/addresses/{first}/", {"is_default": True})
    assert customer.addresses.get(is_default=True).pk == first

    others_default.refresh_from_db()
    assert others_default.is_default


def test_database_allows_only_one_default_per_user(customer: User) -> None:
    Address.objects.create(user=customer, is_default=True, **ADDRESS)

    with pytest.raises(IntegrityError, match="address_one_default_per_user"):
        Address.objects.create(user=customer, is_default=True, **ADDRESS)


@pytest.mark.django_db(transaction=True)
def test_two_default_addresses_created_at_the_same_time(customer: User) -> None:
    barrier = Barrier(2)
    errors: list[Exception] = []

    def create_default() -> None:
        try:
            barrier.wait(timeout=10)
            services.create_address(customer, {**ADDRESS, "is_default": True})
        except Exception as exc:  # Reported by the assert below; a thread cannot fail the test itself.
            errors.append(exc)
        finally:
            connection.close()

    threads = [Thread(target=create_default) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    assert customer.addresses.count() == 2
    assert customer.addresses.filter(is_default=True).count() == 1
