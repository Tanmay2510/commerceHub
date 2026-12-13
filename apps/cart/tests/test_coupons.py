from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import IntegrityError
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.cart.models import Coupon, CouponRedemption, DiscountType
from apps.cart.tests.conftest import make_coupon
from apps.catalog.models import Product

pytestmark = pytest.mark.django_db

CART = "/api/cart/"
COUPON = "/api/cart/coupon/"
ADMIN = "/api/admin/coupons/"


@pytest.fixture
def client(api_as, customer: User, lamp: Product) -> APIClient:
    """A customer with two lamps in the cart: subtotal 400."""
    client = api_as(customer)
    client.post("/api/cart/items/", {"product_id": lamp.pk, "quantity": 2})
    return client


# --- Using a coupon ---


def test_apply_and_remove_a_coupon(client: APIClient) -> None:
    make_coupon(code="TEN")

    applied = client.post(COUPON, {"code": "ten"})  # Case does not matter.
    assert applied.status_code == 200
    assert (applied.data["coupon_code"], applied.data["discount"]) == ("TEN", "40.00")
    assert applied.data["total"] == "474.80"  # 360 + 64.80 tax + 50 shipping
    assert client.get(CART).data == applied.data

    removed = client.delete(COUPON)
    assert removed.status_code == 200
    assert (removed.data["coupon_code"], removed.data["discount"], removed.data["total"]) == (None, "0.00", "522.00")


def test_fixed_and_capped_coupons_through_the_api(client: APIClient) -> None:
    make_coupon(code="FLAT", discount_type=DiscountType.FIXED, value=Decimal("75.00"))
    make_coupon(code="HALF", value=Decimal("50"), max_discount=Decimal("120.00"))

    assert client.post(COUPON, {"code": "FLAT"}).data["discount"] == "75.00"
    replaced = client.post(COUPON, {"code": "HALF"})  # One coupon per cart.
    assert (replaced.data["coupon_code"], replaced.data["discount"]) == ("HALF", "120.00")


NOW = timezone.now()


@pytest.mark.parametrize(
    ("fields", "code"),
    [
        ({"is_active": False}, "COUPON_INACTIVE"),
        ({"valid_from": NOW + timedelta(days=1), "valid_to": NOW + timedelta(days=2)}, "COUPON_NOT_YET_VALID"),
        ({"valid_from": NOW - timedelta(days=2), "valid_to": NOW - timedelta(days=1)}, "COUPON_EXPIRED"),
        ({"usage_limit": 3, "times_used": 3}, "COUPON_USAGE_LIMIT_REACHED"),
        ({"min_order_value": Decimal("400.01")}, "COUPON_MINIMUM_NOT_MET"),
    ],
)
def test_coupons_that_cannot_be_used(client: APIClient, fields: dict, code: str) -> None:
    make_coupon(code="NOPE", **fields)

    response = client.post(COUPON, {"code": "NOPE"})

    assert response.status_code == 409
    assert response.data["error"]["code"] == code
    assert client.get(CART).data["coupon_code"] is None


def test_coupon_at_its_limits_still_works(client: APIClient) -> None:
    make_coupon(code="EDGE", min_order_value=Decimal("400.00"), usage_limit=3, times_used=2)

    assert client.post(COUPON, {"code": "EDGE"}).status_code == 200


def test_per_user_limit_counts_only_that_user(
    client: APIClient, api_as, customer: User, other_customer: User
) -> None:
    coupon = make_coupon(code="ONCE", per_user_limit=1)
    CouponRedemption.objects.create(coupon=coupon, user=customer)

    refused = client.post(COUPON, {"code": "ONCE"})

    assert refused.status_code == 409
    assert refused.data["error"]["code"] == "COUPON_USER_LIMIT_REACHED"
    assert api_as(other_customer).post(COUPON, {"code": "ONCE"}).status_code == 200


def test_unknown_coupon_is_a_404(client: APIClient) -> None:
    response = client.post(COUPON, {"code": "MISSING"})

    assert response.status_code == 404
    assert response.data["error"]["code"] == "COUPON_NOT_FOUND"


def test_applying_a_coupon_does_not_use_it_up(client: APIClient) -> None:
    coupon = make_coupon(code="TEN", usage_limit=1)

    client.post(COUPON, {"code": "TEN"})

    coupon.refresh_from_db()
    assert coupon.times_used == 0
    assert not CouponRedemption.objects.exists()


def test_coupon_that_stops_working_gives_a_warning_and_no_discount(client: APIClient) -> None:
    coupon = make_coupon(code="BIG", min_order_value=Decimal("300.00"))
    cart = client.post(COUPON, {"code": "BIG"}).data
    item_url = f"/api/cart/items/{cart['items'][0]['id']}/"

    smaller = client.patch(item_url, {"quantity": 1}).data
    assert (smaller["coupon_code"], smaller["discount"], smaller["total"]) == ("BIG", "0.00", "286.00")
    assert [warning["code"] for warning in smaller["warnings"]] == ["COUPON_MINIMUM_NOT_MET"]

    assert client.patch(item_url, {"quantity": 2}).data["discount"] == "40.00"  # It works again.

    Coupon.objects.filter(pk=coupon.pk).update(is_active=False)
    assert [warning["code"] for warning in client.get(CART).data["warnings"]] == ["COUPON_INACTIVE"]


