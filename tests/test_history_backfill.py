import json

from sqlalchemy import select

from backend.database import get_db
from backend.models import ProcessingRun
from backend.history_backfill import backfill_history

from tests.test_pipeline import (
    test_db,
    invoice,
    pdf_file,
    setup_pipeline,
    create_corrected_pdf
)

from backend.pipeline import process_invoice


def make_legacy():

    with get_db() as db:

        for record in db.scalars(
            select(ProcessingRun)
        ).all():

            record.invoice_key = None
            record.submission_type = "UNCLASSIFIED"


def snapshot():

    with get_db() as db:

        return [
            {
                "invoice_key": record.invoice_key,
                "submission_type": record.submission_type,
                "invoice_id": record.invoice_id,
                "result_json": record.result_json,
                "superseded": record.superseded
            }
            for record in db.scalars(
                select(ProcessingRun)
                .order_by(ProcessingRun.id)
            ).all()
        ]


def test_dry_run_does_not_modify_database(
    setup_pipeline, pdf_file
):

    process_invoice(pdf_file)

    make_legacy()

    before = snapshot()

    report = backfill_history()

    assert report["updated"] == 1
    assert snapshot() == before


def test_apply_preserves_original_results(
    setup_pipeline, pdf_file
):

    process_invoice(pdf_file)

    make_legacy()

    before = snapshot()

    report = backfill_history(apply=True)

    after = snapshot()

    assert report["updated"] == 1

    assert after[0]["invoice_key"] == (
        "VENDOR:1:INV-TEST-001"
    )

    assert after[0]["submission_type"] == "ORIGINAL"

    for field in [
        "invoice_id",
        "result_json",
        "superseded"
    ]:
        assert after[0][field] == before[0][field]


def test_backfill_is_idempotent(
    setup_pipeline, pdf_file
):

    process_invoice(pdf_file)

    make_legacy()

    backfill_history(apply=True)

    before = snapshot()

    report = backfill_history(apply=True)

    assert report["updated"] == 0
    assert report["skipped"] == 1
    assert snapshot() == before


def test_historical_duplicate_classification(
    setup_pipeline, pdf_file
):

    process_invoice(pdf_file)
    process_invoice(pdf_file)

    make_legacy()

    report = backfill_history(apply=True)

    assert report["updated"] == 2

    records = snapshot()

    assert records[0]["submission_type"] == "ORIGINAL"
    assert records[1]["submission_type"] == "DUPLICATE"


def test_unverified_identity_skipped(
    setup_pipeline, pdf_file
):

    process_invoice(pdf_file)

    make_legacy()

    with get_db() as db:

        record = db.scalar(select(ProcessingRun))

        result = json.loads(record.result_json)

        result["matching"]["checks"] = []

        record.result_json = json.dumps(result)

    report = backfill_history(apply=True)

    assert report["updated"] == 0
    assert report["skipped"] == 1
    assert snapshot()[0]["invoice_key"] is None
