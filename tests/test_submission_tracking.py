import pytest

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import backend.database as database

from backend.models import Base, ProcessingRun

from backend.submission_tracking import (
    build_invoice_key,
    classify_submission
)


@pytest.fixture
def history_db(monkeypatch):

    engine = create_engine("sqlite:///:memory:")

    Base.metadata.create_all(engine)

    Session = sessionmaker(
        bind=engine,
        expire_on_commit=False
    )

    monkeypatch.setattr(
        database, "SessionLocal", Session
    )

    yield

    engine.dispose()


@pytest.fixture
def invoice(history_db):

    return {
        "invoice_number": "INV-001",
        "file_hash": "b" * 64
    }


def add_run(**overrides):

    values = {
        "run_id": "previous-run",
        "filename": "previous.pdf",
        "invoice_key": "VENDOR:1:INV-001",
        "file_hash": "a" * 64,
        "status": "COMPLETED",
        "submission_type": "ORIGINAL",
        "superseded": False
    }

    values.update(overrides)

    with database.get_db() as db:
        db.add(ProcessingRun(**values))


def classify(invoice, vendor_id=1, duplicate=False):

    return classify_submission(
        invoice,
        vendor_id,
        {
            "is_duplicate": duplicate,
            "status": "DUPLICATE" if duplicate else "CLEAR"
        },
        "current-run"
    )


def test_normalized_invoice_key(invoice):

    invoice["invoice_number"] = "  inv-001  "

    assert build_invoice_key(
        invoice, 1
    ) == "VENDOR:1:INV-001"


def test_original_submission(invoice):

    assert classify(invoice)["submission_type"] == "ORIGINAL"


def test_registered_duplicate(invoice):

    assert classify(
        invoice, duplicate=True
    )["submission_type"] == "DUPLICATE"


def test_repeat_submission(invoice):

    add_run(file_hash=invoice["file_hash"])

    assert classify(
        invoice
    )["submission_type"] == "REPEAT_SUBMISSION"


def test_corrected_resubmission(invoice):

    add_run()

    result = classify(invoice)

    assert result["submission_type"] == "CORRECTED_RESUBMISSION"
    assert result["supersedes_run_id"] == "previous-run"


def test_retry_after_extraction_failure(invoice):

    add_run(
        status="FAILED",
        invoice_key=None,
        file_hash=invoice["file_hash"]
    )

    assert classify(invoice)["submission_type"] == "RETRY"


def test_current_run_excluded(invoice):

    add_run(run_id="current-run")

    assert classify(invoice)["submission_type"] == "ORIGINAL"


def test_processing_run_excluded(invoice):

    add_run(status="PROCESSING")

    assert classify(invoice)["submission_type"] == "ORIGINAL"


def test_superseded_record_excluded(invoice):

    add_run(superseded=True)

    assert classify(invoice)["submission_type"] == "ORIGINAL"


def test_different_vendor(invoice):

    add_run()

    assert classify(
        invoice, vendor_id=2
    )["submission_type"] == "ORIGINAL"


def test_unverified_vendor(invoice):

    assert classify(
        invoice, vendor_id=None
    )["submission_type"] == "UNCLASSIFIED"


def test_classification_does_not_modify_history(invoice):

    add_run()

    classify(invoice)

    with database.get_db() as db:

        record = db.query(ProcessingRun).first()

        assert record.superseded is False


def test_duplicate_overrides_resubmission(invoice):

    add_run()

    result = classify(invoice, duplicate=True)

    assert result["submission_type"] == "DUPLICATE"
    assert result["supersedes_run_id"] is None
