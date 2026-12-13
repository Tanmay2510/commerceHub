"""Who may call an endpoint. DRF permissions are like Express middleware that ends the request or lets it through."""

from typing import Any

from django.http import Http404
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.accounts.models import Role


def has_role(request: Request, *roles: str) -> bool:
    # An anonymous user has no `role`, so is_authenticated must be checked first.
    return request.user.is_authenticated and request.user.role in roles


class IsCustomer(BasePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        return has_role(request, Role.CUSTOMER)


class IsAdminOrAbove(BasePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        return has_role(request, Role.ADMIN, Role.SUPER_ADMIN)


class IsSuperAdmin(BasePermission):
    def has_permission(self, request: Request, view: APIView) -> bool:
        return has_role(request, Role.SUPER_ADMIN)


class IsOwner(BasePermission):
    """For objects with a `user` foreign key. Second line of defence: the view's queryset should already be filtered."""

    def has_object_permission(self, request: Request, view: APIView, obj: Any) -> bool:
        if obj.user_id != request.user.id:
            # Returning False would give a 403, which confirms that the object exists (D27).
            raise Http404
        return True
