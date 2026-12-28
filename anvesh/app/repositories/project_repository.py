"""
Phase 6 — Project Repository.

Provides data access and persistence operations for ResearchProject aggregate,
including references, corpus papers, extracted evidence items, timeline nodes,
evidence matrices, gap records, literature review drafts, and export history.
"""
from __future__ import annotations

import json
import logging
import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy import select, update, delete
from sqlalchemy.orm import Session

from anvesh.app.models.project_models import (
    ResearchProject,
    ProjectInput,
    ProjectReference,
    ProjectCorpusPaper,
    PaperEvidenceItem,
    ResearchTimelineNode,
    ResearchEvidenceMatrix,
    ResearchGapRecord,
    LiteratureReviewDraft,
    ProjectExportRecord,
)

logger = logging.getLogger(__name__)


class ProjectRepository:
    def __init__(self, session_factory):
        self._session_factory = session_factory

    def _get_session(self) -> Session:
        return self._session_factory()

    # ── Projects ─────────────────────────────────────────────────────────

    def create_project(
        self,
        name: str,
        topic: str = "",
        research_questions: str = "",
        description: str = "",
        citation_style: str = "IEEE",
        corpus_id: Optional[str] = None,
    ) -> ResearchProject:
        with self._get_session() as session:
            project_id = str(uuid.uuid4())
            project = ResearchProject(
                id=project_id,
                name=name,
                topic=topic,
                research_questions=research_questions,
                description=description,
                citation_style=citation_style,
                corpus_id=corpus_id,
            )
            # Create associated empty input
            proj_input = ProjectInput(
                id=str(uuid.uuid4()),
                project_id=project_id,
                title=name,
            )
            session.add(project)
            session.add(proj_input)
            session.commit()
            session.refresh(project)
            return project

    def get_project(self, project_id: str) -> Optional[ResearchProject]:
        with self._get_session() as session:
            return session.get(ResearchProject, project_id)

    def list_projects(self) -> List[ResearchProject]:
        with self._get_session() as session:
            stmt = select(ResearchProject).order_by(ResearchProject.updated_at.desc())
            return list(session.scalars(stmt).all())

    def update_project(self, project_id: str, **kwargs) -> Optional[ResearchProject]:
        with self._get_session() as session:
            project = session.get(ResearchProject, project_id)
            if not project:
                return None
            for key, val in kwargs.items():
                if hasattr(project, key):
                    setattr(project, key, val)
            session.commit()
            session.refresh(project)
            return project

    def delete_project(self, project_id: str) -> bool:
        with self._get_session() as session:
            project = session.get(ResearchProject, project_id)
            if not project:
                return False
            session.delete(project)
            session.commit()
            return True

    # ── Project Inputs ───────────────────────────────────────────────────

    def get_or_create_input(self, project_id: str) -> ProjectInput:
        with self._get_session() as session:
            stmt = select(ProjectInput).where(ProjectInput.project_id == project_id)
            item = session.scalars(stmt).first()
            if item:
                return item
            item = ProjectInput(id=str(uuid.uuid4()), project_id=project_id)
            session.add(item)
            session.commit()
            session.refresh(item)
            return item

    def update_input(self, project_id: str, **kwargs) -> Optional[ProjectInput]:
        with self._get_session() as session:
            stmt = select(ProjectInput).where(ProjectInput.project_id == project_id)
            item = session.scalars(stmt).first()
            if not item:
                item = ProjectInput(id=str(uuid.uuid4()), project_id=project_id)
                session.add(item)
            for k, v in kwargs.items():
                if hasattr(item, k):
                    setattr(item, k, v)
            session.commit()
            session.refresh(item)
            return item

    # ── References ───────────────────────────────────────────────────────

    def add_reference(
        self,
        project_id: str,
        citation_key: str,
        entry_type: str = "article",
        title: str = "",
        authors: str = "",
        year: Optional[int] = None,
        journal: str = "",
        booktitle: str = "",
        volume: str = "",
        issue: str = "",
        pages: str = "",
        publisher: str = "",
        doi: str = "",
        url: str = "",
        raw_bibtex: str = "",
        extra_fields: Optional[Dict[str, Any]] = None,
        canonical_paper_id: Optional[str] = None,
    ) -> ProjectReference:
        with self._get_session() as session:
            ref = ProjectReference(
                id=str(uuid.uuid4()),
                project_id=project_id,
                citation_key=citation_key,
                entry_type=entry_type,
                title=title,
                authors=authors,
                year=year,
                journal=journal,
                booktitle=booktitle,
                volume=volume,
                issue=issue,
                pages=pages,
                publisher=publisher,
                doi=doi,
                url=url,
                raw_bibtex=raw_bibtex,
                extra_fields_json=json.dumps(extra_fields or {}),
                canonical_paper_id=canonical_paper_id or (doi.lower().strip() if doi else None),
            )
            session.add(ref)
            session.commit()
            session.refresh(ref)
            return ref

    def get_references(self, project_id: str) -> List[ProjectReference]:
        with self._get_session() as session:
            stmt = (
                select(ProjectReference)
                .where(ProjectReference.project_id == project_id)
                .order_by(ProjectReference.citation_key.asc())
            )
            return list(session.scalars(stmt).all())

    def get_reference_by_key(self, project_id: str, citation_key: str) -> Optional[ProjectReference]:
        with self._get_session() as session:
            stmt = select(ProjectReference).where(
                ProjectReference.project_id == project_id,
                ProjectReference.citation_key == citation_key,
            )
            return session.scalars(stmt).first()

    def update_reference(self, reference_id: str, **kwargs) -> Optional[ProjectReference]:
        with self._get_session() as session:
            ref = session.get(ProjectReference, reference_id)
            if not ref:
                return None
            for k, v in kwargs.items():
                if hasattr(ref, k):
                    setattr(ref, k, v)
            session.commit()
            session.refresh(ref)
            return ref

    def delete_reference(self, reference_id: str) -> bool:
        with self._get_session() as session:
            ref = session.get(ProjectReference, reference_id)
            if not ref:
                return False
            session.delete(ref)
            session.commit()
            return True

    # ── Corpus Papers ────────────────────────────────────────────────────

    def add_corpus_paper(
        self,
        project_id: str,
        canonical_paper_id: str,
        title: str,
        authors: str = "",
        year: Optional[int] = None,
        doi: str = "",
        abstract: str = "",
        document_id: Optional[str] = None,
        full_text_path: str = "",
        is_open_access: bool = False,
        pdf_url: str = "",
        source_provider: str = "",
        citation_count: int = 0,
    ) -> ProjectCorpusPaper:
        with self._get_session() as session:
            # Check if canonical paper already linked to project
            stmt = select(ProjectCorpusPaper).where(
                ProjectCorpusPaper.project_id == project_id,
                ProjectCorpusPaper.canonical_paper_id == canonical_paper_id,
            )
            existing = session.scalars(stmt).first()
            if existing:
                existing.title = title or existing.title
                existing.authors = authors or existing.authors
                existing.year = year or existing.year
                existing.doi = doi or existing.doi
                existing.abstract = abstract or existing.abstract
                if document_id:
                    existing.document_id = document_id
                if full_text_path:
                    existing.full_text_path = full_text_path
                existing.is_open_access = is_open_access or existing.is_open_access
                existing.pdf_url = pdf_url or existing.pdf_url
                session.commit()
                session.refresh(existing)
                return existing

            paper = ProjectCorpusPaper(
                id=str(uuid.uuid4()),
                project_id=project_id,
                canonical_paper_id=canonical_paper_id,
                document_id=document_id,
                title=title,
                authors=authors,
                year=year,
                doi=doi,
                abstract=abstract,
                full_text_path=full_text_path,
                is_open_access=is_open_access,
                pdf_url=pdf_url,
                source_provider=source_provider,
                citation_count=citation_count,
            )
            session.add(paper)
            session.commit()
            session.refresh(paper)
            return paper

    def get_corpus_papers(self, project_id: str) -> List[ProjectCorpusPaper]:
        with self._get_session() as session:
            stmt = (
                select(ProjectCorpusPaper)
                .where(ProjectCorpusPaper.project_id == project_id)
                .order_by(ProjectCorpusPaper.year.desc().nullslast())
            )
            return list(session.scalars(stmt).all())

    # ── Evidence Items ───────────────────────────────────────────────────

    def add_evidence_item(
        self,
        project_id: str,
        statement: str,
        evidence_type: str = "finding",
        excerpt: str = "",
        reference_id: Optional[str] = None,
        document_id: Optional[str] = None,
        document_version: int = 1,
        page_number: Optional[int] = None,
        section_title: str = "",
        chunk_id: Optional[str] = None,
        provenance_type: str = "EXTRACTED_FACT",
        confidence: float = 1.0,
        is_verified: bool = True,
    ) -> PaperEvidenceItem:
        with self._get_session() as session:
            item = PaperEvidenceItem(
                id=str(uuid.uuid4()),
                project_id=project_id,
                reference_id=reference_id,
                document_id=document_id,
                document_version=document_version,
                page_number=page_number,
                section_title=section_title,
                chunk_id=chunk_id,
                evidence_type=evidence_type,
                excerpt=excerpt,
                statement=statement,
                provenance_type=provenance_type,
                confidence=confidence,
                is_verified=is_verified,
            )
            session.add(item)
            session.commit()
            session.refresh(item)
            return item

    def get_evidence_items(
        self,
        project_id: str,
        reference_id: Optional[str] = None,
        evidence_type: Optional[str] = None,
    ) -> List[PaperEvidenceItem]:
        with self._get_session() as session:
            stmt = select(PaperEvidenceItem).where(PaperEvidenceItem.project_id == project_id)
            if reference_id:
                stmt = stmt.where(PaperEvidenceItem.reference_id == reference_id)
            if evidence_type:
                stmt = stmt.where(PaperEvidenceItem.evidence_type == evidence_type)
            stmt = stmt.order_by(PaperEvidenceItem.created_at.asc())
            return list(session.scalars(stmt).all())

    # ── Timeline Nodes ───────────────────────────────────────────────────

    def set_timeline_nodes(self, project_id: str, nodes: List[Dict[str, Any]]) -> List[ResearchTimelineNode]:
        with self._get_session() as session:
            # Clear old nodes
            session.execute(delete(ResearchTimelineNode).where(ResearchTimelineNode.project_id == project_id))
            created_nodes = []
            for n in nodes:
                node = ResearchTimelineNode(
                    id=str(uuid.uuid4()),
                    project_id=project_id,
                    year=int(n.get("year", 2020)),
                    era_category=n.get("era_category", "Methodological"),
                    title=n.get("title", ""),
                    problem_addressed=n.get("problem_addressed", ""),
                    method_introduced=n.get("method_introduced", ""),
                    reported_contribution=n.get("reported_contribution", ""),
                    limitations=n.get("limitations", ""),
                    supporting_reference_ids_json=json.dumps(n.get("supporting_reference_ids", [])),
                    supporting_evidence_ids_json=json.dumps(n.get("supporting_evidence_ids", [])),
                    documented_lineage_json=json.dumps(n.get("documented_lineage", [])),
                    is_stale=False,
                )
                session.add(node)
                created_nodes.append(node)
            session.commit()
            return created_nodes

    def get_timeline_nodes(self, project_id: str) -> List[ResearchTimelineNode]:
        with self._get_session() as session:
            stmt = (
                select(ResearchTimelineNode)
                .where(ResearchTimelineNode.project_id == project_id)
                .order_by(ResearchTimelineNode.year.asc())
            )
            return list(session.scalars(stmt).all())

    # ── Evidence Matrix ──────────────────────────────────────────────────

    def save_evidence_matrix(
        self, project_id: str, name: str, matrix_data: List[Dict[str, Any]]
    ) -> ResearchEvidenceMatrix:
        with self._get_session() as session:
            # Overwrite or create matrix
            stmt = select(ResearchEvidenceMatrix).where(
                ResearchEvidenceMatrix.project_id == project_id,
                ResearchEvidenceMatrix.name == name,
            )
            existing = session.scalars(stmt).first()
            if existing:
                existing.matrix_data_json = json.dumps(matrix_data)
                existing.is_stale = False
                session.commit()
                session.refresh(existing)
                return existing
            matrix = ResearchEvidenceMatrix(
                id=str(uuid.uuid4()),
                project_id=project_id,
                name=name,
                matrix_data_json=json.dumps(matrix_data),
                is_stale=False,
            )
            session.add(matrix)
            session.commit()
            session.refresh(matrix)
            return matrix

    def get_evidence_matrix(self, project_id: str, name: str = "Main Evidence Matrix") -> Optional[ResearchEvidenceMatrix]:
        with self._get_session() as session:
            stmt = select(ResearchEvidenceMatrix).where(
                ResearchEvidenceMatrix.project_id == project_id,
                ResearchEvidenceMatrix.name == name,
            )
            return session.scalars(stmt).first()

    # ── Research Gap Records ─────────────────────────────────────────────

    def save_gap_records(self, project_id: str, gaps: List[Dict[str, Any]]) -> List[ResearchGapRecord]:
        with self._get_session() as session:
            session.execute(delete(ResearchGapRecord).where(ResearchGapRecord.project_id == project_id))
            created = []
            for g in gaps:
                rec = ResearchGapRecord(
                    id=str(uuid.uuid4()),
                    project_id=project_id,
                    taxonomy_category=g.get("taxonomy_category", "Methodological"),
                    nature=g.get("nature", "CROSS_STUDY_INFERENCE"),
                    title=g.get("title", ""),
                    description=g.get("description", ""),
                    supporting_evidence_ids_json=json.dumps(g.get("supporting_evidence_ids", [])),
                    counterevidence_findings_json=json.dumps(g.get("counterevidence_findings", [])),
                    confidence_score=float(g.get("confidence_score", 0.8)),
                    verification_status=g.get("verification_status", "EVIDENCE_SUPPORTED"),
                    proposed_work_relationship=g.get("proposed_work_relationship", ""),
                    suggested_experiments=g.get("suggested_experiments", ""),
                    is_stale=False,
                )
                session.add(rec)
                created.append(rec)
            session.commit()
            return created

    def get_gap_records(self, project_id: str) -> List[ResearchGapRecord]:
        with self._get_session() as session:
            stmt = (
                select(ResearchGapRecord)
                .where(ResearchGapRecord.project_id == project_id)
                .order_by(ResearchGapRecord.confidence_score.desc())
            )
            return list(session.scalars(stmt).all())

    # ── Literature Review Drafts ─────────────────────────────────────────

    def create_review_draft(
        self,
        project_id: str,
        title: str,
        organization_paradigm: str,
        content_markdown: str,
        section_breakdown: List[Dict[str, Any]],
        cited_reference_ids: List[str],
        user_notes: str = "",
    ) -> LiteratureReviewDraft:
        with self._get_session() as session:
            # Determine next version number
            stmt = (
                select(LiteratureReviewDraft.version)
                .where(LiteratureReviewDraft.project_id == project_id)
                .order_by(LiteratureReviewDraft.version.desc())
            )
            last_version = session.scalars(stmt).first() or 0
            new_version = last_version + 1

            draft = LiteratureReviewDraft(
                id=str(uuid.uuid4()),
                project_id=project_id,
                version=new_version,
                title=title,
                organization_paradigm=organization_paradigm,
                content_markdown=content_markdown,
                section_breakdown_json=json.dumps(section_breakdown),
                cited_reference_ids_json=json.dumps(cited_reference_ids),
                user_notes=user_notes,
                is_stale=False,
                is_user_approved=False,
            )
            session.add(draft)
            session.commit()
            session.refresh(draft)
            return draft

    def get_review_drafts(self, project_id: str) -> List[LiteratureReviewDraft]:
        with self._get_session() as session:
            stmt = (
                select(LiteratureReviewDraft)
                .where(LiteratureReviewDraft.project_id == project_id)
                .order_by(LiteratureReviewDraft.version.desc())
            )
            return list(session.scalars(stmt).all())

    def get_latest_review_draft(self, project_id: str) -> Optional[LiteratureReviewDraft]:
        with self._get_session() as session:
            stmt = (
                select(LiteratureReviewDraft)
                .where(LiteratureReviewDraft.project_id == project_id)
                .order_by(LiteratureReviewDraft.version.desc())
            )
            return session.scalars(stmt).first()

    def update_review_draft(self, draft_id: str, **kwargs) -> Optional[LiteratureReviewDraft]:
        with self._get_session() as session:
            draft = session.get(LiteratureReviewDraft, draft_id)
            if not draft:
                return None
            for k, v in kwargs.items():
                if hasattr(draft, k):
                    if k in ("section_breakdown", "cited_reference_ids"):
                        setattr(draft, f"{k}_json", json.dumps(v))
                    else:
                        setattr(draft, k, v)
            session.commit()
            session.refresh(draft)
            return draft

    # ── Export Records ───────────────────────────────────────────────────

    def add_export_record(
        self,
        project_id: str,
        format: str,
        file_path: str,
        citation_style: str = "IEEE",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> ProjectExportRecord:
        with self._get_session() as session:
            rec = ProjectExportRecord(
                id=str(uuid.uuid4()),
                project_id=project_id,
                format=format,
                file_path=file_path,
                citation_style=citation_style,
                metadata_json=json.dumps(metadata or {}),
            )
            session.add(rec)
            session.commit()
            session.refresh(rec)
            return rec

    def get_export_records(self, project_id: str) -> List[ProjectExportRecord]:
        with self._get_session() as session:
            stmt = (
                select(ProjectExportRecord)
                .where(ProjectExportRecord.project_id == project_id)
                .order_by(ProjectExportRecord.created_at.desc())
            )
            return list(session.scalars(stmt).all())

    # ── Safe Stale Flagging ──────────────────────────────────────────────

    def mark_project_analyses_stale(self, project_id: str) -> None:
        """Flags dependent timeline nodes, evidence matrix, gap records, and drafts as stale."""
        with self._get_session() as session:
            session.execute(
                update(ResearchTimelineNode)
                .where(ResearchTimelineNode.project_id == project_id)
                .values(is_stale=True)
            )
            session.execute(
                update(ResearchEvidenceMatrix)
                .where(ResearchEvidenceMatrix.project_id == project_id)
                .values(is_stale=True)
            )
            session.execute(
                update(ResearchGapRecord)
                .where(ResearchGapRecord.project_id == project_id)
                .values(is_stale=True)
            )
            session.execute(
                update(LiteratureReviewDraft)
                .where(LiteratureReviewDraft.project_id == project_id)
                .values(is_stale=True)
            )
            session.commit()
