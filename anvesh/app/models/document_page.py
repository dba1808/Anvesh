from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from anvesh.app.database.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class DocumentPage(Base):
    """Page-aware storage for fine-grained retrieval and citation."""
    __tablename__ = "document_pages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    detected_images_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    detected_tables_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    section_heading: Mapped[str] = mapped_column(String(256), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "document_id": self.document_id,
            "page_number": self.page_number,
            "text": self.text,
            "detected_images_count": self.detected_images_count,
            "detected_tables_count": self.detected_tables_count,
            "section_heading": self.section_heading,
            "created_at": self.created_at,
        }


class DocumentBlock(Base):
    """Block-level storage preserving bounding-box coordinates for exact evidence citations."""
    __tablename__ = "document_blocks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    block_index: Mapped[int] = mapped_column(Integer, nullable=False)
    
    # Bounding box coordinates (x0, y0, x1, y1) in PDF points
    bbox_x0: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    bbox_y0: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    bbox_x1: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    bbox_y1: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    block_type: Mapped[str] = mapped_column(String(32), default="text", nullable=False)  # text, heading, table_candidate, image_candidate
    section: Mapped[str] = mapped_column(String(256), default="", nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), default="pdf_block", nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "document_id": self.document_id,
            "page_number": self.page_number,
            "block_index": self.block_index,
            "bbox": (self.bbox_x0, self.bbox_y0, self.bbox_x1, self.bbox_y1),
            "text": self.text,
            "block_type": self.block_type,
            "section": self.section,
            "source_type": self.source_type,
        }
