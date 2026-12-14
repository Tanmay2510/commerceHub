"""The order report as CSV, one line at a time, so memory use is the same for ten orders and for a million (D25)."""

import csv
from collections.abc import Iterator
from typing import Any

from django.db.models import QuerySet

from apps.core.dates import business_zone
from apps.orders.models import Order

ROWS_PER_FETCH = 2000
HEADER = [
    "Order number",
    "Placed at (India)",
    "Customer",
    "Status",
    "Subtotal",
    "Discount",
    "Tax",
    "Shipping",
    "Total",
    "Coupon",
]
# The last two are a tab and a carriage return: some spreadsheets skip them and then see the formula behind them.
FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")


class _Echo:
    """csv.writer wants a file to write to. This one hands each line straight back instead of storing it."""

    def write(self, line: str) -> str:
        return line


def order_csv_lines(orders: QuerySet[Order]) -> Iterator[str]:
    """A generator: it stops at every `yield` until the web server has sent the line and asks for the next one."""
    writer = csv.writer(_Echo())
    yield writer.writerow(HEADER)

    # values_list() loads only these columns. iterator() reads from a database cursor and keeps no row in memory.
    rows = orders.values_list(
        "order_number",
        "created_at",
        "user__email",
        "status",
        "subtotal",
        "discount_total",
        "tax_total",
        "shipping_total",
        "grand_total",
        "coupon_code",
    ).iterator(chunk_size=ROWS_PER_FETCH)
    for order_number, created_at, *rest in rows:
        placed_at = created_at.astimezone(business_zone()).strftime("%Y-%m-%d %H:%M")
        yield writer.writerow([safe_cell(value) for value in (order_number, placed_at, *rest)])


def safe_cell(value: Any) -> Any:
    """A spreadsheet runs text such as "=1+1" as a formula. A quote in front makes it plain text.

    Only text needs this. Numbers stay numbers, and "=1+1@example.com" is a valid email address.
    """
    if isinstance(value, str) and value.startswith(FORMULA_STARTS):
        return f"'{value}"
    return value
