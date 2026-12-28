from pathlib import Path
import fitz
import pytest

from anvesh.app.database.session import session_scope
from anvesh.app.ingestion.document_service import DocumentService
from anvesh.app.ingestion.pdf_processor import PDFProcessor
from anvesh.app.repositories.document_repository import DocumentRepository


def create_multipage_pdf(path: Path) -> Path:
    doc = fitz.open()
    # Page 1
    p1 = doc.new_page()
    p1.insert_text((72, 72), "Deep Learning Fundamentals\nAuthor: Geoffrey Hinton\ndoi: 10.1000/182\nAbstract\nNeural networks learn representations.\n1. Introduction")
    # Page 2
    p2 = doc.new_page()
    p2.insert_text((72, 72), "2. Methodology\nWe train deep models.\n3. References\n[1] Rumelhart et al.")
    doc.save(path)
    doc.close()
    return path


def test_pdf_processor_page_and_block_extraction(tmp_path):
    pdf_path = create_multipage_pdf(tmp_path / "deep_learning.pdf")
    processor = PDFProcessor()
    result = processor.extract(pdf_path)

    assert result.page_count == 2
    assert len(result.pages) == 2
    assert result.has_references_section is True
    assert len(result.all_blocks) >= 2

    # Check bbox coordinates exist on blocks
    first_block = result.all_blocks[0]
    assert len(first_block.bbox) == 4
    assert first_block.page_number == 1


def test_document_service_page_and_block_persistence(test_settings, tmp_path):
    pdf_path = create_multipage_pdf(tmp_path / "persist_test.pdf")
    service = DocumentService(test_settings)
    doc = service.import_pdf(pdf_path, allow_enrichment=False)

    assert doc.page_count == 2
    assert doc.has_references_section == 1

    with session_scope() as session:
        repo = DocumentRepository(session)
        pages = repo.get_document_pages(doc.id)
        assert len(pages) == 2
        assert pages[0].page_number == 1
        assert pages[1].page_number == 2

        blocks = repo.get_document_blocks(doc.id)
        assert len(blocks) >= 2
        assert blocks[0].bbox_x0 >= 0.0
