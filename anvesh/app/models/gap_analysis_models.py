"""
Phase 6 — Research Gap Analyzer data models.

Provides persistence for analysis sessions, corpus membership, structured
research evidence, identified gaps, gap-to-evidence relationships, and
generated reports.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import (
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


# ── Analysis Session ──────────────────────────────────────────────────

class GapAnalysisSession(Base):
    """Top-level research gap analysis session."""
    __tablename__ = "gap_analysis_sessions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    title: Mapped[str] = mapped_column(String(512), default="Research Gap Analysis", nullable=False)
    research_question: Mapped[str] = mapped_column(Text, default="", nullable=False)
    input_type: Mapped[str] = mapped_column(String(64), default="topic", nullable=False)
    # topic | abstract | introduction | full_text | document | papers | combined
    input_text: Mapped[str] = mapped_column(Text, default="", nullable=False)
    input_document_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)

    # Search configuration
    search_queries_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    search_scope_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    target_paper_count: Mapped[int] = mapped_column(Integer, default=50, nullable=False)

    # Analysis configuration
    citation_style: Mapped[str] = mapped_column(String(32), default="IEEE", nullable=False)
    report_length: Mapped[str] = mapped_column(String(32), default="standard", nullable=False)
    # brief | standard | detailed | custom

    # Status tracking
    status: Mapped[str] = mapped_column(String(32), default="created", nullable=False, index=True)
    # created | discovering | extracting | analyzing | generating | completed | failed | cancelled
    progress_stage: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    progress_detail: Mapped[str] = mapped_column(Text, default="", nullable=False)
    error_message: Mapped[str] = mapped_column(Text, default="", nullable=False)

    # Stats
    papers_discovered: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    papers_in_corpus: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    papers_extracted: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    gaps_identified: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, onupdate=_utcnow, nullable=False)

    # Relationships
    corpus_papers: Mapped[List["GapCorpusPaper"]] = relationship(
        "GapCorpusPaper", back_populates="session", cascade="all, delete-orphan"
    )
    evidence_records: Mapped[List["GapEvidence"]] = relationship(
        "GapEvidence", back_populates="session", cascade="all, delete-orphan"
    )
    gap_records: Mapped[List["GapRecord"]] = relationship(
        "GapRecord", back_populates="session", cascade="all, delete-orphan"
    )
    reports: Mapped[List["GapReport"]] = relationship(
        "GapReport", back_populates="session", cascade="all, delete-orphan",
        order_by="GapReport.version"
    )

    def get_search_queries(self) -> List[str]:
        try:
            return json.loads(self.search_queries_json) if self.search_queries_json else []
        except Exception:
            return []

    def set_search_queries(self, queries: List[str]) -> None:
        self.search_queries_json = json.dumps(queries)

    def get_search_scope(self) -> Dict[str, Any]:
        try:
            return json.loads(self.search_scope_json) if self.search_scope_json else {}
        except Exception:
            return {}

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "research_question": self.research_question,
            "input_type": self.input_type,
            "input_text": self.input_text[:500] if self.input_text else "",
            "input_document_id": self.input_document_id,
            "search_queries": self.get_search_queries(),
            "target_paper_count": self.target_paper_count,
            "citation_style": self.citation_style,
            "report_length": self.report_length,
            "status": self.status,
            "progress_stage": self.progress_stage,
            "progress_detail": self.progress_detail,
            "error_message": self.error_message,
            "papers_discovered": self.papers_discovered,
            "papers_in_corpus": self.papers_in_corpus,
            "papers_extracted": self.papers_extracted,
            "gaps_identified": self.gaps_identified,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


# ── Corpus Paper ──────────────────────────────────────────────────────

class GapCorpusPaper(Base):
    """A paper included in the analysis corpus. Stores bibliographic metadata
    independently of the Document table so external-only papers (not imported
    as PDFs) can still participate."""
    __tablename__ = "gap_corpus_papers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("gap_analysis_sessions.id", ondelete="CASCADE"),
        nullable=False, index=True
    )
    # Optional link to local document
    document_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)

    # Bibliographic metadata (always stored)
    title: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    authors_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    journal: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    doi: Mapped[str] = mapped_column(String(256), default="", nullable=False, index=True)
    abstract: Mapped[str] = mapped_column(Text, default="", nullable=False)
    cited_by_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Provider identifiers
    openalex_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    semantic_scholar_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    crossref_id: Mapped[str] = mapped_column(String(128), default="", nullable=False)

    # Access and source info
    open_access_url: Mapped[str] = mapped_column(Text, default="", nullable=False)
    source_url: Mapped[str] = mapped_column(Text, default="", nullable=False)
    access_level: Mapped[str] = mapped_column(String(64), default="abstract_only", nullable=False)
    # full_text | abstract_only | metadata_only | unknown
    scopus_indexed: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    doc_type: Mapped[str] = mapped_column(String(64), default="", nullable=False)

    # Extraction status
    extraction_status: Mapped[str] = mapped_column(String(32), default="pending", nullable=False)
    # pending | extracting | completed | failed | skipped
    extraction_error: Mapped[str] = mapped_column(Text, default="", nullable=False)

    # Inclusion
    included: Mapped[int] = mapped_column(Integer, default=1, nullable=False)  # 1 = included, 0 = excluded
    added_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)

    # Relationships
    session: Mapped[GapAnalysisSession] = relationship("GapAnalysisSession", back_populates="corpus_papers")
    evidence_records: Mapped[List["GapEvidence"]] = relationship(
        "GapEvidence", back_populates="paper", cascade="all, delete-orphan"
    )

    def get_authors(self) -> List[str]:
        try:
            return json.loads(self.authors_json) if self.authors_json else []
        except Exception:
            return []

    def set_authors(self, authors: List[str]) -> None:
        self.authors_json = json.dumps(authors)

    @property
    def display_authors(self) -> str:
        authors = self.get_authors()
        if not authors:
            return "Unknown"
        if len(authors) <= 3:
            return ", ".join(authors)
        return f"{authors[0]} et al."

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "session_id": self.session_id,
            "document_id": self.document_id,
            "title": self.title,
            "authors": self.get_authors(),
            "display_authors": self.display_authors,
            "year": self.year,
            "journal": self.journal,
            "doi": self.doi,
            "abstract": self.abstract[:300] if self.abstract else "",
            "cited_by_count": self.cited_by_count,
            "openalex_id": self.openalex_id,
            "semantic_scholar_id": self.semantic_scholar_id,
            "open_access_url": self.open_access_url,
            "source_url": self.source_url,
            "access_level": self.access_level,
            "scopus_indexed": self.scopus_indexed,
            "doc_type": self.doc_type,
            "extraction_status": self.extraction_status,
            "included": bool(self.included),
            "added_at": self.added_at.isoformat() if self.added_at else None,
        }

    @classmethod
    def from_research_result(cls, session_id: str, paper_id: str, result) -> "GapCorpusPaper":
        """Create from an existing ResearchResult dataclass."""
        return cls(
            id=paper_id,
            session_id=session_id,
            title=result.title or "",
            authors_json=json.dumps(result.authors if result.authors else []),
            year=result.year,
            journal=result.journal or "",
            doi=result.canonical_doi or result.doi or "",
            abstract=result.abstract or "",
            cited_by_count=result.cited_by_count or 0,
            openalex_id=result.openalex_id or "",
            semantic_scholar_id=result.semantic_scholar_id or "",
            crossref_id=getattr(result, "crossref_id", "") or "",
            open_access_url=result.open_access_url or "",
            source_url=result.source_url or "",
            access_level="full_text" if result.open_access_url else "abstract_only",
            scopus_indexed=getattr(result, "scopus_indexed", "") or "",
            doc_type=getattr(result, "doc_type", "") or "",
        )


# ── Extracted Evidence ────────────────────────────────────────────────

class GapEvidence(Base):
    """Structured evidence extracted from a single paper for gap analysis."""
    __tablename__ = "gap_evidence"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("gap_analysis_sessions.id", ondelete="CASCADE"),
        nullable=False, index=True
    )
    paper_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("gap_corpus_papers.id", ondelete="CASCADE"),
        nullable=False, index=True
    )

    # Structured fields
    research_objective: Mapped[str] = mapped_column(Text, default="", nullable=False)
    research_question: Mapped[str] = mapped_column(Text, default="", nullable=False)
    problem_addressed: Mapped[str] = mapped_column(Text, default="", nullable=False)
    research_domain: Mapped[str] = mapped_column(String(256), default="", nullable=False)
    proposed_method: Mapped[str] = mapped_column(Text, default="", nullable=False)
    model_or_algorithm: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    dataset: Mapped[str] = mapped_column(Text, default="", nullable=False)
    sample_size: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    evaluation_metrics: Mapped[str] = mapped_column(Text, default="", nullable=False)
    baseline_methods: Mapped[str] = mapped_column(Text, default="", nullable=False)
    main_findings: Mapped[str] = mapped_column(Text, default="", nullable=False)
    quantitative_results: Mapped[str] = mapped_column(Text, default="", nullable=False)
    stated_limitations: Mapped[str] = mapped_column(Text, default="", nullable=False)
    future_work: Mapped[str] = mapped_column(Text, default="", nullable=False)
    experimental_conditions: Mapped[str] = mapped_column(Text, default="", nullable=False)
    scope_and_assumptions: Mapped[str] = mapped_column(Text, default="", nullable=False)

    # Provenance
    evidence_excerpt: Mapped[str] = mapped_column(Text, default="", nullable=False)
    page_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    section_name: Mapped[str] = mapped_column(String(256), default="", nullable=False)
    extraction_method: Mapped[str] = mapped_column(String(64), default="llm", nullable=False)
    # llm | abstract_parse | metadata | manual
    confidence: Mapped[str] = mapped_column(String(32), default="medium", nullable=False)
    # high | medium | low | unverified
    verification_status: Mapped[str] = mapped_column(String(32), default="unverified", nullable=False)
    # verified | unverified | partially_verified

    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)

    # Relationships
    session: Mapped[GapAnalysisSession] = relationship("GapAnalysisSession", back_populates="evidence_records")
    paper: Mapped[GapCorpusPaper] = relationship("GapCorpusPaper", back_populates="evidence_records")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "session_id": self.session_id,
            "paper_id": self.paper_id,
            "research_objective": self.research_objective,
            "research_question": self.research_question,
            "problem_addressed": self.problem_addressed,
            "research_domain": self.research_domain,
            "proposed_method": self.proposed_method,
            "model_or_algorithm": self.model_or_algorithm,
            "dataset": self.dataset,
            "sample_size": self.sample_size,
            "evaluation_metrics": self.evaluation_metrics,
            "baseline_methods": self.baseline_methods,
            "main_findings": self.main_findings,
            "quantitative_results": self.quantitative_results,
            "stated_limitations": self.stated_limitations,
            "future_work": self.future_work,
            "experimental_conditions": self.experimental_conditions,
            "scope_and_assumptions": self.scope_and_assumptions,
            "evidence_excerpt": self.evidence_excerpt,
            "page_number": self.page_number,
            "section_name": self.section_name,
            "extraction_method": self.extraction_method,
            "confidence": self.confidence,
            "verification_status": self.verification_status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


# ── Research Gap Record ───────────────────────────────────────────────

class GapRecord(Base):
    """An identified research gap with supporting evidence links."""
    __tablename__ = "gap_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("gap_analysis_sessions.id", ondelete="CASCADE"),
        nullable=False, index=True
    )

    # Gap content
    category: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    # methodological | dataset | evaluation | domain | generalization |
    # conflicting | reproducibility | temporal | future_direction
    gap_statement: Mapped[str] = mapped_column(Text, nullable=False)
    explanation: Mapped[str] = mapped_column(Text, default="", nullable=False)
    importance: Mapped[str] = mapped_column(Text, default="", nullable=False)

    # Classification
    evidence_type: Mapped[str] = mapped_column(String(64), default="cross_paper_gap", nullable=False)
    # author_stated_limitation | author_stated_future_work | cross_paper_gap |
    # potential_contradiction | model_generated_hypothesis
    priority: Mapped[str] = mapped_column(String(16), default="medium", nullable=False)
    # high | medium | low

    # Scoring
    evidence_strength: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    supporting_paper_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    priority_reasons_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)

    # Supporting evidence (JSON arrays of IDs)
    supporting_evidence_ids_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    supporting_paper_ids_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    counter_evidence_ids_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)

    # User annotations
    user_relevance: Mapped[str] = mapped_column(String(32), default="", nullable=False)
    # relevant | irrelevant | (empty = not rated)
    user_note: Mapped[str] = mapped_column(Text, default="", nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)

    # Relationships
    session: Mapped[GapAnalysisSession] = relationship("GapAnalysisSession", back_populates="gap_records")

    def get_supporting_evidence_ids(self) -> List[str]:
        try:
            return json.loads(self.supporting_evidence_ids_json) if self.supporting_evidence_ids_json else []
        except Exception:
            return []

    def get_supporting_paper_ids(self) -> List[str]:
        try:
            return json.loads(self.supporting_paper_ids_json) if self.supporting_paper_ids_json else []
        except Exception:
            return []

    def get_counter_evidence_ids(self) -> List[str]:
        try:
            return json.loads(self.counter_evidence_ids_json) if self.counter_evidence_ids_json else []
        except Exception:
            return []

    def get_priority_reasons(self) -> List[str]:
        try:
            return json.loads(self.priority_reasons_json) if self.priority_reasons_json else []
        except Exception:
            return []

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "session_id": self.session_id,
            "category": self.category,
            "gap_statement": self.gap_statement,
            "explanation": self.explanation,
            "importance": self.importance,
            "evidence_type": self.evidence_type,
            "priority": self.priority,
            "evidence_strength": self.evidence_strength,
            "supporting_paper_count": self.supporting_paper_count,
            "priority_reasons": self.get_priority_reasons(),
            "supporting_evidence_ids": self.get_supporting_evidence_ids(),
            "supporting_paper_ids": self.get_supporting_paper_ids(),
            "counter_evidence_ids": self.get_counter_evidence_ids(),
            "user_relevance": self.user_relevance,
            "user_note": self.user_note,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


# ── Gap Report ────────────────────────────────────────────────────────

class GapReport(Base):
    """Versioned report generated from gap analysis results."""
    __tablename__ = "gap_reports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    session_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("gap_analysis_sessions.id", ondelete="CASCADE"),
        nullable=False, index=True
    )
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    citation_style: Mapped[str] = mapped_column(String(32), default="IEEE", nullable=False)
    report_length: Mapped[str] = mapped_column(String(32), default="standard", nullable=False)

    # Report content sections (markdown)
    research_scope: Mapped[str] = mapped_column(Text, default="", nullable=False)
    overview_existing: Mapped[str] = mapped_column(Text, default="", nullable=False)
    established_findings: Mapped[str] = mapped_column(Text, default="", nullable=False)
    methodological_limitations: Mapped[str] = mapped_column(Text, default="", nullable=False)
    potential_gaps: Mapped[str] = mapped_column(Text, default="", nullable=False)
    conflicting_evidence: Mapped[str] = mapped_column(Text, default="", nullable=False)
    future_directions: Mapped[str] = mapped_column(Text, default="", nullable=False)
    suggested_questions: Mapped[str] = mapped_column(Text, default="", nullable=False)
    analysis_limitations: Mapped[str] = mapped_column(Text, default="", nullable=False)
    references: Mapped[str] = mapped_column(Text, default="", nullable=False)
    full_report_markdown: Mapped[str] = mapped_column(Text, default="", nullable=False)

    # Metadata
    word_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    paper_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    gap_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=_utcnow, nullable=False)

    # Relationships
    session: Mapped[GapAnalysisSession] = relationship("GapAnalysisSession", back_populates="reports")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "session_id": self.session_id,
            "version": self.version,
            "citation_style": self.citation_style,
            "report_length": self.report_length,
            "word_count": self.word_count,
            "paper_count": self.paper_count,
            "gap_count": self.gap_count,
            "full_report_markdown": self.full_report_markdown,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
