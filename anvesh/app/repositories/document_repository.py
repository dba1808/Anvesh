from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from anvesh.app.models.collection import Collection, CollectionPaper
from anvesh.app.models.document import Document
from anvesh.app.models.document_page import DocumentBlock, DocumentPage
from anvesh.app.models.metadata_provenance import MetadataField, PaperIdentifier
from anvesh.app.models.paper_relationship import PaperRelationship
from anvesh.app.models.document_intelligence import (
    DocumentIntelligence,
    DetectedSection,
    DetectedFigure,
    DetectedTable,
    DetectedEquation,
    DetectedReference,
    PageAnalysis,
    AIEnrichment,
)


class DocumentRepository:
    def __init__(self, session: Session):
        self.session = session

    def create(self, document: Document) -> Document:
        self.session.add(document)
        self.session.flush()
        return document

    def get(self, document_id: str) -> Document | None:
        return self.session.get(Document, document_id)

    def get_by_fingerprint(self, fingerprint: str) -> Document | None:
        statement = select(Document).where(Document.source_fingerprint == fingerprint)
        return self.session.execute(statement).scalar_one_or_none()

    def get_by_doi(self, doi: str) -> Document | None:
        if not doi:
            return None
        statement = select(Document).where(func.lower(Document.doi) == doi.lower().strip())
        return self.session.execute(statement).scalar_one_or_none()

    def list_all(self) -> list[Document]:
        statement = select(Document).order_by(Document.created_at.desc())
        return list(self.session.execute(statement).scalars())

    def recent(self, limit: int = 5) -> list[Document]:
        statement = select(Document).order_by(Document.created_at.desc()).limit(limit)
        return list(self.session.execute(statement).scalars())

    def search(self, query: str) -> list[Document]:
        term = f"%{query.strip().lower()}%"
        if not query.strip():
            return self.list_all()

        candidates = self.session.execute(
            select(Document).where(
                or_(
                    func.lower(Document.title).like(term),
                    func.lower(Document.authors).like(term),
                    func.lower(Document.filename).like(term),
                    func.lower(Document.doi).like(term),
                    func.lower(Document.journal).like(term),
                    func.lower(Document.concepts).like(term),
                    func.lower(Document.reading_status).like(term),
                )
            )
        ).scalars()

        matches = {doc.id: doc for doc in candidates}
        for doc in self.list_all():
            if doc.id in matches or not doc.text_path:
                continue
            try:
                text = open(doc.text_path, "r", encoding="utf-8", errors="ignore").read().lower()
            except OSError:
                continue
            if query.strip().lower() in text:
                matches[doc.id] = doc
        return sorted(matches.values(), key=lambda item: item.created_at, reverse=True)

    def counts_by_status(self) -> dict[str, int]:
        rows = self.session.execute(select(Document.status, func.count(Document.id)).group_by(Document.status)).all()
        counts = {"total": self.session.scalar(select(func.count(Document.id))) or 0}
        counts.update({status.lower(): count for status, count in rows})
        return counts

    def unique_author_count(self) -> int:
        docs = self.list_all()
        authors = set()
        for doc in docs:
            if doc.authors:
                for name in doc.authors.split(","):
                    name = name.strip()
                    if name and name.lower() != "unknown":
                        authors.add(name.lower())
        return len(authors)

    def unique_concepts(self) -> set[str]:
        docs = self.list_all()
        concepts = set()
        for doc in docs:
            if doc.concepts:
                for c in doc.concepts.split(","):
                    c = c.strip()
                    if c:
                        concepts.add(c)
        return concepts

    def update_status(self, document_id: str, status: str, error_message: str = "") -> None:
        document = self.get(document_id)
        if document:
            document.status = status
            document.error_message = error_message
            document.updated_at = datetime.now(timezone.utc)

    def update_reading_status(self, document_id: str, reading_status: str) -> None:
        document = self.get(document_id)
        if document:
            document.reading_status = reading_status
            document.updated_at = datetime.now(timezone.utc)

    def update_priority(self, document_id: str, priority: str) -> None:
        document = self.get(document_id)
        if document:
            document.priority = priority
            document.updated_at = datetime.now(timezone.utc)

    def delete(self, document_id: str) -> Document | None:
        document = self.get(document_id)
        if document:
            self.session.delete(document)
            self.session.flush()
        return document

    # ── Collections Management ──

    def list_collections(self) -> list[Collection]:
        return list(self.session.execute(select(Collection).order_by(Collection.name)).scalars())

    def get_or_create_collection(self, name: str, description: str = "", color: str = "#1A1A1A") -> Collection:
        coll = self.session.execute(select(Collection).where(Collection.name == name.strip())).scalar_one_or_none()
        if not coll:
            coll = Collection(name=name.strip(), description=description, color=color)
            self.session.add(coll)
            self.session.flush()
        return coll

    def assign_paper_to_collection(self, document_id: str, collection_id: int) -> None:
        exists = self.session.execute(
            select(CollectionPaper).where(
                CollectionPaper.document_id == document_id,
                CollectionPaper.collection_id == collection_id,
            )
        ).scalar_one_or_none()
        if not exists:
            self.session.add(CollectionPaper(document_id=document_id, collection_id=collection_id))
            self.session.flush()

    def remove_paper_from_collection(self, document_id: str, collection_id: int) -> None:
        entry = self.session.execute(
            select(CollectionPaper).where(
                CollectionPaper.document_id == document_id,
                CollectionPaper.collection_id == collection_id,
            )
        ).scalar_one_or_none()
        if entry:
            self.session.delete(entry)
            self.session.flush()

    def get_paper_collections(self, document_id: str) -> list[Collection]:
        return list(
            self.session.execute(
                select(Collection)
                .join(CollectionPaper, Collection.id == CollectionPaper.collection_id)
                .where(CollectionPaper.document_id == document_id)
            ).scalars()
        )

    def get_papers_in_collection(self, collection_id: int) -> list[Document]:
        return list(
            self.session.execute(
                select(Document)
                .join(CollectionPaper, Document.id == CollectionPaper.document_id)
                .where(CollectionPaper.collection_id == collection_id)
                .order_by(Document.created_at.desc())
            ).scalars()
        )

    # ── Page-Aware Storage Queries ──

    def get_document_pages(self, document_id: str) -> list[DocumentPage]:
        return list(
            self.session.execute(
                select(DocumentPage)
                .where(DocumentPage.document_id == document_id)
                .order_by(DocumentPage.page_number)
            ).scalars()
        )

    def get_document_blocks(self, document_id: str, page_number: int | None = None) -> list[DocumentBlock]:
        stmt = select(DocumentBlock).where(DocumentBlock.document_id == document_id)
        if page_number is not None:
            stmt = stmt.where(DocumentBlock.page_number == page_number)
        stmt = stmt.order_by(DocumentBlock.page_number, DocumentBlock.block_index)
        return list(self.session.execute(stmt).scalars())

    # ── Metadata Provenance & Non-Destructive User Edits ──

    def get_metadata_provenance(self, document_id: str) -> list[MetadataField]:
        return list(
            self.session.execute(
                select(MetadataField)
                .where(MetadataField.document_id == document_id)
                .order_by(MetadataField.field_name, MetadataField.created_at.desc())
            ).scalars()
        )

    def update_metadata_field(self, document_id: str, field_name: str, new_value: str) -> None:
        """Non-destructive user edit: updates Document active field and records User edited provenance."""
        doc = self.get(document_id)
        if not doc:
            return

        # Update document entity field
        if hasattr(doc, field_name):
            if field_name == "year":
                try:
                    setattr(doc, field_name, int(new_value) if new_value else None)
                except ValueError:
                    pass
            else:
                setattr(doc, field_name, new_value)
            doc.updated_at = datetime.now(timezone.utc)

        # Mark previous provenance entries for this field as not current
        prev_fields = self.session.execute(
            select(MetadataField).where(
                MetadataField.document_id == document_id,
                MetadataField.field_name == field_name,
            )
        ).scalars()
        for pf in prev_fields:
            pf.is_current = 0

        # Add new User edited provenance entry
        self.session.add(
            MetadataField(
                document_id=document_id,
                field_name=field_name,
                value=new_value,
                source="User edited",
                confidence="High",
                identity_match_score=1.0,
                is_current=1,
            )
        )
        self.session.flush()

    def get_identifiers(self, document_id: str) -> list[PaperIdentifier]:
        return list(
            self.session.execute(
                select(PaperIdentifier).where(PaperIdentifier.document_id == document_id)
            ).scalars()
        )

    # ── Document Intelligence Queries (Day 3) ──

    def get_document_intelligence(self, document_id: str) -> DocumentIntelligence | None:
        return self.session.execute(
            select(DocumentIntelligence).where(DocumentIntelligence.document_id == document_id)
        ).scalar_one_or_none()

    def get_sections(self, document_id: str) -> list[DetectedSection]:
        return list(
            self.session.execute(
                select(DetectedSection)
                .where(DetectedSection.document_id == document_id)
                .order_by(DetectedSection.page_start, DetectedSection.id)
            ).scalars()
        )

    def get_figures(self, document_id: str) -> list[DetectedFigure]:
        return list(
            self.session.execute(
                select(DetectedFigure)
                .where(DetectedFigure.document_id == document_id)
                .order_by(DetectedFigure.page_number, DetectedFigure.id)
            ).scalars()
        )

    def get_tables(self, document_id: str) -> list[DetectedTable]:
        return list(
            self.session.execute(
                select(DetectedTable)
                .where(DetectedTable.document_id == document_id)
                .order_by(DetectedTable.page_number, DetectedTable.id)
            ).scalars()
        )

    def get_equations(self, document_id: str) -> list[DetectedEquation]:
        return list(
            self.session.execute(
                select(DetectedEquation)
                .where(DetectedEquation.document_id == document_id)
                .order_by(DetectedEquation.page_number, DetectedEquation.id)
            ).scalars()
        )

    def get_references(self, document_id: str) -> list[DetectedReference]:
        return list(
            self.session.execute(
                select(DetectedReference)
                .where(DetectedReference.document_id == document_id)
                .order_by(DetectedReference.id)
            ).scalars()
        )

    def get_page_analyses(self, document_id: str) -> list[PageAnalysis]:
        return list(
            self.session.execute(
                select(PageAnalysis)
                .where(PageAnalysis.document_id == document_id)
                .order_by(PageAnalysis.page_number)
            ).scalars()
        )

    def get_ai_enrichments(self, document_id: str, input_type: str | None = None) -> list[AIEnrichment]:
        stmt = select(AIEnrichment).where(AIEnrichment.document_id == document_id)
        if input_type:
            stmt = stmt.where(AIEnrichment.input_type == input_type)
        stmt = stmt.order_by(AIEnrichment.created_at.desc())
        return list(self.session.execute(stmt).scalars())
