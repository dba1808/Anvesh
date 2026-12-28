"""
Phase 6 — Research Project & Academic Writing Data Models.

Defines the persistent ResearchProject entity and associated models:
- ProjectInput (topic, research questions, proposed methods, preliminary data)
- ProjectReference (BibTeX keys, raw entries, canonical paper mapping, discrete statuses)
- ProjectCorpusPaper (link to corpus, Document, full-text vs abstract status)
- PaperEvidenceItem (evidence-level provenance: doc, version, page, section, chunk)
- ResearchTimelineNode (field evolutionary milestones, documented citations)
- ResearchEvidenceMatrix (multi-attribute synthesis matrix)
- ResearchGapRecord (taxonomy, nature, counterevidence, verification)
- LiteratureReviewDraft (multi-paradigm draft versions, markdown, user edits)
- ProjectExportRecord (export history, formats, citation styles)
"""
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


class ResearchProject(Base):
    """The root aggregate entity for a persistent research project."""
    __tablename__ = "research_projects"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    name: Mapped[str] = mapped_column(String(512), nullable=False)
    topic: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    research_questions: Mapped[str] = mapped_column(Text, default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    citation_style: Mapped[str] = mapped_column(String(32), default="IEEE", nullable=False)
    # IEEE | APA 7 | Harvard | Vancouver
    corpus_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)

    status: Mapped[str] = mapped_column(String(32), default="active", nullable=False)
    # active | archived | completed
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    # Relationships
    inputs: Mapped[List[ProjectInput]] = relationship("ProjectInput", back_populates="project", cascade="all, delete-orphan")
    references: Mapped[List[ProjectReference]] = relationship("ProjectReference", back_populates="project", cascade="all, delete-orphan")
    corpus_papers: Mapped[List[ProjectCorpusPaper]] = relationship("ProjectCorpusPaper", back_populates="project", cascade="all, delete-orphan")
    evidence_items: Mapped[List[PaperEvidenceItem]] = relationship("PaperEvidenceItem", back_populates="project", cascade="all, delete-orphan")
    timeline_nodes: Mapped[List[ResearchTimelineNode]] = relationship("ResearchTimelineNode", back_populates="project", cascade="all, delete-orphan")
    evidence_matrices: Mapped[List[ResearchEvidenceMatrix]] = relationship("ResearchEvidenceMatrix", back_populates="project", cascade="all, delete-orphan")
    gap_records: Mapped[List[ResearchGapRecord]] = relationship("ResearchGapRecord", back_populates="project", cascade="all, delete-orphan")
    review_drafts: Mapped[List[LiteratureReviewDraft]] = relationship("LiteratureReviewDraft", back_populates="project", cascade="all, delete-orphan")
    export_records: Mapped[List[ProjectExportRecord]] = relationship("ProjectExportRecord", back_populates="project", cascade="all, delete-orphan")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "topic": self.topic,
            "research_questions": self.research_questions,
            "description": self.description,
            "citation_style": self.citation_style,
            "corpus_id": self.corpus_id,
            "status": self.status,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }


class ProjectInput(Base):
    """Researcher manuscript drafts, objectives, proposed method, and preliminary data."""
    __tablename__ = "project_inputs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("research_projects.id", ondelete="CASCADE"), nullable=False, index=True)

    title: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    abstract: Mapped[str] = mapped_column(Text, default="", nullable=False)
    introduction: Mapped[str] = mapped_column(Text, default="", nullable=False)
    research_objectives: Mapped[str] = mapped_column(Text, default="", nullable=False)
    proposed_method: Mapped[str] = mapped_column(Text, default="", nullable=False)
    expected_contributions: Mapped[str] = mapped_column(Text, default="", nullable=False)
    experimental_results: Mapped[str] = mapped_column(Text, default="", nullable=False)
    manuscript_path: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    project: Mapped[ResearchProject] = relationship("ResearchProject", back_populates="inputs")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "project_id": self.project_id,
            "title": self.title,
            "abstract": self.abstract,
            "introduction": self.introduction,
            "research_objectives": self.research_objectives,
            "proposed_method": self.proposed_method,
            "expected_contributions": self.expected_contributions,
            "experimental_results": self.experimental_results,
            "manuscript_path": self.manuscript_path,
        }


