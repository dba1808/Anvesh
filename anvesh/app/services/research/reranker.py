from __future__ import annotations

import json
import logging
import re
from typing import Any

logger = logging.getLogger(__name__)

_RERANK_PROMPT = """\
You are a scholarly relevance judge. Given a research query and a list of academic papers, \
score how relevant each paper is to the query on a scale of 0 to 100.

Research query: {query}

Papers (as JSON array, each with id, title, abstract, venue, year):
{papers_json}

Return ONLY a JSON object mapping each paper id to its relevance score (integer 0-100).
Example: {{"paper_0": 85, "paper_1": 42, "paper_2": 91}}
Do not include any explanation or markdown.
"""

_MAX_ABSTRACT_CHARS = 400  # truncate abstracts to keep prompt small


class Reranker:
    """Optional OpenRouter-based candidate reranking.

    Provides an additional LLM-based relevance signal that is blended
    with the deterministic score. Always falls back gracefully if
    OpenRouter is unavailable.
    """

    def __init__(self, openrouter_client=None, blend_weight: float = 0.25):
        """
        Args:
            openrouter_client: OpenRouterClient instance or None
            blend_weight: Weight of LLM score in final blended score (0.0 = no LLM, 1.0 = all LLM)
        """
        self._client = openrouter_client
        self._blend_weight = max(0.0, min(1.0, blend_weight))

    def rerank(self, query: str, papers: list[dict[str, Any]]) -> dict[str, float]:
        """Return dict of paper_id -> blended_score_adjustment (0.0-1.0).

        On any failure returns empty dict (caller uses deterministic score only).
        Papers dict must have keys: id, title, abstract (optional), venue, year.
        """
        if not self._client or not papers:
            return {}

        try:
            return self._call_reranker(query, papers)
        except Exception as exc:
            logger.warning("OpenRouter reranking failed, using deterministic scores only: %s", exc)
            return {}

    def _call_reranker(self, query: str, papers: list[dict[str, Any]]) -> dict[str, float]:
        # Build compact paper list (no full texts)
        compact_papers = []
        for i, p in enumerate(papers[:50]):  # cap at 50 to avoid huge prompts
            compact_papers.append({
                "id": f"paper_{i}",
                "original_id": p.get("id", str(i)),
                "title": (p.get("title") or "")[:120],
                "abstract": (p.get("abstract") or "")[:_MAX_ABSTRACT_CHARS],
                "venue": (p.get("venue") or p.get("journal") or "")[:60],
                "year": p.get("year"),
            })

        id_map = {f"paper_{i}": p.get("id", str(i)) for i, p in enumerate(papers[:50])}

        papers_json = json.dumps(
            [{"id": cp["id"], "title": cp["title"], "abstract": cp["abstract"],
              "venue": cp["venue"], "year": cp["year"]} for cp in compact_papers],
            ensure_ascii=False,
        )

        result = self._client.generate_sync(
            messages=[{"role": "user", "content": _RERANK_PROMPT.format(
                query=query, papers_json=papers_json
            )}],
            temperature=0.1,
        )
        content = result.get("content", "")

        # Extract JSON object
        json_match = re.search(r"\{.*?\}", content, re.DOTALL)
        if not json_match:
            return {}

        parsed = json.loads(json_match.group(0))

        # Map back to original ids and normalize to 0.0-1.0
        scores: dict[str, float] = {}
        for paper_key, score_val in parsed.items():
            original_id = id_map.get(paper_key)
            if original_id:
                try:
                    scores[original_id] = max(0.0, min(1.0, float(score_val) / 100.0))
                except (TypeError, ValueError):
                    pass

        return scores

    def blend_score(self, deterministic: float, llm_score: float | None) -> float:
        """Blend deterministic and LLM scores."""
        if llm_score is None:
            return deterministic
        return round(
            (1.0 - self._blend_weight) * deterministic + self._blend_weight * llm_score,
            4,
        )
