from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import DateTime, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from anvesh.app.database.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Document(Base):
    __tablename__ = "documents"
    __table_args__ = (UniqueConstraint("source_fingerprint", name="uq_documents_source_fingerprint"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    authors: Mapped[str] = mapped_column(String(512), default="")
    filename: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(Text, nullable=False)
    text_path: Mapped[str] = mapped_column(Text, nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, default=0)
    file_size: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(32), default="Processing", index=True)
    source_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    error_message: Mapped[str] = mapped_column(Text, default="")

    # Scholarly metadata
    doi: Mapped[str] = mapped_column(String(256), default="", nullable=False, index=True)
    year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=None)
    journal: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    abstract: Mapped[str] = mapped_column(Text, default="", nullable=False)
    source: Mapped[str] = mapped_column(String(64), default="local", nullable=False)
    source_url: Mapped[str] = mapped_column(Text, default="", nullable=False)
    research_area: Mapped[str] = mapped_column(String(256), default="", nullable=False)
    concepts: Mapped[str] = mapped_column(Text, default="", nullable=False)
    cited_by_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Day 2 additions: Research workflow status
    reading_status: Mapped[str] = mapped_column(String(32), default="Unread", nullable=False, index=True)  # Unread, Reading, Read, Archived
    priority: Mapped[str] = mapped_column(String(16), default="Medium", nullable=False, index=True)        # Low, Medium, High

    # Canonical work / versioning support
    canonical_work_id: Mapped[str] = mapped_column(String(64), default="", nullable=False, index=True)
    version_label: Mapped[str] = mapped_column(String(64), default="Main", nullable=False)
    work_id: Mapped[str] = mapped_column(String(64), default="", nullable=False, index=True)
    document_version: Mapped[str] = mapped_column(String(32), default="v1", nullable=False)
    source_identifier: Mapped[str] = mapped_column(String(256), default="", nullable=False, index=True)
    parent_document_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)

    # Document intelligence inspection metrics
    detected_images_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    detected_tables_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    has_references_section: Mapped[bool] = mapped_column(Integer, default=0, nullable=False)  # 0 or 1
    format_support_status: Mapped[str] = mapped_column(String(64), default="Fully supported", nullable=False)

    # Phase 4: Retrieval indexing state & change detection
    indexing_status: Mapped[str] = mapped_column(String(32), default="Not indexed", nullable=False, index=True)
    indexed_content_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    indexed_embedding_model: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    indexing_error: Mapped[str] = mapped_column(Text, default="", nullable=False)
    last_indexed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, default=None)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "authors": self.authors,
            "filename": self.filename,
            "file_path": self.file_path,
            "text_path": self.text_path,
            "page_count": self.page_count,
            "file_size": self.file_size,
            "status": self.status,
            "error_message": self.error_message,
            "doi": self.doi,
            "year": self.year,
            "journal": self.journal,
            "abstract": self.abstract,
            "source": self.source,
            "source_url": self.source_url,
            "research_area": self.research_area,
            "concepts": self.concepts,
            "cited_by_count": self.cited_by_count,
            "reading_status": self.reading_status,
            "priority": self.priority,
            "canonical_work_id": self.canonical_work_id,
            "version_label": self.version_label,
            "work_id": self.work_id or self.canonical_work_id,
            "document_version": self.document_version or self.version_label,
            "source_identifier": self.source_identifier,
            "parent_document_id": self.parent_document_id,
            "detected_images_count": self.detected_images_count,
            "detected_tables_count": self.detected_tables_count,
            "has_references_section": bool(self.has_references_section),
            "format_support_status": self.format_support_status,
            "indexing_status": self.indexing_status or "Not indexed",
            "indexed_content_hash": self.indexed_content_hash or "",
            "indexed_embedding_model": self.indexed_embedding_model or "",
            "indexing_error": self.indexing_error or "",
            "last_indexed_at": self.last_indexed_at.isoformat() if self.last_indexed_at else None,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

