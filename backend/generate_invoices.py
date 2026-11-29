from pathlib import Path
from decimal import Decimal

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from sqlalchemy import select

from backend.database import get_db
from backend.models import Vendor, PurchaseOrder, PurchaseOrderItem


OUTPUT_DIR = Path(__file__).resolve().parent.parent / "sample_invoices"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def money(paise):
    return f"INR {Decimal(paise) / 100:,.2f}"


def create_invoice(
    filename,
    invoice_number,
    po_number,
    quantity=None,
    hide_po=False,
    bank_override=None,
    tax_override=None,
    unknown_vendor=False,
):
    with get_db() as db:
        po = db.scalar(
            select(PurchaseOrder).where(
                PurchaseOrder.po_number == po_number
            )
        )

        if po is None:
            raise ValueError(f"PO not found: {po_number}")

        vendor = db.get(Vendor, po.vendor_id)

        item = db.scalar(
            select(PurchaseOrderItem).where(
                PurchaseOrderItem.po_id == po.id
            )
        )

        qty = quantity if quantity is not None else item.quantity

        subtotal = qty * item.unit_price
        tax = subtotal * item.tax_rate_bps // 10000

        if tax_override is not None:
            tax = tax_override

        total = subtotal + tax

        vendor_name = (
            "Unregistered Industrial Traders"
            if unknown_vendor else vendor.name
        )

        gstin = (
            "07DEMOX9999X1Z0"
            if unknown_vendor else vendor.gstin
        )

        bank_account = (
            bank_override
            if bank_override is not None
            else vendor.bank_account
        )

        path = OUTPUT_DIR / filename

        pdf = canvas.Canvas(str(path), pagesize=A4)
        width, height = A4

        navy = colors.HexColor("#142D4E")
        gray = colors.HexColor("#64748B")
        light = colors.HexColor("#F1F5F9")

        # Header
        pdf.setFillColor(navy)
        pdf.rect(0, height - 110, width, 110, fill=1, stroke=0)

        pdf.setFillColor(colors.white)
        pdf.setFont("Helvetica-Bold", 24)
        pdf.drawString(40, height - 48, "TAX INVOICE")

        pdf.setFont("Helvetica", 11)
        pdf.drawString(40, height - 75, vendor_name)

        pdf.setFillColor(gray)
        pdf.setFont("Helvetica", 9)
        pdf.drawString(40, height - 132, "SUPPLIER DETAILS")

        pdf.setFillColor(navy)
        pdf.setFont("Helvetica-Bold", 13)
        pdf.drawString(40, height - 152, vendor_name)

        pdf.setFont("Helvetica", 10)
        pdf.drawString(40, height - 170, f"GSTIN: {gstin}")

        pdf.drawString(
            40, height - 188,
            f"Email: {vendor.email}"
        )

        # Invoice metadata
        pdf.drawString(
            350, height - 152,
            f"Invoice: {invoice_number}"
        )

        pdf.drawString(
            350, height - 170,
            "Date: 2026-11-25"
        )

        pdf.drawString(
            350, height - 188,
            f"PO: {'Not provided' if hide_po else po_number}"
        )

        # Buyer
        pdf.setFillColor(light)
        pdf.roundRect(
            40, height - 275, width - 80, 60,
            6, fill=1, stroke=0
        )

        pdf.setFillColor(navy)
        pdf.setFont("Helvetica-Bold", 10)
        pdf.drawString(55, height - 235, "BILL TO")

        pdf.setFont("Helvetica", 11)
        pdf.drawString(
            55, height - 254,
            "Apex Industrial Solutions Pvt. Ltd."
        )

        # Items table
        y = height - 315

        pdf.setFillColor(navy)
        pdf.rect(40, y, width - 80, 30, fill=1, stroke=0)

        pdf.setFillColor(colors.white)
        pdf.setFont("Helvetica-Bold", 10)

        pdf.drawString(50, y + 10, "Description")
        pdf.drawString(270, y + 10, "Qty")
        pdf.drawString(320, y + 10, "Unit Price")
        pdf.drawRightString(width - 50, y + 10, "Amount")

        pdf.setFillColor(colors.black)
        pdf.setFont("Helvetica", 10)

        pdf.drawString(50, y - 25, item.description)
        pdf.drawString(270, y - 25, str(qty))
        pdf.drawString(320, y - 25, money(item.unit_price))
        pdf.drawRightString(
            width - 50, y - 25, money(subtotal)
        )

        pdf.setFont("Helvetica", 9)
        pdf.drawString(50, y - 42, f"Item Code: {item.item_code}")

        pdf.setStrokeColor(colors.lightgrey)
        pdf.line(40, y - 55, width - 40, y - 55)

        # Financial summary
        pdf.setFont("Helvetica", 11)

        pdf.drawString(320, y - 85, "Subtotal")
        pdf.drawRightString(
            width - 50, y - 85, money(subtotal)
        )

        pdf.drawString(320, y - 110, "GST (18%)")
        pdf.drawRightString(
            width - 50, y - 110, money(tax)
        )

        pdf.setFillColor(navy)
        pdf.roundRect(
            310, y - 160, width - 350, 35,
            5, fill=1, stroke=0
        )

        pdf.setFillColor(colors.white)
        pdf.setFont("Helvetica-Bold", 12)
        pdf.drawString(320, y - 147, "Total")
        pdf.drawRightString(
            width - 50, y - 147, money(total)
        )

        # Bank details
        pdf.setFillColor(navy)
        pdf.setFont("Helvetica-Bold", 12)
        pdf.drawString(40, 240, "Payment Details")

        pdf.setFont("Helvetica", 10)
        pdf.drawString(40, 220, f"Account: {bank_account}")
        pdf.drawString(40, 202, f"IFSC: {vendor.ifsc}")
        pdf.drawString(40, 184, "Payment Terms: Net 30 days")
        pdf.drawString(40, 166, "Currency: INR")

        # Footer
        pdf.setStrokeColor(colors.lightgrey)
        pdf.line(40, 85, width - 40, 85)

        pdf.setFillColor(gray)
        pdf.setFont("Helvetica", 9)
        pdf.drawCentredString(
            width / 2, 65,
            "Synthetic demonstration invoice - Not for actual payment"
        )

        pdf.save()

        print(f"Generated: {filename}")