class ProjectReference(Base):
    """
    Imported bibliographic reference.
    Separates citation identity (verbatim citation_key) from canonical paper identity.
    Tracks distinct processing statuses.
    """
    __tablename__ = "project_references"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("research_projects.id", ondelete="CASCADE"), nullable=False, index=True)

    # Citation identity (Preserved verbatim from BibTeX/manuscript)
    citation_key: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    entry_type: Mapped[str] = mapped_column(String(64), default="article", nullable=False)

    # Core bibliographic metadata
    title: Mapped[str] = mapped_column(Text, default="", nullable=False)
    authors: Mapped[str] = mapped_column(Text, default="", nullable=False)
    year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    journal: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    booktitle: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    volume: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    issue: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    pages: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    publisher: Mapped[str] = mapped_column(String(256), default="", nullable=False)
    doi: Mapped[str] = mapped_column(String(256), default="", nullable=False, index=True)
    url: Mapped[str] = mapped_column(String(1024), default="", nullable=False)
    raw_bibtex: Mapped[str] = mapped_column(Text, default="", nullable=False)
    extra_fields_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)

    # Canonical Paper Identity (Maps multiple citation keys to shared canonical paper)
    canonical_paper_id: Mapped[Optional[str]] = mapped_column(String(256), nullable=True, index=True)

    # Separate Processing Statuses
    # 1. resolution_status: UNRESOLVED | LIKELY_MATCH | RESOLVED | AMBIGUOUS | METADATA_CONFLICT
    resolution_status: Mapped[str] = mapped_column(String(32), default="UNRESOLVED", nullable=False, index=True)
    resolution_confidence: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    resolution_provider: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    resolution_notes: Mapped[str] = mapped_column(Text, default="", nullable=False)

    # 2. metadata_status: PENDING | ENRICHED | FAILED
    metadata_status: Mapped[str] = mapped_column(String(32), default="PENDING", nullable=False)

    # 3. fulltext_status: UNAVAILABLE | ABSTRACT_ONLY | FULL_TEXT_AVAILABLE | FETCHING | FAILED
    fulltext_status: Mapped[str] = mapped_column(String(32), default="UNAVAILABLE", nullable=False)

    # 4. analysis_status: NOT_ANALYZED | IN_PROGRESS | ABSTRACT_ANALYZED | FULL_TEXT_ANALYZED | FAILED
    analysis_status: Mapped[str] = mapped_column(String(32), default="NOT_ANALYZED", nullable=False)

    # 5. verification_status: UNVERIFIED | EVIDENCE_GROUNDED | COUNTEREVIDENCE_FOUND | USER_VERIFIED
    verification_status: Mapped[str] = mapped_column(String(32), default="UNVERIFIED", nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    project: Mapped[ResearchProject] = relationship("ResearchProject", back_populates="references")
    evidence_items: Mapped[List[PaperEvidenceItem]] = relationship("PaperEvidenceItem", back_populates="reference", cascade="all, delete-orphan")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "project_id": self.project_id,
            "citation_key": self.citation_key,
            "entry_type": self.entry_type,
            "title": self.title,
            "authors": self.authors,
            "year": self.year,
            "journal": self.journal,
            "booktitle": self.booktitle,
            "volume": self.volume,
            "issue": self.issue,
            "pages": self.pages,
            "publisher": self.publisher,
            "doi": self.doi,
            "url": self.url,
            "canonical_paper_id": self.canonical_paper_id,
            "resolution_status": self.resolution_status,
            "resolution_confidence": self.resolution_confidence,
            "resolution_provider": self.resolution_provider,
            "resolution_notes": self.resolution_notes,
            "metadata_status": self.metadata_status,
            "fulltext_status": self.fulltext_status,
            "analysis_status": self.analysis_status,
            "verification_status": self.verification_status,
        }


class ProjectCorpusPaper(Base):
    """
    Links a canonical paper to the project corpus and local document ingestion.
    """
    __tablename__ = "project_corpus_papers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("research_projects.id", ondelete="CASCADE"), nullable=False, index=True)

    canonical_paper_id: Mapped[str] = mapped_column(String(256), nullable=False, index=True)
    document_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)

    title: Mapped[str] = mapped_column(Text, default="", nullable=False)
    authors: Mapped[str] = mapped_column(Text, default="", nullable=False)
    year: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    doi: Mapped[str] = mapped_column(String(256), default="", nullable=False)
    abstract: Mapped[str] = mapped_column(Text, default="", nullable=False)
    full_text_path: Mapped[str] = mapped_column(String(1024), default="", nullable=False)
    is_open_access: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    pdf_url: Mapped[str] = mapped_column(String(1024), default="", nullable=False)
    source_provider: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    citation_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    project: Mapped[ResearchProject] = relationship("ResearchProject", back_populates="corpus_papers")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "project_id": self.project_id,
            "canonical_paper_id": self.canonical_paper_id,
            "document_id": self.document_id,
            "title": self.title,
            "authors": self.authors,
            "year": self.year,
            "doi": self.doi,
            "abstract": self.abstract,
            "full_text_path": self.full_text_path,
            "is_open_access": self.is_open_access,
            "pdf_url": self.pdf_url,
            "source_provider": self.source_provider,
            "citation_count": self.citation_count,
        }


