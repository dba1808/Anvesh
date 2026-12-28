from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from anvesh.app.database.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class ResearchCorpus(Base):
    """User-defined corpus of research papers grouped for a specific research problem."""
    __tablename__ = "research_corpora"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow, nullable=False)

    documents: Mapped[List[ResearchCorpusDocument]] = relationship(
        "ResearchCorpusDocument", back_populates="corpus", cascade="all, delete-orphan"
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "document_count": len(self.documents) if self.documents else 0,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class ResearchCorpusDocument(Base):
    """Association linking documents to research corpora."""
    __tablename__ = "research_corpus_documents"
    __table_args__ = (
        UniqueConstraint("corpus_id", "document_id", name="uq_corpus_document"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    corpus_id: Mapped[str] = mapped_column(String(36), ForeignKey("research_corpora.id", ondelete="CASCADE"), nullable=False, index=True)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    added_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)

    corpus: Mapped[ResearchCorpus] = relationship("ResearchCorpus", back_populates="documents")


class DocumentChunk(Base):
    """Structure-aware chunk preserving Day 3 Document Intelligence provenance and research entity signals."""
    __tablename__ = "document_chunks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    page_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False, index=True)
    section_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    section_path: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    evidence_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    source_type: Mapped[str] = mapped_column(String(64), default="paragraph", nullable=False, index=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    bbox_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    previous_chunk_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    next_chunk_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity_signals_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    # Phase 4 provenance extensions
    chunk_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    document_version: Mapped[str] = mapped_column(String(32), default="v1", nullable=False)
    char_start: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=None)
    char_end: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, default=None)
    parent_chunk_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, default=None)
    extraction_metadata_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)

    def get_extraction_metadata(self) -> Dict[str, Any]:
        try:
            return json.loads(self.extraction_metadata_json) if self.extraction_metadata_json else {}
        except Exception:
            return {}

    def get_bbox(self) -> List[float]:
        try:
            return json.loads(self.bbox_json) if self.bbox_json else []
        except Exception:
            return []

    def get_entity_signals(self) -> Dict[str, List[str]]:
        try:
            return json.loads(self.entity_signals_json) if self.entity_signals_json else {}
        except Exception:
            return {}

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "document_id": self.document_id,
            "page_number": self.page_number,
            "section_id": self.section_id,
            "section_path": self.section_path,
            "evidence_id": self.evidence_id,
            "source_type": self.source_type,
            "text": self.text,
            "token_count": self.token_count,
            "bbox": self.get_bbox(),
            "previous_chunk_id": self.previous_chunk_id,
            "next_chunk_id": self.next_chunk_id,
            "fingerprint": self.fingerprint,
            "entity_signals": self.get_entity_signals(),
            "chunk_index": self.chunk_index,
            "document_version": self.document_version,
            "char_start": self.char_start,
            "char_end": self.char_end,
            "parent_chunk_id": self.parent_chunk_id,
            "extraction_metadata": self.get_extraction_metadata(),
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class VectorMetadata(Base):
    """Application-level metadata mapping layer decoupling FAISS vector ID from document entities."""
    __tablename__ = "vector_metadata"

    vector_id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    chunk_id: Mapped[str] = mapped_column(String(36), ForeignKey("document_chunks.id", ondelete="CASCADE"), nullable=False, index=True)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    corpus_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    section_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    source_type: Mapped[str] = mapped_column(String(64), default="paragraph", nullable=False)
    embedding_model: Mapped[str] = mapped_column(String(128), nullable=False)
    embedding_version: Mapped[str] = mapped_column(String(32), default="v1", nullable=False)


class EmbeddingRecord(Base):
    """Cache for computed embeddings to avoid redundant computation."""
    __tablename__ = "embedding_records"
    __table_args__ = (
        UniqueConstraint("fingerprint", "embedding_model", "embedding_version", name="uq_embedding_cache"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    embedding_model: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    embedding_dimension: Mapped[int] = mapped_column(Integer, nullable=False)
    embedding_version: Mapped[str] = mapped_column(String(32), default="v1", nullable=False)
    model_revision: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    document_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, default=None, index=True)
    embedding_blob: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)


class QueryHistoryRecord(Base):
    """Preserves research questions and workflow context history (not permanent AI memory)."""
    __tablename__ = "query_history"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    query_text: Mapped[str] = mapped_column(Text, nullable=False)
    scope_type: Mapped[str] = mapped_column(String(64), default="all", nullable=False)
    scope_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    retrieval_mode: Mapped[str] = mapped_column(String(32), default="STANDARD", nullable=False)
    selected_document_ids: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    result_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False, index=True)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "query_text": self.query_text,
            "scope_type": self.scope_type,
            "scope_id": self.scope_id,
            "retrieval_mode": self.retrieval_mode,
            "result_count": self.result_count,
            "timestamp": self.timestamp.isoformat() if self.timestamp else None,
        }
