from typing import Any

from django.contrib import admin
from django.forms import ModelForm

from apps.cart.models import Coupon
from apps.cart.services import check_coupon_rules
from apps.core.admin import EditableAdmin, domain_errors_as_form_errors


class CouponForm(ModelForm):
    def clean(self) -> dict[str, Any]:
        data = super().clean()
        if not self.errors:  # The rules compare fields, so every field has to be there.
            with domain_errors_as_form_errors():
                check_coupon_rules(Coupon(**data))
        return data


@admin.register(Coupon)
class CouponAdmin(EditableAdmin):
    form = CouponForm
    list_display = ["code", "discount_type", "value", "valid_from", "valid_to", "times_used", "usage_limit", "is_active"]
    list_filter = ["is_active", "discount_type"]
    search_fields = ["code"]
    ordering = ["-id"]
    readonly_fields = ["times_used"]  # Counted by checkout (D17).
