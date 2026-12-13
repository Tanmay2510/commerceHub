from django.db.models import Q, QuerySet
from django_filters import rest_framework as filters
from rest_framework.filters import OrderingFilter
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.catalog.models import Category, Product


class ProductFilter(filters.FilterSet):
    """?category=3&min_price=100&max_price=500"""

    category = filters.ModelChoiceFilter(queryset=Category.objects.all(), method="filter_category")
    min_price = filters.NumberFilter(field_name="price", lookup_expr="gte")
    max_price = filters.NumberFilter(field_name="price", lookup_expr="lte")

    def filter_category(self, products: QuerySet[Product], name: str, category: Category) -> QuerySet[Product]:
        """The category itself and its subcategories. Two levels is the maximum, so one step down is enough."""
        return products.filter(Q(category=category) | Q(category__parent=category))


class AdminProductFilter(ProductFilter):
    is_active = filters.BooleanFilter()


class StableOrderingFilter(OrderingFilter):
    """?ordering=-price. Adds the id as a tie-breaker.

    Without it, rows with the same price have no fixed order, and one could appear on two pages or on none.
    """

    def get_ordering(self, request: Request, queryset: QuerySet, view: APIView) -> list[str]:
        return [*super().get_ordering(request, queryset, view), "-id"]
