from django.contrib import admin

from apps.core.admin import ReadOnlyMixin
from apps.payments.models import Payment, WebhookEvent


@admin.register(Payment)
class PaymentAdmin(ReadOnlyMixin, admin.ModelAdmin):
    list_display = ["transaction_ref", "order", "amount", "status", "refund_status", "created_at"]
    list_filter = ["status", "refund_status", "created_at"]
    list_select_related = ["order"]
    search_fields = ["transaction_ref", "order__order_number", "order__user__email"]
    ordering = ["-created_at", "-id"]
    exclude = ["idempotency_key"]


@admin.register(WebhookEvent)
class WebhookEventAdmin(ReadOnlyMixin, admin.ModelAdmin):
    list_display = ["event_id", "result", "received_at", "processed_at"]
    list_filter = ["result", "received_at"]
    search_fields = ["event_id"]
    ordering = ["-id"]
