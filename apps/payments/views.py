from django.conf import settings
from django.db.models import QuerySet
from django.http import Http404
from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import action
from rest_framework.filters import SearchFilter
from rest_framework.mixins import ListModelMixin
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.viewsets import GenericViewSet, ReadOnlyModelViewSet

from apps.catalog.filters import StableOrderingFilter
from apps.core.idempotency import get_idempotency_key
from apps.core.permissions import IsAdminOrAbove, IsCustomer
from apps.payments import gateway, services
from apps.payments.models import Payment
from apps.payments.schema import payment_docs, simulate_docs, webhook_docs
from apps.payments.serializers import (
    AdminPaymentSerializer,
    InitiatePaymentSerializer,
    PaymentSerializer,
    RefundSerializer,
    SimulateSerializer,
)


class PaymentViewSet(ReadOnlyModelViewSet):
    """?status=SUCCEEDED&page=2"""

    permission_classes = [IsCustomer]
    serializer_class = PaymentSerializer
    queryset = Payment.objects.none()  # Only tells the API docs the type of {id}. The real one is below.
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["status"]

    def get_queryset(self) -> QuerySet[Payment]:
        # Only the customer's own payments, so another one is a 404 (D27).
        return Payment.objects.filter(order__user=self.request.user).select_related("order").order_by("-id")

    @payment_docs
    def create(self, request: Request) -> Response:
        """{"order_id": 12}, plus an Idempotency-Key header. 201 for a new payment, 200 for a repeat."""
        key = get_idempotency_key(request)
        serializer = InitiatePaymentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment, created = services.initiate_payment(request.user, idempotency_key=key, **serializer.validated_data)
        return Response(
            PaymentSerializer(payment).data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK
        )


class WebhookView(APIView):
    """Called by the payment provider, not by a user. The signature takes the place of a login."""

    authentication_classes = []
    permission_classes = [AllowAny]

    @webhook_docs
    def post(self, request: Request) -> Response:
        # request.body is the exact bytes that were signed. request.data would be parsed already.
        result = services.handle_webhook(request.body, request.headers.get("X-Signature", ""))
        return Response({"status": result})


class SimulateView(APIView):
    """{"outcome": "success"}. Demo only: plays the provider and sends a signed event to the webhook handler (D20)."""

    permission_classes = [IsCustomer]

    @simulate_docs
    def post(self, request: Request, transaction_ref: str) -> Response:
        if not settings.ENABLE_PAYMENT_SIMULATOR:
            raise Http404
        payment = get_object_or_404(Payment, transaction_ref=transaction_ref, order__user=request.user)
        serializer = SimulateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        raw_body = gateway.build_event(payment, serializer.validated_data["outcome"])
        result = services.handle_webhook(raw_body, gateway.sign(raw_body))
        payment.refresh_from_db()
        return Response({"webhook_status": result, "payment": PaymentSerializer(payment).data})


# --- Admin ---


class AdminPaymentViewSet(ListModelMixin, GenericViewSet):
    """?search=asha@example.com&status=SUCCEEDED&refund_status=REFUND_PENDING&ordering=-amount&page=2"""

    permission_classes = [IsAdminOrAbove]
    serializer_class = AdminPaymentSerializer
    queryset = Payment.objects.select_related("order__user")
    filter_backends = [SearchFilter, DjangoFilterBackend, StableOrderingFilter]
    filterset_fields = ["status", "refund_status"]
    search_fields = ["transaction_ref", "order__order_number", "order__user__email"]
    ordering_fields = ["created_at", "amount"]
    ordering = ["-created_at"]

    @extend_schema(request=RefundSerializer, responses={200: AdminPaymentSerializer})
    @action(detail=True, methods=["post"])
    def refund(self, request: Request, pk: str) -> Response:
        """{"reason": "Arrived broken"}"""
        payment = self.get_object()
        serializer = RefundSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        payment = services.refund_by_admin(payment, request.user, **serializer.validated_data)
        return Response(AdminPaymentSerializer(payment).data)
