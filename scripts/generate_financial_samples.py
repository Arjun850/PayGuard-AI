"""Generate the two reproducible tolerance and PO pricing illustrations."""

from decimal import Decimal
from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas


OUTPUT = Path(__file__).resolve().parents[1] / "sample_invoices"


def generate(filename, number, vendor, gstin, email, account, ifsc, po, item,
             description, quantity, price, line_difference=Decimal(0)):
    price = Decimal(price)
    subtotal = quantity * price
    tax = subtotal * Decimal("0.18")

    def money(value):
        return f"INR {value:,.2f}"

    document = Canvas(str(OUTPUT / filename), pagesize=A4, invariant=1)
    document.setTitle(f"{vendor} | {number}")
    document.setFillColor(HexColor("#183d46"))
    document.rect(0, 735, A4[0], 107, fill=1, stroke=0)
    document.setFillColor(HexColor("#ffffff"))
    document.setFont("Helvetica-Bold", 26)
    document.drawString(44, 783, "Tax invoice")
    document.setFont("Helvetica", 13)
    document.drawString(45, 755, vendor)

    lines = [
        f"Supplier: {vendor}", f"GSTIN: {gstin}", f"Email: {email}",
        f"Invoice Number: {number}", "Invoice Date: 2026-11-25",
        f"Purchase Order: {po}", "Currency: INR", "",
        f"Item Code: {item}", f"Description: {description}", f"Quantity: {quantity}",
        f"Unit Price: {money(price)}", f"Line Amount: {money(subtotal + line_difference)}",
        "GST Rate: 18%", "", f"Subtotal: {money(subtotal)}",
        f"GST Amount: {money(tax)}", f"Grand Total: {money(subtotal + tax)}", "",
        f"Bank Account: {account}", f"IFSC: {ifsc}", "Payment Terms: Net 30 days",
    ]
    document.setFillColor(HexColor("#183d46"))
    document.setFont("Helvetica", 11)
    for index, line in enumerate(lines):
        document.drawString(45, 701 - 24 * index, line)
    document.setFont("Helvetica-Oblique", 10)
    document.drawString(45, 65, "Synthetic demonstration invoice")
    document.save()


if __name__ == "__main__":
    generate(
        "16_minor_rounding.pdf", "INV-2026-016", "Bharat Steel Supplies",
        "07DEMOA0001A1Z0", "accounts@steel.example", "DEMO000000001", "DEMO0000001",
        "PO-2026-006", "STEEL-01", "Industrial Steel Sheets", 2, "2000.00",
        line_difference=Decimal("0.04"),
    )
    generate(
        "17_unauthorized_price.pdf", "INV-2026-017", "Precision Components",
        "07DEMOA0002A1Z0", "accounts@precision.example", "DEMO000000002", "DEMO0000002",
        "PO-2026-002", "BEARING-01", "Industrial Bearings", 4, "1510.00",
    )
