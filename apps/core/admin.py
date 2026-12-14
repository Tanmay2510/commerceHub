"""Building blocks for the admin.py files. Nothing is registered here."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from django.contrib import admin
from django.core.exceptions import ValidationError
from django.db.models import Model
from django.forms import ModelForm
from django.http import HttpRequest

from apps.core.exceptions import DomainError


class ReadOnlyMixin:
    """For money, history, and anything that only a service may change. Works for admin pages and for inlines."""

    def has_add_permission(self, request: HttpRequest, obj: Model | None = None) -> bool:
        return False

    def has_change_permission(self, request: HttpRequest, obj: Model | None = None) -> bool:
        return False

    def has_delete_permission(self, request: HttpRequest, obj: Model | None = None) -> bool:
        return False


class EditableAdmin(admin.ModelAdmin):
    """Can be changed but never deleted (D7)."""

    always_saved: list[str] = []  # Columns to write with every change, such as updated_at.

    def has_delete_permission(self, request: HttpRequest, obj: Model | None = None) -> bool:
        return False

    def save_model(self, request: HttpRequest, obj: Model, form: ModelForm, change: bool) -> None:
        """Write only the changed columns.

        Django admin normally writes all of them. A threshold edit would then also write back the stock counters it
        read a moment ago, and undo a reservation made in between.
        """
        if change:
            obj.save(update_fields=[*form.changed_data, *self.always_saved])
        else:
            obj.save()


@contextmanager
def domain_errors_as_form_errors() -> Iterator[None]:
    """Lets a form use the checks in services.py and show the problem next to the fields."""
    try:
        yield
    except DomainError as exc:
        raise ValidationError(exc.details or exc.message) from exc
