from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from anvesh.app.database.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PaperRelationship(Base):
    """Normalized scholarly relationships stored in graph-ready form (ready for Neo4j in later stage)."""
    __tablename__ = "paper_relationships"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    source_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)      # internal document id or canonical DOI
    target_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)      # internal document id, external DOI, or S2 paperId
    target_title: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    target_authors: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    target_year: Mapped[int] = mapped_column(Integer, nullable=True, default=None)
    relationship_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)  # CITES, CITED_BY, RELATED_TO, AUTHORED_BY
    source_provider: Mapped[str] = mapped_column(String(64), default="", nullable=False)   # Semantic Scholar, OpenAlex, Crossref
    confidence: Mapped[str] = mapped_column(String(16), default="High", nullable=False)
    evidence: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "source_id": self.source_id,
            "target_id": self.target_id,
            "target_title": self.target_title,
            "target_authors": self.target_authors,
            "target_year": self.target_year,
            "relationship_type": self.relationship_type,
            "source_provider": self.source_provider,
            "confidence": self.confidence,
            "evidence": self.evidence,
            "created_at": self.created_at,
        }
