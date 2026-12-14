"""Input checking and output shape only. Rules live in services.py."""

from rest_framework import serializers

from apps.payments import gateway
from apps.payments.models import Payment, WebhookResult


class InitiatePaymentSerializer(serializers.Serializer):
    """An amount sent by the client is not a field here, so it is dropped. The order knows what it costs."""

    order_id = serializers.IntegerField(min_value=1)


class SimulateSerializer(serializers.Serializer):
    outcome = serializers.ChoiceField(choices=[gateway.SUCCESS, gateway.FAILURE])


class PaymentSerializer(serializers.ModelSerializer):
    order_number = serializers.CharField(source="order.order_number")

    class Meta:
        model = Payment
        fields = [
            "id",
            "order_id",
            "order_number",
            "amount",
            "currency",
            "status",
            "refund_status",
            "refunded_amount",
            "provider",
            "transaction_ref",
            "failure_reason",
            "created_at",
        ]


class WebhookResultSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=WebhookResult.choices)


class SimulateResultSerializer(serializers.Serializer):
    webhook_status = serializers.ChoiceField(choices=WebhookResult.choices)
    payment = PaymentSerializer()


# --- Admin ---


class RefundSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=255)  # The customer sees this in the order history (A60).


class AdminPaymentSerializer(PaymentSerializer):
    order_status = serializers.CharField(source="order.status")
    customer_email = serializers.EmailField(source="order.user.email")

    class Meta(PaymentSerializer.Meta):
        fields = [*PaymentSerializer.Meta.fields, "order_status", "customer_email", "updated_at"]
