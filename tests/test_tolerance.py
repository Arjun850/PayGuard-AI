import pytest

from backend.tolerance import (
    classify_difference,
    evaluate_invoice_tolerance
)


@pytest.mark.parametrize(
    "difference, expected",
    [
        ("0.00", "PASS"),
        ("0.01", "PASS"),
        ("0.05", "PASS"),
        ("0.06", "WARNING"),
        ("0.50", "WARNING"),
        ("1.00", "WARNING"),
        ("1.01", "MANUAL_REVIEW"),
        ("5.00", "MANUAL_REVIEW"),
        ("5.01", "ON_HOLD"),
        ("100.00", "ON_HOLD"),
        ("-5.01", "ON_HOLD")
    ]
)
def test_tolerance_boundaries(difference, expected):
    result = classify_difference(difference)
    assert result["status"] == expected


def test_cumulative_small_discrepancies():
    result = evaluate_invoice_tolerance(
        ["0.04"] * 30,
        "0.00"
    )

    assert result["status"] == "MANUAL_REVIEW"
    assert result["difference_paise"] == 120


def test_positive_negative_differences_do_not_cancel():
    result = evaluate_invoice_tolerance(
        ["0.60", "-0.60"],
        "0.00"
    )

    assert result["status"] == "MANUAL_REVIEW"
    assert result["difference_paise"] == 120


def test_header_difference_takes_precedence():
    result = evaluate_invoice_tolerance(
        ["0.01", "0.02"],
        "6.00"
    )

    assert result["status"] == "ON_HOLD"
    assert result["difference_paise"] == 600


def test_cumulative_difference_takes_precedence():
    result = evaluate_invoice_tolerance(
        ["3.00", "3.00"],
        "0.01"
    )

    assert result["status"] == "ON_HOLD"
    assert result["difference_paise"] == 600


def test_no_discrepancies():
    result = evaluate_invoice_tolerance(
        ["0.00", "0.00"],
        "0.00"
    )

    assert result["status"] == "PASS"


def test_empty_line_differences():
    result = evaluate_invoice_tolerance([], "0.00")
    assert result["status"] == "PASS"


def test_tolerance_evidence():
    result = evaluate_invoice_tolerance(
        ["0.10", "0.20"],
        "0.15"
    )

    assert result["line_count"] == 2
    assert result["cumulative_line_difference_paise"] == 30
    assert result["header_difference_paise"] == 15
    assert result["maximum_line_difference_paise"] == 20
    assert result["difference_paise"] == 30
