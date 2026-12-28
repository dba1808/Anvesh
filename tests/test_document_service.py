from __future__ import annotations

from pathlib import Path

import fitz
import pytest

from anvesh.app.database.session import session_scope
from anvesh.app.ingestion.document_service import DocumentService, DuplicateDocumentError
from anvesh.app.repositories.document_repository import DocumentRepository


def create_pdf(path: Path) -> Path:
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "Service Import Paper\nAbstract\nService level import test.\nIntroduction")
    document.set_metadata({"title": "Service Import Paper", "author": "Grace Hopper"})
    document.save(path)
    document.close()
    return path


def test_document_service_import_and_delete(test_settings, tmp_path):
    pdf_path = create_pdf(tmp_path / "service.pdf")
    service = DocumentService(test_settings)

    document = service.import_pdf(pdf_path, allow_enrichment=False)
    assert document.status == "Ready"
    assert Path(document.file_path).exists()
    assert Path(document.text_path).exists()

    with session_scope() as session:
        stored = DocumentRepository(session).get(document.id)
        assert stored is not None
        assert stored.title == "Service Import Paper"

    assert service.delete_document(document.id) is True
    assert not Path(document.file_path).exists()
    assert not Path(document.text_path).exists()


def test_document_service_duplicate_import(test_settings, tmp_path):
    pdf_path = create_pdf(tmp_path / "duplicate.pdf")
    service = DocumentService(test_settings)
    service.import_pdf(pdf_path, allow_enrichment=False)

    with pytest.raises(DuplicateDocumentError):
        service.import_pdf(pdf_path, allow_enrichment=False)
