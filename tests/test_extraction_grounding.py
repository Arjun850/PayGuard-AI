import pytest

from backend.extraction_grounding import (
    verify_extraction,
    verify_invoice_number,
    verify_total_amount,
)


def test_grounded_invoice():

    invoice = {
        "invoice_number": "INV-2026-001",
        "total_amount": "236000.00",
        "bank_account": "00012345",
    }

    document = """
Invoice Number: INV-2026-001
Grand Total: INR 2,36,000.00
Bank Account: 00012345
"""

    result = verify_extraction(invoice, document)

    assert result["status"] == "TEXT_MATCH"

    assert result["checks"] == {
        "invoice_number": "FOUND",
        "total_amount": "FOUND",
        "bank_account": "FOUND",
    }

    assert result["decision_floor"] == "PAYMENT_READY"


@pytest.mark.parametrize(
    "document",
    [
        "Grand Total: 2,360,000",
        "Grand Total: 236000.01",
        "Grand Total: 1236000",
        "Grand Total: 2360000",
        "Grand Total: 23,60,00",
    ],
)
def test_incorrect_amount_not_grounded(document):

    assert verify_total_amount(
        "236000", document
    ) == "NOT_FOUND"


def test_invoice_number_prefix_not_accepted():

    assert verify_invoice_number(
        "INV-2026-001",
        "Invoice Number: INV-2026-0019",
    ) == "NOT_FOUND"


def test_missing_fields_require_review():

    result = verify_extraction(
        {},
        "Invoice document",
    )

    assert result["status"] == "UNVERIFIED"

    assert result["decision_floor"] == "MANUAL_REVIEW"


def test_exact_decimal_comparison():

    assert verify_total_amount(
        "1234.567",
        "Grand Total: 1,234.567",
    ) == "FOUND"

    assert verify_total_amount(
        "1234.568",
        "Grand Total: 1,234.567",
    ) == "NOT_FOUND"


def test_subtotal_cannot_be_used_as_grand_total():

    document = """
Subtotal: INR 200000
Tax: INR 36000
Total: INR 236000
"""

    assert verify_total_amount(
        "200000", document
    ) == "NOT_FOUND"


def test_total_on_next_line():

    assert verify_total_amount(
        "236000",
        "Total\nINR 2,36,000.00",
    ) == "FOUND"


def test_conflicting_totals_require_review():

    assert verify_total_amount(
        "236000",
        "Grand Total: 236000\nTotal: 100000",
    ) == "AMBIGUOUS"


def test_conflicting_invoice_numbers():

    assert verify_invoice_number(
        "INV-001",
        "Invoice: INV-001\nInvoice Number: INV-002",
    ) == "AMBIGUOUS"


def test_unlabeled_amount_not_accepted():

    assert verify_total_amount(
        "236000",
        "Some document text contains 236000",
    ) == "NOT_FOUND"


def test_invoice_date_is_not_invoice_number():

    document = """
Invoice Number: INV-2026-012
Invoice Date: 2026-11-25
"""

    assert verify_invoice_number(
        "INV-2026-012", document
    ) == "FOUND"


def test_total_tax_is_not_grand_total():

    document = """
Subtotal: INR 200000
Total Tax: INR 36000
Amount Payable: INR 236000
"""

    assert verify_total_amount(
        "236000", document
    ) == "FOUND"


def test_replaced_bank_account_requires_review():

    invoice = {
        "invoice_number": "INV-001",
        "total_amount": "118000",
        "bank_account": "DEMO000000004",
    }

    document = """
Invoice: INV-001
Total: INR 118000
Account: DEMO999999999
"""

    result = verify_extraction(invoice, document)

    assert result["checks"]["bank_account"] == "NOT_FOUND"
    assert result["status"] == "UNVERIFIED"
    assert result["decision_floor"] == "MANUAL_REVIEW"


def test_bank_account_leading_zeros_preserved():

    from backend.extraction_grounding import verify_bank_account

    assert verify_bank_account(
        "00012345",
        "Bank Account: 00012345",
    ) == "FOUND"

    assert verify_bank_account(
        "12345",
        "Bank Account: 00012345",
    ) == "NOT_FOUND"
