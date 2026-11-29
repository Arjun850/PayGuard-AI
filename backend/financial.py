"""Shared deterministic financial calculation utilities."""

import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

PAISE = Decimal("0.01")
ZERO = Decimal("0")
HUNDRED = Decimal("100")


def to_decimal(value):
    """Convert numeric input without binary floating-point arithmetic."""

    if value is None or isinstance(value, bool):
        raise ValueError("Missing or invalid numeric value")

    if isinstance(value, str):
        value = value.strip()

        if value.startswith("₹"):
            value = value[1:].strip()

        if value.endswith("%"):
            value = value[:-1].strip()

        if "," in value:
            western = r"[+-]?\d{1,3}(,\d{3})+(\.\d+)?"
            indian = r"[+-]?\d{1,2}(,\d{2})*,\d{3}(\.\d+)?"

            if not (
                re.fullmatch(western, value)
                or re.fullmatch(indian, value)
            ):
                raise ValueError("Invalid numeric formatting")

            value = value.replace(",", "")

    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        raise ValueError("Invalid numeric value") from None

    if not number.is_finite():
        raise ValueError("Non-finite numeric value")

    return number


def round_money(value):
    """Round monetary values to two decimal places."""

    return to_decimal(value).quantize(
        PAISE,
        rounding=ROUND_HALF_UP
    )


def to_paise(value):
    """Convert rupees into integer paise."""

    return int(round_money(value) * HUNDRED)


def from_paise(value):
    """Convert integer paise into Decimal rupees."""

    number = to_decimal(value)

    if number != number.to_integral_value():
        raise ValueError("Paise must be an integer")

    return (number / HUNDRED).quantize(PAISE)


def has_excess_precision(value):
    """Identify monetary inputs with more than two decimal places."""

    number = to_decimal(value)
    return number.as_tuple().exponent < -2


def calculate_line_amount(quantity, unit_price):
    return round_money(
        to_decimal(quantity) * to_decimal(unit_price)
    )


def calculate_tax(amount, tax_rate):
    return round_money(
        to_decimal(amount) * to_decimal(tax_rate) / HUNDRED
    )


def absolute_difference(first, second):
    return abs(to_decimal(first) - to_decimal(second))
