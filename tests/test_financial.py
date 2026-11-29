from decimal import Decimal

import pytest

from backend.financial import (
    to_decimal,
    round_money,
    to_paise,
    from_paise,
    calculate_line_amount,
    calculate_tax,
    has_excess_precision,
    absolute_difference
)


def test_decimal_conversion():
    assert to_decimal("100.50") == Decimal("100.50")


def test_indian_number_format():
    assert to_decimal("1,00,000.50") == Decimal("100000.50")


def test_western_number_format():
    assert to_decimal("100,000.50") == Decimal("100000.50")


def test_percentage_conversion():
    assert to_decimal("18%") == Decimal("18")


def test_round_half_up():
    assert round_money("10.005") == Decimal("10.01")


def test_round_down():
    assert round_money("10.004") == Decimal("10.00")


def test_to_paise():
    assert to_paise("10.005") == 1001


def test_from_paise():
    assert from_paise(1001) == Decimal("10.01")


def test_fractional_paise_rejected():
    with pytest.raises(ValueError):
        from_paise("100.5")


def test_line_amount():
    assert calculate_line_amount(3, "99.99") == Decimal("299.97")


def test_tax_calculation():
    assert calculate_tax("299.97", 18) == Decimal("53.99")


def test_zero_tax():
    assert calculate_tax("1000", 0) == Decimal("0.00")


def test_excess_precision():
    assert has_excess_precision("10.005") is True


def test_valid_precision():
    assert has_excess_precision("10.05") is False


def test_exact_decimal_arithmetic():
    assert absolute_difference("0.3", "0.1") == Decimal("0.2")


@pytest.mark.parametrize(
    "value",
    [None, True, False, "NaN", "Infinity", "-Infinity", "abc", "1,2", ""]
)
def test_invalid_numeric_input(value):
    with pytest.raises(ValueError):
        to_decimal(value)
