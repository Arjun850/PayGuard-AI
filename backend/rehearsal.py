"""Offline input adapter for the exact, synthetic PDFs supplied with the demo."""

from decimal import Decimal
from pathlib import Path

from backend import config
from backend.document_reader import read_invoice_document
from backend.extraction import calculate_file_hash, finalize_extraction


_MANIFEST = Path(__file__).with_name("rehearsal_samples.sha256")
PACKAGED_SAMPLES = dict(line.split(maxsplit=1) for line in _MANIFEST.read_text().splitlines())


def _number(value):
    if value is None:
        return None
    return Decimal(value.removeprefix("INR ").replace(",", "").removesuffix("%"))


def _text_fields(document_text):
    """Read the two known one-line-per-field text layouts from their PDF text."""
    lines = [line.strip() for line in document_text.splitlines() if line.strip()]
    fields = {}
    for line in lines:
        label, separator, value = line.partition(": ")
        if separator:
            fields.setdefault(label, value)

    if "SUPPLIER DETAILS" in lines:
        vendor_name = lines[lines.index("SUPPLIER DETAILS") + 1]
        start = lines.index("Amount") + 1
        description, quantity, price, amount = lines[start:start + 4]
        subtotal = lines[lines.index("Subtotal") + 1]
        tax = lines[lines.index("GST (18%)") + 1]
        total = lines[lines.index("Total") + 1]
        tax_rate = "18%"
    else:
        vendor_name = fields["Supplier"]
        description = fields.get("Description")
        quantity = fields["Quantity"].split()[0]
        price = fields.get("Unit Price", fields.get("Bundled Price"))
        amount = fields.get("Line Amount")
        tax_rate = fields.get("GST Rate")
        if "Bundled Price" in fields:
            description = lines[lines.index("Item Code: " + fields["Item Code"]) - 1]
            tax_rate = next(line.split()[-1] for line in lines if line.startswith("Price inclusive of GST"))
        subtotal = fields.get("Subtotal")
        tax = fields.get("GST Amount", fields.get("Total Tax"))
        total = fields.get("Grand Total", fields.get("Amount Payable"))

    po = fields.get("PO", fields.get("Purchase Order"))
    return {
        "invoice_number": fields.get("Invoice", fields.get("Invoice Number")),
        "invoice_date": fields.get("Date", fields.get("Invoice Date")),
        "vendor_name": vendor_name,
        "vendor_gstin": fields["GSTIN"],
        "vendor_email": fields.get("Email"),
        "po_number": None if po == "Not provided" else po,
        "currency": fields["Currency"],
        "bank_account": fields.get("Account", fields.get("Bank Account")),
        "ifsc_code": fields.get("IFSC"),
        "payment_terms": fields.get("Payment Terms"),
        "subtotal": _number(subtotal),
        "tax_amount": _number(tax),
        "total_amount": _number(total),
        "items": [{
            "item_code": fields["Item Code"], "description": description,
            "quantity": _number(quantity), "unit_price": _number(price),
            "tax_rate": _number(tax_rate), "amount": _number(amount),
        }],
    }


def _scan_transcription():
    # Only the byte-identical supplied scan has a rehearsal transcription.
    return {
        "invoice_number": "INV-2026-011", "invoice_date": "2026-11-25",
        "vendor_name": "Metro Electricals", "vendor_gstin": "07DEMOA0003A1Z0",
        "vendor_email": "accounts@metro.example", "po_number": "PO-2026-008",
        "currency": "INR", "bank_account": "DEMO000000003", "ifsc_code": "DEMO0000003",
        "payment_terms": "Net 30 days", "subtotal": 250000, "tax_amount": 45000,
        "total_amount": 295000,
        "items": [{
            "item_code": "MOTOR-02", "description": "Heavy Duty Electric Motors",
            "quantity": 10, "unit_price": 25000, "tax_rate": 18, "amount": 250000,
        }],
    }


def extract_packaged_invoice(file_path):
    if not config.DEMO_MODE:
        raise ValueError("Local rehearsal requires demo mode.")
    digest = calculate_file_hash(file_path)
    sample = PACKAGED_SAMPLES.get(digest)
    if sample is None:
        raise ValueError("Local rehearsal accepts only the original packaged sample PDFs.")

    document = read_invoice_document(file_path)
    if sample == "11_scanned_invoice.pdf":
        document["method"] = "REHEARSAL_SCAN_TRANSCRIPTION"
        data = _scan_transcription()
        source = "SUPPLIED_SCAN_TRANSCRIPTION"
    else:
        data = _text_fields(document["text"])
        source = "PACKAGED_PDF_TEXT_TEMPLATE"

    result = finalize_extraction(file_path, document, data, {
        "status": "LOCAL_REHEARSAL", "attempt_count": 0, "field_source": source,
    })
    if result["file_hash"] != digest:
        raise ValueError("Sample changed while it was being read.")
    return result
