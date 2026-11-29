"""Regenerate sample_invoices/11_scanned_invoice.pdf.

The scanned sample gets its OWN identity (INV-2026-011 on PO-2026-008,
Metro Electricals) so it can never collide with 01_genuine_invoice.pdf
(INV-2026-001 / PO-2026-001) during the demo.

The invoice is first drawn with the normal sample template, then
rasterised and re-embedded as an image-only PDF (no text layer), so the
pipeline must use Gemini Vision.

Run from the project root:  python scripts/generate_scanned_invoice.py
It uses a throw-away synthetic database and never touches real data.
"""

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Must be set BEFORE any backend import.
_TEMP_DIR = tempfile.TemporaryDirectory()
os.environ["DEMO_MODE"] = "true"
os.environ["DATABASE_URL"] = (
    f"sqlite:///{Path(_TEMP_DIR.name) / 'payguard_demo.db'}"
)

import pymupdf  # noqa: E402

from backend.seed_data import seed_database  # noqa: E402
from backend.generate_invoices import (  # noqa: E402
    create_invoice,
    OUTPUT_DIR,
)

INVOICE_NUMBER = "INV-2026-011"
PO_NUMBER = "PO-2026-008"
SOURCE_NAME = "_scan_source.pdf"
TARGET_NAME = "11_scanned_invoice.pdf"
DPI = 150


def main():

    seed_database()

    source = OUTPUT_DIR / SOURCE_NAME
    target = OUTPUT_DIR / TARGET_NAME

    try:
        create_invoice(SOURCE_NAME, INVOICE_NUMBER, PO_NUMBER)

        with pymupdf.open(source) as original:
            page_rect = original[0].rect
            image = original[0].get_pixmap(dpi=DPI).tobytes("png")

        with pymupdf.open() as scanned:
            page = scanned.new_page(
                width=page_rect.width,
                height=page_rect.height,
            )
            page.insert_image(page.rect, stream=image)
            scanned.save(target, garbage=4, deflate=True)

    finally:
        source.unlink(missing_ok=True)

    with pymupdf.open(target) as check:
        assert len(check) == 1, "Expected a single page."
        assert not check[0].get_text().strip(), (
            "Scanned sample must not contain a text layer."
        )

    print(f"Created image-only scan: {target.name} "
          f"({INVOICE_NUMBER}, {PO_NUMBER})")


if __name__ == "__main__":
    main()
