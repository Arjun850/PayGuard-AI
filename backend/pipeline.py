import json
import time

from pathlib import Path
from uuid import uuid4
from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime, timezone

from sqlalchemy import select, or_, text, func
from sqlalchemy.exc import IntegrityError

from backend.document_reader import DocumentError
from backend.database import get_db
from backend.models import Invoice, InvoiceItem, ProcessingRun
from backend.extraction import extract_invoice, calculate_file_hash
from backend.validation import validate_invoice
from backend.matching import match_invoice
from backend.duplicate_detection import detect_duplicate
from backend.submission_tracking import classify_submission
from backend.risk_engine import calculate_risk
from backend.exception_handler import resolve_exception
from backend.audit import log_event, get_audit_trail


def utc_now():
    return datetime.now(timezone.utc)


def to_paise(value):

    return int(
        (Decimal(str(value)) * 100).quantize(
            Decimal("1"),
            rounding=ROUND_HALF_UP
        )
    )


def to_tax_rate(value):

    return Decimal(
        str(value or 0).replace("%", "").strip()
    )


def create_processing_run(run_id, filename):

    with get_db() as db:

        run = ProcessingRun(
            run_id=run_id,
            filename=filename,
            status="PROCESSING",
            current_stage="UPLOAD",
            started_at=utc_now()
        )

        db.add(run)


def update_processing_run(run_id, **values):

    with get_db() as db:

        run = db.scalar(
            select(ProcessingRun).where(
                ProcessingRun.run_id == run_id
            )
        )

        if run is None:
            raise ValueError("Processing run not found.")

        failure_result = None

        if (
            values.get("status") == "FAILED"
            and values.get("result_json")
        ):

            failure_result = json.loads(
                values["result_json"]
            )

            if run.invoice_id is not None:

                from backend.models import AuditLog

                registered = db.get(
                    Invoice, run.invoice_id
                )

                if registered is None:
                    raise RuntimeError(
                        "Registered invoice record is missing."
                    )

                if registered.status == "PAYMENT_READY":
                    registered.status = "RECOVERY_HOLD"

                message = (
                    "Invoice registration preserved. "
                    "Finalization failed. Manual reconciliation "
                    "is required before payment."
                )

                evidence = {
                    "recovery_reason": "FINALIZATION_FAILURE",
                    "invoice_id": registered.id,
                    "registration_preserved": True,
                    "registered_invoice_status": registered.status,
                    "manual_review_required": True,
                    "retry_allowed": False,
                    "billing_balance_reserved": (
                        registered.status in {
                            "PAYMENT_READY",
                            "APPROVED",
                            "PAID",
                            "RECOVERY_HOLD",
                        }
                    ),
                }

                failure_result["invoice_id"] = registered.id
                failure_result["decision"] = "ON_HOLD"
                failure_result["recovery"] = evidence

                persistence = failure_result.get("persistence") or {}
                persistence.update({
                    "saved": True,
                    "message": message,
                })

                failure_result["persistence"] = persistence

                failure_result["resolution"] = {
                    "summary": message,
                    "root_cause": "Post-registration finalization failure.",
                    "recommended_action": "Hold payment pending reconciliation.",
                    "resolution_steps": [
                        "Verify the registered invoice.",
                        "Reconcile the processing and accounting records.",
                        "Obtain authorized human approval before payment.",
                    ],
                    "responsible_team": "Accounts Payable",
                    "requires_review": True,
                    "generated_by": "RULE_BASED_RECOVERY",
                    "payment_decision": "ON_HOLD",
                    "priority": "HIGH",
                }

                event = AuditLog(
                    run_id=run_id,
                    stage="RECOVERY",
                    action="FINALIZATION_FAILURE",
                    status="ON_HOLD",
                    message=message,
                    evidence_json=json.dumps(evidence),
                )

                db.add(event)
                db.flush()

                failure_result.setdefault(
                    "audit_trail", []
                ).append({
                    "stage": event.stage,
                    "action": event.action,
                    "status": event.status,
                    "message": event.message,
                    "evidence": evidence,
                    "created_at": (
                        event.created_at.isoformat()
                        if event.created_at else None
                    ),
                })

                values["result_json"] = json.dumps(
                    failure_result, default=str
                )

        for key, value in values.items():
            setattr(run, key, value)

        # Supersede previous history only after successful registration.
        if (
            run.status == "COMPLETED"
            and run.invoice_id is not None
            and run.supersedes_run_id
            and run.submission_type == "CORRECTED_RESUBMISSION"
        ):

            previous = db.scalar(
                select(ProcessingRun).where(
                    ProcessingRun.run_id == run.supersedes_run_id,
                    ProcessingRun.invoice_key == run.invoice_key,
                    ProcessingRun.invoice_id.is_(None),
                    ProcessingRun.status == "COMPLETED",
                    ProcessingRun.superseded.is_(False)
                )
            )

            if previous is not None:
                previous.superseded = True

        return failure_result


