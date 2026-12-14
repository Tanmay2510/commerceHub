from collections.abc import Callable, Iterable
from datetime import date, timedelta
from typing import Any

from django.shortcuts import get_object_or_404
from drf_spectacular.utils import OpenApiParameter, extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.generics import GenericAPIView
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import Serializer
from rest_framework.views import APIView

from apps.accounts.models import Role, User
from apps.core.dates import business_today
from apps.core.permissions import IsAdminOrAbove
from apps.reports import services
from apps.reports.serializers import (
    BestSellerSerializer,
    CustomerPurchasesSerializer,
    CustomerSerializer,
    CustomerTotalsSerializer,
    DailySalesSerializer,
    DashboardSerializer,
    DateRangeSerializer,
    MonthlyRevenueSerializer,
    PurchaseSerializer,
    StatusCountSerializer,
    TopCategorySerializer,
    TopListSerializer,
)


class DashboardView(APIView):
    permission_classes = [IsAdminOrAbove]

    @extend_schema(responses=DashboardSerializer)
    def get(self, request: Request) -> Response:
        dashboard = {
            "totals": services.dashboard_totals(),
            "low_stock": services.low_stock_items()[: services.DASHBOARD_ROWS],
            "recent_orders": services.recent_orders(),
            "recent_payments": services.recent_payments(),
        }
        return Response(DashboardSerializer(dashboard).data)


def report_docs(name: str, row_serializer: type[Serializer], query: type[Serializer] = DateRangeSerializer) -> Callable:
    """A decorator that documents one report: its query parameters, and the answer built in ReportView.get()."""
    answer = inline_serializer(
        name,
        {
            "date_from": serializers.DateField(allow_null=True),
            "date_to": serializers.DateField(allow_null=True),
            "results": row_serializer(many=True),
        },
    )
    return extend_schema(parameters=[query], responses=answer)


class ReportView(APIView):
    """What the reports have in common. A report says which rows it wants and how they look."""

    permission_classes = [IsAdminOrAbove]
    query_serializer: type[Serializer] = DateRangeSerializer
    row_serializer: type[Serializer]

    def default_date_from(self) -> date | None:
        """Used when the client sends no date_from. None means since the beginning."""
        return None

    def get_rows(self, **params: Any) -> Iterable[dict[str, Any]]:
        raise NotImplementedError

    def get(self, request: Request) -> Response:
        query = self.query_serializer(data={"date_from": self.default_date_from(), **request.query_params.dict()})
        query.is_valid(raise_exception=True)
        params = query.validated_data
        return Response(
            {
                "date_from": params["date_from"],  # Sent back, so the client can see which default was used.
                "date_to": params["date_to"],
                "results": self.row_serializer(self.get_rows(**params), many=True).data,
            }
        )


@report_docs("DailySalesReport", DailySalesSerializer)
class DailySalesView(ReportView):
    """?date_from=2026-12-01&date_to=2026-12-31. The last 30 days unless told otherwise."""

    row_serializer = DailySalesSerializer

    def default_date_from(self) -> date:
        return business_today() - timedelta(days=29)

    def get_rows(self, **params: Any) -> Iterable[dict[str, Any]]:
        return services.daily_sales(**params)


@report_docs("MonthlyRevenueReport", MonthlyRevenueSerializer)
class MonthlyRevenueView(ReportView):
    """?date_from=2026-01-01&date_to=2026-12-31. Starts in the same month of last year unless told otherwise."""

    row_serializer = MonthlyRevenueSerializer

    def default_date_from(self) -> date:
        return (business_today() - timedelta(days=365)).replace(day=1)

    def get_rows(self, **params: Any) -> Iterable[dict[str, Any]]:
        return services.monthly_revenue(**params)


@report_docs("BestSellersReport", BestSellerSerializer, TopListSerializer)
class BestSellersView(ReportView):
    """?limit=10&date_from=2026-12-01. Most units first."""

    query_serializer = TopListSerializer
    row_serializer = BestSellerSerializer

    def get_rows(self, **params: Any) -> Iterable[dict[str, Any]]:
        return services.best_sellers(**params)


@report_docs("TopCategoriesReport", TopCategorySerializer, TopListSerializer)
class TopCategoriesView(ReportView):
    """?limit=10&date_from=2026-12-01. Highest sales first."""

    query_serializer = TopListSerializer
    row_serializer = TopCategorySerializer

    def get_rows(self, **params: Any) -> Iterable[dict[str, Any]]:
        return services.top_categories(**params)


@report_docs("OrderStatusReport", StatusCountSerializer)
class OrderStatusView(ReportView):
    """?date_from=2026-12-01. All orders, paid or not."""

    row_serializer = StatusCountSerializer

    def get_rows(self, **params: Any) -> Iterable[dict[str, Any]]:
        return services.order_status_distribution(**params)


class CustomerPurchasesView(GenericAPIView):
    """?page=2&date_from=2026-12-01. GenericAPIView supplies the pagination methods."""

    permission_classes = [IsAdminOrAbove]

    @extend_schema(
        parameters=[DateRangeSerializer, OpenApiParameter("page", int), OpenApiParameter("page_size", int)],
        responses=CustomerPurchasesSerializer,
    )
    def get(self, request: Request, user_id: int) -> Response:
        customer = get_object_or_404(User, pk=user_id, role=Role.CUSTOMER)
        query = DateRangeSerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        params = query.validated_data

        page = self.paginate_queryset(services.customer_orders(customer, **params))
        return Response(
            {
                "customer": CustomerSerializer(customer).data,
                "totals": CustomerTotalsSerializer(services.customer_totals(customer, **params)).data,
                "orders": self.get_paginated_response(PurchaseSerializer(page, many=True).data).data,
            }
        )
