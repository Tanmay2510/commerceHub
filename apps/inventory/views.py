from django.db.models import QuerySet
from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework.filters import SearchFilter
from rest_framework.generics import ListAPIView
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.permissions import IsAdminOrAbove
from apps.inventory import services
from apps.inventory.filters import InventoryFilter
from apps.inventory.models import InventoryItem, StockMovement
from apps.inventory.serializers import AdjustStockSerializer, InventoryItemSerializer, StockMovementSerializer


class InventoryListView(ListAPIView):
    """?low_stock=true&search=lamp&page=2"""

    permission_classes = [IsAdminOrAbove]
    serializer_class = InventoryItemSerializer
    queryset = InventoryItem.objects.select_related("product").order_by("product_id")
    filter_backends = [SearchFilter, DjangoFilterBackend]
    filterset_class = InventoryFilter
    search_fields = ["product__name", "product__sku"]


class StockMovementListView(ListAPIView):
    """Newest first. Read only: the ledger has no update or delete endpoint."""

    permission_classes = [IsAdminOrAbove]
    serializer_class = StockMovementSerializer

    def get_queryset(self) -> QuerySet[StockMovement]:
        item = get_object_or_404(InventoryItem, product_id=self.kwargs["product_id"])
        return item.movements.select_related("actor").order_by("-created_at", "-id")


class AdjustStockView(APIView):
    """{"delta": -3, "reason": "Damaged in storage"}"""

    permission_classes = [IsAdminOrAbove]

    @extend_schema(request=AdjustStockSerializer, responses={200: InventoryItemSerializer})
    def post(self, request: Request, product_id: int) -> Response:
        serializer = AdjustStockSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = services.adjust_stock(product_id, actor=request.user, **serializer.validated_data)
        return Response(InventoryItemSerializer(item).data)
