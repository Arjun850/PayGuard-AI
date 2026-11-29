from contextlib import nullcontext

import json
from decimal import DecimalException

from sqlalchemy import select, func

from backend.database import get_db
from backend.financial import to_paise
from backend.models import Invoice, Vendor


def normalize(value):
    return str(value or "").strip().upper()


def detect_duplicate(invoice, vendor_id=None, po_id=None, session=None):
    matches = []

    def build_result():
        exact = any(
            m["severity"] == "HIGH"
            for m in matches
        )

        return {
            "is_duplicate": exact,
            "status": (
                "DUPLICATE" if exact else
                "POTENTIAL_DUPLICATE" if matches else
                "CLEAR"
            ),
            "matches": matches
        }

    with (
        get_db() if session is None
        else nullcontext(session)
    ) as db:

        # 1. Exact file hash detection

        file_hash = invoice.get("file_hash")

        if file_hash:
            existing = db.scalar(
                select(Invoice).where(
                    Invoice.file_hash == file_hash
                )
            )

            if existing:
                matches.append({
                    "type": "EXACT_FILE",
                    "severity": "HIGH",
                    "message": "Identical invoice file already exists.",
                    "existing_invoice_id": existing.id,
                    "existing_invoice_number": existing.invoice_number
                })

        # 2. Identify vendor if not supplied

        if vendor_id is None:
            gstin = normalize(invoice.get("vendor_gstin"))

            if gstin:
                vendor = db.scalar(
                    select(Vendor).where(
                        func.upper(Vendor.gstin) == gstin
                    )
                )

                if vendor:
                    vendor_id = vendor.id

        invoice_number = normalize(
            invoice.get("invoice_number")
        )

        # 3. Vendor and invoice number detection

        if vendor_id is not None and invoice_number:

            existing = db.scalar(
                select(Invoice).where(
                    Invoice.vendor_id == vendor_id,
                    func.upper(
                        func.trim(Invoice.invoice_number)
                    ) == invoice_number
                )
            )

            if existing:
                matches.append({
                    "type": "SAME_INVOICE_NUMBER",
                    "severity": "HIGH",
                    "message": "Invoice number already exists for this vendor.",
                    "existing_invoice_id": existing.id,
                    "existing_invoice_number": existing.invoice_number
                })

        # 4. Potential duplicate detection

        if (
            vendor_id is not None
            and po_id is not None
            and invoice_number
            and invoice.get("total_amount") is not None
        ):

            try:
                total_paise = to_paise(invoice["total_amount"])
            except (ValueError, TypeError, DecimalException, OverflowError):
                # Exact duplicate checks have already completed.
                # Financial validation handles invalid totals.
                return build_result()

            candidates = db.scalars(
                select(Invoice).where(
                    Invoice.vendor_id == vendor_id,
                    Invoice.po_id == po_id,
                    Invoice.total_amount == total_paise,
                    func.upper(
                        func.trim(Invoice.invoice_number)
                    ) != invoice_number
                )
            ).all()

            for candidate in candidates:

                if str(candidate.invoice_date)[:10] == str(
                    invoice.get("invoice_date", "")
                )[:10]:

                    matches.append({
                        "type": "SIMILAR_INVOICE",
                        "severity": "MEDIUM",
                        "message": (
                            "Another invoice has the same "
                            "vendor, PO, date and total amount."
                        ),
                        "existing_invoice_id": candidate.id,
                        "existing_invoice_number": (
                            candidate.invoice_number
                        )
                    })

    return build_result()


if __name__ == "__main__":
    from backend.extraction import extract_invoice
    from backend.matching import match_invoice

    invoice = extract_invoice(
        "sample_invoices/01_genuine_invoice.pdf"
    )

    matching = match_invoice(invoice)

    result = detect_duplicate(
        invoice,
        vendor_id=matching["vendor_id"],
        po_id=matching["po_id"]
    )

    print("PayGuard AI - Duplicate Detection")
    print("=" * 50)
    print(json.dumps(result, indent=4))
    print("=" * 50)