def test_clearing_the_cart_also_removes_the_coupon(client: APIClient) -> None:
    make_coupon(code="TEN")
    client.post(COUPON, {"code": "TEN"})

    assert client.delete(CART).data["coupon_code"] is None


# --- Admin ---


@pytest.fixture
def payload() -> dict:
    return {
        "code": "WELCOME10",
        "discount_type": "PERCENT",
        "value": "10.00",
        "valid_from": "2026-01-01T00:00:00Z",
        "valid_to": "2027-01-01T00:00:00Z",
    }


def test_admin_creates_lists_and_updates_coupons(api_as, admin: User, payload: dict) -> None:
    client = api_as(admin)

    created = client.post(ADMIN, payload)
    assert created.status_code == 201
    assert (created.data["is_active"], created.data["times_used"], created.data["usage_limit"]) == (True, 0, None)

    url = f"{ADMIN}{created.data['id']}/"
    assert client.patch(url, {"usage_limit": 100}).data["usage_limit"] == 100
    assert client.get(url).data["code"] == "WELCOME10"
    assert client.get(ADMIN, {"search": "welcome"}).data["count"] == 1


def test_coupons_are_deactivated_and_never_deleted(api_as, admin: User) -> None:
    coupon = make_coupon()
    client = api_as(admin)
    url = f"{ADMIN}{coupon.pk}/"

    assert client.delete(url).status_code == 405
    assert client.post(f"{url}deactivate/").data["is_active"] is False
    assert client.get(ADMIN, {"is_active": "false"}).data["count"] == 1
    assert client.post(f"{url}reactivate/").data["is_active"] is True


def test_coupon_code_is_unique_ignoring_case(api_as, admin: User, payload: dict) -> None:
    client = api_as(admin)
    make_coupon(code="welcome10")
    other = make_coupon(code="OTHER")

    for response in (client.post(ADMIN, payload), client.patch(f"{ADMIN}{other.pk}/", {"code": "Welcome10"})):
        assert response.status_code == 409
        assert response.data["error"]["code"] == "COUPON_CODE_ALREADY_EXISTS"


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"value": "100.01"}, "value"),
        ({"value": "0"}, "value"),
        ({"discount_type": "FIXED", "max_discount": "5.00"}, "max_discount"),
        ({"valid_to": "2025-01-01T00:00:00Z"}, "valid_to"),
        ({"usage_limit": 0}, "usage_limit"),
        ({"min_order_value": "-1"}, "min_order_value"),
        ({"code": "TEN OFF"}, "code"),
    ],
)
def test_invalid_coupon_settings_are_a_400(api_as, admin: User, payload: dict, changes: dict, field: str) -> None:
    response = api_as(admin).post(ADMIN, {**payload, **changes})

    assert response.status_code == 400
    assert set(response.data["error"]["details"]) == {field}
    assert not Coupon.objects.exists()


def test_coupon_rules_also_hold_for_a_partial_update(api_as, admin: User) -> None:
    """Only the type is sent, but the stored value of 500 would become 500%."""
    coupon = make_coupon(discount_type=DiscountType.FIXED, value=Decimal("500"))

    response = api_as(admin).patch(f"{ADMIN}{coupon.pk}/", {"discount_type": "PERCENT"})

    assert response.status_code == 400
    assert response.data["error"]["code"] == "INVALID_COUPON_RULES"
    coupon.refresh_from_db()
    assert coupon.discount_type == DiscountType.FIXED


def test_times_used_and_is_active_cannot_be_set_directly(api_as, admin: User, payload: dict) -> None:
    response = api_as(admin).post(ADMIN, {**payload, "times_used": 50, "is_active": False}, format="json")

    assert (response.data["times_used"], response.data["is_active"]) == (0, True)


def test_only_admins_manage_coupons(api: APIClient, api_as, customer: User, payload: dict) -> None:
    coupon = make_coupon()
    for client, expected in ((api, 401), (api_as(customer), 403)):
        assert client.get(ADMIN).status_code == expected
        assert client.post(ADMIN, payload).status_code == expected
        assert client.patch(f"{ADMIN}{coupon.pk}/", {"value": "99"}).status_code == expected
        assert client.post(f"{ADMIN}{coupon.pk}/deactivate/").status_code == expected


@pytest.mark.parametrize(
    ("values", "constraint"),
    [
        ({"value": Decimal("0")}, "coupon_value_positive"),
        ({"value": Decimal("101")}, "coupon_percent_at_most_100"),
        ({"valid_to": NOW - timedelta(days=30)}, "coupon_dates_in_order"),
    ],
)
def test_database_blocks_impossible_coupons(values: dict, constraint: str) -> None:
    coupon = make_coupon()

    with pytest.raises(IntegrityError, match=constraint):
        Coupon.objects.filter(pk=coupon.pk).update(**values)


def test_database_blocks_a_duplicate_code_ignoring_case() -> None:
    make_coupon(code="TEN")

    with pytest.raises(IntegrityError, match="coupon_code_unique_ignoring_case"):
        make_coupon(code="ten")
