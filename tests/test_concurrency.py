from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from sqlalchemy import create_engine, select, func, event
from sqlalchemy.orm import sessionmaker

from backend import database, pipeline
from backend.models import (
    Base,
    Vendor,
    PurchaseOrder,
    PurchaseOrderItem,
    GoodsReceipt,
    Invoice,
    InvoiceItem
)
from backend.matching import match_invoice
from backend.validation import validate_invoice
from backend.duplicate_detection import detect_duplicate
from backend.risk_engine import calculate_risk


@pytest.fixture
def concurrent_db(tmp_path, monkeypatch):

    engine = create_engine(
        f"sqlite:///{tmp_path / 'concurrency.db'}",
        connect_args={
            "check_same_thread": False,
            "timeout": 10
        }
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, record):
        connection.execute("PRAGMA foreign_keys=ON")

    Base.metadata.create_all(engine)

    sessions = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False
    )

    monkeypatch.setattr(
        database, "SessionLocal", sessions
    )

    with database.get_db() as db:

        db.add(Vendor(
            id=1,
            vendor_code="V001",
            name="Test Vendor",
            gstin="TESTGSTIN001",
            email="test@example.com",
            bank_account="TESTBANK001",
            ifsc="TESTIFSC001",
            status="ACTIVE"
        ))

        db.flush()

        db.add(PurchaseOrder(
            id=1,
            po_number="PO-CONCURRENT-001",
            vendor_id=1,
            order_date="2026-11-01",
            currency="INR",
            total_amount=2360000,
            status="OPEN"
        ))

        db.flush()

        db.add(PurchaseOrderItem(
            id=1,
            po_id=1,
            item_code="ITEM-001",
            description="Test Product",
            quantity=20,
            unit_price=100000,
            tax_rate_bps=1800
        ))

        db.flush()

        db.add(GoodsReceipt(
            receipt_number="GR-001",
            po_item_id=1,
            received_quantity=20,
            receipt_date="2026-11-20"
        ))

    yield engine

    engine.dispose()


def make_invoice(number, quantity, file_hash):

    subtotal = quantity * 1000
    tax = quantity * 180

    return {
        "invoice_number": number,
        "invoice_date": "2026-11-25",
        "vendor_name": "Test Vendor",
        "vendor_gstin": "TESTGSTIN001",
        "bank_account": "TESTBANK001",
        "ifsc_code": "TESTIFSC001",
        "po_number": "PO-CONCURRENT-001",
        "currency": "INR",
        "subtotal": subtotal,
        "tax_amount": tax,
        "total_amount": subtotal + tax,
        "file_hash": file_hash,
        "items": [{
            "item_code": "ITEM-001",
            "description": "Test Product",
            "quantity": quantity,
            "unit_price": 1000,
            "tax_rate": 18,
            "amount": subtotal
        }]
    }


def register_simultaneously(invoices):

    barrier = Barrier(2)

    def worker(invoice):

        validation = validate_invoice(invoice)
        matching = match_invoice(invoice)

        duplicate = detect_duplicate(
            invoice,
            vendor_id=matching["vendor_id"],
            po_id=matching["po_id"]
        )

        risk = calculate_risk(
            invoice,
            validation,
            matching,
            duplicate
        )

        assert risk["decision"] == "PAYMENT_READY"

        # Both invoices must pass initial verification
        # before either attempts registration.

        barrier.wait(timeout=10)

        return pipeline.save_invoice(
            invoice,
            validation,
            matching,
            duplicate,
            risk
        )

    with ThreadPoolExecutor(max_workers=2) as executor:

        futures = [
            executor.submit(worker, invoice)
            for invoice in invoices
        ]

        return [
            future.result(timeout=20)
            for future in futures
        ]


def test_concurrent_overbilling_prevented(concurrent_db):

    invoices = [
        make_invoice("INV-A", 15, "a" * 64),
        make_invoice("INV-B", 14, "b" * 64)
    ]

    results = register_simultaneously(invoices)

    assert sum(
        invoice_id is not None
        for invoice_id, message in results
    ) == 1

    with database.get_db() as db:

        count = db.scalar(
            select(func.count(Invoice.id))
        )

        billed = db.scalar(
            select(func.sum(InvoiceItem.quantity))
        )

        assert count == 1
        assert billed in (14, 15)
        assert billed <= 20


def test_concurrent_duplicate_prevented(concurrent_db):

    invoices = [
        make_invoice("INV-SAME", 5, "a" * 64),
        make_invoice("INV-SAME", 5, "b" * 64)
    ]

    results = register_simultaneously(invoices)

    assert sum(
        invoice_id is not None
        for invoice_id, message in results
    ) == 1

    with database.get_db() as db:

        assert db.scalar(
            select(func.count(Invoice.id))
        ) == 1


def test_concurrent_valid_invoices_allowed(concurrent_db):

    invoices = [
        make_invoice("INV-A", 8, "a" * 64),
        make_invoice("INV-B", 12, "b" * 64)
    ]

    results = register_simultaneously(invoices)

    assert all(
        invoice_id is not None
        for invoice_id, message in results
    )

    with database.get_db() as db:

        assert db.scalar(
            select(func.count(Invoice.id))
        ) == 2

        assert db.scalar(
            select(func.sum(InvoiceItem.quantity))
        ) == 20
