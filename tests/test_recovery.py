import json

from sqlalchemy import select, func

from backend import database
from backend.models import (
    ProcessingRun,
    Invoice,
    AuditLog,
)
from backend.recovery import recover_interrupted_runs
from backend.processing_lock import processing_guard

from tests.test_seeding import temporary_db
from tests.test_demo_reset import demo_db


def create_interrupted_run(
    run_id="INTERRUPTED-001",
    stage="EXTRACTION",
):
    with database.get_db() as db:
        db.add(ProcessingRun(
            run_id=run_id,
            filename="interrupted.pdf",
            status="PROCESSING",
            current_stage=stage,
        ))


def get_run(run_id):
    with database.get_db() as db:
        return db.scalar(
            select(ProcessingRun).where(
                ProcessingRun.run_id == run_id
            )
        )


def test_interrupted_extraction_recovered(temporary_db):

    database.init_db()
    create_interrupted_run()

    result = recover_interrupted_runs()

    assert result["recovered_count"] == 1

    run = get_run("INTERRUPTED-001")

    assert run.status == "FAILED"
    assert run.completed_at is not None

    saved = json.loads(run.result_json)

    assert saved["decision"] == "ON_HOLD"
    assert saved["failed_stage"] == "EXTRACTION"
    assert saved["recovery"]["retry_allowed"] is True


def test_recovery_is_idempotent(temporary_db):

    database.init_db()
    create_interrupted_run()

    first = recover_interrupted_runs()
    second = recover_interrupted_runs()

    assert first["recovered_count"] == 1
    assert second["recovered_count"] == 0

    with database.get_db() as db:
        count = db.scalar(
            select(func.count()).select_from(AuditLog)
        )

        assert count == 1


def test_active_processing_not_interrupted(temporary_db):

    database.init_db()
    create_interrupted_run()

    with processing_guard() as acquired:

        assert acquired is True

        result = recover_interrupted_runs()

        assert result["status"] == (
            "SKIPPED_LOCK_UNAVAILABLE"
        )

        assert result["recovered_count"] == 0

    run = get_run("INTERRUPTED-001")

    assert run.status == "PROCESSING"


def test_completed_runs_not_modified(demo_db):

    result = recover_interrupted_runs()

    assert result["recovered_count"] == 0

    run = get_run("RESET-RUN-001")

    assert run.status == "COMPLETED"
    assert run.invoice_id is not None


def test_registered_invoice_preserved_after_crash(demo_db):

    with database.get_db() as db:

        run = db.scalar(
            select(ProcessingRun).where(
                ProcessingRun.run_id == "RESET-RUN-001"
            )
        )

        invoice_id = run.invoice_id

        run.status = "PROCESSING"
        run.current_stage = "FINAL_DECISION"

    result = recover_interrupted_runs()

    assert result["recovered_count"] == 1

    run = get_run("RESET-RUN-001")

    assert run.status == "FAILED"
    assert run.invoice_id == invoice_id

    saved = json.loads(run.result_json)

    assert saved["decision"] == "ON_HOLD"

    assert saved["recovery"][
        "registration_preserved"
    ] is True

    assert saved["recovery"][
        "manual_review_required"
    ] is True

    assert saved["recovery"]["retry_allowed"] is False

    with database.get_db() as db:
        assert db.get(Invoice, invoice_id) is not None


def test_recovery_audit_evidence(temporary_db):

    database.init_db()
    create_interrupted_run(stage="MATCHING")

    recover_interrupted_runs()

    run = get_run("INTERRUPTED-001")
    saved = json.loads(run.result_json)

    event = saved["audit_trail"][-1]

    assert event["stage"] == "RECOVERY"
    assert event["status"] == "ON_HOLD"

    assert event["evidence"][
        "interrupted_stage"
    ] == "MATCHING"


