from types import SimpleNamespace

import pytest
from django.contrib.auth.models import AnonymousUser
from django.http import Http404

from apps.accounts.models import Role, User
from apps.core.permissions import IsAdminOrAbove, IsCustomer, IsOwner, IsSuperAdmin


@pytest.mark.parametrize(
    ("permission", "allowed_roles"),
    [
        (IsCustomer, {Role.CUSTOMER}),
        (IsAdminOrAbove, {Role.ADMIN, Role.SUPER_ADMIN}),
        (IsSuperAdmin, {Role.SUPER_ADMIN}),
    ],
)
def test_role_permissions(permission: type, allowed_roles: set[str]) -> None:
    for role in Role.values:
        request = SimpleNamespace(user=User(role=role))
        assert permission().has_permission(request, None) is (role in allowed_roles)

    assert permission().has_permission(SimpleNamespace(user=AnonymousUser()), None) is False


def test_is_owner_hides_other_users_objects() -> None:
    request = SimpleNamespace(user=User(id=1))

    assert IsOwner().has_object_permission(request, None, SimpleNamespace(user_id=1))
    with pytest.raises(Http404):
        IsOwner().has_object_permission(request, None, SimpleNamespace(user_id=2))
