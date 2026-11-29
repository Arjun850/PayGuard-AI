from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

import backend.matching as matching


@pytest.fixture
def invoice():
    return {
        "invoice_number": "TEST-MATCH-001",
        "vendor_name": "Test Vendor",
        "vendor_gstin": "TESTGSTIN001",
        "bank_account": "TESTBANK001",
        "ifsc_code": "TESTIFSC001",
        "po_number": "PO-TEST-001",
        "currency": "INR",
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


@pytest.fixture
def setup_database(monkeypatch):

    def configure(
        received=100,
        billed=0,
        unknown_vendor=False,
        billed_amount=0,
        po_total=11800000
    ):

        vendor = SimpleNamespace(
            id=1,
            vendor_code="V001",
            name="Test Vendor",
            gstin="TESTGSTIN001",
            bank_account="TESTBANK001",
            ifsc="TESTIFSC001",
            status="ACTIVE"
        )

        po = SimpleNamespace(
            id=1,
            po_number="PO-TEST-001",
            vendor_id=1,
            status="OPEN",
            currency="INR",
            total_amount=po_total
        )

        po_item = SimpleNamespace(
            id=1,
            po_id=1,
            item_code="ITEM-001",
            quantity=100,
            unit_price=100000,
            tax_rate_bps=1800
        )

        db = MagicMock()

        db.scalar.side_effect = [
            None if unknown_vendor else vendor,
            po,
            billed_amount,
            received,
            billed
        ]

        db.scalars.return_value.all.return_value = [
            po_item
        ]

        @contextmanager
        def mock_get_db():
            yield db

        monkeypatch.setattr(
            matching,
            "get_db",
            mock_get_db
        )

    return configure


def has_check(result, name, status):
    return any(
        name.lower() in check["check"].lower()
        and check["status"] == status
        for check in result["checks"]
    )


def test_genuine_invoice(invoice, setup_database):
    setup_database()

    result = matching.match_invoice(invoice)

    assert result["status"] == "MATCHED"
    assert result["is_matched"] is True


def test_overbilling(invoice, setup_database):
    setup_database()

    invoice["items"][0]["quantity"] = 120

    result = matching.match_invoice(invoice)

    assert result["status"] == "FAILED"
    assert has_check(result, "ordered quantity", "FAILED")


def test_partial_delivery(invoice, setup_database):
    setup_database(received=5)

    result = matching.match_invoice(invoice)

    assert result["status"] == "REVIEW"
    assert has_check(result, "goods receipt", "WARNING")


def test_missing_purchase_order(invoice, setup_database):
    setup_database()

    invoice["po_number"] = None

    result = matching.match_invoice(invoice)

    assert result["status"] == "REVIEW"
    assert has_check(
        result, "Purchase order verification", "WARNING"
    )


def test_changed_bank_details(invoice, setup_database):
    setup_database()

    invoice["bank_account"] = "CHANGEDBANK999"

    result = matching.match_invoice(invoice)

    assert result["status"] == "FAILED"
    assert has_check(result, "Bank verification", "FAILED")


def test_unknown_vendor(invoice, setup_database):
    setup_database(unknown_vendor=True)

    result = matching.match_invoice(invoice)

    assert result["status"] == "REVIEW"
    assert has_check(result, "Vendor verification", "WARNING")


def test_incorrect_unit_price(invoice, setup_database):
    setup_database()

    invoice["items"][0]["unit_price"] = 1500

    result = matching.match_invoice(invoice)

    assert result["status"] == "FAILED"
    assert has_check(result, "price", "FAILED")


def test_incorrect_tax_rate(invoice, setup_database):
    setup_database()

    invoice["items"][0]["tax_rate"] = 28

    result = matching.match_invoice(invoice)

    assert result["status"] == "FAILED"
    assert has_check(result, "tax rate", "FAILED")


def test_no_goods_received(invoice, setup_database):
    setup_database(received=0)

    result = matching.match_invoice(invoice)

    assert result["status"] == "FAILED"
    assert has_check(result, "goods receipt", "FAILED")


def test_previously_billed_quantity(invoice, setup_database):
    setup_database(received=100, billed=95)

    result = matching.match_invoice(invoice)

    assert result["status"] == "FAILED"
    assert has_check(result, "ordered quantity", "FAILED")


def test_valid_partial_invoice(invoice, setup_database):
    setup_database(received=50, billed=20)

    result = matching.match_invoice(invoice)

    assert result["status"] == "MATCHED"
    assert result["is_matched"] is True


def test_currency_mismatch(invoice, setup_database):
    setup_database()

    invoice["currency"] = "USD"

    result = matching.match_invoice(invoice)

    assert result["status"] == "FAILED"
    assert has_check(result, "Currency verification", "FAILED")

def test_exact_remaining_received_quantity(
    invoice, setup_database
):
    setup_database(received=80, billed=60)

    invoice["items"][0]["quantity"] = 20

    result = matching.match_invoice(invoice)

    assert result["status"] == "MATCHED"


def test_cumulative_received_quantity_exceeded(
    invoice, setup_database
):
    setup_database(received=80, billed=60)

    invoice["items"][0]["quantity"] = 30

    result = matching.match_invoice(invoice)

    assert result["status"] == "REVIEW"

    assert has_check(
        result, "goods receipt", "WARNING"
    )


def test_cumulative_ordered_quantity_exceeded(
    invoice, setup_database
):
    setup_database(received=100, billed=60)

    invoice["items"][0]["quantity"] = 50

    result = matching.match_invoice(invoice)

    assert result["status"] == "FAILED"

    assert has_check(
        result, "ordered quantity", "FAILED"
    )


def test_repeated_line_items_aggregated(
    invoice, setup_database
):
    setup_database(received=80, billed=60)

    invoice["items"][0]["quantity"] = 15

    invoice["items"].append(
        dict(invoice["items"][0])
    )

    result = matching.match_invoice(invoice)

    assert result["status"] == "REVIEW"

    receipt_check = next(
        check for check in result["checks"]
        if "goods receipt" in check["check"]
    )

    assert receipt_check["evidence"]["invoice_quantity"] == 30
    assert receipt_check["evidence"]["shortage_quantity"] == 10


def test_fully_billed_goods(
    invoice, setup_database
):
    setup_database(received=80, billed=80)

    result = matching.match_invoice(invoice)

    assert result["status"] == "FAILED"

    assert has_check(
        result, "goods receipt", "FAILED"
    )


def test_fractional_quantity_rejected(
    invoice, setup_database
):
    setup_database()

    invoice["items"][0]["quantity"] = 10.5

    result = matching.match_invoice(invoice)

    assert result["status"] == "FAILED"


def test_price_precision_not_silently_rounded(
    invoice, setup_database
):
    setup_database()

    invoice["items"][0]["unit_price"] = "1000.001"

    result = matching.match_invoice(invoice)

    assert result["status"] == "FAILED"


def test_po_monetary_limit_passed(
    invoice, setup_database
):
    setup_database(
        po_total=10000000,
        billed_amount=7000000
    )

    invoice["total_amount"] = 20000

    result = matching.match_invoice(invoice)

    assert has_check(
        result, "PO monetary limit", "PASSED"
    )


def test_po_monetary_exact_remaining_balance(
    invoice, setup_database
):
    setup_database(
        po_total=10000000,
        billed_amount=7000000
    )

    invoice["total_amount"] = 30000

    result = matching.match_invoice(invoice)

    assert has_check(
        result, "PO monetary limit", "PASSED"
    )


def test_po_monetary_limit_exceeded(
    invoice, setup_database
):
    setup_database(
        po_total=10000000,
        billed_amount=7000000
    )

    invoice["total_amount"] = 40000

    result = matching.match_invoice(invoice)

    assert result["status"] == "FAILED"

    assert has_check(
        result, "PO monetary limit", "FAILED"
    )


def test_po_monetary_limit_exceeded_by_one_paisa(
    invoice, setup_database
):
    setup_database(
        po_total=10000000,
        billed_amount=7000000
    )

    invoice["total_amount"] = "30000.01"

    result = matching.match_invoice(invoice)

    assert result["status"] == "FAILED"

    check = next(
        c for c in result["checks"]
        if c["check"] == "PO monetary limit"
    )

    assert check["evidence"]["excess_amount_paise"] == 1


def test_po_fully_billed(
    invoice, setup_database
):
    setup_database(
        po_total=10000000,
        billed_amount=10000000
    )

    result = matching.match_invoice(invoice)

    assert has_check(
        result, "PO monetary limit", "FAILED"
    )


def test_invalid_invoice_total(
    invoice, setup_database
):
    setup_database()

    invoice["total_amount"] = "INVALID"

    result = matching.match_invoice(invoice)

    assert has_check(
        result, "PO monetary limit", "FAILED"
    )


def test_missing_invoice_total(
    invoice, setup_database
):
    setup_database()

    invoice.pop("total_amount")

    result = matching.match_invoice(invoice)

    assert has_check(
        result, "PO monetary limit", "FAILED"
    )


def test_negative_invoice_total(
    invoice, setup_database
):
    setup_database()

    invoice["total_amount"] = -1000

    result = matching.match_invoice(invoice)

    assert has_check(
        result, "PO monetary limit", "FAILED"
    )
