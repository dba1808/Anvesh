"""
Phase 6 — Structured Evidence Matrix & Claim Extractor Service.

Extracts evidence units (findings, methodology, datasets, metrics, limitations, future work)
from full text or abstract with evidence-level provenance.
Constructs and persists the multi-attribute ResearchEvidenceMatrix.
"""
from __future__ import annotations

import csv
import io
import json
import logging
import re
from typing import Any, Dict, List, Optional

from anvesh.app.models.project_models import (
    PaperEvidenceItem,
    ProjectCorpusPaper,
    ProjectReference,
    ResearchEvidenceMatrix,
)
from anvesh.app.repositories.project_repository import ProjectRepository
from anvesh.app.services.ai.openrouter_client import OpenRouterClient

logger = logging.getLogger(__name__)


class EvidenceService:
    """Extracts verifiable claims with document-level provenance and builds evidence matrices."""

    def __init__(self, project_repo: ProjectRepository, ai_client: Optional[OpenRouterClient] = None):
        self.repo = project_repo
        self.ai = ai_client

    def extract_paper_evidence(
        self,
        project_id: str,
        reference_id: str,
        text_content: str,
        coverage_tier: str = "ABSTRACT_ONLY",
        document_id: Optional[str] = None,
        page_number: Optional[int] = None,
        section_title: str = "",
    ) -> List[PaperEvidenceItem]:
        """
        Extracts atomic evidence items from source text.
        If AI client is available, extracts structured units; otherwise performs deterministic parsing.
        """
        if not text_content or not text_content.strip():
            return []

        evidence_items: List[PaperEvidenceItem] = []
        parsed_claims = []

        if self.ai and len(text_content.strip()) > 100:
            try:
                parsed_claims = self._extract_with_ai(text_content, coverage_tier)
            except Exception as e:
                logger.warning(f"AI evidence extraction failed, using deterministic fallback: {e}")
                parsed_claims = self._extract_deterministic(text_content, coverage_tier)
        else:
            parsed_claims = self._extract_deterministic(text_content, coverage_tier)

        for c in parsed_claims:
            excerpt_text = c.get("excerpt", "")
            # Safeguard 3: Verify excerpt is genuinely present in source text
            if excerpt_text and excerpt_text.strip() not in text_content:
                # If excerpt is not verbatim in text, treat as extracted fact, not direct quotation
                prov_type = "EXTRACTED_FACT"
                excerpt_text = ""
            else:
                prov_type = c.get("provenance_type", "EXTRACTED_FACT")

            item = self.repo.add_evidence_item(
                project_id=project_id,
                reference_id=reference_id,
                document_id=document_id,
                document_version=1,
                page_number=page_number,
                section_title=section_title or c.get("section", "Abstract" if coverage_tier == "ABSTRACT_ONLY" else "Main"),
                evidence_type=c.get("evidence_type", "finding"),
                excerpt=excerpt_text,
                statement=c.get("statement", ""),
                provenance_type=prov_type,
                confidence=float(c.get("confidence", 0.9)),
                is_verified=True,
            )
            evidence_items.append(item)

        # Update reference analysis status
        analysis_st = "FULL_TEXT_ANALYZED" if coverage_tier == "FULL_TEXT" else "ABSTRACT_ANALYZED"
        self.repo.update_reference(reference_id, analysis_status=analysis_st)

        return evidence_items

    def _extract_with_ai(self, text: str, coverage_tier: str) -> List[Dict[str, Any]]:
        """Uses structured prompting with OpenRouter to extract grounded claims and verbatim quotes."""
        prompt = f"""You are an expert research methodologist. Analyze the following academic text ({coverage_tier}).
Extract atomic, verifiable evidence items. Every statement must be strictly grounded.
Do NOT invent claims or findings not present in the text.
Return a valid JSON array of objects with the following schema:
[
  {{
    "evidence_type": "finding" | "methodology" | "dataset" | "metric" | "limitation" | "future_work",
    "statement": "Clear factual statement of the finding or limitation",
    "excerpt": "Verbatim quote copied EXACTLY from the text supporting this statement",
    "provenance_type": "DIRECT_QUOTATION" or "EXTRACTED_FACT",
    "section": "Estimated section or Abstract",
    "confidence": 0.95
  }}
]

TEXT:
\"\"\"
{text[:4000]}
\"\"\"
"""
        messages = [
            {"role": "system", "content": "You extract verified academic evidence. Respond ONLY with a valid JSON array."},
            {"role": "user", "content": prompt},
        ]
        res = self.ai.generate_sync(messages, temperature=0.1)
        content = res.get("content", "").strip()

        # Extract JSON block
        if "```json" in content:
            content = content.split("```json")[1].split("```")[0].strip()
        elif "```" in content:
            content = content.split("```")[1].split("```")[0].strip()

        data = json.loads(content)
        if isinstance(data, list):
            return data
        return []

    def _extract_deterministic(self, text: str, coverage_tier: str) -> List[Dict[str, Any]]:
        """Fallback rule-based extraction matching limitation keywords and method sentences."""
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) > 15]
        claims = []

        limitation_keywords = ["limitation", "however", "although", "drawback", "restrict", "failure", "computational cost"]
        method_keywords = ["propose", "introduce", "develop", "present", "we design", "framework", "architecture"]
        dataset_keywords = ["dataset", "benchmark", "corpus", "evaluated on", "tested on", "experiment"]

        for s in sentences:
            s_lower = s.lower()
            if any(k in s_lower for k in limitation_keywords):
                claims.append({
                    "evidence_type": "limitation",
                    "statement": s,
                    "excerpt": s,
                    "provenance_type": "DIRECT_QUOTATION",
                    "section": "Limitations / Abstract",
                    "confidence": 0.85,
                })
            elif any(k in s_lower for k in method_keywords):
                claims.append({
                    "evidence_type": "methodology",
                    "statement": s,
                    "excerpt": s,
                    "provenance_type": "DIRECT_QUOTATION",
                    "section": "Methods / Abstract",
                    "confidence": 0.90,
                })
            elif any(k in s_lower for k in dataset_keywords):
                claims.append({
                    "evidence_type": "dataset",
                    "statement": s,
                    "excerpt": s,
                    "provenance_type": "DIRECT_QUOTATION",
                    "section": "Evaluation / Abstract",
                    "confidence": 0.85,
                })

        # Ensure at least general finding if sentences exist
        if not claims and sentences:
            claims.append({
                "evidence_type": "finding",
                "statement": sentences[0],
                "excerpt": sentences[0],
                "provenance_type": "DIRECT_QUOTATION",
                "section": "Abstract",
                "confidence": 0.8,
            })

        return claims

    def build_evidence_matrix(self, project_id: str) -> ResearchEvidenceMatrix:
        """
        Synthesizes all references, corpus papers, and extracted evidence items
        into a unified ResearchEvidenceMatrix.
        """
        refs = self.repo.get_references(project_id)
        evidence_items = self.repo.get_evidence_items(project_id)

        # Index evidence by reference_id
        ev_by_ref: Dict[str, List[PaperEvidenceItem]] = {}
        for ev in evidence_items:
            if ev.reference_id:
                ev_by_ref.setdefault(ev.reference_id, []).append(ev)

        matrix_rows: List[Dict[str, Any]] = []

        for ref in refs:
            items = ev_by_ref.get(ref.id, [])
            method_items = [i.statement for i in items if i.evidence_type == "methodology"]
            dataset_items = [i.statement for i in items if i.evidence_type == "dataset"]
            metric_items = [i.statement for i in items if i.evidence_type == "metric"]
            limitation_items = [i.statement for i in items if i.evidence_type == "limitation"]
            finding_items = [i.statement for i in items if i.evidence_type == "finding"]
            future_work_items = [i.statement for i in items if i.evidence_type == "future_work"]

            row = {
                "reference_id": ref.id,
                "citation_key": ref.citation_key,
                "title": ref.title,
                "authors": ref.authors,
                "year": ref.year or "N/A",
                "journal_or_venue": ref.journal or ref.booktitle or "N/A",
                "doi": ref.doi,
                "coverage_tier": "Full Text" if ref.fulltext_status == "FULL_TEXT_AVAILABLE" else ("Abstract Only" if ref.fulltext_status == "ABSTRACT_ONLY" else "Metadata Only"),
                "analysis_status": ref.analysis_status,
                "methodology": "; ".join(method_items[:3]) or "Not specified",
                "datasets_and_benchmarks": "; ".join(dataset_items[:2]) or "Not specified",
                "metrics_and_results": "; ".join(metric_items[:2]) or "Not specified",
                "reported_findings": "; ".join(finding_items[:2]) or "Not specified",
                "stated_limitations": "; ".join(limitation_items[:2]) or "None explicitly stated",
                "future_work": "; ".join(future_work_items[:2]) or "None stated",
                "evidence_count": len(items),
            }
            matrix_rows.append(row)

        saved = self.repo.save_evidence_matrix(project_id, "Main Evidence Matrix", matrix_rows)
        return saved

    def export_matrix_csv(self, project_id: str) -> str:
        """Serializes the evidence matrix to standard CSV string."""
        matrix = self.repo.get_evidence_matrix(project_id)
        rows = json.loads(matrix.matrix_data_json) if matrix else []
        if not rows:
            return ""

        output = io.StringIO()
        fieldnames = [
            "citation_key",
            "title",
            "authors",
            "year",
            "journal_or_venue",
            "doi",
            "coverage_tier",
            "methodology",
            "datasets_and_benchmarks",
            "metrics_and_results",
            "stated_limitations",
            "future_work",
        ]
        writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for r in rows:
            writer.writerow(r)

        return output.getvalue()
