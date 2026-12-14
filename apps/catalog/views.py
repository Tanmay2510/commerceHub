from django.db.models import Prefetch, QuerySet
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status
from rest_framework.decorators import action
from rest_framework.filters import SearchFilter
from rest_framework.generics import ListAPIView
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer
from rest_framework.viewsets import GenericViewSet, ReadOnlyModelViewSet

from apps.catalog import services
from apps.catalog.filters import AdminProductFilter, ProductFilter, StableOrderingFilter
from apps.catalog.models import Category, Product, ProductImage
from apps.catalog.serializers import (
    AdminCategorySerializer,
    AdminProductSerializer,
    CategoryTreeSerializer,
    ProductImageSerializer,
    ProductSerializer,
)
from apps.core.permissions import IsAdminOrAbove
from apps.inventory.models import available_expression

# --- Public ---


class CategoryTreeView(ListAPIView):
    """Active categories with their active subcategories. Not paginated: a menu needs all of them."""

    authentication_classes = []  # Tokens are not read, so an expired one cannot block browsing.
    permission_classes = [AllowAny]
    serializer_class = CategoryTreeSerializer
    pagination_class = None

    def get_queryset(self) -> QuerySet[Category]:
        active = Category.objects.filter(is_active=True).order_by("name", "id")
        return active.filter(parent=None).prefetch_related(Prefetch("children", queryset=active))


class ProductViewSet(ReadOnlyModelViewSet):
    """?search=lamp&category=3&min_price=100&max_price=500&ordering=-price&page=2"""

    authentication_classes = []
    permission_classes = [AllowAny]
    serializer_class = ProductSerializer
    # select_related is a JOIN. `available` is one more JOIN in the same query, so the stock row itself is not loaded.
    queryset = (
        Product.objects.visible().select_related("category").annotate(available=available_expression("inventory__"))
    )
    filter_backends = [SearchFilter, DjangoFilterBackend, StableOrderingFilter]
    filterset_class = ProductFilter
    search_fields = ["name", "sku", "description"]
    ordering_fields = ["price", "name", "created_at"]
    ordering = ["-created_at"]

    def get_queryset(self) -> QuerySet[Product]:
        """One extra query for the images of all products on the page. The list gets only the first image of each."""
        images = ProductImage.objects.order_by("product_id", "position", "id")
        if self.action == "list":
            images = images.distinct("product_id")  # DISTINCT ON: the first row of each product in the order above.
        return super().get_queryset().prefetch_related(Prefetch("images", queryset=images))


# --- Admin ---


class CatalogAdminViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    GenericViewSet,
):
    """Shared by categories and products. There is no delete mixin, so DELETE is a 405 (D7)."""

    permission_classes = [IsAdminOrAbove]
    http_method_names = ["get", "post", "patch", "head", "options"]  # No PUT.


class AdminCategoryViewSet(CatalogAdminViewSet):
    """?search=phone&parent=1&is_active=false"""

    serializer_class = AdminCategorySerializer
    queryset = Category.objects.order_by("name", "id")
    filter_backends = [SearchFilter, DjangoFilterBackend]
    search_fields = ["name", "slug"]
    filterset_fields = ["parent", "is_active"]

    def perform_create(self, serializer: BaseSerializer) -> None:
        serializer.instance = services.create_category(serializer.validated_data)

    def perform_update(self, serializer: BaseSerializer) -> None:
        serializer.instance = services.update_category(serializer.instance, serializer.validated_data)

    @extend_schema(request=None)
    @action(detail=True, methods=["post"])
    def deactivate(self, request: Request, pk: str) -> Response:
        category = services.set_category_active(self.get_object(), False)
        return Response(self.get_serializer(category).data)

    @extend_schema(request=None)
    @action(detail=True, methods=["post"])
    def reactivate(self, request: Request, pk: str) -> Response:
        category = services.set_category_active(self.get_object(), True)
        return Response(self.get_serializer(category).data)


class AdminProductViewSet(CatalogAdminViewSet):
    """Same search, filters and ordering as the public list, plus ?is_active=false"""

    serializer_class = AdminProductSerializer
    queryset = Product.objects.select_related("category").prefetch_related("images")
    filter_backends = ProductViewSet.filter_backends
    filterset_class = AdminProductFilter
    search_fields = ProductViewSet.search_fields
    ordering_fields = ProductViewSet.ordering_fields
    ordering = ProductViewSet.ordering

    def perform_create(self, serializer: BaseSerializer) -> None:
        serializer.instance = services.create_product(serializer.validated_data)

    def perform_update(self, serializer: BaseSerializer) -> None:
        serializer.instance = services.update_product(serializer.instance, serializer.validated_data)

    @extend_schema(request=None)
    @action(detail=True, methods=["post"])
    def deactivate(self, request: Request, pk: str) -> Response:
        product = services.set_product_active(self.get_object(), False)
        return Response(self.get_serializer(product).data)

    @extend_schema(request=None)
    @action(detail=True, methods=["post"])
    def reactivate(self, request: Request, pk: str) -> Response:
        product = services.set_product_active(self.get_object(), True)
        return Response(self.get_serializer(product).data)

    @action(detail=True, methods=["post"], parser_classes=[MultiPartParser], serializer_class=ProductImageSerializer)
    def images(self, request: Request, pk: str) -> Response:
        """Multipart form with `image`, and optionally `alt_text` and `position`."""
        product = self.get_object()
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        image = services.add_product_image(product, serializer.validated_data)
        return Response(self.get_serializer(image).data, status=status.HTTP_201_CREATED)
