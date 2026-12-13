from decimal import ROUND_HALF_UP, Decimal


def round_money(amount: Decimal) -> Decimal:
    """Two decimals, and exactly half a paisa goes up. Python's own round() would send 0.125 to 0.12."""
    return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
