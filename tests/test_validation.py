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