from django.contrib import admin
from django.contrib.auth.models import Group
from rest_framework_simplejwt.token_blacklist.models import BlacklistedToken, OutstandingToken

from apps.accounts.models import User
from apps.core.admin import ReadOnlyMixin

# simplejwt adds these pages by itself, and they show complete refresh tokens. With one of those, an admin could act as
# a super admin. INSTALLED_APPS lists simplejwt before this app, so they are registered by the time this runs.
admin.site.unregister([OutstandingToken, BlacklistedToken])
admin.site.unregister(Group)  # Not used: roles replace groups (D8).


@admin.register(User)
class UserAdmin(ReadOnlyMixin, admin.ModelAdmin):
    """Read only: who may change whose role or access is decided by PATCH /api/admin/users/{id}/."""

    list_display = ["email", "first_name", "last_name", "role", "is_active", "created_at"]
    list_filter = ["role", "is_active"]
    search_fields = ["email", "first_name", "last_name"]
    ordering = ["-id"]
    # Listed one by one, so the password hash stays out.
    fields = ["email", "first_name", "last_name", "role", "is_active", "last_login", "created_at", "updated_at"]
