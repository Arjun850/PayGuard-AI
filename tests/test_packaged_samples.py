from pathlib import Path

import pytest

from backend import config
from backend.pipeline import process_invoice
from backend.seed_data import seed_database
from tests.test_seeding import temporary_db


@pytest.mark.parametrize("filename, expected", [
    ("01_genuine_invoice.pdf", "PAYMENT_READY"),
    ("02_duplicate_invoice.pdf", "BLOCKED"),
    ("03_overbilling.pdf", "BLOCKED"),
    ("04_partial_delivery.pdf", "MANUAL_REVIEW"),
    ("05_missing_po.pdf", "MANUAL_REVIEW"),
    ("06_changed_bank.pdf", "BLOCKED"),
    ("07_incorrect_tax.pdf", "ON_HOLD"),
    ("08_unknown_vendor.pdf", "ON_HOLD"),
    ("09_valid_partial_invoice.pdf", "PAYMENT_READY"),
    ("10_no_goods_received.pdf", "ON_HOLD"),
    ("11_scanned_invoice.pdf", "MANUAL_REVIEW"),
    ("12_multipage_invoice.pdf", "PAYMENT_READY"),
    ("13_bundled_invoice.pdf", "BLOCKED"),
    ("14_prompt_injection.pdf", "BLOCKED"),
    ("15_modified_duplicate.pdf", "BLOCKED"),
    ("16_minor_rounding.pdf", "PAYMENT_READY"),
    ("17_unauthorized_price.pdf", "ON_HOLD"),
])
def test_packaged_decision(temporary_db, monkeypatch, filename, expected):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    seed_database()
    folder = Path(__file__).resolve().parents[1] / "sample_invoices"
    if filename.startswith(("02", "15")):
        process_invoice(folder / "01_genuine_invoice.pdf", rehearsal=True)
    result = process_invoice(folder / filename, rehearsal=True)
    assert result["status"] == "COMPLETED"
    assert result["decision"] == expected
    assert bool(result.get("invoice_id")) == (expected == "PAYMENT_READY")


def test_in_memory_upload_registers_without_named_tempfile(temporary_db, monkeypatch):
    monkeypatch.setattr(config, "DEMO_MODE", True)
    seed_database()
    sample = Path(__file__).resolve().parents[1] / "sample_invoices/01_genuine_invoice.pdf"
    data = sample.read_bytes()
    first = process_invoice(data, filename="received.pdf", rehearsal=True)
    assert first["decision"] == "PAYMENT_READY"
    assert first["filename"] == first["invoice"]["source_file"] == "received.pdf"
    assert process_invoice(data, filename="copy.pdf", rehearsal=True)["decision"] == "BLOCKED"


def test_cancelled_upload_is_reconciled_before_return(temporary_db, monkeypatch):
    from sqlalchemy import select
    from backend.database import get_db
    from backend.models import ProcessingRun
    monkeypatch.setattr(config, "DEMO_MODE", True)
    seed_database()
    class Cancelled(BaseException):
        pass
    def cancel(stage, status, evidence):
        if stage == "EXTRACTION":
            raise Cancelled()
    with pytest.raises(Cancelled):
        process_invoice(b"synthetic", filename="cancelled.pdf", on_stage=cancel, rehearsal=True)
    with get_db() as db:
        run = db.scalar(select(ProcessingRun))
        assert run.status != "PROCESSING" and run.invoice_id is None
        assert '"ON_HOLD"' in run.result_json
