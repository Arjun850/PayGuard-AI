"""Previously unseen synthetic PDFs. Only the provider response is stubbed."""
from copy import deepcopy
from pathlib import Path

import pymupdf
import pytest
from sqlalchemy import func, select, text

from backend import database, gemini_service, pipeline
from backend.master_data import master_transaction, create_vendor, create_purchase_order, record_receipt
from backend.models import Invoice
from tests.test_seeding import temporary_db


@pytest.fixture
def workspace(temporary_db, tmp_path, monkeypatch):
    database.init_db()
    vendor = dict(vendor_code="AUDIT-V", name="Copper Mill", gstin="07ABCDE1234F1Z1",
                  email="ap@example.com", bank_account="000123456789", ifsc="ABCD0000123")
    with master_transaction() as db:
        create_vendor(db, vendor)
        create_purchase_order(db, dict(po_number="CM-PO", vendor_code="AUDIT-V",
                              order_date="2025-01-01", currency="INR"), [
            dict(item_code="W", description="Casing", quantity=100, unit_price=10, tax_rate=0),
            dict(item_code="B", description="Casing bolt", quantity=10, unit_price=20, tax_rate=5)])
        for ref, code, qty in [("R1", "W", 60), ("R2", "W", 40), ("R3", "B", 10)]:
            record_receipt(db, dict(receipt_number=ref, po_number="CM-PO", item_code=code,
                                    received_quantity=qty, receipt_date="2025-01-02"))
    def run(number="CM-001", qty=30, *, fields=None, omit=None, extra="", title="Supplier tax invoice"):
        invoice = dict(invoice_number=number, invoice_date="2025-01-04", vendor_name=vendor["name"],
                       vendor_gstin=vendor["gstin"], bank_account=vendor["bank_account"],
                       ifsc_code=vendor["ifsc"], currency="INR", po_number="CM-PO",
                       subtotal=qty*10, tax_amount=0, total_amount=qty*10,
                       items=[dict(item_code="W", description="Casing", quantity=qty,
                                   unit_price=10, tax_rate=0, amount=qty*10)])
        invoice.update(fields or {})
        labels = dict(invoice_number="Invoice no.", invoice_date="Invoice date", bank_account="Account",
                      ifsc_code="IFSC", vendor_gstin="GSTIN", po_number="PO", currency="Currency",
                      total_amount="Amount due")
        lines = [title, "Copper Mill | delivery settlement"] + [
            f"{label}: {invoice[key]}" for key, label in labels.items() if key != omit
        ] + [f"Casing   {qty} units @ INR 10", extra]
        path = tmp_path / "statement.pdf"
        with pymupdf.open() as doc:
            doc.new_page().insert_text((60,70), "\n".join(lines))
            doc.save(path)
        def provider(**request):
            if "response_schema" in request:
                return deepcopy(invoice), {"attempt_count": 1}
            raise RuntimeError("No live explanation in fixture")
        monkeypatch.setattr(gemini_service, "generate_json", provider)
        before = count()
        result = pipeline.process_invoice(path)
        assert result["status"] == "COMPLETED"
        assert count() - before == int(result["decision"] == "PAYMENT_READY")
        assert result["audit_trail"][-1]["status"] == result["decision"]
        return result
    yield run
    with database.get_db() as db:
        assert db.scalar(text("PRAGMA integrity_check")) == "ok"
        assert db.execute(text("PRAGMA foreign_key_check")).all() == []


def count():
    with database.get_db() as db:
        return db.scalar(select(func.count(Invoice.id)))


@pytest.mark.parametrize("kwargs", [
    pytest.param(dict(omit="po_number"), id="A06-imagined-PO"),
    pytest.param(dict(extra="Purchase Order: SECOND-PO"), id="M07-M11-conflicting-orders"),
    pytest.param(dict(extra="Invoice no.: CM-SECOND"), id="I19-second-invoice"),
    pytest.param(dict(title="Pro-forma invoice"), id="I20-pro-forma"),
    pytest.param(dict(title="Sales receipt"), id="I21-receipt"),
    pytest.param(dict(title="Credit note"), id="F23-credit-note"),
    pytest.param(dict(extra="Currency: GBP"), id="I25-conflicting-currency"),
    pytest.param(dict(fields={"bank_account":"000123456788"}), id="V08-unauthorized-account"),
    pytest.param(dict(fields={"ifsc_code":"ABCD0000128"}), id="V07-unauthorized-ifsc"),
    pytest.param(dict(fields={"ifsc_code":"ABCD0000128","bank_account":"000123456788"}), id="V09-both-changed"),
])
def test_unseen_documents_stop_registration(workspace, kwargs):
    result = workspace(**kwargs)
    assert result["decision"] in {"MANUAL_REVIEW", "ON_HOLD", "BLOCKED"}
    assert not result["invoice_id"]


def test_independent_split_balance(workspace):
    assert workspace()["decision"] == "PAYMENT_READY"
    assert workspace("CM-002", 40)["decision"] == "PAYMENT_READY"
    assert workspace("CM-003", 40)["decision"] != "PAYMENT_READY"
    # A differently numbered 30-unit bill resembles the first one and needs investigation.
    third = workspace("CM-004", 30)
    assert third["duplicate"]["status"] == "POTENTIAL_DUPLICATE"
    assert not third["invoice_id"]
    with database.get_db() as db:
        assert db.scalar(select(func.sum(Invoice.total_amount))) == 70000
    assert workspace("CM/001",30,fields={"invoice_date":"2025-01-05"})["decision"] != "PAYMENT_READY"
