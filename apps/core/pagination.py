from rest_framework.pagination import PageNumberPagination


class DefaultPagination(PageNumberPagination):
    """?page=2&page_size=50. A page_size above the maximum is reduced to 100."""

    page_size = 20
    page_size_query_param = "page_size"
    max_page_size = 100
