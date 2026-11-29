"""Deterministic arithmetic tolerance policy."""

from backend.config import (
    FINANCIAL_AUTO_PASS_PAISE,
    FINANCIAL_WARNING_PAISE,
    FINANCIAL_REVIEW_PAISE
)

from backend.financial import to_decimal, to_paise


def classify_difference(difference):
    """Classify an absolute financial discrepancy."""

    difference = abs(to_decimal(difference))
    paise = to_paise(difference)

    if paise <= FINANCIAL_AUTO_PASS_PAISE:
        status = "PASS"

    elif paise <= FINANCIAL_WARNING_PAISE:
        status = "WARNING"

    elif paise <= FINANCIAL_REVIEW_PAISE:
        status = "MANUAL_REVIEW"

    else:
        status = "ON_HOLD"

    return {
        "difference_paise": paise,
        "difference_rupees": str(difference),
        "status": status,
        "policy": "ARITHMETIC_TOLERANCE",
        "thresholds_paise": {
            "auto_pass": FINANCIAL_AUTO_PASS_PAISE,
            "warning": FINANCIAL_WARNING_PAISE,
            "review": FINANCIAL_REVIEW_PAISE
        }
    }


def evaluate_invoice_tolerance(
    line_differences,
    header_difference
):
    """Prevent small line discrepancies from accumulating unnoticed."""

    differences = [
        abs(to_decimal(value))
        for value in line_differences
    ]

    cumulative_difference = sum(
        differences,
        to_decimal(0)
    )

    header_difference = abs(
        to_decimal(header_difference)
    )

    effective_difference = max(
        cumulative_difference,
        header_difference
    )

    result = classify_difference(effective_difference)

    result.update({
        "line_count": len(differences),
        "cumulative_line_difference_paise":
            to_paise(cumulative_difference),
        "header_difference_paise":
            to_paise(header_difference),
        "maximum_line_difference_paise":
            to_paise(max(differences, default=to_decimal(0)))
    })

    return result
