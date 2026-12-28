from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class BoundingBox:
    x0: float
    y0: float
    x1: float
    y1: float

    def to_tuple(self) -> tuple[float, float, float, float]:
        return (self.x0, self.y0, self.x1, self.y1)


@dataclass
class ExtractedFigure:
    page_number: int
    bbox: BoundingBox
    figure_number: str = ""
    caption: str = ""
    confidence: float = 1.0
    image_bytes: bytes | None = None
    ai_analysis: dict[str, Any] | None = None


@dataclass
class ExtractedTable:
    page_number: int
    bbox: BoundingBox
    table_number: str = ""
    caption: str = ""
    confidence: float = 1.0
    structured_data: list[list[str]] | None = None


@dataclass
class ExtractedSection:
    title: str
    level: int
    page_start: int
    page_end: int
    parent_index: int | None = None


@dataclass
class ExtractedReference:
    page_number: int
    bbox: BoundingBox
    raw_text: str
    detected_doi: str = ""
    detected_title: str = ""
    confidence: float = 1.0


@dataclass
class DocumentIntelligenceResult:
    document_id: str
    processing_mode: str
    
    sections: list[ExtractedSection] = field(default_factory=list)
    figures: list[ExtractedFigure] = field(default_factory=list)
    tables: list[ExtractedTable] = field(default_factory=list)
    references: list[ExtractedReference] = field(default_factory=list)
    
    quality_scores: dict[str, float] = field(default_factory=dict)
    diagnostics: list[str] = field(default_factory=list)
    
    ai_enrichments: list[dict[str, Any]] = field(default_factory=list)
