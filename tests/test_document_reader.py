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


def test_exact_page_limit_and_repeated_headers(tmp_path):
    path = create_pdf(tmp_path / "fifty.pdf", ["text"] * 50)
    result = read_invoice_document(path)
    assert result["page_count"] == 50 and result["method"] == "PDF_TEXT"


def test_unusually_large_page_never_rendered(tmp_path):
    path = tmp_path / "large.pdf"
    with pymupdf.open() as doc:
        doc.new_page(width=16000,height=600)
        doc.save(path)
    with pytest.raises(ValueError, match="dimensions"):
        read_invoice_document(path)


def test_scan_with_long_text_layer_still_requires_vision(tmp_path):
    path=create_pdf(tmp_path/"scan-layer.pdf", ["image"])
    second=tmp_path/"layered.pdf"
    with pymupdf.open(path) as doc:
        doc[0].insert_text((35,40), "Machine-readable transcription. " * 5)
        doc.save(second)
    assert read_invoice_document(second)["method"]=="GEMINI_VISION"


def test_renamed_non_pdf(tmp_path):
    path = tmp_path/"renamed.pdf"
    Image.new("RGB",(60,60),"white").save(path,format="PNG")
    with pytest.raises(ValueError):
        read_invoice_document(path)


@pytest.mark.parametrize("angle", [0,90])
def test_small_or_rotated_image_remains_review_only(tmp_path,angle):
    path = tmp_path/"scan.pdf"
    buffer=io.BytesIO()
    Image.new("RGB",(32,24),"gray").save(buffer,format="PNG")
    with pymupdf.open() as doc:
        page=doc.new_page()
        page.insert_image(page.rect,stream=buffer.getvalue())
        page.set_rotation(angle)
        doc.save(path)
    assert read_invoice_document(path)["method"]=="GEMINI_VISION"


def test_blank_document_cannot_enter_text_verification(tmp_path):
    path=tmp_path/"blank.pdf"
    with pymupdf.open() as d:
        d.new_page()
        d.save(path)
    assert read_invoice_document(path)["method"]=="GEMINI_VISION"


def test_repeated_subtotal_across_pages_is_one_financial_value(tmp_path):
    from backend.financial_provenance import find_reported_amounts
    path=tmp_path/"carried-forward.pdf"
    with pymupdf.open() as d:
        for caption in ["Itemized invoice", "Invoice continuation"]:
            d.new_page().insert_text((30,40), caption+"\nSubtotal: INR 100.00")
        d.save(path)
    result=read_invoice_document(path)
    assert result["page_count"]==2
    assert find_reported_amounts(result["text"],r"subtotal")==[100]


def test_nonfinite_page_dimension_fails_before_text_access():
    from types import SimpleNamespace
    from backend.document_reader import inspect_pages, DocumentError
    page=SimpleNamespace(rect=SimpleNamespace(width=float("nan"), height=100))
    with pytest.raises(DocumentError, match="dimensions"):
        inspect_pages([page])
