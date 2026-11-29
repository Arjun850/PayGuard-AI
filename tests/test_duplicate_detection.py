from contextlib import contextmanager

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import backend.duplicate_detection as duplicate

from backend.models import (
    Base,
    Vendor,
    PurchaseOrder,
    Invoice
)


@pytest.fixture
def setup_database(monkeypatch):

    engine = create_engine("sqlite:///:memory:")

    Base.metadata.create_all(engine)

    Session = sessionmaker(bind=engine)

    with Session() as db:

        db.add_all([
            Vendor(
                id=1,
                vendor_code="TEST-V001",
                name="Test Vendor",
                gstin="TESTGSTIN001",
                bank_account="TESTBANK001",
                ifsc="TESTIFSC001",
                status="ACTIVE"
            ),
            Vendor(
                id=2,
                vendor_code="TEST-V002",
                name="Second Vendor",
                gstin="TESTGSTIN002",
                bank_account="TESTBANK002",
                ifsc="TESTIFSC002",
                status="ACTIVE"
            )
        ])

        db.flush()

        db.add(
            PurchaseOrder(
                id=1,
                po_number="PO-TEST-001",
                vendor_id=1,
                order_date="2026-11-25",
                currency="INR",
                total_amount=1180000,
                status="OPEN"
            )
        )

        db.flush()

        db.add(
            Invoice(
                id=1,
                invoice_number="INV-TEST-001",
                vendor_id=1,
                po_id=1,
                invoice_date="2026-11-25",
                currency="INR",
                subtotal=1000000,
                tax_amount=180000,
                total_amount=1180000,
                file_hash="a" * 64,
                status="APPROVED"
            )
        )

        db.commit()

    @contextmanager
    def mock_get_db():
        with Session() as db:
            yield db

    monkeypatch.setattr(
        duplicate,
        "get_db",
        mock_get_db
    )

    yield

    engine.dispose()


@pytest.fixture
def invoice(setup_database):

    return {
        "invoice_number": "INV-TEST-002",
        "vendor_gstin": "TESTGSTIN001",
        "invoice_date": "2026-11-25",
        "total_amount": 11800,
        "file_hash": "b" * 64
    }


def has_match(result, match_type):

    return any(
        match["type"] == match_type
        for match in result["matches"]
    )


def test_exact_file_duplicate(invoice):

    invoice["file_hash"] = "a" * 64

    result = duplicate.detect_duplicate(
        invoice,
        vendor_id=1
    )

    assert result["is_duplicate"] is True
    assert result["status"] == "DUPLICATE"
    assert has_match(result, "EXACT_FILE")


def test_same_invoice_number(invoice):

    invoice["invoice_number"] = "INV-TEST-001"

    result = duplicate.detect_duplicate(
        invoice,
        vendor_id=1
    )

    assert result["is_duplicate"] is True
    assert result["status"] == "DUPLICATE"
    assert has_match(result, "SAME_INVOICE_NUMBER")


def test_potential_duplicate(invoice):

    result = duplicate.detect_duplicate(
        invoice,
        vendor_id=1,
        po_id=1
    )

    assert result["is_duplicate"] is False
    assert result["status"] == "POTENTIAL_DUPLICATE"
    assert has_match(result, "SIMILAR_INVOICE")


def test_genuine_invoice(invoice):

    invoice["total_amount"] = 15000

    result = duplicate.detect_duplicate(
        invoice,
        vendor_id=1,
        po_id=1
    )

    assert result["is_duplicate"] is False
    assert result["status"] == "CLEAR"
    assert result["matches"] == []


def test_different_vendor(invoice):

    invoice["invoice_number"] = "INV-TEST-001"
    invoice["vendor_gstin"] = "TESTGSTIN002"

    result = duplicate.detect_duplicate(
        invoice,
        vendor_id=2
    )

    assert result["status"] == "CLEAR"


def test_invoice_number_normalization(invoice):

    invoice["invoice_number"] = "  inv-test-001  "

    result = duplicate.detect_duplicate(
        invoice,
        vendor_id=1
    )

    assert result["status"] == "DUPLICATE"
    assert has_match(result, "SAME_INVOICE_NUMBER")


def test_vendor_lookup_using_gstin(invoice):

    invoice["invoice_number"] = "INV-TEST-001"

    result = duplicate.detect_duplicate(invoice)

    assert result["status"] == "DUPLICATE"
    assert has_match(result, "SAME_INVOICE_NUMBER")


def test_different_invoice_date(invoice):

    invoice["invoice_date"] = "2026-11-26"

    result = duplicate.detect_duplicate(
        invoice,
        vendor_id=1,
        po_id=1
    )

    assert result["status"] == "CLEAR"


def test_multiple_duplicate_signals(invoice):

    invoice["file_hash"] = "a" * 64
    invoice["invoice_number"] = "INV-TEST-001"

    result = duplicate.detect_duplicate(
        invoice,
        vendor_id=1,
        po_id=1
    )

    assert result["status"] == "DUPLICATE"
    assert has_match(result, "EXACT_FILE")
    assert has_match(result, "SAME_INVOICE_NUMBER")
    assert len(result["matches"]) == 2