def save_invoice(
    invoice, validation, matching, duplicate, risk,
    registration_evidence=None, run_id=None
):

    if registration_evidence is None:
        registration_evidence = {}

    registration_evidence["attempted"] = False

    # Invalid or unverified invoices remain in processing history.

    if not validation.get("is_valid"):
        return None, "Financial validation failed."

    if not matching.get("vendor_id"):
        return None, "Vendor could not be verified."

    if duplicate.get("status") != "CLEAR":
        return None, "Duplicate or potential duplicate detected."

    if risk["decision"] != "PAYMENT_READY":
        return None, "Invoice requires review before registration."

    subtotal = to_paise(invoice["subtotal"])
    tax_amount = to_paise(invoice["tax_amount"])
    total_amount = to_paise(invoice["total_amount"])

    if total_amount != subtotal + tax_amount:
        return None, "Financial totals do not reconcile."

    prepared_items = []

    matched_items = {
        str(item["item_code"]).strip().upper(): item
        for item in matching.get("matched_items", [])
    }

    for item in invoice.get("items", []):

        quantity = Decimal(str(item["quantity"]))

        if quantity != quantity.to_integral_value():
            return None, "Fractional quantities are not supported."

        unit_price = Decimal(str(item["unit_price"]))
        tax_rate = to_tax_rate(item.get("tax_rate"))

        item_tax = to_paise(
            quantity * unit_price * tax_rate / 100
        )

        matched = matched_items.get(
            str(item.get("item_code") or "").strip().upper(),
            {}
        )

        prepared_items.append({
            "po_item_id": matched.get("po_item_id"),
            "description": (
                item.get("description")
                or item.get("item_code")
                or "Invoice item"
            ),
            "quantity": int(quantity),
            "unit_price": to_paise(unit_price),
            "tax_amount": item_tax
        })

    registered_subtotal = sum(
        item["quantity"] * item["unit_price"]
        for item in prepared_items
    )

    registered_tax = sum(
        item["tax_amount"]
        for item in prepared_items
    )

    if (
        registered_subtotal != subtotal
        or registered_tax != tax_amount
    ):
        return None, (
            "Header and line-item amounts require reconciliation "
            "before invoice registration."
        )

    if any(
        item["po_item_id"] is None
        for item in prepared_items
    ):
        return None, "Invoice line item has no verified PO mapping."

    with get_db() as db:

        # Acquire SQLite write reservation before final verification.
        if db.get_bind().dialect.name != "sqlite":
            return None, "Unsupported registration transaction backend."

        db.execute(text("BEGIN IMMEDIATE"))

        registration_evidence["attempted"] = True
        registration_evidence["transaction_policy"] = "BEGIN_IMMEDIATE"

        # Recheck current vendor, PO, goods receipts and billed balance
        # using the same transaction that registers the invoice.

        # Check duplicate identity before available billing
        # balance, so confirmed duplicates are always blocked.
        fresh_duplicate = detect_duplicate(
            invoice,
            vendor_id=matching["vendor_id"],
            po_id=matching["po_id"],
            session=db
        )

        registration_evidence["duplicate"] = fresh_duplicate

        if fresh_duplicate.get("status") != "CLEAR":
            return None, (
                "Final registration duplicate check failed."
            )

        fresh_matching = match_invoice(
            invoice,
            session=db
        )

        registration_evidence["matching"] = fresh_matching

        if (
            fresh_matching.get("status") != "MATCHED"
            or not fresh_matching.get("is_matched")
            or fresh_matching.get("vendor_id")
            != matching.get("vendor_id")
            or fresh_matching.get("po_id")
            != matching.get("po_id")
            or fresh_matching.get("matched_items")
            != matching.get("matched_items")
        ):
            return None, (
                "Final registration verification failed. "
                "Vendor, PO or available billing balance "
                "must be reviewed again."
            )

        existing = db.scalar(
            select(Invoice).where(
                or_(
                    Invoice.file_hash == invoice["file_hash"],
                    (
                        (Invoice.vendor_id == matching["vendor_id"])
                        & (
                            func.upper(func.trim(Invoice.invoice_number))
                            == invoice["invoice_number"].strip().upper()
                        )
                    )
                )
            )
        )

        if existing:
            registration_evidence["duplicate"] = {
                "is_duplicate": True,
                "status": "DUPLICATE",
                "matches": [
                    {
                        "type": "REGISTRATION_CONFLICT",
                        "severity": "HIGH",
                        "message": "Invoice already registered.",
                        "existing_invoice_id": existing.id,
                        "existing_invoice_number": (
                            existing.invoice_number
                        ),
                    }
                ],
            }

            return None, "Invoice already exists in database."

        record = Invoice(
            invoice_number=invoice["invoice_number"],
            vendor_id=matching["vendor_id"],
            po_id=matching.get("po_id"),
            invoice_date=invoice["invoice_date"],
            currency=invoice.get("currency", "INR"),
            subtotal=subtotal,
            tax_amount=tax_amount,
            total_amount=total_amount,
            file_hash=invoice["file_hash"],
            status=risk["decision"],
            decision_reason=json.dumps(
                risk["risk_factors"]
            )
        )

        db.add(record)
        db.flush()

        for item in prepared_items:

            db.add(
                InvoiceItem(
                    invoice_id=record.id,
                    **item
                )
            )

        db.flush()

        if run_id is not None:

            run = db.scalar(
                select(ProcessingRun).where(
                    ProcessingRun.run_id == run_id
                )
            )

            if run is None:
                raise ValueError("Processing run not found.")

            if run.status != "PROCESSING" or run.invoice_id is not None:
                raise ValueError("Invalid registration run state.")

            # Link the invoice within the registration transaction.
            run.invoice_id = record.id
            db.flush()

        return record.id, "Invoice saved successfully."


