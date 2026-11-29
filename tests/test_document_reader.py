import io

import pymupdf
import pytest

from PIL import Image, ImageDraw

from backend.document_reader import read_invoice_document


def create_pdf(path, page_types):

    with pymupdf.open() as document:

        for page_type in page_types:

            page = document.new_page()

            if page_type == "text":

                page.insert_text(
                    (50, 50),
                    "Invoice: INV-TEST-001",
                )

                page.insert_text(
                    (50, 80),
                    "Total: INR 11800.00",
                )

            elif page_type == "image":

                image = Image.new(
                    "RGB", (800, 1000), "white"
                )

                draw = ImageDraw.Draw(image)

                draw.text(
                    (50, 50),
                    "Invoice: INV-SCAN-001",
                    fill="black",
                )

                draw.text(
                    (50, 100),
                    "Total: INR 11800.00",
                    fill="black",
                )

                buffer = io.BytesIO()
                image.save(buffer, format="PNG")

                page.insert_image(
                    page.rect,
                    stream=buffer.getvalue(),
                )

        document.save(path)

    return path


def test_text_pdf_detection(tmp_path):

    path = create_pdf(
        tmp_path / "text.pdf", ["text"]
    )

    result = read_invoice_document(path)

    assert result["method"] == "PDF_TEXT"
    assert result["page_count"] == 1
    assert result["images"] == []
    assert "INV-TEST-001" in result["text"]


def test_scanned_pdf_detection(tmp_path):

    path = create_pdf(
        tmp_path / "scanned.pdf", ["image"]
    )

    result = read_invoice_document(path)

    assert result["method"] == "GEMINI_VISION"
    assert result["page_count"] == 1
    assert len(result["images"]) == 1

    image = Image.open(
        io.BytesIO(result["images"][0])
    )

    assert max(image.size) <= 1801


def test_mixed_pdf_uses_all_page_images(tmp_path):

    path = create_pdf(
        tmp_path / "mixed.pdf",
        ["text", "image"],
    )

    result = read_invoice_document(path)

    assert result["method"] == "GEMINI_VISION"
    assert result["page_count"] == 2
    assert len(result["images"]) == 2


def test_multipage_text_pdf(tmp_path):

    path = create_pdf(
        tmp_path / "multipage.pdf",
        ["text", "text", "text"],
    )

    result = read_invoice_document(path)

    assert result["method"] == "PDF_TEXT"
    assert result["page_count"] == 3
    assert result["text"].count("INV-TEST-001") == 3


def test_vision_page_limit(tmp_path):

    path = create_pdf(
        tmp_path / "large_scan.pdf",
        ["image"] * 6,
    )

    with pytest.raises(ValueError, match="five-page"):

        read_invoice_document(path)


def test_corrupted_pdf(tmp_path):

    path = tmp_path / "corrupted.pdf"

    path.write_bytes(b"This is not a valid PDF.")

    with pytest.raises(ValueError):

        read_invoice_document(path)


def test_missing_pdf(tmp_path):

    with pytest.raises(FileNotFoundError):

        read_invoice_document(
            tmp_path / "missing.pdf"
        )


def test_password_protected_pdf_rejected(tmp_path):

    path = tmp_path / "protected.pdf"

    with pymupdf.open() as document:

        page = document.new_page()

        page.insert_text(
            (50, 50),
            "Protected synthetic invoice",
        )

        document.save(
            path,
            encryption=pymupdf.PDF_ENCRYPT_AES_256,
            owner_pw="synthetic-owner-password",
            user_pw="synthetic-user-password",
        )

    with pytest.raises(ValueError):
        read_invoice_document(path)


def test_empty_pdf_rejected(tmp_path):

    path = tmp_path / "empty.pdf"
    path.write_bytes(b"")

    with pytest.raises(ValueError):
        read_invoice_document(path)


def test_pdf_above_maximum_page_count(tmp_path):

    path = create_pdf(
        tmp_path / "too_many_pages.pdf",
        ["text"] * 51,
    )

    with pytest.raises(ValueError):
        read_invoice_document(path)


def test_document_upload_size_boundary(
    tmp_path, monkeypatch
):
    from backend import document_reader

    path = create_pdf(
        tmp_path / "boundary.pdf",
        ["text"],
    )

    exact_size = path.stat().st_size

    monkeypatch.setattr(
        document_reader,
        "MAX_UPLOAD_MB",
        exact_size / (1024 * 1024),
    )

    result = read_invoice_document(path)

    assert result["method"] == "PDF_TEXT"

    with path.open("ab") as file:
        file.write(b"\n")

    assert path.stat().st_size == exact_size + 1

    with pytest.raises(ValueError):
        read_invoice_document(path)
