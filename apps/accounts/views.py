from dataclasses import asdict

from django.db.models import QuerySet
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.filters import SearchFilter
from rest_framework.generics import ListAPIView
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import BaseSerializer
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework.viewsets import ModelViewSet

from apps.accounts import services
from apps.accounts.models import Address, User
from apps.accounts.serializers import (
    AddressSerializer,
    AdminUserSerializer,
    ChangePasswordSerializer,
    LoginSerializer,
    MessageSerializer,
    PasswordResetConfirmSerializer,
    PasswordResetSerializer,
    ProfileSerializer,
    RegisterSerializer,
    TokenPairSerializer,
    UserAccessSerializer,
)
from apps.core.permissions import IsAdminOrAbove, IsCustomer, IsOwner


class PublicAPIView(APIView):
    """No login needed. Tokens are not even read, so an expired one in the header cannot block a login.

    Each subclass sets `throttle_scope`, the name of its limit in settings. Like express-rate-limit: too many is a 429.
    """

    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]


class RegisterView(PublicAPIView):
    throttle_scope = "register"

    @extend_schema(request=RegisterSerializer, responses={201: ProfileSerializer})
    def post(self, request: Request) -> Response:
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = services.register_customer(**serializer.validated_data)
        return Response(ProfileSerializer(user).data, status=status.HTTP_201_CREATED)


class LoginView(PublicAPIView):
    throttle_scope = "login"

    @extend_schema(request=LoginSerializer, responses=TokenPairSerializer)
    def post(self, request: Request) -> Response:
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        tokens = services.login(**serializer.validated_data)
        return Response(asdict(tokens))


class PasswordResetView(PublicAPIView):
    throttle_scope = "password_reset"

    @extend_schema(request=PasswordResetSerializer, responses={200: MessageSerializer})
    def post(self, request: Request) -> Response:
        serializer = PasswordResetSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.request_password_reset(**serializer.validated_data)
        return Response({"message": "If an account exists for this email, reset instructions have been sent."})


class PasswordResetConfirmView(PublicAPIView):
    throttle_scope = "password_reset"  # One shared limit for both steps.

    @extend_schema(request=PasswordResetConfirmSerializer, responses={204: None})
    def post(self, request: Request) -> Response:
        serializer = PasswordResetConfirmSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.confirm_password_reset(**serializer.validated_data)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeView(APIView):
    """Always request.user, so there is no id in the URL to tamper with."""

    @extend_schema(responses=ProfileSerializer)
    def get(self, request: Request) -> Response:
        return Response(ProfileSerializer(request.user).data)

    @extend_schema(request=ProfileSerializer(partial=True), responses=ProfileSerializer)
    def patch(self, request: Request) -> Response:
        serializer = ProfileSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        user = services.update_profile(request.user, serializer.validated_data)
        return Response(ProfileSerializer(user).data)


class ChangePasswordView(APIView):
    @extend_schema(request=ChangePasswordSerializer, responses={204: None})
    def post(self, request: Request) -> Response:
        serializer = ChangePasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.change_password(request.user, **serializer.validated_data)
        return Response(status=status.HTTP_204_NO_CONTENT)


class AddressViewSet(ModelViewSet):
    serializer_class = AddressSerializer
    permission_classes = [IsCustomer, IsOwner]
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]  # No PUT.
    queryset = Address.objects.none()  # Only tells the API docs the type of {id}. The real one is below.

    def get_queryset(self) -> QuerySet[Address]:
        # Another customer's address is never loaded, so it is a 404 (D27).
        return Address.objects.filter(user=self.request.user).order_by("-is_default", "id")

    def perform_create(self, serializer: BaseSerializer) -> None:
        serializer.instance = services.create_address(self.request.user, serializer.validated_data)

    def perform_update(self, serializer: BaseSerializer) -> None:
        serializer.instance = services.update_address(serializer.instance, serializer.validated_data)


class AdminUserListView(ListAPIView):
    """?search=asha&role=CUSTOMER&is_active=true&page=2"""

    permission_classes = [IsAdminOrAbove]
    serializer_class = AdminUserSerializer
    queryset = User.objects.order_by("-id")
    filter_backends = [SearchFilter, DjangoFilterBackend]
    search_fields = ["email", "first_name", "last_name"]
    filterset_fields = ["role", "is_active"]


class AdminUserDetailView(APIView):
    permission_classes = [IsAdminOrAbove]

    @extend_schema(request=UserAccessSerializer(partial=True), responses=AdminUserSerializer)
    def patch(self, request: Request, user_id: int) -> Response:
        serializer = UserAccessSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        user = services.update_user_access(request.user, user_id, serializer.validated_data)
        return Response(AdminUserSerializer(user).data)
