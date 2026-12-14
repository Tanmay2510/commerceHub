from typing import Any

from django.contrib import admin
from django.forms import ModelForm
from django.http import HttpRequest

from apps.catalog.models import Category, Product
from apps.catalog.services import check_parent
from apps.core.admin import EditableAdmin, domain_errors_as_form_errors
from apps.inventory.services import create_inventory_item


class CategoryForm(ModelForm):
    def clean(self) -> dict[str, Any]:
        data = super().clean()
        if data.get("parent"):
            # Locks rows, which is fine: Django admin handles every save inside a transaction.
            with domain_errors_as_form_errors():
                check_parent(data["parent"], self.instance if self.instance.pk else None)
        return data


@admin.register(Category)
class CategoryAdmin(EditableAdmin):
    form = CategoryForm
    list_display = ["name", "parent", "slug", "is_active"]
    list_filter = ["is_active"]
    list_select_related = ["parent"]
    search_fields = ["name", "slug"]
    ordering = ["name"]
    prepopulated_fields = {"slug": ["name"]}


@admin.register(Product)
class ProductAdmin(EditableAdmin):
    list_display = ["name", "sku", "category", "price", "is_active", "created_at"]
    list_filter = ["is_active", "category"]
    list_select_related = ["category"]
    search_fields = ["name", "sku"]
    ordering = ["-id"]
    prepopulated_fields = {"slug": ["name", "sku"]}
    always_saved = ["updated_at"]

    def save_model(self, request: HttpRequest, obj: Product, form: ModelForm, change: bool) -> None:
        super().save_model(request, obj, form, change)
        if not change:
            create_inventory_item(obj)  # Every product has a stock row (D14). Same transaction as the product.
