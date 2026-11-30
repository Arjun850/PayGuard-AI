"""Independent textual grounding of extracted invoice fields."""

import re
import unicodedata

from decimal import Decimal, InvalidOperation


def normalize_text(value):
    return unicodedata.normalize(
        "NFKC", str(value)
    ).casefold()


AMOUNT_PATTERN = re.compile(
    r"(?<![\w.,/+\-(])"
    r"[+-]?[0-9][0-9,]*(?:\.[0-9]+)?"
    r"(?![\w.,/+\-)])"
)


def parse_document_amount(token):

    integer_part = token.lstrip("+-").split(".")[0]

    if "," in integer_part:

        western = re.fullmatch(
            r"\d{1,3}(?:,\d{3})+",
            integer_part,
        )

        indian = re.fullmatch(
            r"\d{1,2}(?:,\d{2})*,\d{3}",
            integer_part,
        )

        if not western and not indian:
            return None

    try:
        value = Decimal(token.replace(",", ""))

        return value if value.is_finite() else None

    except InvalidOperation:
        return None


def labeled_values(document_text, label_pattern):

    lines = [
        line.strip()
        for line in normalize_text(document_text).splitlines()
        if line.strip()
    ]

    pattern = re.compile(
        r"^(?:" + label_pattern + r")"
        r"(?:\s*[:=]\s*|\s+|$)(.*)$"
    )

    values = []

    for index, line in enumerate(lines):

        match = pattern.fullmatch(line)

        if not match:
            continue

        value = match.group(1).strip()

        if not value and index + 1 < len(lines):
            value = lines[index + 1]

        values.append(value)

    return values


def verify_invoice_number(invoice_number, document_text):

    if invoice_number is None:
        return "MISSING"

    expected = normalize_text(invoice_number).strip()

    if not expected:
        return "MISSING"

    values = labeled_values(
        document_text,
        r"invoice\s+(?:number|no\.?|#)|"
        r"invoice(?=\s*[:=]|\s*$)",
    )

    if not values:
        return "NOT_FOUND"

    if len(set(values)) > 1:
        return "AMBIGUOUS"

    return (
        "FOUND" if values[0] == expected
        else "NOT_FOUND"
    )


def verify_total_amount(total_amount, document_text):

    if total_amount is None:
        return "MISSING"

    try:
        expected = Decimal(str(total_amount))

        if not expected.is_finite():
            return "INVALID"

    except (InvalidOperation, ValueError):
        return "INVALID"

    values = labeled_values(
        document_text,
        r"grand\s+total|invoice\s+total|"
        r"total\s+amount|amount\s+payable|"
        r"amount\s+due|"
        r"total(?=\s*[:=]|\s*$|\s+(?:inr\b|usd\b|eur\b|gbp\b|rs\.?|₹|\$|€|£|[+-]?\d))",
    )

    candidates = []

    for value in values:

        value = re.sub(
            r"^(?:inr|usd|eur|gbp|rs\.?|₹|\$|€|£)\s*",
            "",
            value,
        ).strip()

        if not AMOUNT_PATTERN.fullmatch(value):
            return "NOT_FOUND"

        amount = parse_document_amount(value)

        if amount is None:
            return "NOT_FOUND"

        candidates.append(amount)

    if not candidates:
        return "NOT_FOUND"

    if len(set(candidates)) > 1:
        return "AMBIGUOUS"

    return (
        "FOUND" if candidates[0] == expected
        else "NOT_FOUND"
    )


def verify_bank_account(bank_account, document_text):

    if bank_account is None:
        return "MISSING"

    expected = normalize_text(bank_account).strip()

    if not expected:
        return "MISSING"

    values = labeled_values(
        document_text,
        r"(?:bank\s+)?account"
        r"(?:\s+(?:number|no\.?))?",
    )

    if not values:
        return "NOT_FOUND"

    if len(set(values)) > 1:
        return "AMBIGUOUS"

    return (
        "FOUND" if values[0] == expected
        else "NOT_FOUND"
    )


def verify_extraction(invoice, document_text):

    checks = {
        "invoice_number": verify_invoice_number(
            invoice.get("invoice_number"),
            document_text,
        ),
        "total_amount": verify_total_amount(
            invoice.get("total_amount"),
            document_text,
        ),
    }

    checks["bank_account"] = verify_bank_account(
        invoice.get("bank_account"),
        document_text,
    )

    source_checks = {}
    for field, labels in {
        "po_number": r"(?:purchase order|p\.?o\.?)(?:\s+(?:number|no\.?|ref(?:erence)?))?",
        "ifsc_code": r"ifsc(?:\s+code)?",
        "vendor_gstin": r"gstin",
        "currency": r"currency",
    }.items():
        if invoice.get(field):
            values = set(labeled_values(document_text, labels))
            expected = normalize_text(invoice[field]).strip()
            source_checks[field] = (
                "AMBIGUOUS" if len(values) > 1 else "FOUND" if values == {expected} else "NOT_FOUND"
            )
    # A non-payable document can repeat invoice-like identifiers and matching figures.
    if re.search(r"(?im)^\s*(?:pro[ -]?forma(?: invoice)?|quotation|quote|purchase order|"
                 r"(?:payment |sales |goods )?receipt|credit note)(?:\s*#.*)?\s*$", document_text):
        source_checks["document_type"] = "NON_PAYABLE_OR_AMBIGUOUS"

    grounded = all(
        status == "FOUND"
        for status in (*checks.values(), *source_checks.values())
    )

    return {
        "status": (
            "TEXT_MATCH"
            if grounded
            else "UNVERIFIED"
        ),
        "method": "INDEPENDENT_TEXT_COMPARISON",
        "checks": checks,
        "source_checks": source_checks,
        "decision_floor": (
            "PAYMENT_READY"
            if grounded
            else "MANUAL_REVIEW"
        ),
    }
