"""Deterministic invoice financial validation."""

import json
from datetime import date
from decimal import DecimalException

from backend.financial import (
    ZERO,
    to_decimal,
    to_paise,
    round_money,
    calculate_line_amount,
    calculate_tax,
    has_excess_precision
)

from backend.tolerance import evaluate_invoice_tolerance
from backend.config import FINANCIAL_REVIEW_PAISE


def validate_invoice(invoice):

    errors = []
    warnings = []
    line_evidence = []
    line_differences = []
    precision_issues = []

    required_fields = [
        "invoice_number",
        "invoice_date",
        "vendor_name",
        "currency",
        "subtotal",
        "tax_amount",
        "total_amount"
    ]

    for field in required_fields:
        if invoice.get(field) in (None, ""):
            errors.append(f"Missing required field: {field}")

    if not invoice.get("po_number"):
        warnings.append("Purchase order number is missing.")

    if not invoice.get("bank_account"):
        warnings.append("Bank account details are missing.")

    if not invoice.get("vendor_gstin"):
        warnings.append("Vendor GSTIN is missing.")

    try:
        invoice_date = date.fromisoformat(
            invoice.get("invoice_date", "")
        )

        if invoice_date > date.today():
            errors.append("Invoice date is in the future.")

    except (ValueError, TypeError):
        errors.append("Invalid invoice date.")

    def monetary_value(value, field):
        number = to_decimal(value)

        if has_excess_precision(number):
            precision_issues.append(field)

        return round_money(number)

    items = invoice.get("items")

    calculated_subtotal = ZERO
    calculated_tax = ZERO

    if not isinstance(items, list) or not items:
        errors.append("Invoice contains no valid line items.")
        items = []

    for index, item in enumerate(items, start=1):

        try:
            quantity = to_decimal(item.get("quantity"))

            unit_price = monetary_value(
                item.get("unit_price"),
                f"Item {index}: unit price"
            )

            tax_rate = to_decimal(item.get("tax_rate"))

            amount = monetary_value(
                item.get("amount"),
                f"Item {index}: amount"
            )

            if quantity <= ZERO:
                errors.append(f"Item {index}: Invalid quantity.")
                continue

            if quantity != quantity.to_integral_value():
                errors.append(
                    f"Item {index}: Fractional quantity is unsupported."
                )
                continue

            if unit_price < ZERO or amount < ZERO:
                errors.append(f"Item {index}: Negative monetary amount.")
                continue

            if not ZERO <= tax_rate <= 100:
                errors.append(f"Item {index}: Invalid tax rate.")
                continue

            if has_excess_precision(tax_rate):
                errors.append(
                    f"Item {index}: Unsupported tax rate precision."
                )
                continue

            expected_amount = calculate_line_amount(
                quantity,
                unit_price
            )

            expected_tax = calculate_tax(
                expected_amount,
                tax_rate
            )

            difference = abs(expected_amount - amount)

            line_differences.append(difference)

            calculated_subtotal += expected_amount
            calculated_tax += expected_tax

            line_evidence.append({
                "item_index": index,
                "item_code": item.get("item_code"),
                "expected_amount_paise": to_paise(expected_amount),
                "reported_amount_paise": to_paise(amount),
                "difference_paise": to_paise(difference),
                "expected_tax_paise": to_paise(expected_tax)
            })

        except (
            ValueError,
            TypeError,
            AttributeError,
            DecimalException,
            OverflowError
        ):
            errors.append(f"Item {index}: Invalid numeric data.")

    calculated_total = calculated_subtotal + calculated_tax

    header_differences = {}
    header_difference = ZERO

    try:
        subtotal = monetary_value(
            invoice.get("subtotal"), "subtotal"
        )

        tax_amount = monetary_value(
            invoice.get("tax_amount"), "tax_amount"
        )

        total_amount = monetary_value(
            invoice.get("total_amount"), "total_amount"
        )

        if min(subtotal, tax_amount, total_amount) < ZERO:
            errors.append("Negative invoice amount.")

        differences = {
            "subtotal": abs(subtotal - calculated_subtotal),
            "tax": abs(tax_amount - calculated_tax),
            "total": abs(total_amount - calculated_total),
            "header_balance": abs(
                total_amount - subtotal - tax_amount
            )
        }

        header_difference = max(differences.values())

        header_differences = {
            name: to_paise(value)
            for name, value in differences.items()
        }

        # Preserve exact accounting consistency for registration.
        if total_amount != subtotal + tax_amount:
            warnings.append(
                "Invoice header amounts do not balance exactly."
            )

    except (
        ValueError,
        TypeError,
        DecimalException,
        OverflowError
    ):
        errors.append("Invalid invoice financial amounts.")

    tolerance = evaluate_invoice_tolerance(
        line_differences,
        header_difference
    )

    tolerance_status = tolerance["status"]

    if tolerance_status == "ON_HOLD":

        errors.append(
            "Financial discrepancy exceeds permitted tolerance."
        )

        if header_differences.get("subtotal", 0) > FINANCIAL_REVIEW_PAISE:
            errors.append("Invoice subtotal mismatch.")

        if header_differences.get("tax", 0) > FINANCIAL_REVIEW_PAISE:
            errors.append("Incorrect tax amount.")

        if header_differences.get("total", 0) > FINANCIAL_REVIEW_PAISE:
            errors.append("Invoice total amount mismatch.")

    elif tolerance_status == "MANUAL_REVIEW":

        warnings.append(
            "Cumulative financial discrepancy requires manual review."
        )

    elif tolerance_status == "WARNING":

        warnings.append(
            "Financial discrepancy exceeds automatic rounding tolerance."
        )

    for field in precision_issues:
        warnings.append(
            f"Excess decimal precision: {field}."
        )

    return {
        "is_valid": len(errors) == 0,

        "status": (
            "FAILED" if errors else
            "WARNING" if warnings else
            "PASSED"
        ),

        "errors": errors,
        "warnings": warnings,

        "calculated_subtotal": str(
            round_money(calculated_subtotal)
        ),

        "calculated_tax": str(
            round_money(calculated_tax)
        ),

        "calculated_total": str(
            round_money(calculated_total)
        ),

        "financial_evidence": {
            "calculated_subtotal_paise":
                to_paise(calculated_subtotal),

            "calculated_tax_paise":
                to_paise(calculated_tax),

            "calculated_total_paise":
                to_paise(calculated_total),

            "line_items": line_evidence,
            "header_differences_paise": header_differences,
            "precision_issues": precision_issues,
            "rounding_policy": "ROUND_HALF_UP",
            "tax_calculation_policy": "PER_LINE",
            "tolerance": tolerance
        }
    }


if __name__ == "__main__":

    from backend.extraction import extract_invoice

    invoice = extract_invoice(
        "sample_invoices/01_genuine_invoice.pdf"
    )

    result = validate_invoice(invoice)

    print("PayGuard AI - Invoice Validation")
    print("=" * 50)
    print(json.dumps(result, indent=4))
    print("=" * 50)
