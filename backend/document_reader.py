"""Inspect uploaded PDFs before text extraction, preview or visual processing."""

import math
from contextlib import contextmanager
from pathlib import Path

import pymupdf

from backend.config import MAX_UPLOAD_MB


MAX_DOCUMENT_PAGES = 50
MAX_VISION_PAGES = 5
MAX_IMAGE_DIMENSION = 1800
MAX_PAGE_POINTS = 14400
MAX_TEXT_CHARACTERS = 120000
VISION_DPI = 144


class DocumentError(ValueError):
    """A document validation message suitable for display to an operator."""


@contextmanager
def open_invoice_document(source):
    """Apply identical limits to an uploaded buffer and a file on disk."""
    is_buffer = isinstance(source, bytes)
    if is_buffer:
        size = len(source)
    else:
        source = Path(source)
        if not source.is_file():
            raise FileNotFoundError("Invoice file not found.")
        size = source.stat().st_size

    if not size:
        raise DocumentError("The uploaded PDF is empty.")
    if size > MAX_UPLOAD_MB * 1024 * 1024:
        raise DocumentError("Invoice exceeds the upload size limit.")

    try:
        document = pymupdf.open(stream=source) if is_buffer else pymupdf.open(source)
    except Exception:
        raise DocumentError("Unable to open invoice PDF.") from None

    with document:
        if not document.is_pdf:
            raise DocumentError("Only PDF invoices are supported.")
        if document.needs_pass:
            raise DocumentError("Password-protected PDFs are not supported.")
        if document.is_repaired:
            raise DocumentError("Damaged PDF requires manual verification.")
        if not 1 <= len(document) <= MAX_DOCUMENT_PAGES:
            raise DocumentError("Invoice must contain between 1 and 50 pages.")
        yield document


def inspect_pages(document):
    page_texts = []
    total_length = 0
    requires_vision = False

    for page in document:
        dimensions = (page.rect.width, page.rect.height)
        if not all(math.isfinite(n) and 0 < n <= MAX_PAGE_POINTS for n in dimensions):
            raise DocumentError("PDF page dimensions exceed the supported range.")

        text = page.get_text().strip()
        total_length += len(text) + (2 if page_texts else 0)
        if total_length > MAX_TEXT_CHARACTERS:
            raise DocumentError("Invoice text exceeds processing limit.")
        page_texts.append(text)
        # OCR-layer PDFs can contain readable text plus a different full-page raster.
        # Send the visible page through the same review-only path as image-only scans.
        image_dominates = any(
            (pymupdf.Rect(info["bbox"]) & page.cropbox).get_area() >= page.cropbox.get_area() * 0.8
            for info in page.get_image_info()
        )
        if not text or image_dominates or (len(text) < 80 and page.get_images()):
            requires_vision = True

    if requires_vision and len(document) > MAX_VISION_PAGES:
        raise DocumentError("Scanned invoice exceeds the five-page visual processing limit.")

    return "\n\n".join(page_texts), requires_vision


def render_page(page, scale):
    scale = min(scale, MAX_IMAGE_DIMENSION / max(page.rect.width, page.rect.height))
    pixmap = page.get_pixmap(
        matrix=pymupdf.Matrix(scale, scale), colorspace=pymupdf.csRGB, alpha=False
    )
    return pixmap.tobytes("png")


def read_invoice_document(file_path):
    with open_invoice_document(file_path) as document:
        text, requires_vision = inspect_pages(document)
        return {
            "method": "GEMINI_VISION" if requires_vision else "PDF_TEXT",
            "page_count": len(document),
            "text": text,
            "images": [render_page(page, VISION_DPI / 72) for page in document]
            if requires_vision else [],
        }
