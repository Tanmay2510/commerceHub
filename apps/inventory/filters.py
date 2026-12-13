from django.db.models import F, QuerySet
from django_filters import rest_framework as filters

from apps.inventory.models import InventoryItem, available_expression


class InventoryFilter(filters.FilterSet):
    """?low_stock=true"""

    low_stock = filters.BooleanFilter(method="filter_low_stock")

    def filter_low_stock(self, items: QuerySet[InventoryItem], name: str, value: bool) -> QuerySet[InventoryItem]:
        """Low means available <= the product's own threshold (A14)."""
        # alias() is annotate() for a value that is only needed in the filter.
        items = items.alias(available_now=available_expression())
        if value:
            return items.filter(available_now__lte=F("low_stock_threshold"))
        return items.filter(available_now__gt=F("low_stock_threshold"))