def process_invoice(file_path, on_stage=None, *, rehearsal=False, filename=None):

    from backend.processing_lock import processing_guard

    try:
        with processing_guard() as acquired:
            if not acquired:
                raise RuntimeError("Invoice processing is temporarily unavailable.")
            return _process_invoice(file_path, on_stage=on_stage,
                                    rehearsal=rehearsal, filename=filename)
    except BaseException:
        # Streamlit navigation can unwind the script outside the ordinary
        # exception path. Release the shared writer guard before reconciliation.
        from backend.recovery import recover_interrupted_runs
        recover_interrupted_runs()
        raise


def _process_invoice(file_path, on_stage=None, *, rehearsal=False, filename=None):

    uploaded = isinstance(file_path, bytes)
    if uploaded:
        filename = Path(filename or "invoice.pdf").name
    else:
        file_path = Path(file_path)
        filename = file_path.name

    run_id = str(uuid4())
    start_time = time.perf_counter()

    create_processing_run(
        run_id,
        filename
    )

    result = {
        "run_id": run_id,
        "filename": filename,
        "processing_mode": "LOCAL_REHEARSAL" if rehearsal else "LIVE_GEMINI",
        "status": "PROCESSING"
    }

    result["stage_timings"] = {}

    current_stage = "UPLOAD"
    stage_started_at = time.perf_counter()

    def emit_stage(stage, status, detail):
        if on_stage is None:
            return

        try:
            on_stage(stage, status, detail)
        except Exception:
            # UI notification failures must not change
            # financial processing or payment decisions.
            import logging
            logging.getLogger(__name__).warning(
                "Stage callback failed."
            )

    def start_stage(stage):

        nonlocal current_stage, stage_started_at

        current_stage = stage
        stage_started_at = time.perf_counter()

        emit_stage(
            stage,
            "RUNNING",
            {
                "message": "Processing stage started.",
                "elapsed_ms": 0,
            },
        )

        update_processing_run(
            run_id,
            current_stage=stage
        )

    def finish_stage(status, message, notify=True):

        elapsed_ms = int(
            (time.perf_counter() - stage_started_at) * 1000
        )

        detail = {
            "message": message,
            "elapsed_ms": elapsed_ms,
        }

        result["stage_timings"][current_stage] = {
            "status": status,
            **detail,
        }

        if notify:
            emit_stage(
                current_stage,
                status,
                detail,
            )

        return detail

    def record_stage(
        run_id, stage, action, status, message, evidence
    ):

        log_event(
            run_id, stage, action,
            status, message, evidence
        )

        # Final decision is emitted only after the
        # completed processing run is saved.
        if stage != "FINAL_DECISION":
            finish_stage(status, message)

    try:

        # STAGE 1: FILE VERIFICATION

        start_stage("UPLOAD")

        if not uploaded and not file_path.exists():
            raise FileNotFoundError("Invoice file not found.")

        if Path(filename).suffix.lower() != ".pdf":
            raise ValueError("Only PDF invoices are supported.")

        file_hash = calculate_file_hash(file_path)

        update_processing_run(
            run_id,
            file_hash=file_hash
        )

        record_stage(
            run_id,
            "UPLOAD",
            "RECEIVE_INVOICE",
            "SUCCESS",
            "Invoice PDF received.",
            {
                "filename": filename,
                "file_hash": file_hash
            }
        )

        # STAGE 2: AI EXTRACTION

        start_stage("EXTRACTION")

        if rehearsal:
            from backend.rehearsal import extract_packaged_invoice

            invoice = extract_packaged_invoice(file_path)
        else:
            invoice = extract_invoice(file_path)

        # Use the independently calculated file hash.
        invoice["file_hash"] = file_hash
        if uploaded:
            invoice["source_file"] = filename

        result["invoice"] = invoice

        record_stage(
            run_id,
            "EXTRACTION",
            "EXTRACT_INVOICE",
            "SUCCESS",
            "Invoice data extracted successfully.",
            {
                "invoice_number": invoice.get("invoice_number"),
                "total_amount": invoice.get("total_amount"),
                "items_count": len(invoice.get("items", [])),
                "ai_metadata": invoice.get("ai_metadata", {}),
                "grounding": invoice.get("grounding", {}),
                "extraction_method": invoice.get("extraction_method"),
                "document_metadata": invoice.get("document_metadata", {}),
                "financial_source_evidence": invoice.get(
                    "financial_source_evidence", {}
                )
            }
        )

        # STAGE 3: FINANCIAL VALIDATION

        start_stage("VALIDATION")

        validation = validate_invoice(invoice)

        result["validation"] = validation

        record_stage(
            run_id,
            "VALIDATION",
            "VALIDATE_INVOICE",
            validation["status"],
            "Financial validation completed.",
            {
                "errors": validation.get("errors", []),
                "warnings": validation.get("warnings", []),
                "issues": validation.get("issues", []),
                "financial_evidence": validation.get(
                    "financial_evidence", {}
                )
            }
        )

        # STAGE 4: THREE-WAY MATCHING

        start_stage("MATCHING")

        matching = match_invoice(invoice)

        result["matching"] = matching

        record_stage(
            run_id,
            "MATCHING",
            "THREE_WAY_MATCH",
            matching["status"],
            "Vendor, PO and goods receipt verification completed.",
            {
                "passed_checks": matching["passed_checks"],
                "failed_checks": matching["failed_checks"],
                "warning_checks": matching["warning_checks"],
                "vendor_id": matching.get("vendor_id"),
                "po_id": matching.get("po_id"),
                "checks": matching.get("checks", []),
                "matched_items": matching.get("matched_items", [])
            }
        )

        # STAGE 5: DUPLICATE DETECTION

        start_stage("DUPLICATE_DETECTION")

        duplicate = detect_duplicate(
            invoice,
            vendor_id=matching.get("vendor_id"),
            po_id=matching.get("po_id")
        )

        # Establish identity only after vendor verification.

        vendor_verified = any(
            check.get("check", "").lower() == "vendor verification"
            and check.get("status") == "PASSED"
            for check in matching.get("checks", [])
        )

        submission = classify_submission(
            invoice,
            vendor_id=(
                matching.get("vendor_id")
                if vendor_verified else None
            ),
            duplicate=duplicate,
            current_run_id=run_id
        )

        result["submission"] = submission

        # History-based duplicate signals must also reach risk engine.
        if submission["submission_type"] == "DUPLICATE":

            duplicate["is_duplicate"] = True
            duplicate["status"] = "DUPLICATE"

        update_processing_run(
            run_id,
            invoice_key=submission["invoice_key"],
            submission_type=submission["submission_type"]
        )

        duplicate["submission"] = submission

        result["duplicate"] = duplicate

        record_stage(
            run_id,
            "DUPLICATE_DETECTION",
            "CHECK_DUPLICATE",
            duplicate["status"],
            "Duplicate invoice verification completed.",
            duplicate
        )

        # STAGE 6: FINANCIAL RISK ASSESSMENT

        start_stage("RISK_ASSESSMENT")

        risk = calculate_risk(
            invoice,
            validation,
            matching,
            duplicate
        )

        result["risk"] = risk

        record_stage(
            run_id,
            "RISK_ASSESSMENT",
            "CALCULATE_RISK",
            "SUCCESS",
            "Financial risk assessment completed.",
            risk
        )

        # STAGE 7: AI EXCEPTION RESOLUTION

        start_stage("EXCEPTION_RESOLUTION")

        resolution = resolve_exception(
            invoice,
            validation,
            matching,
            duplicate,
            risk,
            **({"local_only": True} if rehearsal else {}),
        )

        result["resolution"] = resolution

        record_stage(
            run_id,
            "EXCEPTION_RESOLUTION",
            "GENERATE_RESOLUTION",
            "SUCCESS",
            "Exception resolution report generated.",
            {
                "generated_by": resolution["generated_by"],
                "requires_review": resolution["requires_review"],
                "ai_metadata": resolution.get("ai_metadata", {})
            }
        )

        # STAGE 8: DATABASE PERSISTENCE

        start_stage("PERSISTENCE")

        registration_evidence = {}

        try:

            invoice_id, persistence_message = save_invoice(
                invoice,
                validation,
                matching,
                duplicate,
                risk,
                registration_evidence=registration_evidence,
                run_id=run_id
            )

        except IntegrityError:

            invoice_id = None

            persistence_message = (
                "Database constraint prevented invoice insertion."
            )

        result["invoice_id"] = invoice_id

        result["persistence"] = {
            "saved": invoice_id is not None,
            "message": persistence_message,
            "registration_evidence": registration_evidence
        }

        record_stage(
            run_id,
            "PERSISTENCE",
            "SAVE_INVOICE",
            "SUCCESS" if invoice_id else "NOT_REGISTERED",
            persistence_message,
            result["persistence"]
        )

        # Fail safely if a payment-ready invoice cannot be saved.
        # Preserve the original financial risk assessment.

        start_stage("FINAL_DECISION")

        final_decision = risk["decision"]

        if final_decision == "PAYMENT_READY" and invoice_id is None:

            late_duplicate = registration_evidence.get(
                "duplicate", {}
            )

            confirmed_duplicate = (
                late_duplicate.get("is_duplicate") is True
                or late_duplicate.get("status") == "DUPLICATE"
            )

            final_decision = (
                "BLOCKED" if confirmed_duplicate else "ON_HOLD"
            )

            # Override the payment recommendation, not the risk score.

            result["resolution"] = {
                "requires_review": True,
                "generated_by": "RULE_ENGINE",
                "summary": (
                    "Financial checks passed, but invoice "
                    "registration failed."
                ),
                "root_cause": persistence_message,
                "recommended_action": (
                    "Do not release payment until the invoice "
                    "is successfully registered."
                ),
                "resolution_steps": [
                    "Investigate the invoice registration failure.",
                    "Verify database records and constraints.",
                    "Resolve the persistence issue.",
                    "Reprocess the invoice before payment approval."
                ],
                "responsible_team": "Accounts Payable / IT Support",
                "priority": (
                    "CRITICAL" if confirmed_duplicate else "HIGH"
                ),
                "payment_decision": final_decision
            }

        result["decision"] = final_decision

        result["status"] = "COMPLETED"

        result["processing_time_ms"] = int(
            (time.perf_counter() - start_time) * 1000
        )

        # STAGE 9: FINAL DECISION

        record_stage(
            run_id,
            "FINAL_DECISION",
            "FINALIZE_PROCESSING",
            final_decision,
            f"Final payment decision: {final_decision}",
            {
                "risk_score": risk["risk_score"],
                "invoice_id": invoice_id,
                "original_risk_decision": risk["decision"],
                "final_payment_decision": final_decision,
                "requires_review": result["resolution"]["requires_review"],
                "persistence_message": persistence_message,
                "decision_constraints": risk.get(
                    "decision_constraints", []
                ),
                "persistence": result.get("persistence", {})
            }
        )

        result["audit_trail"] = get_audit_trail(run_id)

        final_stage_detail = finish_stage(
            final_decision,
            f"Final payment decision: {final_decision}",
            notify=False,
        )

        update_processing_run(
            run_id,
            invoice_id=invoice_id,
            supersedes_run_id=(
                submission["supersedes_run_id"]
                if invoice_id is not None
                and final_decision == "PAYMENT_READY"
                else None
            ),
            status="COMPLETED",
            current_stage="COMPLETED",
            result_json=json.dumps(result, default=str),
            processing_time_ms=result["processing_time_ms"],
            completed_at=utc_now()
        )

        emit_stage(
            "FINAL_DECISION",
            final_decision,
            final_stage_detail,
        )

        return result

    except Exception as error:

        result["status"] = "FAILED"
        result["decision"] = "ON_HOLD"
        # Unexpected exceptions can include SQL bind parameters or provider diagnostics.
        from backend.gemini_service import GeminiServiceError
        public_error = (
            str(error) if isinstance(error, (DocumentError, GeminiServiceError))
            else f"Verification stopped during {current_stage}. Review the document and retry."
        )
        result["error"] = public_error
        result["failed_stage"] = current_stage

        if isinstance(error, GeminiServiceError):
            result["ai_failure"] = {
                "status": "AI_UNAVAILABLE",
                "attempt_count": len(error.attempts),
                "attempts": error.attempts,
            }

        finish_stage(
            "FAILED",
            "Processing failed. Payment is on hold.",
        )

        result["processing_time_ms"] = int(
            (time.perf_counter() - start_time) * 1000
        )

        log_event(
            run_id,
            current_stage,
            "PROCESSING_ERROR",
            "FAILED",
            public_error,
            result.get("ai_failure", {})
        )

        result["audit_trail"] = get_audit_trail(run_id)

        result = update_processing_run(
            run_id,
            status="FAILED",
            current_stage=current_stage,
            error_message=public_error,
            result_json=json.dumps(result, default=str),
            processing_time_ms=result["processing_time_ms"],
            completed_at=utc_now()
        )

        return result


