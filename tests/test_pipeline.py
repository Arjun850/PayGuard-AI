import json
from copy import deepcopy
from unittest.mock import MagicMock

import pytest

from sqlalchemy import create_engine, event, select, func
from sqlalchemy.orm import sessionmaker
from sqlalchemy.exc import IntegrityError

import backend.database as database
import backend.pipeline as pipeline
import backend.exception_handler as handler

from backend.models import (
    Base,
    Vendor,
    PurchaseOrder,
    PurchaseOrderItem,
    GoodsReceipt,
    Invoice,
    InvoiceItem,
    ProcessingRun,
    AuditLog
)


@pytest.fixture
def test_db(monkeypatch):

    engine = create_engine("sqlite:///:memory:")

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)

    Session = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False
    )

    monkeypatch.setattr(database, "SessionLocal", Session)

    with database.get_db() as db:

        db.add(
            Vendor(
                id=1,
                vendor_code="TEST-V001",
                name="Test Vendor",
                gstin="07DEMOA0001A1Z0",
                bank_account="TESTBANK001",
                ifsc="TESTIFSC001",
                status="ACTIVE"
            )
        )

        db.flush()

        db.add(
            PurchaseOrder(
                id=1,
                po_number="PO-TEST-001",
                vendor_id=1,
                order_date="2026-11-25",
                currency="INR",
                total_amount=11800000,
                status="OPEN"
            )
        )

        db.flush()

        db.add(
            PurchaseOrderItem(
                id=1,
                po_id=1,
                item_code="ITEM-001",
                description="Test Product",
                quantity=100,
                unit_price=100000,
                tax_rate_bps=1800
            )
        )

        db.flush()

        db.add(
            GoodsReceipt(
                receipt_number="GR-TEST-001",
                po_item_id=1,
                received_quantity=50,
                receipt_date="2026-11-25"
            )
        )

    yield Session

    engine.dispose()


