from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from anvesh.app.database.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class RAGSession(Base):
    """Represents a research dialogue session with explicit scope and retrieval mode."""
    __tablename__ = "rag_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    title: Mapped[str] = mapped_column(String(255), default="Research Session", nullable=False)
    scope_type: Mapped[str] = mapped_column(String(64), default="all", nullable=False)  # current_paper, selected_papers, corpus, all
    scope_target_ids: Mapped[str] = mapped_column(Text, default="[]", nullable=False)   # JSON list of IDs
    retrieval_mode: Mapped[str] = mapped_column(String(32), default="STANDARD", nullable=False)  # STANDARD, RESEARCH, DEEP
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow, nullable=False)

    messages: Mapped[List[RAGMessage]] = relationship(
        "RAGMessage", back_populates="session", cascade="all, delete-orphan", order_by="RAGMessage.created_at"
    )

    def get_target_ids(self) -> List[str]:
        try:
            return json.loads(self.scope_target_ids) if self.scope_target_ids else []
        except Exception:
            return []

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "scope_type": self.scope_type,
            "scope_target_ids": self.get_target_ids(),
            "retrieval_mode": self.retrieval_mode,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "message_count": len(self.messages) if self.messages else 0,
        }


class RAGMessage(Base):
    """Interaction turn within a RAG session, capturing answer text and multidimensional quality metrics."""
    __tablename__ = "rag_messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    session_id: Mapped[str] = mapped_column(String(36), ForeignKey("rag_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    role: Mapped[str] = mapped_column(String(32), nullable=False)  # user, assistant
    content: Mapped[str] = mapped_column(Text, nullable=False)
    
    # Multidimensional Answer Quality Tracking
    retrieval_quality: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    grounding_score: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    citation_correctness: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    verification_status: Mapped[str] = mapped_column(String(64), default="UNVERIFIED", nullable=False)
    
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False, index=True)

    session: Mapped[RAGSession] = relationship("RAGSession", back_populates="messages")
    source_packets: Mapped[List[RAGSourcePacket]] = relationship(
        "RAGSourcePacket", back_populates="message", cascade="all, delete-orphan", order_by="RAGSourcePacket.source_number"
    )
    claims: Mapped[List[AnswerClaim]] = relationship(
        "AnswerClaim", back_populates="message", cascade="all, delete-orphan"
    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "session_id": self.session_id,
            "role": self.role,
            "content": self.content,
            "retrieval_quality": self.retrieval_quality,
            "grounding_score": self.grounding_score,
            "citation_correctness": self.citation_correctness,
            "verification_status": self.verification_status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "source_packets": [s.to_dict() for s in self.source_packets] if self.source_packets else [],
            "claims": [c.to_dict() for c in self.claims] if self.claims else [],
        }


class RAGSourcePacket(Base):
    """Stable, numbered source identity supplied to the LLM and linked back to reader coordinate."""
    __tablename__ = "rag_source_packets"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    message_id: Mapped[str] = mapped_column(String(36), ForeignKey("rag_messages.id", ondelete="CASCADE"), nullable=False, index=True)
    source_number: Mapped[int] = mapped_column(Integer, nullable=False)  # 1 for [1], 2 for [2]
    chunk_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("document_chunks.id", ondelete="SET NULL"), nullable=True)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    document_title: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    page_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    section_path: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    evidence_type: Mapped[str] = mapped_column(String(64), default="paragraph", nullable=False)
    evidence_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    bbox_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)

    message: Mapped[RAGMessage] = relationship("RAGMessage", back_populates="source_packets")

    def get_bbox(self) -> List[float]:
        try:
            return json.loads(self.bbox_json) if self.bbox_json else []
        except Exception:
            return []

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "source_number": self.source_number,
            "chunk_id": self.chunk_id,
            "document_id": self.document_id,
            "document_title": self.document_title,
            "page_number": self.page_number,
            "section_path": self.section_path,
            "evidence_type": self.evidence_type,
            "evidence_id": self.evidence_id,
            "text": self.text,
            "bbox": self.get_bbox(),
        }


class AnswerClaim(Base):
    """Structured atomic assertion extracted from a generated answer for verification and conflict tracking."""
    __tablename__ = "answer_claims"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    message_id: Mapped[str] = mapped_column(String(36), ForeignKey("rag_messages.id", ondelete="CASCADE"), nullable=False, index=True)
    claim_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_ids_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)  # JSON array of source packet numbers/IDs
    verification_status: Mapped[str] = mapped_column(
        String(32), default="UNVERIFIED", nullable=False
    )  # SUPPORTED, PARTIALLY_SUPPORTED, UNSUPPORTED, CONFLICTING, UNVERIFIED
    support_level: Mapped[str] = mapped_column(
        String(32), default="UNKNOWN", nullable=False
    )  # HIGH, MEDIUM, LOW, UNKNOWN
    numerical_data_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)

    message: Mapped[RAGMessage] = relationship("RAGMessage", back_populates="claims")

    def get_source_ids(self) -> List[str]:
        try:
            return json.loads(self.source_ids_json) if self.source_ids_json else []
        except Exception:
            return []

    def get_numerical_data(self) -> Dict[str, Any]:
        try:
            return json.loads(self.numerical_data_json) if self.numerical_data_json else {}
        except Exception:
            return {}

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "claim_text": self.claim_text,
            "source_ids": self.get_source_ids(),
            "verification_status": self.verification_status,
            "support_level": self.support_level,
            "numerical_data": self.get_numerical_data(),
        }
