from __future__ import annotations

from pathlib import Path

import fitz
import pytest

from anvesh.app.ingestion.pdf_processor import PDFProcessingError, PDFProcessor


def create_pdf(path: Path, text: str = "A Useful Research Paper\nAbstract\nThis paper tests extraction.\nIntroduction") -> Path:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), text)
    document.set_metadata({"title": "A Useful Research Paper", "author": "Ada Lovelace"})
    document.save(path)
    document.close()
    return path


def test_pdf_metadata_extraction(tmp_path):
    pdf_path = create_pdf(tmp_path / "paper.pdf")
    result = PDFProcessor().extract(pdf_path)
    assert result.title == "A Useful Research Paper"
    assert result.authors == "Ada Lovelace"
    assert result.page_count == 1


def test_pdf_text_extraction(tmp_path):
    pdf_path = create_pdf(tmp_path / "paper.pdf")
    result = PDFProcessor().extract(pdf_path)
    assert "This paper tests extraction" in result.text
    assert "tests extraction" in result.abstract


def test_invalid_pdf_handling(tmp_path):
    invalid = tmp_path / "not_pdf.pdf"
    invalid.write_text("not a real pdf", encoding="utf-8")
    with pytest.raises(PDFProcessingError):
        PDFProcessor().extract(invalid)