@pytest.fixture
def invoice():

    return {
        "invoice_number": "INV-TEST-001",
        "invoice_date": "2026-11-25",
        "vendor_name": "Test Vendor",
        "vendor_gstin": "07DEMOA0001A1Z0",
        "vendor_email": "test@example.com",
        "po_number": "PO-TEST-001",
        "currency": "INR",
        "bank_account": "TESTBANK001",
        "ifsc_code": "TESTIFSC001",
        "payment_terms": "Net 30 days",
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


@pytest.fixture
def pdf_file(tmp_path):

    import pymupdf

    path = tmp_path / "test_invoice.pdf"

    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((50, 50), "Test Invoice")
        document.save(str(path))

    return path


@pytest.fixture
def setup_pipeline(test_db, invoice, monkeypatch):

    monkeypatch.setenv(
        "GEMINI_API_KEY", "synthetic-test-key"
    )
    monkeypatch.setenv(
        "GEMINI_MODEL", "test-primary-model"
    )
    monkeypatch.setenv(
        "GEMINI_FALLBACK_MODEL", ""
    )
    monkeypatch.setenv(
        "GEMINI_SECONDARY_FALLBACK_MODEL", ""
    )


    def mock_extract(file_path):

        result = deepcopy(invoice)

        result["file_hash"] = (
            pipeline.calculate_file_hash(file_path)
        )

        result["source_file"] = file_path.name

        return result

    monkeypatch.setattr(
        pipeline,
        "extract_invoice",
        mock_extract
    )

    client = MagicMock()

    client.models.generate_content.return_value.text = (
        json.dumps({
            "summary": "Financial exception detected.",
            "root_cause": "Verification checks did not pass.",
            "recommended_action": "Verify original records.",
            "resolution_steps": [
                "Review invoice.",
                "Verify supporting records.",
                "Obtain human approval."
            ],
            "responsible_team": "Accounts Payable"
        })
    )

    monkeypatch.setattr(
        handler.gemini_service.genai,
        "Client",
        MagicMock(return_value=client)
    )

    return invoice


def update_quantity(invoice, quantity):

    invoice["items"][0]["quantity"] = quantity
    invoice["items"][0]["amount"] = quantity * 1000

    invoice["subtotal"] = quantity * 1000
    invoice["tax_amount"] = quantity * 180
    invoice["total_amount"] = quantity * 1180


def count_records(model):

    with database.get_db() as db:

        return db.scalar(
            select(func.count()).select_from(model)
        )


def test_genuine_invoice(setup_pipeline, pdf_file):

    result = pipeline.process_invoice(pdf_file)

    assert result["status"] == "COMPLETED"
    assert result["decision"] == "PAYMENT_READY"
    assert result["risk"]["risk_score"] == 0
    assert result["persistence"]["saved"] is True
    assert result["invoice_id"] is not None


def test_duplicate_invoice(setup_pipeline, pdf_file):

    first = pipeline.process_invoice(pdf_file)
    second = pipeline.process_invoice(pdf_file)

    assert first["decision"] == "PAYMENT_READY"
    assert second["decision"] == "BLOCKED"
    assert second["duplicate"]["status"] == "DUPLICATE"
    assert second["persistence"]["saved"] is False

    assert count_records(Invoice) == 1


def test_changed_bank_details(setup_pipeline, pdf_file):

    setup_pipeline["bank_account"] = "CHANGEDBANK999"

    result = pipeline.process_invoice(pdf_file)

    assert result["status"] == "COMPLETED"
    assert result["decision"] == "BLOCKED"
    assert result["risk"]["risk_score"] == 90
    assert result["persistence"]["saved"] is False
    assert count_records(Invoice) == 0


def test_partial_delivery(setup_pipeline, pdf_file):

    update_quantity(setup_pipeline, 60)

    result = pipeline.process_invoice(pdf_file)

    assert result["status"] == "COMPLETED"
    assert result["decision"] == "MANUAL_REVIEW"
    assert result["risk"]["risk_score"] == 35
    assert result["persistence"]["saved"] is False


def test_incorrect_financial_totals(
    setup_pipeline, pdf_file
):

    setup_pipeline["total_amount"] = 15000

    result = pipeline.process_invoice(pdf_file)

    assert result["status"] == "COMPLETED"
    assert result["validation"]["is_valid"] is False
    assert result["decision"] == "ON_HOLD"
    assert result["persistence"]["saved"] is False


def test_missing_pdf_file(setup_pipeline, tmp_path):

    result = pipeline.process_invoice(
        tmp_path / "missing.pdf"
    )

    assert result["status"] == "FAILED"
    assert result["decision"] == "ON_HOLD"
    assert result["failed_stage"] == "UPLOAD"


def test_unsupported_file_format(
    setup_pipeline, tmp_path
):

    path = tmp_path / "invoice.txt"
    path.write_text("Unsupported invoice")

    result = pipeline.process_invoice(path)

    assert result["status"] == "FAILED"
    assert result["decision"] == "ON_HOLD"
    assert result["failed_stage"] == "UPLOAD"


def test_ai_extraction_failure(
    setup_pipeline, pdf_file, monkeypatch
):

    def failed_extraction(file_path):
        raise RuntimeError("Simulated extraction failure")

    monkeypatch.setattr(
        pipeline,
        "extract_invoice",
        failed_extraction
    )

    result = pipeline.process_invoice(pdf_file)

    assert result["status"] == "FAILED"
    assert result["decision"] == "ON_HOLD"
    assert result["failed_stage"] == "EXTRACTION"

    assert count_records(Invoice) == 0


def test_database_insertion_failure(
    setup_pipeline, pdf_file, monkeypatch
):

    def failed_save(*args, **kwargs):

        raise IntegrityError(
            "INSERT",
            {},
            Exception("Simulated database failure")
        )

    monkeypatch.setattr(
        pipeline,
        "save_invoice",
        failed_save
    )

    result = pipeline.process_invoice(pdf_file)

    assert result["status"] == "COMPLETED"
    assert result["risk"]["decision"] == "PAYMENT_READY"
    assert result["decision"] == "ON_HOLD"
    assert result["persistence"]["saved"] is False
    assert result["invoice_id"] is None


def test_invoice_persistence(setup_pipeline, pdf_file):

    result = pipeline.process_invoice(pdf_file)

    assert result["persistence"]["saved"] is True

    with database.get_db() as db:

        record = db.get(
            Invoice,
            result["invoice_id"]
        )

        assert record is not None
        assert record.invoice_number == "INV-TEST-001"
        assert record.status == "PAYMENT_READY"
        assert record.subtotal == 1000000
        assert record.tax_amount == 180000
        assert record.total_amount == 1180000

        item = db.scalar(
            select(InvoiceItem).where(
                InvoiceItem.invoice_id == record.id
            )
        )

        assert item is not None
        assert item.quantity == 10
        assert item.po_item_id == 1
        assert item.unit_price == 100000
        assert item.tax_amount == 180000


def test_audit_trail(setup_pipeline, pdf_file):

    result = pipeline.process_invoice(pdf_file)

    expected_stages = [
        "UPLOAD",
        "EXTRACTION",
        "VALIDATION",
        "MATCHING",
        "DUPLICATE_DETECTION",
        "RISK_ASSESSMENT",
        "EXCEPTION_RESOLUTION",
        "PERSISTENCE",
        "FINAL_DECISION"
    ]

    actual_stages = [
        entry["stage"]
        for entry in result["audit_trail"]
    ]

    assert actual_stages == expected_stages
    assert count_records(AuditLog) == 9

    assert result["audit_trail"][-1]["status"] == (
        "PAYMENT_READY"
    )


def test_processing_history(setup_pipeline, pdf_file):

    first = pipeline.process_invoice(pdf_file)
    second = pipeline.process_invoice(pdf_file)

    history = pipeline.get_processing_history()

    assert len(history) == 2
    assert count_records(ProcessingRun) == 2

    assert history[0]["run_id"] == second["run_id"]
    assert history[1]["run_id"] == first["run_id"]

    assert history[0]["result"]["decision"] == "BLOCKED"

    assert history[1]["result"]["decision"] == (
        "PAYMENT_READY"
    )

    assert history[0]["status"] == "COMPLETED"
    assert history[1]["status"] == "COMPLETED"
def test_persistence_failure_resolution_consistency(
    setup_pipeline, pdf_file, monkeypatch
):

    def failed_save(*args, **kwargs):

        raise IntegrityError(
            "INSERT",
            {},
            Exception("Simulated database failure")
        )

    monkeypatch.setattr(
        pipeline,
        "save_invoice",
        failed_save
    )

    result = pipeline.process_invoice(pdf_file)

    assert result["status"] == "COMPLETED"

    assert result["risk"]["decision"] == "PAYMENT_READY"

    assert result["decision"] == "ON_HOLD"

    assert result["resolution"]["payment_decision"] == "ON_HOLD"

    assert result["resolution"]["requires_review"] is True

    assert result["resolution"]["priority"] == "HIGH"

    assert result["resolution"]["generated_by"] == "RULE_ENGINE"

    assert result["persistence"]["saved"] is False

    assert result["invoice_id"] is None

    assert count_records(Invoice) == 0

    final_event = result["audit_trail"][-1]

    assert final_event["status"] == "ON_HOLD"

    assert final_event["evidence"]["requires_review"] is True

    assert final_event["evidence"]["final_payment_decision"] == "ON_HOLD"

    assert final_event["evidence"]["original_risk_decision"] == "PAYMENT_READY"

def create_corrected_pdf(pdf_file):

    import pymupdf

    corrected = pdf_file.parent / "corrected_invoice.pdf"

    with pymupdf.open() as document:
        page = document.new_page()
        page.insert_text((50, 50), "Corrected Test Invoice")
        document.save(str(corrected))

    return corrected


def get_run(run_id):

    with database.get_db() as db:

        return db.scalar(
            select(ProcessingRun).where(
                ProcessingRun.run_id == run_id
            )
        )


def test_original_submission_tracking(
    setup_pipeline, pdf_file
):

    result = pipeline.process_invoice(pdf_file)

    assert result["decision"] == "PAYMENT_READY"
    assert result["submission"]["submission_type"] == "ORIGINAL"

    record = get_run(result["run_id"])

    assert record.invoice_key == "VENDOR:1:INV-TEST-001"
    assert record.submission_type == "ORIGINAL"


def test_duplicate_submission_tracking(
    setup_pipeline, pdf_file
):

    pipeline.process_invoice(pdf_file)

    second = pipeline.process_invoice(pdf_file)

    assert second["submission"]["submission_type"] == "DUPLICATE"
    assert second["decision"] == "BLOCKED"
    assert count_records(Invoice) == 1


def test_repeat_rejected_submission(
    setup_pipeline, pdf_file
):

    setup_pipeline["bank_account"] = "CHANGEDBANK999"

    first = pipeline.process_invoice(pdf_file)
    second = pipeline.process_invoice(pdf_file)

    assert first["decision"] == "BLOCKED"
    assert second["decision"] == "BLOCKED"

    assert second["submission"]["submission_type"] == "REPEAT_SUBMISSION"

    assert get_run(first["run_id"]).superseded is False


def test_successful_corrected_resubmission(
    setup_pipeline, pdf_file
):

    setup_pipeline["bank_account"] = "CHANGEDBANK999"

    first = pipeline.process_invoice(pdf_file)

    assert first["decision"] == "BLOCKED"

    setup_pipeline["bank_account"] = "TESTBANK001"

    corrected = create_corrected_pdf(pdf_file)

    second = pipeline.process_invoice(corrected)

    assert second["submission"]["submission_type"] == "CORRECTED_RESUBMISSION"
    assert second["decision"] == "PAYMENT_READY"
    assert second["persistence"]["saved"] is True

    assert get_run(first["run_id"]).superseded is True

    assert get_run(second["run_id"]).supersedes_run_id == first["run_id"]

    assert count_records(Invoice) == 1


def test_unsuccessful_correction_not_superseded(
    setup_pipeline, pdf_file
):

    setup_pipeline["bank_account"] = "CHANGEDBANK999"

    first = pipeline.process_invoice(pdf_file)

    corrected = create_corrected_pdf(pdf_file)

    second = pipeline.process_invoice(corrected)

    assert second["submission"]["submission_type"] == "CORRECTED_RESUBMISSION"
    assert second["decision"] == "BLOCKED"

    assert get_run(first["run_id"]).superseded is False

    assert get_run(second["run_id"]).supersedes_run_id is None

    assert count_records(Invoice) == 0


def test_retry_after_failed_extraction(
    setup_pipeline, pdf_file, monkeypatch
):

    original_extract = pipeline.extract_invoice

    def failed_extraction(file_path):
        raise RuntimeError("Temporary extraction failure")

    monkeypatch.setattr(
        pipeline,
        "extract_invoice",
        failed_extraction
    )

    first = pipeline.process_invoice(pdf_file)

    assert first["status"] == "FAILED"

    monkeypatch.setattr(
        pipeline,
        "extract_invoice",
        original_extract
    )

    second = pipeline.process_invoice(pdf_file)

    assert second["submission"]["submission_type"] == "RETRY"
    assert second["decision"] == "PAYMENT_READY"

    assert get_run(first["run_id"]).superseded is False


def test_submission_history_fields(
    setup_pipeline, pdf_file
):

    pipeline.process_invoice(pdf_file)

    history = pipeline.get_processing_history()

    assert history[0]["submission_type"] == "ORIGINAL"
    assert history[0]["invoice_key"] == "VENDOR:1:INV-TEST-001"
    assert history[0]["superseded"] is False
    assert history[0]["supersedes_run_id"] is None


def test_corrected_submission_persistence_failure(
    setup_pipeline, pdf_file, monkeypatch
):
    original_bank = setup_pipeline["bank_account"]

    setup_pipeline["bank_account"] = "CHANGEDBANK999"

    first = pipeline.process_invoice(pdf_file)

    assert first["decision"] == "BLOCKED"

    setup_pipeline["bank_account"] = original_bank

    corrected = create_corrected_pdf(pdf_file)

    def failed_save(*args, **kwargs):
        return None, "Simulated database registration failure."

    monkeypatch.setattr(
        pipeline, "save_invoice", failed_save
    )

    second = pipeline.process_invoice(corrected)

    assert second["submission"]["submission_type"] == (
        "CORRECTED_RESUBMISSION"
    )

    assert second["decision"] == "ON_HOLD"
    assert second["persistence"]["saved"] is False

    assert get_run(first["run_id"]).superseded is False
    assert get_run(second["run_id"]).supersedes_run_id is None

    assert count_records(Invoice) == 0


def test_registered_invoice_cannot_be_resubmitted_as_correction(
    setup_pipeline, pdf_file
):
    first = pipeline.process_invoice(pdf_file)

    assert first["decision"] == "PAYMENT_READY"

    corrected = create_corrected_pdf(pdf_file)

    second = pipeline.process_invoice(corrected)

    assert second["submission"]["submission_type"] == "DUPLICATE"
    assert second["decision"] == "BLOCKED"

    assert get_run(first["run_id"]).superseded is False
    assert count_records(Invoice) == 1


def test_detailed_financial_audit(
    setup_pipeline, pdf_file
):
    result = pipeline.process_invoice(pdf_file)

    assert result["decision"] == "PAYMENT_READY"

    audit = {
        entry["stage"]: entry["evidence"]
        for entry in result["audit_trail"]
    }

    assert "financial_evidence" in audit["VALIDATION"]
    assert "issues" in audit["VALIDATION"]
    assert "checks" in audit["MATCHING"]
    assert "decision_constraints" in audit["FINAL_DECISION"]


def test_registration_revalidation_evidence(
    setup_pipeline, pdf_file
):
    result = pipeline.process_invoice(pdf_file)

    evidence = result["persistence"]["registration_evidence"]

    assert evidence["attempted"] is True
    assert evidence["transaction_policy"] == "BEGIN_IMMEDIATE"
    assert evidence["matching"]["status"] == "MATCHED"
    assert evidence["duplicate"]["status"] == "CLEAR"


def test_registered_invoice_history_link(
    setup_pipeline, pdf_file
):
    result = pipeline.process_invoice(pdf_file)

    run = get_run(result["run_id"])

    assert run.invoice_id == result["invoice_id"]
    assert run.status == "COMPLETED"


def test_late_duplicate_blocks_payment(
    setup_pipeline, pdf_file, monkeypatch
):
    def late_duplicate(*args, **kwargs):

        kwargs["registration_evidence"]["duplicate"] = {
            "is_duplicate": True,
            "status": "DUPLICATE"
        }

        return None, "Final registration duplicate check failed."

    monkeypatch.setattr(
        pipeline, "save_invoice", late_duplicate
    )

    result = pipeline.process_invoice(pdf_file)

    assert result["risk"]["decision"] == "PAYMENT_READY"
    assert result["decision"] == "BLOCKED"
    assert result["resolution"]["payment_decision"] == "BLOCKED"
    assert result["invoice_id"] is None


def test_accounting_reconciliation_prevents_registration(
    setup_pipeline, pdf_file
):
    setup_pipeline["subtotal"] += 0.01
    setup_pipeline["total_amount"] += 0.01

    result = pipeline.process_invoice(pdf_file)

    assert result["invoice_id"] is None
    assert result["decision"] != "PAYMENT_READY"
    assert result["persistence"]["saved"] is False


# --------------------------------------------------
# LIVE STAGE CALLBACK TESTS
# --------------------------------------------------

EXPECTED_LIVE_STAGES = [
    "UPLOAD",
    "EXTRACTION",
    "VALIDATION",
    "MATCHING",
    "DUPLICATE_DETECTION",
    "RISK_ASSESSMENT",
    "EXCEPTION_RESOLUTION",
    "PERSISTENCE",
    "FINAL_DECISION",
]


def test_live_callback_stage_order(setup_pipeline, pdf_file):
    from backend.pipeline import process_invoice

    events = []

    def callback(stage, status, detail):
        events.append((stage, status, detail))

    result = process_invoice(
        pdf_file,
        on_stage=callback,
    )

    assert result["status"] == "COMPLETED"
    assert result["decision"] == "PAYMENT_READY"

    assert len(events) == 18

    assert [
        stage for stage, status, detail in events
        if status == "RUNNING"
    ] == EXPECTED_LIVE_STAGES

    expected_statuses = [
        "SUCCESS",
        "SUCCESS",
        "PASSED",
        "MATCHED",
        "CLEAR",
        "SUCCESS",
        "SUCCESS",
        "SUCCESS",
        "PAYMENT_READY",
    ]

    for index, stage in enumerate(EXPECTED_LIVE_STAGES):
        started = events[index * 2]
        finished = events[index * 2 + 1]

        assert started[0] == stage
        assert started[1] == "RUNNING"

        assert finished[0] == stage
        assert finished[1] == expected_statuses[index]

        assert started[2]["elapsed_ms"] == 0
        assert isinstance(
            finished[2]["elapsed_ms"], int
        )
        assert finished[2]["elapsed_ms"] >= 0
        assert finished[2]["message"]


def test_live_callback_extraction_failure(
    setup_pipeline, pdf_file, monkeypatch
):
    from backend import pipeline

    events = []

    def fail_extraction(*args, **kwargs):
        raise RuntimeError(
            "Simulated extraction failure"
        )

    monkeypatch.setattr(
        pipeline,
        "extract_invoice",
        fail_extraction,
    )

    result = pipeline.process_invoice(
        pdf_file,
        on_stage=lambda stage, status, detail:
            events.append((stage, status)),
    )

    assert result["status"] == "FAILED"
    assert result["decision"] == "ON_HOLD"
    assert result["failed_stage"] == "EXTRACTION"

    assert events == [
        ("UPLOAD", "RUNNING"),
        ("UPLOAD", "SUCCESS"),
        ("EXTRACTION", "RUNNING"),
        ("EXTRACTION", "FAILED"),
    ]


def test_live_callback_missing_file(
    setup_pipeline, tmp_path
):
    from backend.pipeline import process_invoice

    events = []

    result = process_invoice(
        tmp_path / "missing.pdf",
        on_stage=lambda stage, status, detail:
            events.append((stage, status)),
    )

    assert result["status"] == "FAILED"
    assert result["decision"] == "ON_HOLD"

    assert events == [
        ("UPLOAD", "RUNNING"),
        ("UPLOAD", "FAILED"),
    ]


def test_live_callback_duplicate_decision(
    setup_pipeline, pdf_file
):
    from backend.pipeline import process_invoice

    first = process_invoice(pdf_file)

    assert first["decision"] == "PAYMENT_READY"

    events = []

    result = process_invoice(
        pdf_file,
        on_stage=lambda stage, status, detail:
            events.append((stage, status)),
    )

    assert result["status"] == "COMPLETED"
    assert result["decision"] == "BLOCKED"

    assert (
        "DUPLICATE_DETECTION", "DUPLICATE"
    ) in events

    assert (
        "PERSISTENCE", "NOT_REGISTERED"
    ) in events

    assert events[-1] == (
        "FINAL_DECISION", "BLOCKED"
    )


def test_callback_failure_does_not_change_decision(
    setup_pipeline, pdf_file
):
    from backend.pipeline import process_invoice

    def broken_callback(stage, status, detail):
        raise RuntimeError(
            "Simulated UI callback failure"
        )

    result = process_invoice(
        pdf_file,
        on_stage=broken_callback,
    )

    assert result["status"] == "COMPLETED"
    assert result["decision"] == "PAYMENT_READY"
    assert result["invoice_id"] is not None


def test_final_callback_after_database_commit(
    setup_pipeline, pdf_file
):
    from backend.pipeline import process_invoice
    from backend.database import get_db
    from backend.models import ProcessingRun
    from sqlalchemy import select

    committed_statuses = []

    def callback(stage, status, detail):

        if (
            stage == "FINAL_DECISION"
            and status == "PAYMENT_READY"
        ):
            with get_db() as db:
                run = db.scalar(
                    select(ProcessingRun)
                    .order_by(ProcessingRun.id.desc())
                    .limit(1)
                )

                committed_statuses.append(
                    (run.status, run.invoice_id)
                )

    result = process_invoice(
        pdf_file,
        on_stage=callback,
    )

    assert committed_statuses == [
        ("COMPLETED", result["invoice_id"])
    ]


# --------------------------------------------------
# PERMANENT STAGE TIMING TESTS
# --------------------------------------------------


def test_stage_timings_saved_in_database(
    setup_pipeline, pdf_file
):
    import json
    from backend.pipeline import process_invoice

    result = process_invoice(pdf_file)

    assert result["decision"] == "PAYMENT_READY"

    timings = result["stage_timings"]

    assert list(timings) == EXPECTED_LIVE_STAGES
    assert len(timings) == 9

    for stage, detail in timings.items():
        assert isinstance(detail["elapsed_ms"], int)
        assert detail["elapsed_ms"] >= 0
        assert detail["status"]
        assert detail["message"]

    run = get_run(result["run_id"])

    saved_result = json.loads(run.result_json)

    assert saved_result["stage_timings"] == timings

    assert timings["FINAL_DECISION"]["status"] == (
        "PAYMENT_READY"
    )


def test_callback_and_saved_timings_consistent(
    setup_pipeline, pdf_file
):
    from backend.pipeline import process_invoice

    callback_timings = {}

    def callback(stage, status, detail):
        if status != "RUNNING":
            callback_timings[stage] = {
                "status": status,
                **detail,
            }

    result = process_invoice(
        pdf_file,
        on_stage=callback,
    )

    assert len(callback_timings) == 9
    assert callback_timings == result["stage_timings"]


def test_failed_stage_timings_saved(
    setup_pipeline, pdf_file, monkeypatch
):
    import json
    from backend import pipeline

    def fail_extraction(*args, **kwargs):
        raise RuntimeError(
            "Simulated extraction failure"
        )

    monkeypatch.setattr(
        pipeline,
        "extract_invoice",
        fail_extraction,
    )

    result = pipeline.process_invoice(pdf_file)

    assert result["status"] == "FAILED"
    assert result["decision"] == "ON_HOLD"

    timings = result["stage_timings"]

    assert list(timings) == [
        "UPLOAD",
        "EXTRACTION",
    ]

    assert timings["UPLOAD"]["status"] == "SUCCESS"
    assert timings["EXTRACTION"]["status"] == "FAILED"

    run = get_run(result["run_id"])

    saved_result = json.loads(run.result_json)

    assert saved_result["stage_timings"] == timings


# --------------------------------------------------
# AI RELIABILITY INTEGRATION TESTS
# --------------------------------------------------


def test_pipeline_extraction_model_fallback(
    setup_pipeline, pdf_file, monkeypatch
):
    import json
    from unittest.mock import MagicMock
    from google.genai import errors
    from backend import pipeline, extraction, gemini_service

    monkeypatch.setenv(
        "GEMINI_FALLBACK_MODEL", "test-fallback-model"
    )

    monkeypatch.setattr(
        pipeline,
        "extract_invoice",
        extraction.extract_invoice,
    )

    response = MagicMock()
    response.text = json.dumps(setup_pipeline)

    client = MagicMock()

    client.models.generate_content.side_effect = [
        errors.ClientError(
            429,
            {
                "error": {
                    "code": 429,
                    "message": "Simulated rate limit",
                }
            },
        ),
        response,
    ]

    monkeypatch.setattr(
        gemini_service.genai,
        "Client",
        MagicMock(return_value=client),
    )

    import pymupdf
    from pathlib import Path

    with pymupdf.open() as document:

        page = document.new_page()

        page.insert_text(
            (50, 50),
            f"Invoice: {setup_pipeline['invoice_number']}",
        )

        page.insert_text(
            (50, 80),
            f"Total: INR {setup_pipeline['total_amount']}",
        )

        page.insert_text(
            (50, 110),
            f"Bank Account: {setup_pipeline['bank_account']}",
        )

        Path(pdf_file).write_bytes(document.tobytes())

    result = pipeline.process_invoice(pdf_file)

    assert result["status"] == "COMPLETED"
    assert result["decision"] == "PAYMENT_READY"

    metadata = result["invoice"]["ai_metadata"]

    assert metadata["fallback_used"] is True
    assert metadata["model_used"] == "test-fallback-model"
    assert metadata["attempt_count"] == 2

    run = get_run(result["run_id"])
    saved = json.loads(run.result_json)

    assert saved["invoice"]["ai_metadata"] == metadata


def test_pipeline_extraction_api_failure_on_hold(
    setup_pipeline, pdf_file, monkeypatch
):
    import json
    from unittest.mock import MagicMock
    from google.genai import errors
    from backend import pipeline, extraction, gemini_service

    monkeypatch.setattr(
        pipeline,
        "extract_invoice",
        extraction.extract_invoice,
    )

    client = MagicMock()

    client.models.generate_content.side_effect = (
        errors.ClientError(
            401,
            {
                "error": {
                    "code": 401,
                    "message": "Private API diagnostic",
                }
            },
        )
    )

    monkeypatch.setattr(
        gemini_service.genai,
        "Client",
        MagicMock(return_value=client),
    )

    result = pipeline.process_invoice(pdf_file)

    assert result["status"] == "FAILED"
    assert result["decision"] == "ON_HOLD"
    assert result["failed_stage"] == "EXTRACTION"

    assert result.get("invoice_id") is None

    assert result["ai_failure"]["attempt_count"] == 1

    assert result["ai_failure"]["attempts"][0][
        "reason"
    ] == "HTTP_401"

    assert "Private API diagnostic" not in result["error"]

    run = get_run(result["run_id"])
    saved = json.loads(run.result_json)

    assert saved["ai_failure"] == result["ai_failure"]


def test_pipeline_resolution_api_failure_preserves_decision(
    setup_pipeline, pdf_file, monkeypatch
):
    from unittest.mock import MagicMock
    from google.genai import errors
    from backend import pipeline, gemini_service

    setup_pipeline["bank_account"] = "UNVERIFIED-BANK"

    client = MagicMock()

    client.models.generate_content.side_effect = (
        errors.ClientError(
            429,
            {
                "error": {
                    "code": 429,
                    "message": "Simulated rate limit",
                }
            },
        )
    )

    monkeypatch.setattr(
        gemini_service.genai,
        "Client",
        MagicMock(return_value=client),
    )

    result = pipeline.process_invoice(pdf_file)

    assert result["status"] == "COMPLETED"
    assert result["decision"] == "BLOCKED"

    assert result["resolution"]["generated_by"] == (
        "RULE_BASED_FALLBACK"
    )

    assert result["resolution"]["payment_decision"] == (
        "BLOCKED"
    )

    assert result["resolution"]["ai_metadata"][
        "status"
    ] == "AI_UNAVAILABLE"

    assert result.get("invoice_id") is None


def test_late_duplicate_takes_priority_over_billing_balance(
    setup_pipeline, pdf_file, monkeypatch
):
    from backend import pipeline

    update_quantity(setup_pipeline, 50)

    original_save = pipeline.save_invoice

    competing_invoice_ids = []

    def competing_registration(*args, **kwargs):

        existing_id, message = original_save(
            *args[:5]
        )

        assert existing_id is not None, message

        competing_invoice_ids.append(existing_id)

        return original_save(*args, **kwargs)

    monkeypatch.setattr(
        pipeline,
        "save_invoice",
        competing_registration,
    )

    result = pipeline.process_invoice(pdf_file)

    assert result["status"] == "COMPLETED"

    assert result["risk"]["decision"] == (
        "PAYMENT_READY"
    )

    assert result["decision"] == "BLOCKED"

    assert result["invoice_id"] is None
    assert result["persistence"]["saved"] is False

    duplicate = result["persistence"][
        "registration_evidence"
    ]["duplicate"]

    assert duplicate["status"] == "DUPLICATE"
    assert duplicate["is_duplicate"] is True

    assert len(competing_invoice_ids) == 1

    from backend.models import Invoice

    assert count_records(Invoice) == 1


def test_post_registration_exception_preserves_invoice(
    setup_pipeline, pdf_file, monkeypatch
):
    import json

    from backend import pipeline, database
    from backend.models import Invoice, InvoiceItem

    original_update = pipeline.update_processing_run

    def fail_finalization(run_id, **values):

        if values.get("status") == "COMPLETED":

            raise RuntimeError(
                "Simulated post-registration finalization failure."
            )

        return original_update(run_id, **values)

    monkeypatch.setattr(
        pipeline,
        "update_processing_run",
        fail_finalization,
    )

    result = pipeline.process_invoice(pdf_file)

    assert result["status"] == "FAILED"
    assert result["decision"] == "ON_HOLD"
    assert result["invoice_id"] is not None

    assert result["recovery"]["registration_preserved"] is True
    assert result["recovery"]["billing_balance_reserved"] is True
    assert result["recovery"]["retry_allowed"] is False
    assert result["recovery"]["manual_review_required"] is True

    assert result["resolution"]["payment_decision"] == "ON_HOLD"

    with database.get_db() as db:

        invoice = db.get(
            Invoice, result["invoice_id"]
        )

        assert invoice.status == "RECOVERY_HOLD"

    assert count_records(Invoice) == 1
    assert count_records(InvoiceItem) == 1

    run = get_run(result["run_id"])

    assert run.status == "FAILED"
    assert run.invoice_id == result["invoice_id"]

    saved = json.loads(run.result_json)

    assert saved["decision"] == "ON_HOLD"
    assert saved["recovery"] == result["recovery"]

    assert saved["audit_trail"][-1]["action"] == (
        "FINALIZATION_FAILURE"
    )


def test_unverified_extraction_requires_manual_review(
    setup_pipeline, pdf_file
):
    from backend import pipeline

    setup_pipeline["grounding"] = {
        "status": "UNVERIFIED",
        "checks": {
            "invoice_number": "FOUND",
            "total_amount": "NOT_FOUND",
        },
    }

    result = pipeline.process_invoice(pdf_file)

    assert result["status"] == "COMPLETED"
    assert result["decision"] == "MANUAL_REVIEW"
    assert result["invoice_id"] is None


def test_grounding_cannot_override_blocked_decision(
    setup_pipeline, pdf_file
):
    from backend import pipeline

    setup_pipeline["bank_account"] = "UNVERIFIED-BANK"

    setup_pipeline["grounding"] = {
        "status": "UNVERIFIED",
        "checks": {
            "invoice_number": "FOUND",
            "total_amount": "NOT_FOUND",
        },
    }

    result = pipeline.process_invoice(pdf_file)

    assert result["decision"] == "BLOCKED"
    assert result["invoice_id"] is None


def test_verified_grounding_allows_valid_invoice(
    setup_pipeline, pdf_file
):
    from backend import pipeline

    setup_pipeline["grounding"] = {
        "status": "TEXT_MATCH",
        "checks": {
            "invoice_number": "FOUND",
            "total_amount": "FOUND",
            "bank_account": "FOUND",
        },
    }

    result = pipeline.process_invoice(pdf_file)

    assert result["decision"] == "PAYMENT_READY"
    assert result["invoice_id"] is not None


def test_vision_invoice_cannot_be_payment_ready(
    setup_pipeline, pdf_file
):
    from backend import pipeline

    setup_pipeline["extraction_method"] = "GEMINI_VISION"

    setup_pipeline["grounding"] = {
        "status": "VISION_UNVERIFIED",
        "method": "VISUAL_EXTRACTION",
        "checks": {
            "invoice_number": "NOT_INDEPENDENTLY_VERIFIED",
            "total_amount": "NOT_INDEPENDENTLY_VERIFIED",
        },
        "decision_floor": "MANUAL_REVIEW",
    }

    result = pipeline.process_invoice(pdf_file)

    assert result["status"] == "COMPLETED"
    assert result["decision"] == "MANUAL_REVIEW"
    assert result["invoice_id"] is None


def test_vision_cannot_bypass_grounding_constraint(
    setup_pipeline, pdf_file
):
    from backend import pipeline

    setup_pipeline["extraction_method"] = "GEMINI_VISION"

    setup_pipeline["grounding"] = {
        "status": "TEXT_MATCH",
        "checks": {
            "invoice_number": "FOUND",
            "total_amount": "FOUND",
            "bank_account": "FOUND",
        },
    }

    result = pipeline.process_invoice(pdf_file)

    assert result["status"] == "COMPLETED"
    assert result["decision"] == "MANUAL_REVIEW"
    assert result["invoice_id"] is None
