from pathlib import Path

import fitz
from PIL import Image, ImageDraw
from pptx import Presentation
import pytest

from app.services.documents.extractor import (
    DocumentExtractionError,
    extract_pdf,
    extract_pptx,
    extract_text_syllabus,
)


def _create_sample_pdf(path: Path) -> None:
    doc = fitz.open()
    page1 = doc.new_page()
    page1.insert_text((72, 72), "Unit 1: Differential Calculus", fontsize=18)
    page1.insert_text(
        (72, 110),
        "Derivatives measure the instantaneous rate of change of a function.\n"
        "Formula: f'(x) = lim(h->0) (f(x+h) - f(x)) / h.",
        fontsize=11,
    )
    page2 = doc.new_page()
    page2.insert_text((72, 72), "1.2 The Chain Rule", fontsize=16)
    page2.insert_text(
        (72, 110),
        "The chain rule computes the derivative of a composite function h(x) = f(g(x)).\n"
        "Backpropagation applies the chain rule across neural network layers.",
        fontsize=11,
    )
    doc.save(str(path))
    doc.close()


def _create_sample_pptx(path: Path) -> None:
    prs = Presentation()
    slide1 = prs.slides.add_slide(prs.slide_layouts[1])
    slide1.shapes.title.text = "Linear Algebra Foundations"
    slide1.placeholders[1].text = "Vectors, matrices, and eigenvalues in machine learning."
    notes = slide1.notes_slide.notes_text_frame
    notes.text = "Emphasize dot products and orthogonality."

    slide2 = prs.slides.add_slide(prs.slide_layouts[1])
    slide2.shapes.title.text = "Principal Component Analysis"
    slide2.placeholders[1].text = "Covariance matrix eigendecomposition reduces dimensionality."
    prs.save(str(path))


def _create_image_only_pdf(path: Path) -> None:
    img_path = path.parent / "scanned_page.png"
    img = Image.new("RGB", (400, 200), color="white")
    draw = ImageDraw.Draw(img)
    draw.text((20, 40), "Scanned Lecture Page", fill="black")
    img.save(img_path)

    doc = fitz.open()
    page = doc.new_page()
    page.insert_image(fitz.Rect(20, 20, 380, 180), filename=str(img_path))
    doc.save(str(path))
    doc.close()


def test_extract_pdf_structure_and_pages(tmp_path: Path) -> None:
    pdf_path = tmp_path / "calculus.pdf"
    _create_sample_pdf(pdf_path)

    result = extract_pdf(pdf_path, "calculus")
    assert result.page_count == 2
    assert result.ocr_used is False
    assert any("Differential Calculus" in t.name for t in result.topics)
    assert any("Chain Rule" in t.name for t in result.topics)
    assert len(result.chunks) >= 2
    assert result.chunks[0].page_or_slide_number == 1
    assert "instantaneous rate of change" in result.chunks[0].content


def test_extract_pptx_slides_and_notes(tmp_path: Path) -> None:
    pptx_path = tmp_path / "linalg.pptx"
    _create_sample_pptx(pptx_path)

    result = extract_pptx(pptx_path, "linalg")
    assert result.page_count == 2
    assert result.title == "Linear Algebra Foundations"
    assert [t.name for t in result.topics] == [
        "Linear Algebra Foundations",
        "Principal Component Analysis",
    ]
    assert any("Emphasize dot products" in c.content for c in result.chunks)


def test_extract_text_syllabus_sections(tmp_path: Path) -> None:
    md_path = tmp_path / "syllabus.md"
    md_path.write_text(
        "# CS301 Neural Networks\n\n"
        "## Module 1: Perceptrons\nBinary classification and activation functions.\n\n"
        "## Module 2: Backpropagation\nGradient descent and chain rule updates.\n",
        encoding="utf-8",
    )

    result = extract_text_syllabus(md_path, "syllabus")
    assert result.title == "CS301 Neural Networks"
    assert any("Module 1: Perceptrons" in t.name for t in result.topics)
    assert any("Module 2: Backpropagation" in t.name for t in result.topics)


def test_scanned_pdf_ocr_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    scanned_pdf = tmp_path / "scanned.pdf"
    _create_image_only_pdf(scanned_pdf)

    monkeypatch.setattr(
        "app.services.documents.extractor.run_ocr_on_image_bytes",
        lambda _bytes: ("Chapter 1: OCR Extracted Limits\nLimits define continuity.", None),
    )
    result = extract_pdf(scanned_pdf, "scanned")
    assert result.ocr_used is True
    assert result.chunks[0].content_type == "ocr"
    assert "OCR Extracted Limits" in result.chunks[0].content


def test_scanned_pdf_without_tesseract_reports_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scanned_pdf = tmp_path / "scanned_no_ocr.pdf"
    _create_image_only_pdf(scanned_pdf)

    monkeypatch.setattr(
        "app.services.documents.extractor.run_ocr_on_image_bytes",
        lambda _bytes: ("", "Tesseract OCR binary is not installed."),
    )
    with pytest.raises(DocumentExtractionError, match="Tesseract OCR"):
        extract_pdf(scanned_pdf, "scanned_no_ocr")


def test_corrupted_pdf_raises_extraction_error(tmp_path: Path) -> None:
    bad_pdf = tmp_path / "corrupt.pdf"
    bad_pdf.write_bytes(b"%PDF-1.4\nthis is not valid pdf structure")
    with pytest.raises(DocumentExtractionError):
        extract_pdf(bad_pdf, "corrupt")
