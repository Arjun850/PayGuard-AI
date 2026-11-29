"""Source verification for tax-inclusive invoices."""

import re

from decimal import Decimal, InvalidOperation

from backend.extraction_grounding import (
    normalize_text,
    labeled_values,
    AMOUNT_PATTERN,
    parse_document_amount,
)


INCLUSIVE_PATTERN = re.compile(
    r"\b(?:inclusive\s+of\s+(?:gst|tax|vat)"
    r"|including\s+(?:gst|tax|vat)"
    r"|(?:gst|tax|vat)[\s-]+inclusive"
    r"|(?:gst|tax|vat)\s+included)\b"
)


FIELD_LABELS = {
    "subtotal": (
        r"sub\s*total|taxable\s+value|"
        r"amount\s+before\s+tax|"
        r"net\s+amount\s+before\s+tax"
    ),
    "tax_amount": (
        r"total\s+tax|tax\s+amount|"
        r"total\s+gst|gst\s+amount|"
        r"gst(?:\s*\(\d+(?:\.\d+)?%\))?|"
        r"vat\s+amount"
    ),
}


def find_reported_amounts(document_text, label_pattern):

    amounts = []

    for value in labeled_values(
        document_text, label_pattern
    ):

        value = re.sub(
            r"^(?:inr|usd|eur|gbp|rs\.?|₹|\$|€|£)\s*",
            "",
            value,
        ).strip()

        if not AMOUNT_PATTERN.fullmatch(value):
            continue

        amount = parse_document_amount(value)

        if amount is not None:
            amounts.append(amount)

    return sorted(set(amounts))


def verify_inclusive_financial_fields(
    invoice, document_text
):

    text = normalize_text(document_text)

    if not INCLUSIVE_PATTERN.search(text):
        return None

    evidence = {
        "tax_inclusive": True,
        "policy": "EXPLICIT_REPORTED_VALUES_ONLY",
        "fields": {},
    }

    for field, label_pattern in FIELD_LABELS.items():

        reported = find_reported_amounts(
            text, label_pattern
        )

        extracted = invoice.get(field)

        status = "NOT_EXPLICITLY_REPORTED"

        if len(reported) > 1:

            status = "AMBIGUOUS"

        elif len(reported) == 1:

            try:
                extracted_value = Decimal(str(extracted))

                status = (
                    "VERIFIED"
                    if extracted_value == reported[0]
                    else "EXTRACTION_MISMATCH"
                )

            except (InvalidOperation, ValueError):
                status = "EXTRACTION_MISMATCH"

        evidence["fields"][field] = {
            "status": status,
            "original_extracted_value": extracted,
            "reported_values": [
                str(value) for value in reported
            ],
        }

        if status != "VERIFIED":
            invoice[field] = None

    return evidence
