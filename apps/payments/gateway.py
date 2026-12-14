"""The simulated payment provider (D20), and the signed messages it sends. A real provider would replace this file."""

import hashlib
import hmac
import json
from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from uuid import uuid4

from django.conf import settings
from rest_framework import serializers

from apps.payments.exceptions import InvalidSignature, InvalidWebhookBody
from apps.payments.models import Payment

SUCCESS = "success"
FAILURE = "failure"


@dataclass(frozen=True)
class GatewayEvent:
    event_id: str
    transaction_ref: str
    outcome: str
    amount: Decimal
    currency: str
    failure_reason: str
    payload: dict[str, Any]  # The whole message as it arrived, for the records.


class GatewayEventSerializer(serializers.Serializer):
    event_id = serializers.CharField(max_length=64)
    transaction_ref = serializers.CharField(max_length=64)
    outcome = serializers.ChoiceField(choices=[SUCCESS, FAILURE])
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    currency = serializers.CharField(max_length=3)
    failure_reason = serializers.CharField(max_length=255, allow_blank=True, default="")


def initiate(payment: Payment) -> str:
    """Ask the provider to start a payment. Returns the provider's reference for it."""
    return f"SIM-{uuid4().hex}"


def sign(raw_body: bytes) -> str:
    return hmac.new(settings.PAYMENT_WEBHOOK_SECRET.encode(), raw_body, hashlib.sha256).hexdigest()


def build_event(payment: Payment, outcome: str) -> bytes:
    """The body of the message that the provider would send when the customer has paid, or failed to."""
    event = {
        "event_id": f"evt_{uuid4().hex}",
        "transaction_ref": payment.transaction_ref,
        "outcome": outcome,
        "amount": str(payment.amount),  # A string, because many JSON parsers turn numbers into floats.
        "currency": payment.currency,
        "failure_reason": "Declined by the simulator" if outcome == FAILURE else "",
    }
    return json.dumps(event).encode()


def read_event(raw_body: bytes, signature: str) -> GatewayEvent:
    """Check who sent the message, and only then look at what it says."""
    # compare_digest takes equally long for every wrong guess. As bytes, because it rejects non-ASCII strings.
    if not hmac.compare_digest(sign(raw_body).encode(), signature.encode()):
        raise InvalidSignature
    try:
        payload = json.loads(raw_body)
    except ValueError as exc:
        raise InvalidWebhookBody from exc
    serializer = GatewayEventSerializer(data=payload)
    serializer.is_valid(raise_exception=True)
    return GatewayEvent(**serializer.validated_data, payload=payload)
