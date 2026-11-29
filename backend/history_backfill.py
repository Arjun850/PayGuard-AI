"""Backfill verified historical invoice identities."""

import argparse
import json

from sqlalchemy import select

from backend.database import get_db
from backend.models import ProcessingRun, Vendor, Invoice
from backend.submission_tracking import build_invoice_key


def backfill_history(apply=False):

    report = {
        "updated": 0,
        "skipped": 0,
        "records": []
    }

    seen = {}

    with get_db() as db:

        records = db.scalars(
            select(ProcessingRun)
            .order_by(ProcessingRun.id)
        ).all()

        for record in records:

            if record.invoice_key:
                seen.setdefault(
                    record.invoice_key, []
                ).append(record.file_hash)

                report["skipped"] += 1
                continue

            if (
                record.status != "COMPLETED"
                or record.submission_type != "UNCLASSIFIED"
            ):
                report["skipped"] += 1
                continue

            try:
                result = json.loads(record.result_json or "{}")
            except (ValueError, TypeError):
                report["skipped"] += 1
                continue

            invoice = result.get("invoice") or {}
            matching = result.get("matching") or {}
            duplicate = result.get("duplicate") or {}

            vendor_id = matching.get("vendor_id")

            vendor = (
                db.get(Vendor, vendor_id)
                if vendor_id is not None else None
            )

            verified = vendor is not None and any(
                check.get("check", "").lower()
                == "vendor verification"
                and check.get("status") == "PASSED"
                and check.get("evidence", {}).get("vendor_code")
                == vendor.vendor_code
                for check in matching.get("checks", [])
            )

            if not verified:
                report["skipped"] += 1
                continue

            key = build_invoice_key(invoice, vendor_id)

            if not key or not record.file_hash:
                report["skipped"] += 1
                continue

            previous_hashes = seen.get(key, [])

            if record.invoice_id is not None:

                registered = db.get(Invoice, record.invoice_id)

                if (
                    registered is None
                    or registered.vendor_id != vendor_id
                    or build_invoice_key(
                        {"invoice_number": registered.invoice_number},
                        vendor_id
                    ) != key
                    or registered.file_hash != record.file_hash
                ):
                    report["skipped"] += 1
                    continue

                submission_type = (
                    "ORIGINAL" if not previous_hashes
                    else "UNCLASSIFIED"
                )

            elif (
                duplicate.get("is_duplicate") is True
                or duplicate.get("status") == "DUPLICATE"
            ):
                submission_type = "DUPLICATE"

            elif record.file_hash in previous_hashes:
                submission_type = "REPEAT_SUBMISSION"

            elif not previous_hashes:
                submission_type = "ORIGINAL"

            else:
                # Do not invent historical correction relationships.
                submission_type = "UNCLASSIFIED"

            report["records"].append({
                "filename": record.filename,
                "invoice_key": key,
                "submission_type": submission_type,
                "decision": result.get("decision")
            })

            if apply:
                record.invoice_key = key
                record.submission_type = submission_type

            seen.setdefault(key, []).append(record.file_hash)

            report["updated"] += 1

    return report


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--apply",
        action="store_true"
    )

    args = parser.parse_args()

    print("MODE:", "APPLY" if args.apply else "DRY RUN")

    print(json.dumps(
        backfill_history(apply=args.apply),
        indent=2
    ))
