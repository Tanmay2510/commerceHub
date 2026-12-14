"""The documentation of payments and the webhook, kept out of views.py because the examples are long."""

from drf_spectacular.utils import OpenApiExample, OpenApiParameter, OpenApiResponse, extend_schema

from apps.core.schema import IDEMPOTENCY_KEY, ErrorSerializer
from apps.payments.gateway import GatewayEventSerializer
from apps.payments.serializers import (
    InitiatePaymentSerializer,
    PaymentSerializer,
    SimulateResultSerializer,
    SimulateSerializer,
    WebhookResultSerializer,
)

TRANSACTION_REF = "SIM-5f0c8a3d1b7e4c6f9a2d8e0b4c7f1a35"

PAYMENT_EXAMPLE = {
    "id": 7,
    "order_id": 12,
    "order_number": "CH-20261214-V77JWW",
    "amount": "522.00",
    "currency": "INR",
    "status": "INITIATED",
    "refund_status": "NONE",
    "refunded_amount": "0.00",
    "provider": "simulator",
    "transaction_ref": TRANSACTION_REF,
    "failure_reason": "",
    "created_at": "2026-12-14T09:31:00Z",
}

payment_docs = extend_schema(
    summary="Start paying for an order",
    description="The amount is always the order's own total.",
    parameters=[IDEMPOTENCY_KEY],
    request=InitiatePaymentSerializer,
    responses={
        201: PaymentSerializer,
        200: OpenApiResponse(PaymentSerializer, "A repeat with the same key. The first payment is returned."),
        404: OpenApiResponse(ErrorSerializer, "ORDER_NOT_FOUND"),
        409: OpenApiResponse(ErrorSerializer, "ORDER_NOT_PAYABLE or PAYMENT_IN_PROGRESS."),
        422: OpenApiResponse(ErrorSerializer, "IDEMPOTENCY_KEY_REUSED: the key belongs to a different request."),
    },
    examples=[
        OpenApiExample("Pay for order 12", {"order_id": 12}, request_only=True),
        OpenApiExample("Payment", PAYMENT_EXAMPLE, response_only=True, status_codes=["200", "201"]),
        OpenApiExample(
            "Another payment is open",
            {
                "error": {
                    "code": "PAYMENT_IN_PROGRESS",
                    "message": "This order already has an open payment. Finish that one first.",
                    "details": {"payment_id": 7},
                }
            },
            response_only=True,
            status_codes=["409"],
        ),
    ],
)

webhook_docs = extend_schema(
    summary="Receive the result of a payment from the provider",
    description=(
        "Called by the payment provider, not by a user. There is no login: the signature proves who sent it. "
        "The same event can safely arrive more than once."
    ),
    parameters=[
        OpenApiParameter(
            "X-Signature",
            str,
            OpenApiParameter.HEADER,
            required=True,
            description="HMAC-SHA256 of the raw request body with the shared webhook secret, as hexadecimal text.",
        )
    ],
    request={"application/json": GatewayEventSerializer},
    responses={
        200: OpenApiResponse(WebhookResultSerializer, "Received. The provider must not send it again."),
        400: OpenApiResponse(ErrorSerializer, "INVALID_SIGNATURE or INVALID_WEBHOOK_BODY. Nothing is saved."),
        404: OpenApiResponse(ErrorSerializer, "UNKNOWN_TRANSACTION. Nothing is saved, so a later retry can succeed."),
    },
    examples=[
        OpenApiExample(
            "Paid",
            {
                "event_id": "evt_1c9d2f",
                "transaction_ref": TRANSACTION_REF,
                "outcome": "success",
                "amount": "522.00",
                "currency": "INR",
                "failure_reason": "",
            },
            request_only=True,
        ),
        OpenApiExample("First delivery", {"status": "processed"}, response_only=True, status_codes=["200"]),
        OpenApiExample("Repeat", {"status": "duplicate"}, response_only=True, status_codes=["200"]),
        OpenApiExample(
            "Wrong signature",
            {
                "error": {
                    "code": "INVALID_SIGNATURE",
                    "message": "The webhook signature is missing or wrong.",
                    "details": {},
                }
            },
            response_only=True,
            status_codes=["400"],
        ),
    ],
)

simulate_docs = extend_schema(
    summary="Play the payment provider (demo only)",
    description="Decides whether your own payment succeeds. Answers 404 if the simulator is switched off.",
    request=SimulateSerializer,
    responses={200: SimulateResultSerializer},
    examples=[OpenApiExample("Success", {"outcome": "success"}, request_only=True)],
)
