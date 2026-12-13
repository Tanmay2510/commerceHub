from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db.models import QuerySet
from django_filters import rest_framework as filters

from apps.orders.models import Order


class AdminOrderFilter(filters.FilterSet):
    """?status=PENDING&date_from=2026-12-01&date_to=2026-12-31

    Both dates are included. They are days in India, like the report dates (A29), while timestamps are stored in UTC.
    """

    date_from = filters.DateFilter(method="filter_date_from")
    date_to = filters.DateFilter(method="filter_date_to")

    class Meta:
        model = Order
        fields = ["status"]

    def filter_date_from(self, orders: QuerySet[Order], name: str, day: date) -> QuerySet[Order]:
        return orders.filter(created_at__gte=_business_time(day, time.min))

    def filter_date_to(self, orders: QuerySet[Order], name: str, day: date) -> QuerySet[Order]:
        return orders.filter(created_at__lte=_business_time(day, time.max))


def _business_time(day: date, at: time) -> datetime:
    return datetime.combine(day, at, tzinfo=ZoneInfo(settings.BUSINESS_TIME_ZONE))
