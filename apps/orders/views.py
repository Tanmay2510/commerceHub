from django.db.models import QuerySet
from django.http import StreamingHttpResponse
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.filters import SearchFilter
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer
from rest_framework.views import APIView
from rest_framework.viewsets import ReadOnlyModelViewSet

from apps.catalog.filters import StableOrderingFilter
from apps.core.dates import business_today
from apps.core.idempotency import get_idempotency_key
from apps.core.permissions import IsAdminOrAbove, IsCustomer, IsOwner
from apps.orders import services, state_machine
from apps.orders.export import order_csv_lines
from apps.orders.filters import AdminOrderFilter
from apps.orders.models import Order, OrderStatus
from apps.orders.schema import checkout_docs
from apps.orders.serializers import (
    AdminOrderDetailSerializer,
    AdminOrderSummarySerializer,
    AdminTransitionSerializer,
    CancelOrderSerializer,
    CheckoutSerializer,
    OrderDetailSerializer,
    OrderSummarySerializer,
)


class CheckoutView(APIView):
    """{"shipping_address_id": 3}, plus an Idempotency-Key header. 201 for a new order, 200 for a repeat."""

    permission_classes = [IsCustomer]

    @checkout_docs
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
    queryset = Order.objects.none()  # Only tells the API docs the type of {id}. The real one is below.
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["status"]

    def get_queryset(self) -> QuerySet[Order]:
        orders = Order.objects.filter(user=self.request.user).order_by("-created_at", "-id")
        if self.action == "retrieve":
            orders = orders.prefetch_related("items", "history")
        return orders

    def get_serializer_class(self) -> type[BaseSerializer]:
        return OrderDetailSerializer if self.action == "retrieve" else OrderSummarySerializer

    @extend_schema(request=CancelOrderSerializer, responses={200: OrderDetailSerializer})
    @action(detail=True, methods=["post"])
    def cancel(self, request: Request, pk: str) -> Response:
        """{"reason": "Ordered by mistake"}"""
        order = self.get_object()  # Only finds the customer's own orders, so another one is a 404 (D27).
        serializer = CancelOrderSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = state_machine.transition(order, OrderStatus.CANCELLED, request.user, **serializer.validated_data)
        return Response(OrderDetailSerializer(order).data)


# --- Admin ---


class AdminOrderViewSet(ReadOnlyModelViewSet):
    """?search=asha@example.com&status=PENDING&date_from=2026-12-01&date_to=2026-12-31&ordering=-grand_total&page=2"""

    permission_classes = [IsAdminOrAbove]
    filter_backends = [SearchFilter, DjangoFilterBackend, StableOrderingFilter]
    filterset_class = AdminOrderFilter
    search_fields = ["order_number", "user__email"]
    ordering_fields = ["created_at", "grand_total"]
    ordering = ["-created_at"]

    def get_queryset(self) -> QuerySet[Order]:
        orders = Order.objects.select_related("user")
        if self.action == "retrieve":
            orders = orders.prefetch_related("items", "history__actor")
        return orders

    def get_serializer_class(self) -> type[BaseSerializer]:
        return AdminOrderDetailSerializer if self.action == "retrieve" else AdminOrderSummarySerializer

    @extend_schema(responses={(200, "text/csv"): OpenApiTypes.STR})
    @action(detail=False)
    def export(self, request: Request) -> StreamingHttpResponse:
        """The same search, filters and ordering as the list, as a CSV file with every matching order."""
        orders = self.filter_queryset(self.get_queryset())
        return StreamingHttpResponse(
            order_csv_lines(orders),
            content_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="orders-{business_today()}.csv"'},
        )

    @extend_schema(request=AdminTransitionSerializer, responses={200: AdminOrderDetailSerializer})
    @action(detail=True, methods=["post"])
    def transition(self, request: Request, pk: str) -> Response:
        """{"to_status": "SHIPPED", "reason": "Handed to the courier"}"""
        order = self.get_object()
        serializer = AdminTransitionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        order = state_machine.transition(order, actor=request.user, **serializer.validated_data)
        return Response(AdminOrderDetailSerializer(order).data)
