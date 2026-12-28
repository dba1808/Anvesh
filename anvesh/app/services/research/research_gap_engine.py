"""
Phase 6 — Grounded Research Gap Engine & Proposed Work Alignment Service.

Analyzes corpus evidence to discover gaps across 6 taxonomy dimensions:
1. Methodological Limitations
2. Dataset & Evaluation Deficiencies
3. Generalization & Robustness Gaps
4. Conflicting Findings & Reproducibility
5. Author-Stated Future Directions
6. Underexplored Problem Formulations

Implements Safeguard 6:
- Mandatory counterevidence search across corpus.
- Strict nature distinction (AUTHOR_STATED, CROSS_STUDY, HYPOTHESIS).
- Evidence-backed proposed work alignment (novelty verification, baseline recommendations).
"""
from __future__ import annotations

import json
import logging
from typing import Any, Dict, List, Optional

from anvesh.app.models.project_models import (
    PaperEvidenceItem,
    ProjectInput,
    ProjectReference,
    ResearchGapRecord,
)
from anvesh.app.repositories.project_repository import ProjectRepository
from anvesh.app.services.ai.openrouter_client import OpenRouterClient

logger = logging.getLogger(__name__)


class ResearchGapEngine:
    """Evidence-grounded gap analysis engine with counterevidence checks and manuscript alignment."""

    def __init__(self, project_repo: ProjectRepository, ai_client: Optional[OpenRouterClient] = None):
        self.repo = project_repo
        self.ai = ai_client

    def analyze_gaps(self, project_id: str) -> List[ResearchGapRecord]:
        """
        Executes grounded research gap analysis across the project corpus.
        Performs counterevidence verification and aligns with the researcher's proposed study.
        """
        refs = self.repo.get_references(project_id)
        evidence_items = self.repo.get_evidence_items(project_id)
        proj_input = self.repo.get_or_create_input(project_id)

        # Separate evidence by type
        limitations = [e for e in evidence_items if e.evidence_type == "limitation"]
        future_works = [e for e in evidence_items if e.evidence_type == "future_work"]
        findings = [e for e in evidence_items if e.evidence_type == "finding"]
        methods = [e for e in evidence_items if e.evidence_type == "methodology"]

        candidate_gaps: List[Dict[str, Any]] = []

        # 1. Author-Stated Limitations
        for lim in limitations:
            ref = next((r for r in refs if r.id == lim.reference_id), None)
            key = ref.citation_key if ref else "Reference"
            candidate_gaps.append({
                "taxonomy_category": "Methodological",
                "nature": "AUTHOR_STATED_LIMITATION",
                "title": f"Reported limitation in [{key}]: {lim.statement[:80]}",
                "description": f"The authors of [{key}] explicitly documented this limitation: \"{lim.excerpt or lim.statement}\"",
                "supporting_evidence_ids": [lim.id],
                "confidence_score": 0.95,
                "verification_status": "EVIDENCE_SUPPORTED",
            })

        # 2. Author-Stated Future Work
        for fw in future_works:
            ref = next((r for r in refs if r.id == fw.reference_id), None)
            key = ref.citation_key if ref else "Reference"
            candidate_gaps.append({
                "taxonomy_category": "Author-Stated Future Work",
                "nature": "AUTHOR_STATED_FUTURE_WORK",
                "title": f"Open direction proposed in [{key}]",
                "description": f"The authors of [{key}] proposed investigating: \"{fw.excerpt or fw.statement}\"",
                "supporting_evidence_ids": [fw.id],
                "confidence_score": 0.90,
                "verification_status": "EVIDENCE_SUPPORTED",
            })

        # If AI client is available, synthesize cross-study gaps and contrast against proposed work
        if self.ai and len(evidence_items) > 0:
            try:
                ai_gaps = self._synthesize_cross_study_gaps(evidence_items, refs, proj_input)
                candidate_gaps.extend(ai_gaps)
            except Exception as e:
                logger.warning(f"AI gap synthesis failed: {e}")

        # 3. Mandatory Counterevidence Check (Safeguard 6)
        for g in candidate_gaps:
            counterevidence = self._check_counterevidence(g, evidence_items, refs)
            g["counterevidence_findings"] = counterevidence
            if counterevidence:
                g["verification_status"] = "CONTRADICTED_BY_LITERATURE"
                g["confidence_score"] = max(0.4, g.get("confidence_score", 0.8) - 0.3)

        # 4. Connect to User's Proposed Work (Safeguard 6 / Section 7)
        for g in candidate_gaps:
            self._align_gap_with_proposed_work(g, proj_input)

        # Persist and return gap records
        saved = self.repo.save_gap_records(project_id, candidate_gaps)
        return saved

    def _check_counterevidence(
        self, gap: Dict[str, Any], evidence_items: List[PaperEvidenceItem], refs: List[ProjectReference]
    ) -> List[Dict[str, str]]:
        """
        Scans other papers in the corpus for evidence that resolves or challenges this candidate gap.
        """
        gap_desc_lower = (gap.get("title", "") + " " + gap.get("description", "")).lower()
        counter: List[Dict[str, str]] = []

        # Extract primary keywords
        keywords = [w for w in gap_desc_lower.split() if len(w) > 5 and w not in ("reported", "limitation", "authors", "investigated")]

        for ev in evidence_items:
            # Skip if this is the supporting evidence itself
            if ev.id in gap.get("supporting_evidence_ids", []):
                continue

            # Look for findings or methods that tackle these keywords
            if ev.evidence_type in ("finding", "methodology"):
                ev_lower = ev.statement.lower()
                matches = [k for k in keywords if k in ev_lower]
                if len(matches) >= 2:
                    ref = next((r for r in refs if r.id == ev.reference_id), None)
                    key = ref.citation_key if ref else "Another paper"
                    counter.append({
                        "citation_key": key,
                        "statement": ev.statement,
                        "excerpt": ev.excerpt,
                        "counter_note": f"Paper [{key}] reports addressing aspects of this topic: \"{ev.statement[:120]}\"",
                    })
                    if len(counter) >= 2:
                        break

        return counter

    def _align_gap_with_proposed_work(self, gap: Dict[str, Any], proj_input: ProjectInput) -> None:
        """
        Compares candidate gap against researcher's proposed method, objectives, and claims.
        """
        if not proj_input or not proj_input.proposed_method:
            gap["proposed_work_relationship"] = "Proposed work method not yet configured in project inputs."
            gap["suggested_experiments"] = "Configure baseline experiments against current published models."
            return

        method_text = proj_input.proposed_method.lower()
        objectives_text = proj_input.research_objectives.lower()
        gap_title = gap.get("title", "").lower()

        # Check relevance
        overlap_words = [w for w in gap_title.split() if len(w) > 4 and (w in method_text or w in objectives_text)]
        if overlap_words:
            gap["proposed_work_relationship"] = (
                f"Proposed method directly addresses this area (keywords: {', '.join(overlap_words[:3])}). "
                "Evidence indicates an opportunity to demonstrate superior robustness or benchmark generalization."
            )
            gap["suggested_experiments"] = (
                "Conduct comparative ablation studies and report standard error margins against the baseline papers."
            )
        else:
            gap["proposed_work_relationship"] = "Not directly addressed by researcher's currently declared methodology."
            gap["suggested_experiments"] = "Evaluate whether addressing this gap would expand the study's scope."

    def _synthesize_cross_study_gaps(
        self, evidence_items: List[PaperEvidenceItem], refs: List[ProjectReference], proj_input: ProjectInput
    ) -> List[Dict[str, Any]]:
        """Synthesizes high-level cross-study gaps using OpenRouter."""
        ev_summary = "\n".join(
            f"- [{e.evidence_type.upper()}] {e.statement} (Excerpt: {e.excerpt})" for e in evidence_items[:25]
        )
        prompt = f"""You are a senior academic reviewer. Given the following extracted evidence from published papers,
identify up to 4 significant, evidence-backed research gaps across these categories:
- Methodological
- Dataset/Evaluation
- Generalization/Robustness
- Conflicting/Reproducibility
- Underexplored Problem

USER PROPOSED WORK:
Title: {proj_input.title}
Objectives: {proj_input.research_objectives}
Proposed Method: {proj_input.proposed_method}

Return a valid JSON array of objects with schema:
[
  {{
    "taxonomy_category": "Methodological" | "Dataset/Evaluation" | "Generalization/Robustness" | "Conflicting/Reproducibility" | "Underexplored Problem",
    "nature": "CROSS_STUDY_INFERENCE" or "HYPOTHESIS_REQUIRING_VERIFICATION",
    "title": "Clear concise gap title",
    "description": "Evidence-grounded explanation of the gap and why it remains open",
    "supporting_evidence_ids": [],
    "confidence_score": 0.85,
    "verification_status": "EVIDENCE_SUPPORTED",
    "proposed_work_relationship": "How user's proposed method addresses or differs from this",
    "suggested_experiments": "Specific benchmarks or ablation tests recommended"
  }}
]

EVIDENCE:
{ev_summary}
"""
        messages = [
            {"role": "system", "content": "You are a scientific research reviewer. Return ONLY a valid JSON array."},
            {"role": "user", "content": prompt},
        ]
        res = self.ai.generate_sync(messages, temperature=0.1)
        content = res.get("content", "").strip()
        if "```json" in content:
            content = content.split("```json")[1].split("```")[0].strip()
        elif "```" in content:
            content = content.split("```")[1].split("```")[0].strip()

        data = json.loads(content)
        if isinstance(data, list):
            return data
        return []
