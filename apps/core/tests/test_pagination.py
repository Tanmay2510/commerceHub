import pytest
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory

from apps.core.pagination import DefaultPagination


@pytest.mark.parametrize(
    ("query", "expected_size"),
    [({}, 20), ({"page_size": 50}, 50), ({"page_size": 500}, 100)],
)
def test_page_size_defaults_to_20_and_is_capped_at_100(query: dict[str, int], expected_size: int) -> None:
    request = Request(APIRequestFactory().get("/", query))

    page = DefaultPagination().paginate_queryset(range(200), request)

    assert len(page) == expected_size
