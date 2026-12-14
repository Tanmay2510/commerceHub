"""What every endpoint has in common in the OpenAPI documentation. Connected in config/settings/base.py."""

from typing import Any

from drf_spectacular.openapi import AutoSchema
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter
from rest_framework import serializers

IDEMPOTENCY_KEY = OpenApiParameter(
    "Idempotency-Key",
    OpenApiTypes.STR,
    OpenApiParameter.HEADER,
    required=True,
    description=(
        "Any unique text of 8 to 64 characters, such as a UUID. Make a new one for each new purchase, and send the same one "
        "when you repeat a request whose answer got lost. The repeat returns the first result with status 200."
    ),
)


class ErrorBodySerializer(serializers.Serializer):
    code = serializers.CharField(help_text="For programs, for example INSUFFICIENT_STOCK.")
    message = serializers.CharField(help_text="For people.")
    details = serializers.DictField(help_text="For example the invalid fields. Empty if there is nothing to add.")


class ErrorSerializer(serializers.Serializer):
    """Documentation only. The real errors are built in error_handler.py."""

    error = ErrorBodySerializer()


class TaggedAutoSchema(AutoSchema):
    """Groups the endpoints by the first part of their path: "orders", or "admin: orders" under /api/admin/."""

    def get_tags(self) -> list[str]:
        parts = self.path.removeprefix("/api").strip("/").split("/")
        return [f"admin: {parts[1]}" if parts[0] == "admin" else parts[0]]


def add_error_response(result: dict[str, Any], **kwargs: Any) -> dict[str, Any]:
    """Runs on the finished document. Adds the error format to every endpoint, so no view has to repeat it."""
    for operations in result["paths"].values():
        for operation in operations.values():
            operation["responses"]["default"] = {
                "description": "Every error has this format.",
                "content": {"application/json": {"schema": {"$ref": "#/components/schemas/Error"}}},
            }
    return result
