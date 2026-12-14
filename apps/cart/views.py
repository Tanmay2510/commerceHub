from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, status
from rest_framework.decorators import action
from rest_framework.filters import SearchFilter
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer
from rest_framework.views import APIView
from rest_framework.viewsets import GenericViewSet

from apps.accounts.models import User
from apps.cart import services
from apps.cart.models import Coupon
from apps.cart.serializers import (
    AddItemSerializer,
    AdminCouponSerializer,
    ApplyCouponSerializer,
    CartSerializer,
    ChangeQuantitySerializer,
)
from apps.core.permissions import IsAdminOrAbove, IsCustomer

# --- Customer. Every endpoint works on request.user's own cart and answers with the whole updated cart. ---


def cart_response(user: User, status_code: int = status.HTTP_200_OK) -> Response:
    return Response(CartSerializer(services.get_priced_cart(user)).data, status=status_code)


class CartView(APIView):
    permission_classes = [IsCustomer]

    @extend_schema(responses=CartSerializer)
    def get(self, request: Request) -> Response:
        return cart_response(request.user)

    @extend_schema(responses={200: CartSerializer})
    def delete(self, request: Request) -> Response:
        services.clear_cart(request.user)
        return cart_response(request.user)


class CartItemListView(APIView):
    """{"product_id": 12, "quantity": 2}"""

    permission_classes = [IsCustomer]

    @extend_schema(request=AddItemSerializer, responses={201: CartSerializer})
    def post(self, request: Request) -> Response:
        serializer = AddItemSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.add_item(request.user, **serializer.validated_data)
        return cart_response(request.user, status.HTTP_201_CREATED)


class CartItemDetailView(APIView):
    permission_classes = [IsCustomer]

    @extend_schema(request=ChangeQuantitySerializer, responses=CartSerializer)
    def patch(self, request: Request, item_id: int) -> Response:
        serializer = ChangeQuantitySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.change_quantity(request.user, item_id, **serializer.validated_data)
        return cart_response(request.user)

    @extend_schema(responses={200: CartSerializer})
    def delete(self, request: Request, item_id: int) -> Response:
        services.remove_item(request.user, item_id)
        return cart_response(request.user)


class CartCouponView(APIView):
    """{"code": "WELCOME10"}"""

    permission_classes = [IsCustomer]

    @extend_schema(request=ApplyCouponSerializer, responses={200: CartSerializer})
    def post(self, request: Request) -> Response:
        serializer = ApplyCouponSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.apply_coupon(request.user, **serializer.validated_data)
        return cart_response(request.user)

    @extend_schema(responses={200: CartSerializer})
    def delete(self, request: Request) -> Response:
        services.remove_coupon(request.user)
        return cart_response(request.user)


# --- Admin ---


class AdminCouponViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    GenericViewSet,
):
    """?search=welcome&is_active=true. There is no delete mixin, so DELETE is a 405: coupons are deactivated."""

    permission_classes = [IsAdminOrAbove]
    http_method_names = ["get", "post", "patch", "head", "options"]  # No PUT.
    serializer_class = AdminCouponSerializer
    queryset = Coupon.objects.order_by("-id")
    filter_backends = [SearchFilter, DjangoFilterBackend]
    search_fields = ["code"]
    filterset_fields = ["is_active", "discount_type"]

    def perform_create(self, serializer: BaseSerializer) -> None:
        serializer.instance = services.create_coupon(serializer.validated_data)

    def perform_update(self, serializer: BaseSerializer) -> None:
        serializer.instance = services.update_coupon(serializer.instance.pk, serializer.validated_data)

    @extend_schema(request=None)
    @action(detail=True, methods=["post"])
    def deactivate(self, request: Request, pk: str) -> Response:
        coupon = services.update_coupon(self.get_object().pk, {"is_active": False})
        return Response(self.get_serializer(coupon).data)

    @extend_schema(request=None)
    @action(detail=True, methods=["post"])
    def reactivate(self, request: Request, pk: str) -> Response:
        coupon = services.update_coupon(self.get_object().pk, {"is_active": True})
        return Response(self.get_serializer(coupon).data)
