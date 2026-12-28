from __future__ import annotations

import difflib
import hashlib
import logging
import shutil
import uuid
from pathlib import Path
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError

from anvesh.app.config.settings import Settings
from anvesh.app.database.session import session_scope
from anvesh.app.ingestion.metadata_fusion import MetadataFusionEngine
from anvesh.app.ingestion.pdf_processor import PDFProcessingError, PDFProcessor
from anvesh.app.models.document import Document
from anvesh.app.models.document_page import DocumentBlock, DocumentPage
from anvesh.app.models.metadata_provenance import MetadataField, PaperIdentifier
from anvesh.app.repositories.document_repository import DocumentRepository
from anvesh.app.services.trail_service import TrailService
from anvesh.app.services.documents.intelligence_service import IntelligenceService

logger = logging.getLogger(__name__)


class DuplicateDocumentError(Exception):
    def __init__(self, message: str, existing_document_id: str = "", duplicate_reason: str = ""):
        super().__init__(message)
        self.existing_document_id = existing_document_id
        self.duplicate_reason = duplicate_reason


class DocumentService:
    """Orchestrates document ingestion, metadata fusion, duplicate detection, and page-aware storage."""

    def __init__(
        self,
        settings: Settings,
        processor: PDFProcessor | None = None,
        fusion_engine: MetadataFusionEngine | None = None,
    ):
        self.settings = settings
        self.processor = processor or PDFProcessor()
        self.fusion_engine = fusion_engine or MetadataFusionEngine()

    def import_document(self, source_path: str | Path, allow_enrichment: bool = True) -> Document:
        """Import any supported research document with format-specific handling."""
        source = Path(source_path)
        if not source.exists():
            raise PDFProcessingError(f"The file '{source.name}' is not accessible.")

        suffix = source.suffix.lower()
        if suffix == ".pdf":
            return self.import_pdf(source, allow_enrichment=allow_enrichment)
        elif suffix in {".txt", ".md"}:
            return self._import_text_document(source)
        elif suffix in {".png", ".jpg", ".jpeg", ".tiff", ".docx"}:
            return self._register_unsupported_format(source)
        else:
            raise PDFProcessingError(f"Unsupported file format '{suffix}'. Supported formats: PDF, TXT, MD, PNG, JPG, DOCX.")

    def import_pdf(self, source_path: str | Path, allow_enrichment: bool = True) -> Document:
        source = Path(source_path)
        if source.suffix.lower() != ".pdf":
            raise PDFProcessingError("The selected file is not a PDF.")
        if not source.exists():
            raise PDFProcessingError("The selected file is not accessible.")

        fingerprint = self._fingerprint(source)
        
        # Check duplicate by hash
        with session_scope() as session:
            repo = DocumentRepository(session)
            existing = repo.get_by_fingerprint(fingerprint)
            if existing:
                raise DuplicateDocumentError(
                    f"This exact PDF file is already in your library ('{existing.title}').",
                    existing_document_id=existing.id,
                    duplicate_reason="Identical file fingerprint",
                )

        document_id = str(uuid.uuid4())
        stored_pdf = self.settings.documents_dir / f"{document_id}_{self._safe_filename(source.name)}"
        text_path = self.settings.extracted_text_dir / f"{document_id}.txt"
        shutil.copy2(source, stored_pdf)

        # Initial placeholder document
        processing_document = Document(
            id=document_id,
            title=source.stem,
            authors="",
            filename=source.name,
            file_path=str(stored_pdf),
            text_path=str(text_path),
            page_count=0,
            file_size=source.stat().st_size,
            status="Processing",
            source_fingerprint=fingerprint,
            error_message="",
            doi="",
            year=None,
            journal="",
            abstract="",
            source="local",
            source_url="",
            research_area="",
            concepts="",
            cited_by_count=0,
            reading_status="Unread",
            priority="Medium",
            canonical_work_id=document_id,
            version_label="Main PDF",
            detected_images_count=0,
            detected_tables_count=0,
            has_references_section=0,
            format_support_status="Fully supported",
        )

        try:
            with session_scope() as session:
                DocumentRepository(session).create(processing_document)
        except IntegrityError as exc:
            raise DuplicateDocumentError("This PDF is already in your library.") from exc

        try:
            # 1. Structural extraction
            extraction = self.processor.extract(stored_pdf)
            text_path.write_text(extraction.text, encoding="utf-8")

            # 2. Metadata Fusion & External Enrichment
            fused = self.fusion_engine.fuse(
                pdf_metadata=extraction.pdf_metadata,
                first_page_text=extraction.first_page_text,
                full_text=extraction.text,
                allow_network=allow_enrichment,
            )

            # 3. Duplicate check by DOI and Title similarity
            self._check_semantic_duplicates(fused.doi, fused.title, fused.authors, fused.year, document_id)

            # 4. Save enriched document and page-aware records
            with session_scope() as session:
                repo = DocumentRepository(session)
                doc = repo.get(document_id)
                if doc is None:
                    raise PDFProcessingError("Import document record lost.")

                doc.title = fused.title or extraction.title
                doc.authors = fused.authors or extraction.authors
                doc.page_count = extraction.page_count
                doc.abstract = fused.abstract or extraction.abstract
                doc.doi = fused.doi
                doc.year = fused.year
                doc.journal = fused.journal
                doc.source = fused.source_provider
                doc.concepts = fused.concepts
                doc.cited_by_count = fused.cited_by_count
                doc.status = "Ready"
                doc.error_message = ""
                doc.detected_images_count = extraction.detected_images_count
                doc.detected_tables_count = extraction.detected_tables_count
                doc.has_references_section = 1 if extraction.has_references_section else 0
                doc.format_support_status = "Fully supported"

                # Persist Page-Aware records
                for p in extraction.pages:
                    session.add(
                        DocumentPage(
                            document_id=document_id,
                            page_number=p.page_number,
                            text=p.text,
                            detected_images_count=p.detected_images_count,
                            detected_tables_count=p.detected_tables_count,
                            section_heading=p.section_heading,
                        )
                    )

                # Persist Block-Level Bounding Boxes
                for b in extraction.all_blocks:
                    session.add(
                        DocumentBlock(
                            document_id=document_id,
                            page_number=b.page_number,
                            block_index=b.block_index,
                            bbox_x0=b.bbox[0],
                            bbox_y0=b.bbox[1],
                            bbox_x1=b.bbox[2],
                            bbox_y1=b.bbox[3],
                            text=b.text,
                            block_type=b.block_type,
                            section=b.section,
                            source_type="pdf_block",
                        )
                    )

                # Persist Metadata Provenance
                for prov in fused.field_provenance:
                    session.add(
                        MetadataField(
                            document_id=document_id,
                            field_name=prov.field_name,
                            value=prov.value,
                            source=prov.source,
                            confidence=prov.confidence,
                            identity_match_score=prov.identity_match_score,
                            is_current=1,
                        )
                    )

                # Persist Identifiers
                for id_type, id_val in fused.external_identifiers.items():
                    session.add(
                        PaperIdentifier(
                            document_id=document_id,
                            identifier_type=id_type,
                            value=id_val,
                        )
                    )
            
            # Run intelligence pipeline
            try:
                intel_service = IntelligenceService()
                intel_service.process_document(document_id, str(stored_pdf))
            except Exception as e:
                logger.error(f"Intelligence processing failed for {document_id}: {e}")

            # Phase 4/5: Index document for Deep Retrieval and RAG
            try:
                from anvesh.app.services.retrieval.indexing_service import IndexingService
                with session_scope() as session:
                    idx_service = IndexingService(session, settings=self.settings)
                    idx_service.index_document(document_id)
                    session.commit()
            except Exception as e:
                logger.error(f"Deep retrieval indexing failed for {document_id}: {e}")

            return doc

        except DuplicateDocumentError:
            # Clean up on duplicate cancel
            self.delete_document(document_id)
            raise
        except Exception as exc:
            logger.exception("PDF ingestion pipeline failed for %s", source)
            with session_scope() as session:
                repo = DocumentRepository(session)
                doc = repo.get(document_id)
                if doc:
                    doc.status = "Failed"
                    doc.error_message = str(exc)
                    return doc
                raise

    def _import_text_document(self, source: Path) -> Document:
        """Import plain text or Markdown research document."""
        document_id = str(uuid.uuid4())
        fingerprint = self._fingerprint(source)
        stored_file = self.settings.documents_dir / f"{document_id}_{self._safe_filename(source.name)}"
        text_path = self.settings.extracted_text_dir / f"{document_id}.txt"
        shutil.copy2(source, stored_file)

        raw_text = source.read_text(encoding="utf-8", errors="ignore")
        text_path.write_text(raw_text, encoding="utf-8")

        lines = [l.strip() for l in raw_text.splitlines() if l.strip()]
        title = lines[0].lstrip("# ") if lines else source.stem

        doc = Document(
            id=document_id,
            title=title,
            authors="Unknown",
            filename=source.name,
            file_path=str(stored_file),
            text_path=str(text_path),
            page_count=1,
            file_size=source.stat().st_size,
            status="Ready",
            source_fingerprint=fingerprint,
            error_message="",
            doi="",
            year=None,
            journal="",
            abstract=raw_text[:500],
            source="Local text import",
            source_url="",
            research_area="",
            concepts="",
            cited_by_count=0,
            reading_status="Unread",
            priority="Medium",
            canonical_work_id=document_id,
            version_label="Text file",
            detected_images_count=0,
            detected_tables_count=0,
            has_references_section=0,
            format_support_status="Text extracted",
        )

        with session_scope() as session:
            DocumentRepository(session).create(doc)
            # Add single page
            session.add(
                DocumentPage(
                    document_id=document_id,
                    page_number=1,
                    text=raw_text,
                    detected_images_count=0,
                    detected_tables_count=0,
                    section_heading="Document Text",
                )
            )

        # Run intelligence pipeline
        try:
            intel_service = IntelligenceService()
            intel_service.process_document(document_id, str(stored_file))
        except Exception as e:
            logger.error(f"Intelligence processing failed for {document_id}: {e}")

        # Phase 4: Index text/markdown document for Deep Retrieval
        try:
            from anvesh.app.services.retrieval.indexing_service import IndexingService
            with session_scope() as session:
                idx_service = IndexingService(session, settings=self.settings)
                idx_service.index_document(document_id)
                session.commit()
        except Exception as e:
            logger.error(f"Deep retrieval indexing failed for {document_id}: {e}")

        return doc

    def _register_unsupported_format(self, source: Path) -> Document:
        """Register image or docx file with explicit readiness indicator."""
        document_id = str(uuid.uuid4())
        fingerprint = self._fingerprint(source)
        stored_file = self.settings.documents_dir / f"{document_id}_{self._safe_filename(source.name)}"
        text_path = self.settings.extracted_text_dir / f"{document_id}.txt"
        shutil.copy2(source, stored_file)

        msg = f"File registered. Full processing for format '{source.suffix}' will be added in a later multimodal/document-processing stage."
        text_path.write_text(msg, encoding="utf-8")

        doc = Document(
            id=document_id,
            title=source.stem,
            authors="Unknown",
            filename=source.name,
            file_path=str(stored_file),
            text_path=str(text_path),
            page_count=1,
            file_size=source.stat().st_size,
            status="Imported",
            source_fingerprint=fingerprint,
            error_message=msg,
            doi="",
            year=None,
            journal="",
            abstract=msg,
            source="Local file registration",
            source_url="",
            research_area="",
            concepts="",
            cited_by_count=0,
            reading_status="Unread",
            priority="Low",
            canonical_work_id=document_id,
            version_label="Raw asset",
            detected_images_count=1 if source.suffix.lower() in {".png", ".jpg", ".jpeg", ".tiff"} else 0,
            detected_tables_count=0,
            has_references_section=0,
            format_support_status="File registered (full processing scheduled for later stage)",
        )

        with session_scope() as session:
            DocumentRepository(session).create(doc)
        return doc

    def _check_semantic_duplicates(
        self, doi: str, title: str, authors: str, year: int | None, current_id: str
    ) -> None:
        """Check if an identical DOI or highly similar title already exists in the library."""
        with session_scope() as session:
            all_docs = session.query(Document).filter(Document.id != current_id).all()
            
            # 1. DOI match
            if doi:
                norm_doi = MetadataFusionEngine.normalize_doi(doi)
                for d in all_docs:
                    if d.doi and MetadataFusionEngine.normalize_doi(d.doi) == norm_doi:
                        raise DuplicateDocumentError(
                            f"A paper with DOI '{doi}' is already in your library ('{d.title}').",
                            existing_document_id=d.id,
                            duplicate_reason=f"Matching DOI: {doi}",
                        )

            # 2. Title + Author similarity
            if title and len(title) > 15:
                norm_title = "".join(c.lower() for c in title if c.isalnum() or c.isspace()).strip()
                for d in all_docs:
                    other_norm = "".join(c.lower() for c in d.title if c.isalnum() or c.isspace()).strip()
                    if other_norm and len(other_norm) > 15:
                        sim = difflib.SequenceMatcher(None, norm_title, other_norm).ratio()
                        if sim >= 0.92:
                            # Verify year if both available
                            if year and d.year and abs(year - d.year) > 1:
                                continue
                            raise DuplicateDocumentError(
                                f"A paper with very similar title already exists in your library ('{d.title}').",
                                existing_document_id=d.id,
                                duplicate_reason=f"Title similarity {int(sim*100)}%",
                            )

    def delete_document(self, document_id: str) -> bool:
        # Phase 4/5: Clean up vector index, chunks, metadata, and FTS5
        try:
            from anvesh.app.services.retrieval.indexing_service import IndexingService
            with session_scope() as session:
                idx_service = IndexingService(session, settings=self.settings)
                idx_service.delete_document_index(document_id)
                session.commit()
        except Exception as exc:
            logger.warning("Failed to clean up index for document %s: %s", document_id, exc)

        with session_scope() as session:
            repository = DocumentRepository(session)
            document = repository.delete(document_id)
            if not document:
                return False
            file_path = Path(document.file_path) if document.file_path else None
            text_path = Path(document.text_path) if document.text_path else None

        for path in (file_path, text_path):
            if path is None:
                continue
            try:
                if path.exists():
                    path.unlink()
            except OSError:
                logger.warning("Could not delete managed file %s", path)
        return True

    @staticmethod
    def _fingerprint(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest()

    @staticmethod
    def _safe_filename(filename: str) -> str:
        safe = "".join(char if char.isalnum() or char in "._-" else "_" for char in filename)
        return safe[:120] or "document.pdf"
