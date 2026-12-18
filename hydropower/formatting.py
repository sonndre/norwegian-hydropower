"""Format Norwegian currency from the integer ticks shared by the NO3 reports."""

from decimal import Decimal

from .forecast import TICKS


def nok(v):
    return f"{Decimal(v) / TICKS:,.2f}".replace("-", "−")
