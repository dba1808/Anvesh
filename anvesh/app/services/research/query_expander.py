from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class QueryExpansionResult:
    original: str
    expanded: list[str] = field(default_factory=list)
    model_used: str | None = None


_LOCAL_SYNONYMS: dict[str, list[str]] = {
    "nlp": ["natural language processing", "text mining", "computational linguistics"],
    "ml": ["machine learning", "deep learning", "statistical learning"],
    "cv": ["computer vision", "image recognition", "visual learning"],
    "rl": ["reinforcement learning", "reward optimization"],
    "gnn": ["graph neural network", "graph convolutional network"],
    "llm": ["large language model", "language model", "generative AI"],
    "rag": ["retrieval augmented generation", "retrieval augmented"],
    "ocr": ["optical character recognition", "document recognition"],
    "gan": ["generative adversarial network", "generative model"],
    "bert": ["transformer language model", "bidirectional encoder"],
    "federated": ["federated learning", "distributed learning", "privacy preserving machine learning"],
    "forgery": ["manipulation detection", "tampering detection", "forensic analysis"],
    "scanned": ["document image", "digitized document", "physical document"],
    "authentication": ["verification", "integrity detection", "origin verification"],
}

_QUERY_EXPANSION_PROMPT = """\
You are a scholarly research query expert. Given a user research query, generate {n} alternative search queries \
that would help find relevant academic papers on the same topic. Include synonyms, related terminology, \
method names, task descriptions, and domain-specific phrases.

User query: {query}

Return ONLY a JSON array of strings (no explanation, no markdown), e.g.:
["alternative query 1", "alternative query 2", "alternative query 3"]
"""


class QueryExpander:
    """Generates alternative scholarly search queries using OpenRouter or local synonyms."""

    def __init__(self, openrouter_client=None, num_expansions: int = 5):
        self._client = openrouter_client  # OpenRouterClient or None
        self._num = num_expansions

    def expand(self, query: str) -> QueryExpansionResult:
        """Return QueryExpansionResult with original + expanded queries."""
        query = query.strip()
        if not query:
            return QueryExpansionResult(original=query, expanded=[])

        # Try OpenRouter first
        if self._client is not None:
            try:
                expanded, model = self._expand_via_openrouter(query)
                if expanded:
                    return QueryExpansionResult(original=query, expanded=expanded, model_used=model)
            except Exception as exc:
                logger.warning("Query expansion via OpenRouter failed, using local fallback: %s", exc)

        # Local fallback
        expanded = self._expand_locally(query)
        return QueryExpansionResult(original=query, expanded=expanded, model_used=None)

    def _expand_via_openrouter(self, query: str) -> tuple[list[str], str]:
        prompt = _QUERY_EXPANSION_PROMPT.format(query=query, n=self._num)
        result = self._client.generate_sync(
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
        )
        content = result.get("content", "")
        model = result.get("model", "")

        # Extract JSON array from response
        json_match = re.search(r"\[.*?\]", content, re.DOTALL)
        if not json_match:
            return [], model

        try:
            parsed = json.loads(json_match.group(0))
            queries = [str(q).strip() for q in parsed if str(q).strip() and str(q).strip() != query]
            return queries[:self._num], model
        except json.JSONDecodeError:
            logger.debug("Failed to parse query expansion JSON: %s", content[:200])
            return [], model

    def _expand_locally(self, query: str) -> list[str]:
        """Generate synonym-based query expansions without LLM."""
        q_lower = query.lower()
        variants: list[str] = []

        # Substitute known abbreviations / synonyms
        for abbr, expansions in _LOCAL_SYNONYMS.items():
            if abbr in q_lower:
                for expansion in expansions:
                    variant = re.sub(re.escape(abbr), expansion, q_lower, flags=re.IGNORECASE)
                    if variant != q_lower and variant not in variants:
                        variants.append(variant.strip())

        # Add "deep learning" / "neural network" suffix for ML-adjacent queries
        if any(kw in q_lower for kw in ("detect", "recogni", "classif", "segment")):
            for prefix in ("deep learning", "neural network"):
                v = f"{prefix} {query}"
                if v not in variants:
                    variants.append(v)

        # Add "survey" / "review" variant
        if len(query.split()) <= 5:
            variants.append(f"survey {query}")

        return variants[:self._num]
