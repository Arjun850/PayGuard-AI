from contextlib import nullcontext

import json
from decimal import DecimalException

from sqlalchemy import select, func

from backend.database import get_db
from backend.financial import to_paise
from backend.models import Invoice, InvoiceItem, Vendor
from rapidfuzz import fuzz


def normalize(value):
    return str(value or "").strip().upper()


def description_signature(descriptions):

    values = [
        " ".join(normalize(value).split())
        for value in descriptions
    ]

    if not values or not all(values):
        return ""

    return " | ".join(sorted(values))


def description_similarity(invoice, previous_items):

    lines = invoice.get("items")

    if not isinstance(lines, list) or not lines:
        return 0

    if not all(isinstance(line, dict) for line in lines):
        return 0

    current = description_signature(
        line.get("description")
        for line in lines
    )

    previous = description_signature(
        item.description
        for item in previous_items
    )

    if not current or not previous:
        return 0

    return int(fuzz.ratio(current, previous))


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

            if not 0 <= total_paise <= (1 << 63) - 1:
                return build_result()

            amount_tolerance = min(
                50000,
                max(0, total_paise // 100),
            )

            candidates = db.scalars(
                select(Invoice).where(
                    Invoice.vendor_id == vendor_id,
                    Invoice.po_id == po_id,
                    Invoice.total_amount.between(
                        total_paise - amount_tolerance,
                        min((1 << 63) - 1, total_paise + amount_tolerance),
                    ),
                    func.upper(
                        func.trim(Invoice.invoice_number)
                    ) != invoice_number
                )
            ).all()

            for candidate in candidates:

                same_date = (
                    str(candidate.invoice_date)[:10]
                    == str(invoice.get("invoice_date", ""))[:10]
                )

                amount_difference = abs(
                    candidate.total_amount - total_paise
                )

                if same_date and amount_difference == 0:

                    matches.append({
                        "type": "SIMILAR_INVOICE",
                        "severity": "MEDIUM",
                        "message": (
                            "Another invoice has the same "
                            "vendor, PO, date and total amount. This can also occur "
                            "with split billing. The register does not link individual "
                            "invoices to receipts, so unused PO capacity cannot "
                            "establish that this is a separate delivery."
                        ),
                        "existing_invoice_id": candidate.id,
                        "existing_invoice_number": (
                            candidate.invoice_number
                        )
                    })

                    continue

                # Modified invoices require matching currency,
                # near-equal totals and similar item descriptions.

                if normalize(candidate.currency) != normalize(
                    invoice.get("currency")
                ):
                    continue

                if total_paise <= 0:
                    continue

                previous_items = db.scalars(
                    select(InvoiceItem).where(
                        InvoiceItem.invoice_id == candidate.id
                    )
                ).all()

                similarity = description_similarity(
                    invoice,
                    previous_items,
                )

                if similarity < 85:
                    continue

                matches.append({
                    "type": "MODIFIED_INVOICE",
                    "severity": "MEDIUM",
                    "message": (
                        "Potential modified duplicate: same vendor "
                        "and PO, similar amount and item descriptions."
                    ),
                    "existing_invoice_id": candidate.id,
                    "existing_invoice_number": (
                        candidate.invoice_number
                    ),
                    "evidence": {
                        "same_vendor": True,
                        "same_purchase_order": True,
                        "same_currency": True,
                        "same_invoice_date": same_date,
                        "previous_invoice_date": candidate.invoice_date,
                        "current_invoice_date": invoice.get("invoice_date"),
                        "previous_total_paise": candidate.total_amount,
                        "current_total_paise": total_paise,
                        "amount_difference_paise": amount_difference,
                        "amount_tolerance_paise": amount_tolerance,
                        "description_similarity": similarity,
                        "similarity_threshold": 85,
                    },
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
