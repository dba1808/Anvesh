from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from anvesh.app.database.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class MetadataField(Base):
    """Tracks field-level provenance, extraction source, and confidence for research auditability."""
    __tablename__ = "metadata_fields"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    field_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)  # title, authors, year, journal, doi, abstract
    value: Mapped[str] = mapped_column(Text, default="", nullable=False)
    source: Mapped[str] = mapped_column(String(64), default="", nullable=False)      # PDF metadata, PDF first page, Crossref, OpenAlex, Semantic Scholar, User edited
    confidence: Mapped[str] = mapped_column(String(16), default="Medium", nullable=False)  # High, Medium, Low
    identity_match_score: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    is_current: Mapped[int] = mapped_column(Integer, default=1, nullable=False)      # 1 = current active value, 0 = historic provenance
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "document_id": self.document_id,
            "field_name": self.field_name,
            "value": self.value,
            "source": self.source,
            "confidence": self.confidence,
            "identity_match_score": self.identity_match_score,
            "is_current": bool(self.is_current),
            "created_at": self.created_at,
        }


class PaperIdentifier(Base):
    """Canonical external identifier mapping (DOI, OpenAlex, Semantic Scholar, ArXiv)."""
    __tablename__ = "paper_identifiers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    identifier_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # doi, openalex_id, semantic_scholar_id, crossref_doi, arxiv_id
    value: Mapped[str] = mapped_column(String(256), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "document_id": self.document_id,
            "identifier_type": self.identifier_type,
            "value": self.value,
            "created_at": self.created_at,
        }
