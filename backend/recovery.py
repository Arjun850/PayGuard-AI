import json
from datetime import datetime, timezone

from sqlalchemy import select, text

from backend.database import get_db
from backend.models import ProcessingRun, AuditLog, Invoice
from backend.processing_lock import processing_guard


def recover_interrupted_runs():

    with processing_guard(
        exclusive=True,
        blocking=False,
    ) as acquired:

        if not acquired:
            return {
                "status": "SKIPPED_LOCK_UNAVAILABLE",
                "recovered_count": 0,
            }

        with get_db() as db:

            db.execute(text("BEGIN IMMEDIATE"))

            runs = db.scalars(
                select(ProcessingRun).where(
                    ProcessingRun.status == "PROCESSING"
                )
            ).all()

            recovered = []

            for run in runs:

                registered = run.invoice_id is not None

                if registered:

                    registered_invoice = db.get(
                        Invoice, run.invoice_id
                    )

                    if registered_invoice is None:
                        raise RuntimeError(
                            "Registered invoice record is missing."
                        )

                    if registered_invoice.status == "PAYMENT_READY":
                        registered_invoice.status = "RECOVERY_HOLD"

                    message = (
                        "Processing interrupted after invoice "
                        "registration. Manual reconciliation "
                        "is required before payment."
                    )
                else:
                    message = (
                        "Processing interrupted before completion. "
                        "Payment is on hold. Reprocess the invoice."
                    )

                evidence = {
                    "recovery_reason": "INTERRUPTED_PROCESSING",
                    "interrupted_stage": run.current_stage,
                    "invoice_id": run.invoice_id,
                    "registration_preserved": registered,
                    "registered_invoice_status": (
                        registered_invoice.status
                        if registered else None
                    ),
                    "billing_balance_reserved": (
                        registered and registered_invoice.status in {
                            "PAYMENT_READY",
                            "APPROVED",
                            "PAID",
                            "RECOVERY_HOLD",
                        }
                    ),
                    "manual_review_required": registered,
                    "retry_allowed": not registered,
                }

                db.add(AuditLog(
                    run_id=run.run_id,
                    stage="RECOVERY",
                    action="RECOVER_INTERRUPTED_RUN",
                    status="ON_HOLD",
                    message=message,
                    evidence_json=json.dumps(evidence),
                ))

                db.flush()

                logs = db.scalars(
                    select(AuditLog)
                    .where(AuditLog.run_id == run.run_id)
                    .order_by(AuditLog.id)
                ).all()

                audit_trail = [
                    {
                        "stage": event.stage,
                        "action": event.action,
                        "status": event.status,
                        "message": event.message,
                        "evidence": json.loads(
                            event.evidence_json
                        ) if event.evidence_json else {},
                        "created_at": (
                            event.created_at.isoformat()
                            if event.created_at else None
                        ),
                    }
                    for event in logs
                ]

                result = {
                    "run_id": run.run_id,
                    "filename": run.filename,
                    "invoice_id": run.invoice_id,
                    "status": "FAILED",
                    "decision": "ON_HOLD",
                    "error": message,
                    "failed_stage": run.current_stage,
                    "processing_time_ms": run.processing_time_ms,
                    "recovery": evidence,
                    "audit_trail": audit_trail,
                }

                run.status = "FAILED"
                run.error_message = message
                run.result_json = json.dumps(
                    result, default=str
                )
                run.completed_at = datetime.now(
                    timezone.utc
                )

                recovered.append(run.run_id)

            return {
                "status": "RECOVERY_COMPLETED",
                "recovered_count": len(recovered),
                "recovered_run_ids": recovered,
            }
