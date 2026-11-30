"""Regression: the scanned sample must not collide with the genuine sample.

Extraction is mocked (no Gemini call). The real sample PDFs are used so
that file hashes are real. Order matters for the demo: genuine first,
then scanned.
"""

import json
from copy import deepcopy
from pathlib import Path
from unittest.mock import MagicMock

import pymupdf
import pytest

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

import backend.pipeline as pipeline
import backend.exception_handler as handler
from backend import database
from backend.seed_data import seed_database

SAMPLES = Path(__file__).resolve().parent.parent / "sample_invoices"

GENUINE = {
    "invoice_number": "INV-2026-001",
    "invoice_date": "2026-11-25",
    "vendor_name": "Bharat Steel Supplies",
    "vendor_gstin": "07DEMOA0001A1Z0",
    "vendor_email": "accounts@steel.example",
    "po_number": "PO-2026-001",
    "currency": "INR",
    "bank_account": "DEMO000000001",
    "ifsc_code": "DEMO0000001",
    "payment_terms": "Net 30 days",
    "subtotal": 200000,
    "tax_amount": 36000,
    "total_amount": 236000,
    "items": [{
        "item_code": "STEEL-01",
        "description": "Industrial Steel Sheets",
        "quantity": 100,
        "unit_price": 2000,
        "tax_rate": 18,
        "amount": 200000,
    }],
    "extraction_method": "PDF_TEXT",
    "grounding": {
        "status": "TEXT_MATCH",
        "checks": {
            "invoice_number": "FOUND",
            "total_amount": "FOUND",
            "bank_account": "FOUND",
        },
    },
}

SCANNED = {
    "invoice_number": "INV-2026-011",
    "invoice_date": "2026-11-25",
    "vendor_name": "Metro Electricals",
    "vendor_gstin": "07DEMOA0003A1Z0",
    "vendor_email": "accounts@metro.example",
    "po_number": "PO-2026-008",
    "currency": "INR",
    "bank_account": "DEMO000000003",
    "ifsc_code": "DEMO0000003",
    "payment_terms": "Net 30 days",
    "subtotal": 250000,
    "tax_amount": 45000,
    "total_amount": 295000,
    "items": [{
        "item_code": "MOTOR-02",
        "description": "Heavy Duty Electric Motors",
        "quantity": 10,
        "unit_price": 25000,
        "tax_rate": 18,
        "amount": 250000,
    }],
    "extraction_method": "GEMINI_VISION",
    "grounding": {
        "status": "VISION_UNVERIFIED",
        "method": "VISUAL_EXTRACTION",
        "checks": {
            "invoice_number": "NOT_INDEPENDENTLY_VERIFIED",
            "total_amount": "NOT_INDEPENDENTLY_VERIFIED",
            "bank_account": "NOT_INDEPENDENTLY_VERIFIED",
        },
        "decision_floor": "MANUAL_REVIEW",
    },
}


@pytest.fixture
def seeded(tmp_path, monkeypatch):

    engine = create_engine(
        f"sqlite:///{tmp_path / 'scan_sample.db'}",
        connect_args={"check_same_thread": False, "timeout": 30},
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, record):
        connection.execute("PRAGMA foreign_keys=ON")

    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(
        database,
        "SessionLocal",
        sessionmaker(
            bind=engine, autoflush=False, expire_on_commit=False
        ),
    )

    seed_database()

    monkeypatch.setenv("GEMINI_API_KEY", "synthetic-test-key")
    monkeypatch.setenv("GEMINI_MODEL", "test-primary-model")
    monkeypatch.setenv("GEMINI_FALLBACK_MODEL", "")
    monkeypatch.setenv("GEMINI_SECONDARY_FALLBACK_MODEL", "")

    def mock_extract(file_path):
        source = SCANNED if file_path.name.startswith("11") else GENUINE
        result = deepcopy(source)
        result["file_hash"] = pipeline.calculate_file_hash(file_path)
        result["source_file"] = file_path.name
        return result

    monkeypatch.setattr(pipeline, "extract_invoice", mock_extract)

    client = MagicMock()
    client.models.generate_content.return_value.text = json.dumps({
        "summary": "Review required.",
        "root_cause": "Verification checks did not pass.",
        "recommended_action": "Verify original records.",
        "resolution_steps": ["Review invoice.", "Verify records."],
        "responsible_team": "Accounts Payable",
    })
    monkeypatch.setattr(
        handler.gemini_service.genai,
        "Client",
        MagicMock(return_value=client),
    )

    yield
    engine.dispose()


def test_scanned_sample_is_single_page_image_only():

    with pymupdf.open(SAMPLES / "11_scanned_invoice.pdf") as document:
        assert len(document) == 1
        assert not document[0].get_text().strip()
        assert document[0].get_images()


def test_scanned_sample_hash_differs_from_genuine():

    assert (
        pipeline.calculate_file_hash(SAMPLES / "11_scanned_invoice.pdf")
        != pipeline.calculate_file_hash(SAMPLES / "01_genuine_invoice.pdf")
    )


def test_scanned_after_genuine_is_review_not_duplicate(seeded):

    genuine = pipeline.process_invoice(
        SAMPLES / "01_genuine_invoice.pdf"
    )

    assert genuine["decision"] == "PAYMENT_READY"
    assert genuine["invoice_id"] is not None

    scanned = pipeline.process_invoice(
        SAMPLES / "11_scanned_invoice.pdf"
    )

    assert scanned["status"] == "COMPLETED"
    assert scanned["duplicate"]["status"] == "CLEAR"
    assert scanned["decision"] == "MANUAL_REVIEW"
    assert scanned["invoice_id"] is None


def test_unverified_scan_with_mismatched_bank_is_blocked(seeded, monkeypatch):
    fields = deepcopy(SCANNED)
    fields["bank_account"] = "DEMO-MISREAD"
    monkeypatch.setattr(pipeline, "extract_invoice", lambda path: fields)

    result = pipeline.process_invoice(SAMPLES / "11_scanned_invoice.pdf")

    assert result["decision"] == "BLOCKED"
    assert result["invoice_id"] is None
    assert {"EXTRACTION_UNVERIFIED", "BANK_MISMATCH"} <= {
        factor["code"] for factor in result["risk"]["risk_factors"]
    }
    evidence = next(check["evidence"] for check in result["matching"]["checks"]
                    if check["code"] == "BANK_MISMATCH")
    assert evidence == {"account_matches": False, "ifsc_matches": True}