def generate_all():

    create_invoice(
        "01_genuine_invoice.pdf",
        "INV-2026-001",
        "PO-2026-001"
    )

    create_invoice(
        "02_duplicate_invoice.pdf",
        "INV-2026-001",
        "PO-2026-001"
    )

    create_invoice(
        "03_overbilling.pdf",
        "INV-2026-003",
        "PO-2026-002",
        quantity=250
    )

    create_invoice(
        "04_partial_delivery.pdf",
        "INV-2026-004",
        "PO-2026-003",
        quantity=20
    )

    create_invoice(
        "05_missing_po.pdf",
        "INV-2026-005",
        "PO-2026-006",
        quantity=40,
        hide_po=True
    )

    create_invoice(
        "06_changed_bank.pdf",
        "INV-2026-006",
        "PO-2026-004",
        bank_override="DEMO999999999"
    )

    create_invoice(
        "07_incorrect_tax.pdf",
        "INV-2026-007",
        "PO-2026-005",
        tax_override=100000
    )

    create_invoice(
        "08_unknown_vendor.pdf",
        "INV-2026-008",
        "PO-2026-008",
        unknown_vendor=True
    )

    create_invoice(
        "09_valid_partial_invoice.pdf",
        "INV-2026-009",
        "PO-2026-005",
        quantity=20
    )

    create_invoice(
        "10_no_goods_received.pdf",
        "INV-2026-010",
        "PO-2026-007"
    )

    print("\nAll 10 sample invoices generated successfully.")


if __name__ == "__main__":
    generate_all()