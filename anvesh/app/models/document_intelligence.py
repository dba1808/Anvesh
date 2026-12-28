from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, JSON
from sqlalchemy.orm import Mapped, mapped_column

from anvesh.app.database.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class DocumentIntelligence(Base):
    """Document-level multimodal intelligence and processing metadata."""
    __tablename__ = "document_intelligence"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    
    document_type: Mapped[str] = mapped_column(String(64), default="Unknown") # Digital PDF, Scanned PDF, Image, etc.
    classification_confidence: Mapped[float] = mapped_column(Float, default=0.0)
    mime_type: Mapped[str] = mapped_column(String(64), default="application/pdf")
    
    processing_mode: Mapped[str] = mapped_column(String(32), default="Standard") # Standard, Enhanced, Deep
    processing_cache_hash: Mapped[str] = mapped_column(String(64), default="")
    
    # Quality Scores (0.0 to 1.0)
    text_extraction_score: Mapped[float] = mapped_column(Float, default=0.0)
    ocr_quality_score: Mapped[float] = mapped_column(Float, default=0.0)
    layout_detection_score: Mapped[float] = mapped_column(Float, default=0.0)
    section_detection_score: Mapped[float] = mapped_column(Float, default=0.0)
    figure_detection_score: Mapped[float] = mapped_column(Float, default=0.0)
    table_extraction_score: Mapped[float] = mapped_column(Float, default=0.0)
    reference_detection_score: Mapped[float] = mapped_column(Float, default=0.0)
    overall_quality_score: Mapped[float] = mapped_column(Float, default=0.0)
    
    research_structure_score: Mapped[float] = mapped_column(Float, default=0.0)
    research_structure_label: Mapped[str] = mapped_column(String(64), default="Unknown")
    
    diagnostics_json: Mapped[str] = mapped_column(Text, default="{}") # JSON list of anomalies/status
    
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow)


class DetectedSection(Base):
    """Hierarchical section detection."""
    __tablename__ = "detected_sections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    level: Mapped[int] = mapped_column(Integer, default=1)
    page_start: Mapped[int] = mapped_column(Integer, default=1)
    page_end: Mapped[int] = mapped_column(Integer, default=1)
    parent_section_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("detected_sections.id", ondelete="SET NULL"), nullable=True)


class DetectedFigure(Base):
    """Extracted figure regions."""
    __tablename__ = "detected_figures"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    figure_number: Mapped[str] = mapped_column(String(32), default="")
    caption: Mapped[str] = mapped_column(Text, default="")
    
    bbox_x0: Mapped[float] = mapped_column(Float, default=0.0)
    bbox_y0: Mapped[float] = mapped_column(Float, default=0.0)
    bbox_x1: Mapped[float] = mapped_column(Float, default=0.0)
    bbox_y1: Mapped[float] = mapped_column(Float, default=0.0)
    
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    image_path: Mapped[str] = mapped_column(String(512), default="")
    
    # Optional JSON containing AI analysis (type, components, key_message, etc.)
    ai_analysis_json: Mapped[str] = mapped_column(Text, default="")


class DetectedTable(Base):
    """Extracted table regions and structured data."""
    __tablename__ = "detected_tables"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    table_number: Mapped[str] = mapped_column(String(32), default="")
    caption: Mapped[str] = mapped_column(Text, default="")
    
    bbox_x0: Mapped[float] = mapped_column(Float, default=0.0)
    bbox_y0: Mapped[float] = mapped_column(Float, default=0.0)
    bbox_x1: Mapped[float] = mapped_column(Float, default=0.0)
    bbox_y1: Mapped[float] = mapped_column(Float, default=0.0)
    
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    extraction_status: Mapped[str] = mapped_column(String(32), default="Detected") # Detected, Extracted, Failed
    
    # Optional JSON containing structured grid of cells
    extracted_data_json: Mapped[str] = mapped_column(Text, default="")


class DetectedEquation(Base):
    """Extracted mathematical equations."""
    __tablename__ = "detected_equations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    equation_number: Mapped[str] = mapped_column(String(32), default="")
    
    bbox_x0: Mapped[float] = mapped_column(Float, default=0.0)
    bbox_y0: Mapped[float] = mapped_column(Float, default=0.0)
    bbox_x1: Mapped[float] = mapped_column(Float, default=0.0)
    bbox_y1: Mapped[float] = mapped_column(Float, default=0.0)
    
    extracted_text: Mapped[str] = mapped_column(Text, default="")
    confidence: Mapped[float] = mapped_column(Float, default=0.0)


class DetectedReference(Base):
    """Individual parsed reference strings from the bibliography."""
    __tablename__ = "detected_references"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    
    bbox_x0: Mapped[float] = mapped_column(Float, default=0.0)
    bbox_y0: Mapped[float] = mapped_column(Float, default=0.0)
    bbox_x1: Mapped[float] = mapped_column(Float, default=0.0)
    bbox_y1: Mapped[float] = mapped_column(Float, default=0.0)
    
    raw_text: Mapped[str] = mapped_column(Text, default="")
    detected_doi: Mapped[str] = mapped_column(String(256), default="")
    detected_title: Mapped[str] = mapped_column(String(512), default="")
    confidence: Mapped[float] = mapped_column(Float, default=0.0)


class PageAnalysis(Base):
    """Per-page metadata for layout and OCR decisions."""
    __tablename__ = "page_analyses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    page_number: Mapped[int] = mapped_column(Integer, nullable=False)
    
    text_density: Mapped[float] = mapped_column(Float, default=0.0)
    image_coverage: Mapped[float] = mapped_column(Float, default=0.0)
    
    ocr_required: Mapped[bool] = mapped_column(Boolean, default=False)
    ocr_confidence: Mapped[float] = mapped_column(Float, default=0.0)
    
    orientation: Mapped[int] = mapped_column(Integer, default=0) # 0, 90, 180, 270
    anomalies: Mapped[str] = mapped_column(Text, default="") # JSON list of issues


class AIEnrichment(Base):
    """Provenance for AI/VLM interpretations."""
    __tablename__ = "ai_enrichments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(String(36), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    
    input_type: Mapped[str] = mapped_column(String(64), nullable=False) # figure, table, document_synopsis
    input_id: Mapped[str] = mapped_column(String(128), default="") # e.g. figure ID
    
    output_json: Mapped[str] = mapped_column(Text, default="{}")
    confidence: Mapped[float] = mapped_column(Float, default=0.0)
    
    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow)
