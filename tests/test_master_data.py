"""Trusted-record boundaries and an independent two-line invoice walkthrough."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import date
import json
from threading import Barrier

import pymupdf
import pytest
from sqlalchemy import func, select

from backend import database, gemini_service, master_data as master, pipeline
from backend.exposure import calculate_exposure
from backend.models import Invoice, MasterDataEvent
from tests.test_seeding import temporary_db


VENDOR = {
    "vendor_code": "V-RIVER", "name": "River Assembly", "gstin": "27ABCDE1234F1Z5",
    "email": "billing@river.example", "bank_account": "000123456789", "ifsc": "DEMO0123456",
}
ORDER = {"po_number": "PO-RIVER", "vendor_code": "V-RIVER", "currency": "INR",
         "order_date": "2025-03-02"}
LINES = [
    {"item_code": "PIN", "description": "Assembly pin", "quantity": 10, "unit_price": 100, "tax_rate": 18},
    {"item_code": "CAP", "description": "Thread cap", "quantity": 3, "unit_price": 200, "tax_rate": 5},
]


def receipt(code, quantity, number="GR-ONE", **changes):
    return {"receipt_number": number, "po_number": "PO-RIVER", "item_code": code,
            "received_quantity": quantity, "receipt_date": "2025-03-03", **changes}


@pytest.fixture
def workspace(temporary_db):
    database.init_db()
    with master.master_transaction() as db:
        master.create_vendor(db, VENDOR)
        master.create_purchase_order(db, ORDER, LINES)


def test_issued_order_and_bank_mask(workspace):
    assert master.list_purchase_orders()[0]["total_paise"] == 181000
    assert master.list_order_lines("PO-RIVER")[1]["tax_rate"] == 5
    assert master.list_vendors()[0]["bank_account"] == "••••6789"
    events = master.list_master_events()
    assert len(events) == 2
    assert {e["actor"] for e in events} == {"Shared workspace operator"}
    assert VENDOR["bank_account"] not in json.dumps(events)
    assert "••••6789" == events[-1]["after"]["bank_account"]


def test_case_insensitive_identity_and_rollback(workspace):
    for change in [{"vendor_code": "v-river", "gstin": "27ABCDE1235F1Z5"},
                   {"vendor_code": "OTHER", "gstin": "27abcde1234f1z5"}]:
        with pytest.raises(ValueError, match="already exists"), master.master_transaction() as db:
            master.create_vendor(db, VENDOR | change)

    with pytest.raises(ValueError, match="Line 2: Duplicate"), master.master_transaction() as db:
        master.create_vendor(db, VENDOR | {"vendor_code": "SECOND", "gstin": "27ABCDE1235F1Z5"})
        master.create_purchase_order(db, ORDER | {"po_number": "NEW"}, [LINES[0], LINES[0]])
    assert len(master.list_vendors()) == 1
    assert len(master.list_master_events()) == 2


@pytest.mark.parametrize("field,value", [
    ("bank_account", "12345"), ("gstin", "INVALID"), ("ifsc", "DEMO1234567"),
    ("email", "accounts@"), ("name", "Accounts\nTeam"),
])
def test_vendor_fields_reject_invalid_values(workspace, field, value):
    data = VENDOR | {"vendor_code": "ALT", "gstin": "27ABCDE1235F1Z5", field: value}
    with pytest.raises(ValueError), master.master_transaction() as db:
        master.create_vendor(db, data)
    assert len(master.list_vendors()) == 1


def test_status_and_stale_vendor_edits(workspace):
    original = master.list_vendors()[0]
    with master.master_transaction() as db:
        master.update_vendor(db, "v-river", name="River Industries", email=None, status="INACTIVE",
                             expected=original)
    with pytest.raises(ValueError, match="changed"), master.master_transaction() as db:
        master.update_vendor(db, "V-RIVER", name="River Assembly", email=None, status="ACTIVE",
                             expected=original)
    with pytest.raises(ValueError, match="active vendor"), master.master_transaction() as db:
        master.create_purchase_order(db, ORDER | {"po_number": "SECOND"}, LINES)
    with pytest.raises(ValueError, match="active vendor"), master.master_transaction() as db:
        master.record_receipt(db, receipt("PIN", 1))
    event = master.list_master_events()[0]
    assert event["before"] == original
    assert event["after"]["status"] == "INACTIVE"
    assert event["after"]["email"] is None


@pytest.mark.parametrize("field,value", [
    ("quantity", 0), ("quantity", -1), ("quantity", "1.2"), ("quantity", "1E999"),
    ("unit_price", 0), ("unit_price", "2.019"), ("unit_price", "NaN"),
    ("tax_rate", -1), ("tax_rate", 101), ("tax_rate", ".001"), ("description", ""),
])
def test_invalid_second_po_line_is_atomic(workspace, field, value):
    with pytest.raises(ValueError, match="Line 2:"), master.master_transaction() as db:
        master.create_purchase_order(db, ORDER | {"po_number": "ALT"},
                                     [LINES[0], LINES[1] | {field: value}])
    assert len(master.list_purchase_orders()) == 1


def test_half_paise_tax_rounds_once_per_line_and_order_limits(workspace):
    with master.master_transaction() as db:
        master.create_purchase_order(db, ORDER | {"po_number": "ROUND"},
                                     [LINES[0] | {"quantity": 1, "unit_price": ".05", "tax_rate": 10}])
    assert master.list_purchase_orders()[0]["total_paise"] == 6
    with pytest.raises(ValueError, match="already exists"), master.master_transaction() as db:
        master.create_purchase_order(db, ORDER | {"po_number": "po-river"}, LINES)
    with pytest.raises(ValueError, match="currency"), master.master_transaction() as db:
        master.create_purchase_order(db, ORDER | {"po_number": "ALT", "currency": "XYZ"}, LINES)
    with pytest.raises(ValueError, match="future"), master.master_transaction() as db:
        master.create_purchase_order(db, ORDER | {"po_number": "ALT", "order_date": "2999-10-11"}, LINES)


@pytest.mark.parametrize("changes,message", [
    ({"receipt_date": "2025-03-01"}, "precedes"), ({"receipt_date": "2025-02-29"}, "valid date"),
    ({"receipt_date": "2999-03-03"}, "future"), ({"received_quantity": 11}, "pending delivery"),
    ({"received_quantity": 0}, "positive whole"), ({"po_number": "MISSING"}, "does not exist"),
    ({"item_code": "OTHER"}, "does not belong"),
])
def test_receipt_limits_and_relationships(workspace, changes, message):
    with pytest.raises(ValueError, match=message), master.master_transaction() as db:
        master.record_receipt(db, receipt("PIN", 1) | changes)
    assert master.list_receipts() == []


def test_receipt_reference_per_item_and_safe_closure(workspace):
    with master.master_transaction() as db:
        master.record_receipt(db, receipt("PIN", 1))
        master.record_receipt(db, receipt("CAP", 1))
    with pytest.raises(ValueError, match="already exists"), master.master_transaction() as db:
        master.record_receipt(db, receipt("PIN", 1, "gr-one"))
    with pytest.raises(ValueError, match="Reconcile"), master.master_transaction() as db:
        master.close_purchase_order(db, ORDER["po_number"])
    with master.master_transaction() as db:
        master.create_purchase_order(db, ORDER | {"po_number": "CANCEL"}, LINES)
        master.close_purchase_order(db, "CANCEL")
    with pytest.raises(ValueError, match="open"), master.master_transaction() as db:
        master.record_receipt(db, receipt("PIN", 1, po_number="CANCEL"))
    assert len(master.list_receipts()) == 2


def test_simultaneous_receipts_cannot_exceed_order(workspace):
    barrier = Barrier(2, timeout=10)

    def deliver(reference):
        barrier.wait()
        try:
            with master.master_transaction() as db:
                master.record_receipt(db, receipt("PIN", 7, reference))
        except ValueError as exc:
            assert "pending delivery of 3" in str(exc)
            return False
        return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(deliver, ("GR-A", "GR-B"))) == [False, True]
    assert master.list_order_lines("PO-RIVER")[0]["received"] == 7
    assert len(master.list_master_events()) == 3


def synthetic_invoice(folder, pin_qty):
    """Create a real two-line PDF and the corresponding mock provider response."""
    items = [
        {"item_code": line["item_code"], "description": line["description"], "quantity": qty,
         "unit_price": line["unit_price"], "amount": qty * line["unit_price"], "tax_rate": line["tax_rate"]}
        for line, qty in zip(LINES, (pin_qty, 3))
    ]
    subtotal = sum(item["amount"] for item in items)
    tax = sum(item["amount"] * item["tax_rate"] // 100 for item in items)
    data = {
        "invoice_number": "RIVER-004", "invoice_date": date.today().isoformat(),
        "vendor_name": VENDOR["name"], "vendor_gstin": VENDOR["gstin"],
        "vendor_email": VENDOR["email"], "po_number": ORDER["po_number"], "currency": "INR",
        "bank_account": VENDOR["bank_account"], "ifsc_code": VENDOR["ifsc"],
        "payment_terms": "Net 30", "subtotal": subtotal, "tax_amount": tax,
        "total_amount": subtotal + tax, "items": items,
    }
    text = [
        f"Invoice: {data['invoice_number']}", f"Invoice date: {data['invoice_date']}",
        f"Vendor: {VENDOR['name']}", f"GSTIN: {VENDOR['gstin']}", f"Email: {VENDOR['email']}",
        f"PO: {ORDER['po_number']}", f"Account: {VENDOR['bank_account']}", f"IFSC: {VENDOR['ifsc']}",
        "Currency: INR", "Terms: Net 30",
        *[f"{i['item_code']} {i['description']} Qty {i['quantity']} Price {i['unit_price']} "
          f"Amount {i['amount']} Tax {i['tax_rate']}%" for i in items],
        f"Subtotal: {subtotal}", f"Tax: {tax}", f"Total: INR {subtotal + tax}",
    ]
    path = folder / f"river-{pin_qty}.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page().insert_text((40, 50), "\n".join(text))
        pdf.save(path)
    return path, data


def test_custom_business_from_partial_receipt_through_registered_duplicate(workspace, tmp_path, monkeypatch):
    original_pdf, original_fields = synthetic_invoice(tmp_path, 9)
    corrected_pdf, corrected_fields = synthetic_invoice(tmp_path, 8)

    def fake_provider(**request):
        if "response_schema" in request:
            rows = corrected_fields if "Qty 8 " in request["contents"] else original_fields
            return deepcopy(rows), {"attempt_count": 1}
        raise RuntimeError("Offline exception explanation uses the rule fallback.")

    monkeypatch.setattr(gemini_service, "generate_json", fake_provider)
    with master.master_transaction() as db:
        master.record_receipt(db, receipt("PIN", 2))
        master.record_receipt(db, receipt("CAP", 3))
    first = pipeline.process_invoice(original_pdf)
    assert first["status"] == "COMPLETED"
    assert first["decision"] in {"ON_HOLD", "MANUAL_REVIEW", "BLOCKED"}
    assert "PARTIAL_DELIVERY" in [c["code"] for c in first["matching"]["checks"]]
    assert not first["persistence"]["saved"]

    with master.master_transaction() as db:
        master.record_receipt(db, receipt("PIN", 6, "GR-TWO"))
    corrected = pipeline.process_invoice(corrected_pdf)
    assert corrected["invoice"]["grounding"]["status"] == "TEXT_MATCH"
    assert corrected["decision"] == "PAYMENT_READY"
    assert corrected["submission"]["supersedes_run_id"] == first["run_id"]
    assert corrected["persistence"]["saved"]
    duplicate = pipeline.process_invoice(corrected_pdf)
    assert duplicate["decision"] == "BLOCKED"
    assert duplicate["submission"]["submission_type"] == "DUPLICATE"
    assert not duplicate["persistence"]["saved"]

    po = master.list_purchase_orders()[0]
    assert (po["total_paise"], po["billed_paise"], po["remaining_paise"]) == (181000, 157400, 23600)
    assert [(i["received"], i["billed"]) for i in master.list_order_lines("PO-RIVER")] == [(8, 8), (3, 3)]
    with master.master_transaction() as db:
        master.close_purchase_order(db, "PO-RIVER")
    assert master.list_master_events()[0]["operation"] == "CLOSE"
    with database.get_db() as db:
        assert db.scalar(select(func.count(Invoice.id))) == 1
        assert db.scalar(select(func.count(MasterDataEvent.id))) == 6
    for result in (first, corrected, duplicate):
        assert result["audit_trail"][-1]["status"] == result["decision"]
    exposure = calculate_exposure(pipeline.get_processing_history())
    assert exposure["selected_invoice_identities"] == 1
    assert exposure["excluded"]["superseded"] == 1
    assert exposure["currencies"]["INR"]["decision_amounts_paise"]["PAYMENT_READY"] == 157400
    assert exposure["currencies"]["INR"]["confirmed_duplicate_exposure_paise"] == 157400

@pytest.mark.parametrize("field,value", [("quantity", "20%"), ("quantity", "₹2"), ("unit_price", "5%"),
                                           ("unit_price", "₹5"), ("tax_rate", "₹18")])
def test_procurement_rejects_mixed_units(field, value):
    line = dict(item_code="PART", description="Part", quantity="2", unit_price="5", tax_rate="0")
    line[field] = value
    with pytest.raises(ValueError):
        master.validate_order_line(line)
