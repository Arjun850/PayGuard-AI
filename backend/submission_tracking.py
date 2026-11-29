"""Invoice submission history and classification."""

from sqlalchemy import select, or_

from backend.database import get_db
from backend.models import ProcessingRun


def build_invoice_key(invoice, vendor_id):

    number = invoice.get("invoice_number")

    if vendor_id is None or not isinstance(number, str):
        return None

    number = number.strip().upper()

    if not number or len(number) > 100:
        return None

    return f"VENDOR:{vendor_id}:{number}"


def classify_submission(
    invoice,
    vendor_id,
    duplicate,
    current_run_id
):

    invoice_key = build_invoice_key(invoice, vendor_id)
    file_hash = invoice.get("file_hash")

    result = {
        "invoice_key": invoice_key,
        "submission_type": "UNCLASSIFIED",
        "previous_run_id": None,
        "supersedes_run_id": None
    }

    if (
        duplicate.get("is_duplicate")
        or duplicate.get("status") == "DUPLICATE"
    ):
        result["submission_type"] = "DUPLICATE"
        return result

    conditions = []

    if invoice_key:
        conditions.append(
            ProcessingRun.invoice_key == invoice_key
        )

    if file_hash:
        conditions.append(
            ProcessingRun.file_hash == file_hash
        )

    if not conditions:
        return result

    with get_db() as db:

        records = db.scalars(
            select(ProcessingRun)
            .where(
                ProcessingRun.run_id != current_run_id,
                ProcessingRun.superseded.is_(False),
                ProcessingRun.status.in_(
                    ["COMPLETED", "FAILED"]
                ),
                or_(*conditions)
            )
            .order_by(ProcessingRun.id.desc())
        ).all()

        # Previously registered invoices remain protected.
        for record in records:

            if record.invoice_id is not None:

                result["submission_type"] = "DUPLICATE"
                result["previous_run_id"] = record.run_id

                return result

        # Same rejected PDF.
        for record in records:

            if (
                file_hash
                and record.file_hash == file_hash
                and record.status == "COMPLETED"
            ):

                result["submission_type"] = "REPEAT_SUBMISSION"
                result["previous_run_id"] = record.run_id

                return result

        # Different PDF with the same verified identity.
        for record in records:

            if (
                invoice_key
                and record.invoice_key == invoice_key
                and record.status == "COMPLETED"
                and file_hash
                and record.file_hash
                and record.file_hash != file_hash
                and record.submission_type != "DUPLICATE"
            ):

                result["submission_type"] = (
                    "CORRECTED_RESUBMISSION"
                )

                result["previous_run_id"] = record.run_id
                result["supersedes_run_id"] = record.run_id

                return result

        # Retry after a technical processing failure.
        for record in records:

            if record.status == "FAILED":

                result["submission_type"] = "RETRY"
                result["previous_run_id"] = record.run_id

                return result

    if invoice_key:
        result["submission_type"] = "ORIGINAL"

    return result
