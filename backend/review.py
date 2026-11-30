"""Append-only investigation notes for invoice exceptions."""

import json

from sqlalchemy import select, text

from backend.database import get_db
from backend.models import AuditLog, ProcessingRun


ACTIONS = {
    "REVIEW_NOTE": "Add note",
    "REQUEST_CORRECTION": "Request supplier correction",
    "REJECT_SUBMISSION": "Reject submission",
}
STATES = {
    "REQUEST_CORRECTION": "Awaiting correction",
    "REJECT_SUBMISSION": "Rejected",
}
REVIEW_DECISIONS = {"BLOCKED", "ON_HOLD", "MANUAL_REVIEW"}


def _exception_codes(result):
    factors = (result.get("risk") or {}).get("risk_factors", [])
    codes = {f["code"] for f in factors if f.get("code")}
    if result.get("failed_stage"):
        codes.add("PROCESSING_FAILURE")
    return sorted(codes)


def list_cases(limit=10000):
    with get_db() as db:
        runs = db.scalars(select(ProcessingRun).order_by(ProcessingRun.id.desc()).limit(limit)).all()
        events = db.execute(
            select(AuditLog.run_id, AuditLog.action)
            .where(AuditLog.stage == "HUMAN_REVIEW", AuditLog.action.in_(STATES))
            .order_by(AuditLog.id)
        )
        states = {run_id: STATES[action] for run_id, action in events}
        cases = []
        registered = set()
        for run in runs:
            result = json.loads(run.result_json or "{}")
            if run.invoice_id and result.get("decision") == "PAYMENT_READY":
                registered.add(run.invoice_key)
            if result.get("decision") not in REVIEW_DECISIONS:
                continue
            state = states.get(run.run_id, "Open")
            if run.superseded or (run.invoice_key and run.invoice_key in registered and not run.invoice_id):
                state = "Reverified"
            invoice = result.get("invoice") or {}
            cases.append({
                "run_id": run.run_id,
                "invoice": invoice.get("invoice_number") or run.filename,
                "vendor": invoice.get("vendor_name") or "Unverified",
                "decision": result["decision"],
                "exceptions": _exception_codes(result),
                "state": state,
            })
        return cases


def record_review(run_id, action, note):
    if action not in ACTIONS:
        raise ValueError("Choose a supported investigation action.")
    if not isinstance(note, str) or not 1 <= len(note.strip()) <= 2000:
        raise ValueError("Enter an investigation note of 1 to 2,000 characters.")
    with get_db() as db:
        db.execute(text("BEGIN IMMEDIATE"))
        run = db.scalar(select(ProcessingRun).where(ProcessingRun.run_id == run_id))
        result = json.loads(run.result_json or "{}") if run else {}
        if not run or run.superseded or result.get("decision") not in REVIEW_DECISIONS:
            raise ValueError("This run is no longer open for investigation.")
        if run.invoice_key and not run.invoice_id:
            newer = db.scalars(select(ProcessingRun.result_json).where(
                ProcessingRun.invoice_key == run.invoice_key, ProcessingRun.id > run.id,
                ProcessingRun.invoice_id.is_not(None), ProcessingRun.status == "COMPLETED"
            ))
            if any(json.loads(row or "{}").get("decision") == "PAYMENT_READY" for row in newer):
                raise ValueError("A later verified invoice has resolved this submission.")
        if db.scalar(select(AuditLog.id).where(
            AuditLog.run_id == run_id, AuditLog.stage == "HUMAN_REVIEW",
            AuditLog.action == "REJECT_SUBMISSION"
        ).limit(1)):
            raise ValueError("This submission has already been rejected.")
        db.add(AuditLog(
            run_id=run_id, stage="HUMAN_REVIEW", action=action,
            status=STATES.get(action, "RECORDED"), message=note.strip(),
            evidence_json=json.dumps({"actor": "Shared workspace operator", "decision": result["decision"]})
        ))
