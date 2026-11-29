import pytest

from backend.financial_provenance import (
    verify_inclusive_financial_fields,
)


@pytest.fixture
def invoice():

    return {
        "subtotal": "200000.00",
        "tax_amount": "36000.00",
        "total_amount": "236000.00",
    }


def test_inferred_values_are_removed(invoice):

    evidence = verify_inclusive_financial_fields(
        invoice,
        """
Price inclusive of GST at 18%
Grand Total: INR 236000.00
""",
    )

    assert invoice["subtotal"] is None
    assert invoice["tax_amount"] is None
    assert invoice["total_amount"] == "236000.00"

    assert evidence["fields"]["subtotal"]["status"] == (
        "NOT_EXPLICITLY_REPORTED"
    )

    assert evidence["fields"]["subtotal"][
        "original_extracted_value"
    ] == "200000.00"


def test_explicit_values_are_preserved(invoice):

    evidence = verify_inclusive_financial_fields(
        invoice,
        """
Price inclusive of GST at 18%
Subtotal: INR 200000.00
Total Tax: INR 36000.00
Grand Total: INR 236000.00
""",
    )

    assert invoice["subtotal"] == "200000.00"
    assert invoice["tax_amount"] == "36000.00"

    assert evidence["fields"]["subtotal"]["status"] == (
        "VERIFIED"
    )


def test_normal_invoice_not_modified(invoice):

    original = invoice.copy()

    evidence = verify_inclusive_financial_fields(
        invoice,
        "Regular tax invoice",
    )

    assert evidence is None
    assert invoice == original


def test_incorrect_extracted_amount_removed(invoice):

    evidence = verify_inclusive_financial_fields(
        invoice,
        """
GST inclusive
Subtotal: INR 190000.00
Tax Amount: INR 36000.00
""",
    )

    assert invoice["subtotal"] is None
    assert invoice["tax_amount"] == "36000.00"

    assert evidence["fields"]["subtotal"]["status"] == (
        "EXTRACTION_MISMATCH"
    )


def test_conflicting_reported_amounts(invoice):

    evidence = verify_inclusive_financial_fields(
        invoice,
        """
GST inclusive
Subtotal: 200000
Subtotal: 190000
Total Tax: 36000
""",
    )

    assert invoice["subtotal"] is None

    assert evidence["fields"]["subtotal"]["status"] == (
        "AMBIGUOUS"
    )
