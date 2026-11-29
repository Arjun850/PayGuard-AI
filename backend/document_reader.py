"""Bounded text and visual PDF document extraction."""

from pathlib import Path

import pymupdf

from backend.config import MAX_UPLOAD_MB


MAX_DOCUMENT_PAGES = 50
MAX_VISION_PAGES = 5
MAX_IMAGE_DIMENSION = 1800
MAX_TEXT_CHARACTERS = 120000
VISION_DPI = 144


def read_invoice_document(file_path):

    path = Path(file_path)

    if not path.is_file():
        raise FileNotFoundError("Invoice file not found.")

    if path.stat().st_size > MAX_UPLOAD_MB * 1024 * 1024:
        raise ValueError("Invoice exceeds the upload size limit.")

    try:
        document = pymupdf.open(path)

    except Exception:
        raise ValueError(
            "Unable to open invoice PDF."
        ) from None

    with document:

        if not document.is_pdf:
            raise ValueError("Only PDF invoices are supported.")

        if document.needs_pass:
            raise ValueError(
                "Password-protected PDFs are not supported."
            )

        if document.is_repaired:
            raise ValueError(
                "Damaged PDF requires manual verification."
            )

        page_count = len(document)

        if page_count == 0:
            raise ValueError("Invoice PDF has no pages.")

        if page_count > MAX_DOCUMENT_PAGES:
            raise ValueError(
                "Invoice exceeds the supported page limit."
            )

        page_texts = []
        requires_vision = False

        for page in document:

            text = page.get_text().strip()

            page_texts.append(text)

            if not text:
                requires_vision = True

            elif len(text) < 80 and page.get_images():
                requires_vision = True

        combined_text = "\n\n".join(page_texts)

        if not requires_vision:

            if len(combined_text) > MAX_TEXT_CHARACTERS:
                raise ValueError(
                    "Invoice text exceeds processing limit."
                )

            return {
                "method": "PDF_TEXT",
                "page_count": page_count,
                "text": combined_text,
                "images": [],
            }

        if page_count > MAX_VISION_PAGES:
            raise ValueError(
                "Scanned invoice exceeds the five-page "
                "visual processing limit."
            )

        images = []

        for page in document:

            longest_dimension = max(
                page.rect.width,
                page.rect.height,
            )

            if longest_dimension <= 0:
                raise ValueError("Invalid PDF page dimensions.")

            scale = min(
                VISION_DPI / 72,
                MAX_IMAGE_DIMENSION / longest_dimension,
            )

            pixmap = page.get_pixmap(
                matrix=pymupdf.Matrix(scale, scale),
                colorspace=pymupdf.csRGB,
                alpha=False,
            )

            images.append(pixmap.tobytes("png"))

        return {
            "method": "GEMINI_VISION",
            "page_count": page_count,
            "text": combined_text,
            "images": images,
        }
