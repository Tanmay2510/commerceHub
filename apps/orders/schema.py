"""The documentation of checkout, kept out of views.py because the examples are long."""

from drf_spectacular.utils import OpenApiExample, OpenApiResponse, extend_schema

from apps.core.schema import IDEMPOTENCY_KEY, ErrorSerializer
from apps.orders.serializers import CheckoutSerializer, OrderDetailSerializer

ADDRESS_EXAMPLE = {
    "label": "Home",
    "line1": "12 MG Road",
    "line2": "",
    "city": "Pune",
    "state": "Maharashtra",
    "postal_code": "411001",
    "country": "India",
    "phone": "+91 98765 43210",
}

ORDER_EXAMPLE = {
    "id": 12,
    "order_number": "CH-20261214-V77JWW",
    "status": "PENDING",
    "items": [
        {
            "product_id": 50,
            "product_name": "Table Lamp",
            "sku": "LAMP-1",
            "unit_price": "200.00",
            "quantity": 2,
            "line_total": "400.00",
        }
    ],
    "subtotal": "400.00",
    "discount_total": "0.00",
    "tax_total": "72.00",
    "shipping_total": "50.00",
    "grand_total": "522.00",
    "coupon_code": "",
    "shipping_address": ADDRESS_EXAMPLE,
    "billing_address": ADDRESS_EXAMPLE,
    "history": [
        {"from_status": "", "to_status": "PENDING", "reason": "Order placed", "created_at": "2026-12-14T09:30:00Z"}
    ],
    "created_at": "2026-12-14T09:30:00Z",
}

checkout_docs = extend_schema(
    summary="Turn the cart into an order",
    description=(
        "Reserves the stock and empties the cart. "
        "The server calculates every price: a price or total in the request is ignored."
    ),
    parameters=[IDEMPOTENCY_KEY],
    request=CheckoutSerializer,
    responses={
        201: OrderDetailSerializer,
        200: OpenApiResponse(OrderDetailSerializer, "A repeat with the same key. The first order is returned."),
        400: OpenApiResponse(ErrorSerializer, "Missing key (IDEMPOTENCY_KEY_INVALID) or EMPTY_CART."),
        404: OpenApiResponse(ErrorSerializer, "ADDRESS_NOT_FOUND"),
        409: OpenApiResponse(ErrorSerializer, "INSUFFICIENT_STOCK or ITEMS_UNAVAILABLE, or the coupon is no longer valid."),
        422: OpenApiResponse(ErrorSerializer, "IDEMPOTENCY_KEY_REUSED: the key belongs to a different request."),
    },
    examples=[
        OpenApiExample("Same address for the bill", {"shipping_address_id": 3}, request_only=True),
        OpenApiExample("Order", ORDER_EXAMPLE, response_only=True, status_codes=["200", "201"]),
        OpenApiExample(
            "Key used for another request",
            {
                "error": {
                    "code": "IDEMPOTENCY_KEY_REUSED",
                    "message": "This Idempotency-Key was already used for a different request.",
                    "details": {},
                }
            },
            response_only=True,
            status_codes=["422"],
        ),
    ],
)
