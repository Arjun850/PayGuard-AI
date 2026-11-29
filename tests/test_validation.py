from copy import deepcopy

from backend.validation import validate_invoice


def valid_invoice():
    return {
        "invoice_number": "TEST-001",
        "invoice_date": "2026-11-25",
        "vendor_name": "Test Vendor",
        "vendor_gstin": "07DEMOA0001A1Z0",
        "po_number": "PO-TEST-001",
        "currency": "INR",
        "bank_account": "DEMO123456",
        "ifsc_code": "DEMO0000001",
        "subtotal": 10000,
        "tax_amount": 1800,
        "total_amount": 11800,
        "items": [
            {
                "item_code": "ITEM-001",
                "description": "Test Product",
                "quantity": 10,
                "unit_price": 1000,
                "tax_rate": 18,
                "amount": 10000
            }
        ]
    }


def test_valid_invoice():
    result = validate_invoice(valid_invoice())
    assert result["is_valid"] is True
    assert result["status"] == "PASSED"


def test_incorrect_tax():
    invoice = valid_invoice()
    invoice["tax_amount"] = 1000
    invoice["total_amount"] = 11000

    result = validate_invoice(invoice)
    assert result["is_valid"] is False


def test_incorrect_total():
    invoice = valid_invoice()
    invoice["total_amount"] = 15000

    result = validate_invoice(invoice)
    assert result["is_valid"] is False


def test_incorrect_subtotal():
    invoice = valid_invoice()
    invoice["subtotal"] = 12000

    result = validate_invoice(invoice)
    assert result["is_valid"] is False


def test_negative_quantity():
    invoice = valid_invoice()
    invoice["items"][0]["quantity"] = -10

    result = validate_invoice(invoice)
    assert result["is_valid"] is False


def test_missing_invoice_number():
    invoice = valid_invoice()
    invoice["invoice_number"] = None

    result = validate_invoice(invoice)
    assert result["is_valid"] is False


def test_missing_purchase_order():
    invoice = valid_invoice()
    invoice["po_number"] = None

    result = validate_invoice(invoice)
    assert result["status"] == "WARNING"


def test_missing_bank_details():
    invoice = valid_invoice()
    invoice["bank_account"] = None

    result = validate_invoice(invoice)
    assert result["status"] == "WARNING"

def test_rounding_tolerance_pass():
    invoice = valid_invoice()
    invoice["items"][0]["amount"] = "10000.05"

    result = validate_invoice(invoice)

    assert result["status"] == "PASSED"
    assert result["financial_evidence"]["tolerance"]["status"] == "PASS"


def test_rounding_tolerance_warning():
    invoice = valid_invoice()
    invoice["items"][0]["amount"] = "10000.50"

    result = validate_invoice(invoice)

    assert result["status"] == "WARNING"
    assert result["financial_evidence"]["tolerance"]["status"] == "WARNING"


def test_manual_review_tolerance():
    invoice = valid_invoice()
    invoice["items"][0]["amount"] = "10003.00"

    result = validate_invoice(invoice)

    assert result["status"] == "WARNING"
    assert result["financial_evidence"]["tolerance"]["status"] == "MANUAL_REVIEW"


def test_large_discrepancy():
    invoice = valid_invoice()
    invoice["items"][0]["amount"] = "10006.00"

    result = validate_invoice(invoice)

    assert result["is_valid"] is False
    assert result["financial_evidence"]["tolerance"]["status"] == "ON_HOLD"


def test_cumulative_line_discrepancies():
    invoice = valid_invoice()

    invoice["items"] = [
        {
            "item_code": f"ITEM-{i}",
            "description": "Test Product",
            "quantity": 1,
            "unit_price": "100.00",
            "tax_rate": 18,
            "amount": "100.04"
        }
        for i in range(30)
    ]

    invoice["subtotal"] = 3000
    invoice["tax_amount"] = 540
    invoice["total_amount"] = 3540

    result = validate_invoice(invoice)
    tolerance = result["financial_evidence"]["tolerance"]

    assert tolerance["cumulative_line_difference_paise"] == 120
    assert tolerance["maximum_line_difference_paise"] == 4
    assert tolerance["status"] == "MANUAL_REVIEW"


def test_excess_decimal_precision():
    invoice = valid_invoice()
    invoice["items"][0]["unit_price"] = "1000.001"

    result = validate_invoice(invoice)

    assert result["status"] == "WARNING"
    assert result["financial_evidence"]["precision_issues"]


def test_fractional_quantity_rejected():
    invoice = valid_invoice()
    invoice["items"][0]["quantity"] = "10.5"

    result = validate_invoice(invoice)

    assert result["is_valid"] is False


def test_non_finite_amount_rejected():
    invoice = valid_invoice()
    invoice["total_amount"] = "NaN"

    result = validate_invoice(invoice)

    assert result["is_valid"] is False


def test_independent_total_verification():
    invoice = valid_invoice()
    invoice["subtotal"] = 10004
    invoice["tax_amount"] = 1804
    invoice["total_amount"] = 11808

    result = validate_invoice(invoice)

    assert result["is_valid"] is False
    assert result["financial_evidence"]["tolerance"]["status"] == "ON_HOLD"


def test_header_balance_warning():
    invoice = valid_invoice()
    invoice["total_amount"] = "11800.01"

    result = validate_invoice(invoice)

    assert result["status"] == "WARNING"


def test_empty_invoice_items():
    invoice = valid_invoice()
    invoice["items"] = []

    result = validate_invoice(invoice)

    assert result["is_valid"] is False


def test_financial_evidence():
    result = validate_invoice(valid_invoice())
    evidence = result["financial_evidence"]

    assert evidence["calculated_subtotal_paise"] == 1000000
    assert evidence["calculated_tax_paise"] == 180000
    assert evidence["calculated_total_paise"] == 1180000
    assert evidence["rounding_policy"] == "ROUND_HALF_UP"
    assert evidence["tax_calculation_policy"] == "PER_LINE"
    assert evidence["tolerance"]["status"] == "PASS"


def test_zero_price_line_in_positive_value_invoice():
    from copy import deepcopy

    invoice = valid_invoice()

    free_item = deepcopy(invoice["items"][0])

    free_item["item_code"] = "FREE-ITEM"
    free_item["unit_price"] = "0.00"
    free_item["amount"] = "0.00"

    invoice["items"].append(free_item)

    result = validate_invoice(invoice)

    assert result["is_valid"] is False

    assert any(
        issue["code"] == "ZERO_UNIT_PRICE"
        for issue in result["issues"]
    )