class PaperEvidenceItem(Base):
    """
    Atomic evidence item extracted from paper full-text or abstract.
    Preserves document version, page, section, chunk, and verbatim excerpts.
    """
    __tablename__ = "paper_evidence_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("research_projects.id", ondelete="CASCADE"), nullable=False, index=True)
    reference_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("project_references.id", ondelete="SET NULL"), nullable=True, index=True)
    document_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)

    document_version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    page_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    section_title: Mapped[str] = mapped_column(String(256), default="", nullable=False)
    chunk_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    # Type: finding | methodology | dataset | metric | limitation | future_work | conflict
    evidence_type: Mapped[str] = mapped_column(String(64), default="finding", nullable=False, index=True)
    # Verbatim excerpt ONLY if present in source text
    excerpt: Mapped[str] = mapped_column(Text, default="", nullable=False)
    # Normalized extracted factual statement
    statement: Mapped[str] = mapped_column(Text, default="", nullable=False)

    # Provenance: DIRECT_QUOTATION | EXTRACTED_FACT | MODEL_SYNTHESIS | USER_EDIT
    provenance_type: Mapped[str] = mapped_column(String(32), default="EXTRACTED_FACT", nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    is_verified: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    project: Mapped[ResearchProject] = relationship("ResearchProject", back_populates="evidence_items")
    reference: Mapped[Optional[ProjectReference]] = relationship("ProjectReference", back_populates="evidence_items")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "project_id": self.project_id,
            "reference_id": self.reference_id,
            "document_id": self.document_id,
            "document_version": self.document_version,
            "page_number": self.page_number,
            "section_title": self.section_title,
            "chunk_id": self.chunk_id,
            "evidence_type": self.evidence_type,
            "excerpt": self.excerpt,
            "statement": self.statement,
            "provenance_type": self.provenance_type,
            "confidence": self.confidence,
            "is_verified": self.is_verified,
        }


class ResearchTimelineNode(Base):
    """
    Evolutionary milestone in the research field.
    Traceable to supporting evidence. Does not infer causal lineage from dates alone.
    """
    __tablename__ = "research_timeline_nodes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("research_projects.id", ondelete="CASCADE"), nullable=False, index=True)

    year: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    # Era category: Foundational | Methodological | Architectural | Dataset/Benchmark | Evaluation Shift | Recent Frontier
    era_category: Mapped[str] = mapped_column(String(128), default="Methodological", nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    problem_addressed: Mapped[str] = mapped_column(Text, default="", nullable=False)
    method_introduced: Mapped[str] = mapped_column(Text, default="", nullable=False)
    reported_contribution: Mapped[str] = mapped_column(Text, default="", nullable=False)
    limitations: Mapped[str] = mapped_column(Text, default="", nullable=False)

    supporting_reference_ids_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    supporting_evidence_ids_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    # Explicit documented citations or lineages only:
    documented_lineage_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)

    is_stale: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    project: Mapped[ResearchProject] = relationship("ResearchProject", back_populates="timeline_nodes")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "project_id": self.project_id,
            "year": self.year,
            "era_category": self.era_category,
            "title": self.title,
            "problem_addressed": self.problem_addressed,
            "method_introduced": self.method_introduced,
            "reported_contribution": self.reported_contribution,
            "limitations": self.limitations,
            "supporting_reference_ids": json.loads(self.supporting_reference_ids_json),
            "supporting_evidence_ids": json.loads(self.supporting_evidence_ids_json),
            "documented_lineage": json.loads(self.documented_lineage_json),
            "is_stale": self.is_stale,
        }


class ResearchEvidenceMatrix(Base):
    """
    Multi-dimensional matrix synthesizing papers across methods, datasets, metrics, and limitations.
    """
    __tablename__ = "research_evidence_matrices"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("research_projects.id", ondelete="CASCADE"), nullable=False, index=True)

    name: Mapped[str] = mapped_column(String(256), default="Main Evidence Matrix", nullable=False)
    # JSON array of rows: [{reference_id, citation_key, title, year, method, dataset, metrics, limitations, findings}]
    matrix_data_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    is_stale: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    project: Mapped[ResearchProject] = relationship("ResearchProject", back_populates="evidence_matrices")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "project_id": self.project_id,
            "name": self.name,
            "matrix_data": json.loads(self.matrix_data_json),
            "is_stale": self.is_stale,
        }


