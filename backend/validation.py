
import json
import math
from datetime import date


def to_number(value):
    if value is None or isinstance(value, bool):
        raise ValueError("Missing or invalid numeric value")

    if isinstance(value, str):
        value = value.replace(",", "")
        value = value.replace("%", "")
        value = value.replace("₹", "").strip()

    number = float(value)

    if not math.isfinite(number):
        raise ValueError("Invalid numeric value")

    return number


def validate_invoice(invoice):
    errors = []
    warnings = []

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

    items = invoice.get("items")
    calculated_subtotal = 0
    calculated_tax = 0

    if not isinstance(items, list) or not items:
        errors.append("Invoice contains no valid line items.")
        items = []

    for index, item in enumerate(items, start=1):

        try:
            quantity = to_number(item.get("quantity"))
            unit_price = to_number(item.get("unit_price"))
            tax_rate = to_number(item.get("tax_rate"))
            amount = to_number(item.get("amount"))

            if quantity <= 0:
                errors.append(
                    f"Item {index}: Invalid quantity."
                )

            if unit_price < 0:
                errors.append(
                    f"Item {index}: Negative unit price."
                )

            if not 0 <= tax_rate <= 100:
                errors.append(
                    f"Item {index}: Invalid tax rate."
                )

            expected_amount = quantity * unit_price

            if abs(expected_amount - amount) > 0.01:
                errors.append(
                    f"Item {index}: Amount mismatch. "
                    f"Expected {expected_amount:.2f}, "
                    f"found {amount:.2f}."
                )

            calculated_subtotal += expected_amount

            calculated_tax += (
                expected_amount * tax_rate / 100
            )

        except (ValueError, TypeError, AttributeError):
            errors.append(
                f"Item {index}: Invalid numeric data."
            )

    try:
        subtotal = to_number(invoice.get("subtotal"))
        tax_amount = to_number(invoice.get("tax_amount"))
        total_amount = to_number(invoice.get("total_amount"))

        if min(subtotal, tax_amount, total_amount) < 0:
            errors.append("Negative invoice amount.")

        if abs(subtotal - calculated_subtotal) > 0.01:
            errors.append("Invoice subtotal mismatch.")

        if abs(tax_amount - calculated_tax) > 0.01:
            errors.append("Incorrect tax amount.")

        if abs(total_amount - subtotal - tax_amount) > 0.01:
            errors.append("Invoice total amount mismatch.")

    except (ValueError, TypeError):
        errors.append("Invalid invoice financial amounts.")

    return {
        "is_valid": len(errors) == 0,
        "status": (
            "FAILED" if errors else
            "WARNING" if warnings else
            "PASSED"
        ),
        "errors": errors,
        "warnings": warnings,
        "calculated_subtotal": round(calculated_subtotal, 2),
        "calculated_tax": round(calculated_tax, 2),
        "calculated_total": round(
            calculated_subtotal + calculated_tax, 2
        )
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