def get_processing_history(limit=100):

    with get_db() as db:

        records = db.scalars(
            select(ProcessingRun)
            .order_by(ProcessingRun.id.desc())
            .limit(limit)
        ).all()

        return [
            {
                "run_id": record.run_id,
                "invoice_id": record.invoice_id,
                "filename": record.filename,
                "invoice_key": record.invoice_key,
                "submission_type": record.submission_type,
                "supersedes_run_id": record.supersedes_run_id,
                "superseded": record.superseded,
                "status": record.status,
                "current_stage": record.current_stage,
                "processing_time_ms": record.processing_time_ms,
                "started_at": (
                    record.started_at.isoformat()
                    if record.started_at else None
                ),
                "result": json.loads(record.result_json)
                if record.result_json else None
            }
            for record in records
        ]


if __name__ == "__main__":

    import sys

    if len(sys.argv) < 2:

        print(
            "Usage: python -m backend.pipeline <invoice.pdf>"
        )

        sys.exit(1)

    result = process_invoice(sys.argv[1])

    print("\n" + "=" * 65)
    print("PAYGUARD AI - INTEGRATED BACKEND PIPELINE")
    print("=" * 65)

    print("Run ID:", result["run_id"])
    print("Filename:", result["filename"])
    print("Processing Status:", result["status"])

    if result["status"] == "COMPLETED":

        print(
            "Invoice Number:",
            result["invoice"].get("invoice_number")
        )

        print(
            "Validation:",
            result["validation"]["status"]
        )

        print(
            "Three-way Matching:",
            result["matching"]["status"]
        )

        print(
            "Duplicate Detection:",
            result["duplicate"]["status"]
        )

        print(
            "Risk Score:",
            result["risk"]["risk_score"]
        )

        print(
            "Risk Level:",
            result["risk"]["risk_level"]
        )

        print("Final Decision:", result["decision"])

        print(
            "Database Saved:",
            result["persistence"]["saved"]
        )

        print("Invoice ID:", result["invoice_id"])

        print(
            "Persistence Message:",
            result["persistence"]["message"]
        )

    else:

        print("Failed Stage:", result.get("failed_stage"))
        print("Error:", result.get("error"))

    print(
        "Processing Time:",
        result["processing_time_ms"],
        "ms"
    )

    print(
        "Audit Records:",
        len(result.get("audit_trail", []))
    )

    print("=" * 65)