class ResearchGapRecord(Base):
    """
    Evidence-grounded research gap record.
    Includes counterevidence checks, confidence score, and proposed work alignment.
    """
    __tablename__ = "research_gap_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("research_projects.id", ondelete="CASCADE"), nullable=False, index=True)

    # Taxonomy: Methodological | Dataset/Evaluation | Generalization/Robustness | Conflicting/Reproducibility | Author-Stated Future Work | Underexplored Problem
    taxonomy_category: Mapped[str] = mapped_column(String(128), default="Methodological", nullable=False)
    # Nature: AUTHOR_STATED_LIMITATION | AUTHOR_STATED_FUTURE_WORK | CROSS_STUDY_INFERENCE | HYPOTHESIS_REQUIRING_VERIFICATION
    nature: Mapped[str] = mapped_column(String(64), default="CROSS_STUDY_INFERENCE", nullable=False)

    title: Mapped[str] = mapped_column(String(512), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)

    supporting_evidence_ids_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    # Findings in literature that challenge, contradict, or narrow this gap:
    counterevidence_findings_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)

    confidence_score: Mapped[float] = mapped_column(Float, default=0.8, nullable=False)
    # Status: UNVERIFIED | EVIDENCE_SUPPORTED | CONTRADICTED_BY_LITERATURE | USER_VALIDATED
    verification_status: Mapped[str] = mapped_column(String(64), default="EVIDENCE_SUPPORTED", nullable=False)

    proposed_work_relationship: Mapped[str] = mapped_column(Text, default="", nullable=False)
    suggested_experiments: Mapped[str] = mapped_column(Text, default="", nullable=False)

    is_stale: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    project: Mapped[ResearchProject] = relationship("ResearchProject", back_populates="gap_records")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "project_id": self.project_id,
            "taxonomy_category": self.taxonomy_category,
            "nature": self.nature,
            "title": self.title,
            "description": self.description,
            "supporting_evidence_ids": json.loads(self.supporting_evidence_ids_json),
            "counterevidence_findings": json.loads(self.counterevidence_findings_json),
            "confidence_score": self.confidence_score,
            "verification_status": self.verification_status,
            "proposed_work_relationship": self.proposed_work_relationship,
            "suggested_experiments": self.suggested_experiments,
            "is_stale": self.is_stale,
        }


class LiteratureReviewDraft(Base):
    """
    Versioned literature review draft.
    Preserves user edits, supports multi-paradigm generation, and tracks staleness.
    """
    __tablename__ = "literature_review_drafts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("research_projects.id", ondelete="CASCADE"), nullable=False, index=True)

    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    title: Mapped[str] = mapped_column(String(512), default="Literature Review", nullable=False)
    # chronological | thematic | methodological | dataset_evaluation | comparative | custom
    organization_paradigm: Mapped[str] = mapped_column(String(64), default="thematic", nullable=False)

    content_markdown: Mapped[str] = mapped_column(Text, default="", nullable=False)
    section_breakdown_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    cited_reference_ids_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)

    user_notes: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_stale: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_user_approved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    project: Mapped[ResearchProject] = relationship("ResearchProject", back_populates="review_drafts")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "project_id": self.project_id,
            "version": self.version,
            "title": self.title,
            "organization_paradigm": self.organization_paradigm,
            "content_markdown": self.content_markdown,
            "section_breakdown": json.loads(self.section_breakdown_json),
            "cited_reference_ids": json.loads(self.cited_reference_ids_json),
            "user_notes": self.user_notes,
            "is_stale": self.is_stale,
            "is_user_approved": self.is_user_approved,
        }


class ProjectExportRecord(Base):
    """Tracks generated academic export files (LaTeX, BibTeX, DOCX, PDF, CSV, JSON)."""
    __tablename__ = "project_export_records"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    project_id: Mapped[str] = mapped_column(String(36), ForeignKey("research_projects.id", ondelete="CASCADE"), nullable=False, index=True)

    # latex | bibtex | docx | pdf | markdown | csv_matrix | json_evidence
    format: Mapped[str] = mapped_column(String(32), nullable=False)
    file_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    citation_style: Mapped[str] = mapped_column(String(32), default="IEEE", nullable=False)
    metadata_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    project: Mapped[ResearchProject] = relationship("ResearchProject", back_populates="export_records")

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "project_id": self.project_id,
            "format": self.format,
            "file_path": self.file_path,
            "citation_style": self.citation_style,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }
