
import json
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import select, delete, text

from backend.database import get_db
from backend.models import AuditLog


def log_event(
    run_id,
    stage,
    action,
    status,
    message,
    evidence=None
):

    with get_db() as db:

        entry = AuditLog(
            run_id=run_id,
            stage=stage,
            action=action,
            status=status,
            message=message,
            evidence_json=json.dumps(
                evidence if evidence is not None else {},
                default=str,
                ensure_ascii=False
            ),
            created_at=datetime.now(timezone.utc)
        )

        db.add(entry)
        db.commit()

        return entry.id


def get_audit_trail(run_id):

    with get_db() as db:

        records = db.scalars(
            select(AuditLog)
            .where(AuditLog.run_id == run_id)
            .order_by(AuditLog.id.asc())
        ).all()

        trail = []

        for record in records:

            try:
                evidence = json.loads(
                    record.evidence_json or "{}"
                )
            except (ValueError, TypeError):
                evidence = {}

            trail.append({
                "id": record.id,
                "run_id": record.run_id,
                "stage": record.stage,
                "action": record.action,
                "status": record.status,
                "message": record.message,
                "evidence": evidence,
                "created_at": (
                    record.created_at.isoformat()
                    if record.created_at else None
                )
            })

        return trail


if __name__ == "__main__":

    test_run_id = str(uuid4())

    try:

        # Create parent processing run first

        with get_db() as db:

            db.execute(
                text("""
                    INSERT INTO processing_runs (
                        run_id,
                        filename,
                        status,
                        current_stage,
                        started_at
                    )
                    VALUES (
                        :run_id,
                        :filename,
                        :status,
                        :current_stage,
                        CURRENT_TIMESTAMP
                    )
                """),
                {
                    "run_id": test_run_id,
                    "filename": "audit_test.pdf",
                    "status": "PROCESSING",
                    "current_stage": "EXTRACTION"
                }
            )

            db.commit()

        print("Temporary processing run created.")

        # Test audit event 1

        log_event(
            run_id=test_run_id,
            stage="EXTRACTION",
            action="EXTRACT_INVOICE",
            status="SUCCESS",
            message="Invoice extracted successfully.",
            evidence={
                "invoice_number": "INV-2026-001"
            }
        )

        # Test audit event 2

        log_event(
            run_id=test_run_id,
            stage="VALIDATION",
            action="VALIDATE_INVOICE",
            status="SUCCESS",
            message="Financial validation passed."
        )

        # Test audit event 3

        log_event(
            run_id=test_run_id,
            stage="RISK_ASSESSMENT",
            action="CALCULATE_RISK",
            status="SUCCESS",
            message="Risk assessment completed.",
            evidence={
                "risk_score": 0,
                "decision": "PAYMENT_READY"
            }
        )

        trail = get_audit_trail(test_run_id)

        print("PayGuard AI - Audit Logging System")
        print("=" * 60)
        print(json.dumps(trail, indent=4))
        print("=" * 60)

        assert len(trail) == 3

        assert [event["stage"] for event in trail] == [
            "EXTRACTION",
            "VALIDATION",
            "RISK_ASSESSMENT"
        ]

        print("Audit records created:", len(trail))
        print("Audit logging test: PASSED")

    finally:

        with get_db() as db:

            # Delete child records first

            db.execute(
                delete(AuditLog).where(
                    AuditLog.run_id == test_run_id
                )
            )

            # Delete parent processing run

            db.execute(
                text("""
                    DELETE FROM processing_runs
                    WHERE run_id = :run_id
                """),
                {"run_id": test_run_id}
            )

            db.commit()

        print("Temporary audit records removed.")
        print("Temporary processing run removed.")
