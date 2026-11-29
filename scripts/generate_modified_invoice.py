from pathlib import Path

from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import A4

target = (
    Path(__file__).resolve().parent.parent
    / "sample_invoices"
    / "15_modified_duplicate.pdf"
)

pdf = canvas.Canvas(str(target), pagesize=A4)

pdf.setFont("Helvetica-Bold", 24)
pdf.drawString(50, 790, "TAX INVOICE")

pdf.setFont("Helvetica", 11)

lines = [
    "Supplier: Bharat Steel Supplies",
    "GSTIN: 07DEMOA0001A1Z0",
    "Email: accounts@steel.example",
    "Invoice Number: INV-2026-015",
    "Invoice Date: 2026-11-26",
    "Purchase Order: PO-2026-001",
    "Currency: INR",
    "",
    "Item Code: STEEL-01",
    "Description: Industrial Steel Sheets",
    "Quantity: 100",
    "Unit Price: INR 2,000.00",
    "Line Amount: INR 200,000.00",
    "GST Rate: 18%",
    "",
    "Subtotal: INR 200,000.00",
    "GST Amount: INR 36,000.00",
    "Grand Total: INR 236,000.00",
    "",
    "Bank Account: DEMO000000001",
    "IFSC: DEMO0000001",
    "Payment Terms: Net 30 days",
    "",
    "Synthetic demonstration invoice.",
]

y = 750

for line in lines:
    pdf.drawString(50, y, line)
    y -= 27

pdf.save()

print("PASS: Created", target.name)
