"""
Phase 6 — Evolutionary Field Timeline Generator Service.

Reconstructs the historical development of the research field from verified
publication years and grounded evidence items.
Preserves strict safeguards:
- No speculative influence or causal lineage inferred purely from dates.
- Direct traceability from timeline nodes to PaperEvidenceItem records.
- Dynamic period segmentation.
"""
from __future__ import annotations

import json
import logging
from collections import defaultdict
from typing import Any, Dict, List, Optional

from anvesh.app.models.project_models import (
    PaperEvidenceItem,
    ProjectReference,
    ResearchTimelineNode,
)
from anvesh.app.repositories.project_repository import ProjectRepository
from anvesh.app.services.ai.openrouter_client import OpenRouterClient

logger = logging.getLogger(__name__)


class FieldEvolutionService:
    """Reconstructs historical methodology evolution strictly from verified paper years and evidence."""

    def __init__(self, project_repo: ProjectRepository, ai_client: Optional[OpenRouterClient] = None):
        self.repo = project_repo
        self.ai = ai_client

    def generate_timeline(self, project_id: str) -> List[ResearchTimelineNode]:
        """
        Groups papers by verified publication year, aligns extracted evidence,
        and constructs chronological evolutionary milestones.
        """
        refs = self.repo.get_references(project_id)
        evidence_items = self.repo.get_evidence_items(project_id)

        # Filter references that have verified years
        valid_refs = [r for r in refs if r.year is not None and r.year > 1900]
        if not valid_refs:
            return []

        # Sort references by year ascending
        valid_refs.sort(key=lambda x: x.year or 0)

        # Index evidence by reference
        ev_by_ref: Dict[str, List[PaperEvidenceItem]] = defaultdict(list)
        for ev in evidence_items:
            if ev.reference_id:
                ev_by_ref[ev.reference_id].append(ev)

        # Cluster years dynamically into developmental periods
        years = sorted(list({r.year for r in valid_refs if r.year}))
        min_year = min(years)
        max_year = max(years)
        span = max_year - min_year

        def _get_era_category(year: int) -> str:
            if span <= 3:
                return "Recent Developments"
            rel = (year - min_year) / span
            if rel < 0.25:
                return "Early Foundational Approaches"
            elif rel < 0.55:
                return "Methodological & Architectural Advances"
            elif rel < 0.80:
                return "Dataset, Benchmark & Evaluation Shifts"
            else:
                return "Current Persistent Limitations & Frontier Directions"

        # Group by (Year, Era)
        nodes_data: List[Dict[str, Any]] = []

        # Group refs by year
        refs_by_year: Dict[int, List[ProjectReference]] = defaultdict(list)
        for r in valid_refs:
            if r.year:
                refs_by_year[r.year].append(r)

        for year in sorted(refs_by_year.keys()):
            year_refs = refs_by_year[year]
            era = _get_era_category(year)

            # Aggregate evidence for this year
            year_ev_ids = []
            year_methods = []
            year_findings = []
            year_limits = []

            for r in year_refs:
                items = ev_by_ref.get(r.id, [])
                for it in items:
                    year_ev_ids.append(it.id)
                    if it.evidence_type == "methodology":
                        year_methods.append(f"{r.citation_key}: {it.statement}")
                    elif it.evidence_type == "limitation":
                        year_limits.append(f"{r.citation_key}: {it.statement}")
                    elif it.evidence_type == "finding":
                        year_findings.append(f"{r.citation_key}: {it.statement}")

            # Titles & contributions
            titles = [f"[{r.citation_key}] {r.title}" for r in year_refs[:3]]
            main_title = f"{year} Milestones: " + (", ".join(r.citation_key for r in year_refs[:4]))

            problem_text = "; ".join(year_findings[:2]) or f"Investigated core questions across {len(year_refs)} study(ies)."
            method_text = "; ".join(year_methods[:2]) or "Methodological proposals reported in publications."
            contrib_text = f"Reported contributions in {', '.join(r.citation_key for r in year_refs[:3])}."
            limit_text = "; ".join(year_limits[:2]) or "Limitations documented in published findings."

            node_dict = {
                "year": year,
                "era_category": era,
                "title": main_title,
                "problem_addressed": problem_text,
                "method_introduced": method_text,
                "reported_contribution": contrib_text,
                "limitations": limit_text,
                "supporting_reference_ids": [r.id for r in year_refs],
                "supporting_evidence_ids": year_ev_ids[:10],
                # Safeguard 5: Documented lineage contains only explicit reference citations, never inferred causality
                "documented_lineage": [r.citation_key for r in year_refs],
            }
            nodes_data.append(node_dict)

        # If AI client is available, synthesize coherent descriptions without altering dates or evidence IDs
        if self.ai and len(nodes_data) > 0:
            try:
                nodes_data = self._refine_timeline_with_ai(nodes_data)
            except Exception as e:
                logger.warning(f"AI timeline refinement failed: {e}")

        # Persist nodes
        saved_nodes = self.repo.set_timeline_nodes(project_id, nodes_data)
        return saved_nodes

    def _refine_timeline_with_ai(self, nodes_data: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Refines synthesis descriptions while strictly preserving years, reference IDs, and evidence IDs."""
        prompt = f"""You are an academic historian of science and technology.
Refine the following literature timeline nodes to make their synthesis and problem formulation sound scholarly.
RULES:
1. Do NOT change any years, citation keys, reference IDs, or evidence IDs.
2. Do NOT assert that an earlier paper 'caused' or 'directly influenced' a later one unless explicit.
3. Keep problem_addressed, method_introduced, reported_contribution, and limitations concise and academic.
Return a valid JSON array matching the exact structure.

NODES:
{json.dumps(nodes_data, indent=2)}
"""
        messages = [
            {"role": "system", "content": "You refine academic literature timelines. Return ONLY a valid JSON array."},
            {"role": "user", "content": prompt},
        ]
        res = self.ai.generate_sync(messages, temperature=0.1)
        content = res.get("content", "").strip()
        if "```json" in content:
            content = content.split("```json")[1].split("```")[0].strip()
        elif "```" in content:
            content = content.split("```")[1].split("```")[0].strip()

        refined = json.loads(content)
        if isinstance(refined, list) and len(refined) == len(nodes_data):
            # Ensure critical IDs were not altered
            for orig, ref in zip(nodes_data, refined):
                ref["supporting_reference_ids"] = orig["supporting_reference_ids"]
                ref["supporting_evidence_ids"] = orig["supporting_evidence_ids"]
                ref["year"] = orig["year"]
            return refined
        return nodes_data
