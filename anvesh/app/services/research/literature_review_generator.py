"""
Phase 6 — Academic Literature Review Generator Service.

Generates continuous, connected academic prose across 6 organizational paradigms:
- Chronological
- Thematic
- Methodological
- Dataset & Benchmark Focused
- Comparative Synthesis
- Custom Outline

Enforces evidence-level citations matching verbatim citation keys.
Supports non-destructive versioning and section-level regeneration.
"""
from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

from anvesh.app.models.project_models import (
    LiteratureReviewDraft,
    PaperEvidenceItem,
    ProjectInput,
    ProjectReference,
    ResearchProject,
)
from anvesh.app.repositories.project_repository import ProjectRepository
from anvesh.app.services.ai.openrouter_client import OpenRouterClient

logger = logging.getLogger(__name__)


class LiteratureReviewGenerator:
    """Academic literature review writing studio and draft version manager."""

    def __init__(self, project_repo: ProjectRepository, ai_client: Optional[OpenRouterClient] = None):
        self.repo = project_repo
        self.ai = ai_client

    def generate_review(
        self,
        project_id: str,
        paradigm: str = "thematic",
        custom_outline: Optional[List[str]] = None,
        title: str = "Literature Review Synthesis",
    ) -> LiteratureReviewDraft:
        """
        Generates a full academic literature review draft.
        Saves as a new draft version, preserving prior versions.
        """
        project = self.repo.get_project(project_id)
        proj_input = self.repo.get_or_create_input(project_id)
        refs = self.repo.get_references(project_id)
        evidence_items = self.repo.get_evidence_items(project_id)

        # Build evidence context by reference
        ev_by_ref: Dict[str, List[PaperEvidenceItem]] = {}
        for ev in evidence_items:
            if ev.reference_id:
                ev_by_ref.setdefault(ev.reference_id, []).append(ev)

        cited_ref_ids: List[str] = []
        sections: List[Dict[str, Any]] = []

        if self.ai and len(refs) > 0:
            try:
                sections, content_markdown = self._generate_with_ai(
                    project, proj_input, refs, ev_by_ref, paradigm, custom_outline
                )
                cited_ref_ids = [r.id for r in refs if r.citation_key in content_markdown]
            except Exception as e:
                logger.warning(f"AI literature review generation failed, falling back to deterministic template: {e}")
                sections, content_markdown = self._generate_deterministic(
                    project, proj_input, refs, ev_by_ref, paradigm
                )
                cited_ref_ids = [r.id for r in refs]
        else:
            sections, content_markdown = self._generate_deterministic(
                project, proj_input, refs, ev_by_ref, paradigm
            )
            cited_ref_ids = [r.id for r in refs]

        draft = self.repo.create_review_draft(
            project_id=project_id,
            title=title,
            organization_paradigm=paradigm,
            content_markdown=content_markdown,
            section_breakdown=sections,
            cited_reference_ids=cited_ref_ids,
            user_notes="Auto-generated draft.",
        )
        return draft

    def regenerate_section(
        self, draft_id: str, section_heading: str, instructions: str = ""
    ) -> LiteratureReviewDraft:
        """Regenerates a single targeted section within an existing draft without altering the rest."""
        with self.repo._get_session() as session:
            draft = session.get(LiteratureReviewDraft, draft_id)
            if not draft:
                raise ValueError("Draft not found")

            project = self.repo.get_project(draft.project_id)
            proj_input = self.repo.get_or_create_input(draft.project_id)
            refs = self.repo.get_references(draft.project_id)

            sections = json.loads(draft.section_breakdown_json)
            target_idx = next((i for i, s in enumerate(sections) if s.get("heading") == section_heading), -1)

            if target_idx == -1:
                raise ValueError(f"Section '{section_heading}' not found in draft breakdown.")

            current_body = sections[target_idx].get("body", "")

            new_body = current_body
            if self.ai:
                prompt = f"""You are an academic writing specialist.
Regenerate ONLY the section '{section_heading}' for this academic literature review.
PROJECT TOPIC: {project.topic or project.name if project else ''}
USER INSTRUCTIONS: {instructions or 'Enhance academic tone, improve paragraph flow and cite references using [citation_key].'}
EXISTING SECTION CONTENT:
{current_body}

AVAILABLE CITATION KEYS:
{', '.join(r.citation_key for r in refs)}

Return ONLY the revised section body paragraphs without markdown header (#).
"""
                messages = [
                    {"role": "system", "content": "You write formal academic literature reviews. Output ONLY section text."},
                    {"role": "user", "content": prompt},
                ]
                res = self.ai.generate_sync(messages, temperature=0.2)
                new_body = res.get("content", "").strip()

            sections[target_idx]["body"] = new_body

            # Rebuild full markdown
            full_md_lines = [f"# {draft.title}\n"]
            for s in sections:
                full_md_lines.append(f"## {s.get('heading')}\n\n{s.get('body')}\n")
            full_content = "\n".join(full_md_lines)

            draft.content_markdown = full_content
            draft.section_breakdown_json = json.dumps(sections)
            session.commit()
            session.refresh(draft)
            return draft

    def _generate_with_ai(
        self,
        project: Optional[ResearchProject],
        proj_input: ProjectInput,
        refs: List[ProjectReference],
        ev_by_ref: Dict[str, List[PaperEvidenceItem]],
        paradigm: str,
        custom_outline: Optional[List[str]],
    ) -> Tuple[List[Dict[str, Any]], str]:
        """Constructs an academic literature review with connected prose using OpenRouter."""
        ref_summaries = []
        for r in refs[:30]:
            items = ev_by_ref.get(r.id, [])
            claims_str = "; ".join(f"[{i.evidence_type}] {i.statement}" for i in items[:4])
            ref_summaries.append(
                f"- Citation Key: [{r.citation_key}] | Title: {r.title} | Year: {r.year or 'N/A'}\n"
                f"  Extracted Claims: {claims_str or 'General contribution'}"
            )

        outline_spec = ""
        if custom_outline:
            outline_spec = f"Follow this specific section outline: {', '.join(custom_outline)}"
        else:
            outline_spec = f"Organize the review according to the '{paradigm}' paradigm."

        prompt = f"""You are a distinguished research professor and peer reviewer.
Compose a rigorous academic literature review for a research paper.

PROJECT TOPIC: {project.name if project else 'Academic Study'}
RESEARCH QUESTIONS: {project.research_questions if project else ''}
PROPOSED METHOD: {proj_input.proposed_method}

ORGANIZATION INSTRUCTIONS:
{outline_spec}

REQUIREMENTS:
1. Write continuous academic paragraphs with smooth transitions. DO NOT write bullet points or standalone lists.
2. Every substantive assertion about prior research MUST cite the paper using its exact key in brackets: e.g. [{refs[0].citation_key if refs else 'key'}].
3. Critically compare and contrast methodologies, benchmarks, reported strengths, and unresolved limitations.
4. Transition logically toward the unresolved research challenges.
5. Return a valid JSON array of sections:
[
  {{
    "heading": "Section Heading",
    "body": "Multiple connected academic paragraphs with [citation_key] citations."
  }}
]

AVAILABLE CORPUS REFERENCES & EXTRACTED EVIDENCE:
{chr(10).join(ref_summaries)}
"""
        messages = [
            {"role": "system", "content": "You write publication-quality academic literature reviews. Respond ONLY with a valid JSON array."},
            {"role": "user", "content": prompt},
        ]
        res = self.ai.generate_sync(messages, temperature=0.2)
        content = res.get("content", "").strip()

        if "```json" in content:
            content = content.split("```json")[1].split("```")[0].strip()
        elif "```" in content:
            content = content.split("```")[1].split("```")[0].strip()

        sections = json.loads(content)
        if not isinstance(sections, list):
            sections = [{"heading": "Review", "body": content}]

        full_md_lines = [f"# Literature Review: {project.name if project else 'Research Field'}\n"]
        for s in sections:
            full_md_lines.append(f"## {s.get('heading')}\n\n{s.get('body')}\n")
        full_md = "\n".join(full_md_lines)

        return sections, full_md

    def _generate_deterministic(
        self,
        project: Optional[ResearchProject],
        proj_input: ProjectInput,
        refs: List[ProjectReference],
        ev_by_ref: Dict[str, List[PaperEvidenceItem]],
        paradigm: str,
    ) -> Tuple[List[Dict[str, Any]], str]:
        """Deterministic academic review template generator for offline or fallback modes."""
        topic = project.topic or project.name if project else "the research domain"

        # Section 1: Introduction & Scope
        intro_body = (
            f"The field of {topic} has witnessed significant methodological progress in recent years. "
            f"Understanding these developments requires systematic synthesis of existing foundational approaches, "
            f"architectural paradigms, and experimental protocols. This review analyzes {len(refs)} key publications "
            f"to trace the progression of the literature, examine prevailing evaluation standards, and identify open challenges."
        )

        # Section 2: Methodological Foundations
        method_paras = []
        for r in refs[:6]:
            items = ev_by_ref.get(r.id, [])
            methods = [i.statement for i in items if i.evidence_type == "methodology"]
            method_desc = methods[0] if methods else "methodological approaches to address core task requirements"
            method_paras.append(
                f"In [{r.citation_key}], {r.authors or 'the authors'} ({r.year or 'n.d.'}) investigated {method_desc}. "
                f"Their findings in '{r.title}' established critical baselines within the field."
            )
        method_body = " ".join(method_paras) if method_paras else "Various methodological approaches have been introduced across the corpus."

        # Section 3: Empirical Benchmarking & Stated Limitations
        limit_paras = []
        for r in refs[:6]:
            items = ev_by_ref.get(r.id, [])
            limits = [i.statement for i in items if i.evidence_type == "limitation"]
            if limits:
                limit_paras.append(
                    f"Despite reported efficacy, [{r.citation_key}] identified key constraints, noting: \"{limits[0]}\"."
                )
        limit_body = (
            "A critical analysis of reported evaluation practices reveals recurrent trade-offs between computational overhead "
            "and out-of-distribution generalization. " + (" ".join(limit_paras) if limit_paras else "Persistent limitations remain documented across the corpus.")
        )

        # Section 4: Synthesis & Transition to Proposed Work
        trans_body = (
            f"In summary, while the established literature provides robust foundational paradigms, critical gaps remain "
            f"in robustness, cross-domain consistency, and standardized benchmarking. "
            f"The proposed study targets these unresolved questions by investigating: {proj_input.research_objectives or proj_input.proposed_method or 'enhanced methodological architectures'}."
        )

        sections = [
            {"heading": "1. Introduction and Field Overview", "body": intro_body},
            {"heading": "2. Methodological Evolution and Paradigms", "body": method_body},
            {"heading": "3. Evaluation Benchmarks and Documented Limitations", "body": limit_body},
            {"heading": "4. Synthesis and Research Rationale", "body": trans_body},
        ]

        full_md_lines = [f"# Literature Review: {project.name if project else 'Research Field'}\n"]
        for s in sections:
            full_md_lines.append(f"## {s.get('heading')}\n\n{s.get('body')}\n")
        full_md = "\n".join(full_md_lines)

        return sections, full_md