def test_automatic_startup_recovery(temporary_db):
    from backend.startup import initialize_application

    database.init_db()
    create_interrupted_run()

    result = initialize_application(False)

    assert result["status"] == "INITIALIZED"
    assert result["recovery"]["recovered_count"] == 1

    run = get_run("INTERRUPTED-001")

    assert run.status == "FAILED"

    saved = json.loads(run.result_json)

    assert saved["decision"] == "ON_HOLD"


def test_startup_recovery_respects_active_lock(temporary_db):
    from backend.startup import initialize_application

    database.init_db()
    create_interrupted_run()

    with processing_guard() as acquired:

        assert acquired is True

        result = initialize_application(False)

        assert result["recovery"]["status"] == (
            "SKIPPED_LOCK_UNAVAILABLE"
        )

    assert get_run("INTERRUPTED-001").status == "PROCESSING"

    result = initialize_application(False)

    assert result["recovery"]["recovered_count"] == 1
    assert get_run("INTERRUPTED-001").status == "FAILED"






def test_recovered_invoice_reserves_billing_balance(demo_db):
    from backend.matching import match_invoice
    from backend.models import (
        Vendor,
        PurchaseOrder,
        PurchaseOrderItem,
    )
    from decimal import Decimal

    with database.get_db() as db:

        run = db.scalar(
            select(ProcessingRun).where(
                ProcessingRun.run_id == "RESET-RUN-001"
            )
        )

        registered = db.get(Invoice, run.invoice_id)
        invoice_id = registered.id

        vendor = db.get(Vendor, registered.vendor_id)
        po = db.get(PurchaseOrder, registered.po_id)

        items = db.scalars(
            select(PurchaseOrderItem).where(
                PurchaseOrderItem.po_id == po.id
            )
        ).all()

        subtotal = sum(
            item.quantity * item.unit_price
            for item in items
        )

        candidate = {
            "invoice_number": "RECOVERY-BALANCE-TEST",
            "invoice_date": "2026-11-25",
            "vendor_name": vendor.name,
            "vendor_gstin": vendor.gstin,
            "po_number": po.po_number,
            "currency": po.currency,
            "bank_account": vendor.bank_account,
            "ifsc_code": vendor.ifsc,
            "subtotal": str(Decimal(subtotal) / 100),
            "tax_amount": str(
                Decimal(po.total_amount - subtotal) / 100
            ),
            "total_amount": str(
                Decimal(po.total_amount) / 100
            ),
            "items": [
                {
                    "item_code": item.item_code,
                    "description": item.description,
                    "quantity": item.quantity,
                    "unit_price": str(
                        Decimal(item.unit_price) / 100
                    ),
                    "tax_rate": str(
                        Decimal(item.tax_rate_bps) / 100
                    ),
                    "amount": str(
                        Decimal(
                            item.quantity * item.unit_price
                        ) / 100
                    ),
                }
                for item in items
            ],
        }

        run.status = "PROCESSING"
        run.current_stage = "FINAL_DECISION"

    before = match_invoice(candidate)

    assert before["status"] == "FAILED"

    assert any(
        check.get("code") == "PO_MONETARY_LIMIT_EXCEEDED"
        for check in before["checks"]
    )

    recovered = recover_interrupted_runs()

    assert recovered["recovered_count"] == 1

    with database.get_db() as db:

        invoice = db.get(Invoice, invoice_id)

        assert invoice.status == "RECOVERY_HOLD"

    after = match_invoice(candidate)

    assert after["status"] == "FAILED"

    assert after["checks"] == before["checks"]


def test_initialization_can_defer_recovery(temporary_db):
    from backend.startup import initialize_application

    database.init_db()
    create_interrupted_run()

    result = initialize_application(
        False,
        recover=False,
    )

    assert "recovery" not in result

    assert get_run(
        "INTERRUPTED-001"
    ).status == "PROCESSING"

    recovery = recover_interrupted_runs()

    assert recovery["recovered_count"] == 1

    assert get_run(
        "INTERRUPTED-001"
    ).status == "FAILED"
