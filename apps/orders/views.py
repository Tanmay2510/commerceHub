from django.db.models import QuerySet
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import status
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer
from rest_framework.views import APIView
from rest_framework.viewsets import ReadOnlyModelViewSet

from apps.core.idempotency import get_idempotency_key
from apps.core.permissions import IsCustomer, IsOwner
from apps.orders import services
from apps.orders.models import Order
from apps.orders.serializers import CheckoutSerializer, OrderDetailSerializer, OrderSummarySerializer


class CheckoutView(APIView):
    """{"shipping_address_id": 3}, plus an Idempotency-Key header. 201 for a new order, 200 for a repeat."""

    permission_classes = [IsCustomer]

    def post(self, request: Request) -> Response:
        key = get_idempotency_key(request)
        serializer = CheckoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order, created = services.checkout(request.user, key, **serializer.validated_data)
        return Response(
            OrderDetailSerializer(order).data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK
        )


class OrderViewSet(ReadOnlyModelViewSet):
    """?status=PENDING&page=2"""

    permission_classes = [IsCustomer, IsOwner]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["status"]

    def get_queryset(self) -> QuerySet[Order]:
        orders = Order.objects.filter(user=self.request.user).order_by("-created_at", "-id")
        if self.action == "retrieve":
            orders = orders.prefetch_related("items", "history")
        return orders

    def get_serializer_class(self) -> type[BaseSerializer]:
        return OrderDetailSerializer if self.action == "retrieve" else OrderSummarySerializer
