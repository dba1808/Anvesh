from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from anvesh.app.services.research.query_expander import QueryExpander
from anvesh.app.services.retrieval.chunking_engine import ResearchEntityExtractor

_ABBR_RE = re.compile(r"\b[A-Z][A-Z0-9\-/]{1,10}\b")
_STOPWORDS = {
    "the", "and", "for", "with", "that", "this", "from", "are", "was", "were",
    "have", "has", "had", "what", "which", "when", "where", "how", "why", "who",
    "into", "about", "using", "used", "based", "does", "can", "could", "should",
    "would", "will", "their", "there", "these", "those", "been", "being", "than",
    "then", "also", "more", "most", "some", "such", "only", "over", "under",
}


@dataclass
class QueryAnalysis:
    raw_query: str
    cleaned_query: str
    intent: str  # "exact_lookup", "method_search", "dataset_search", "metric_search", "comparison", "explanation", "synthesis", "conceptual"
    keywords: List[str] = field(default_factory=list)
    exact_phrases: List[str] = field(default_factory=list)
    abbreviations: List[str] = field(default_factory=list)
    target_sections: List[str] = field(default_factory=list)
    target_source_types: List[str] = field(default_factory=list)
    detected_entities: Dict[str, List[str]] = field(default_factory=dict)
    is_numerical_query: bool = False
    is_multi_paper_query: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "raw_query": self.raw_query,
            "intent": self.intent,
            "keywords": list(self.keywords),
            "exact_phrases": list(self.exact_phrases),
            "abbreviations": list(self.abbreviations),
            "target_sections": list(self.target_sections),
            "target_source_types": list(self.target_source_types),
            "detected_entities": dict(self.detected_entities),
            "is_numerical_query": self.is_numerical_query,
            "is_multi_paper_query": self.is_multi_paper_query,
        }


class QueryAnalyzer:
    """Deterministic, offline-capable analyzer for academic retrieval queries."""

    def __init__(self) -> None:
        self.entity_extractor = ResearchEntityExtractor()

    def analyze_query(self, query: str) -> QueryAnalysis:
        cleaned = (query or "").strip()
        lower_q = cleaned.lower()

        exact_phrases = [p.strip() for p in re.findall(r'"([^"]+)"', cleaned) if p.strip()]
        abbreviations = []
        seen_abbr = set()
        for abbr in _ABBR_RE.findall(cleaned):
            if abbr not in seen_abbr and abbr not in {"AND", "OR", "NOT", "THE"}:
                seen_abbr.add(abbr)
                abbreviations.append(abbr)

        tokens = re.findall(r"[A-Za-z0-9][A-Za-z0-9_\-\./]*", re.sub(r'"[^"]+"', " ", cleaned))
        keywords = []
        seen_kw = set()
        for tok in tokens:
            t_low = tok.lower()
            if len(t_low) >= 2 and t_low not in _STOPWORDS and t_low not in seen_kw:
                seen_kw.add(t_low)
                keywords.append(tok)

        entities = self.entity_extractor.extract_signals(cleaned)

        # Intent classification
        if exact_phrases:
            intent = "exact_lookup"
        elif any(w in lower_q for w in ("compare", "contrast", "difference between", "versus", " vs ")):
            intent = "comparison"
        elif any(w in lower_q for w in ("dataset", "benchmark corpus", "training set", "test set")) or (
            entities.get("datasets") and len(keywords) <= 4
        ):
            intent = "dataset_search"
        elif any(w in lower_q for w in ("accuracy", "f1", "auc", "precision", "recall", "score", "psnr", "ssim", "metric", "table", "percentage", "how much")):
            intent = "metric_search"
        elif any(w in lower_q for w in ("method", "algorithm", "architecture", "model", "backbone", "framework", "pipeline")) and not lower_q.startswith(("why ", "how ")):
            intent = "method_search"
        elif any(w in lower_q for w in ("how does", "why does", "explain", "mechanism", "intuition")):
            intent = "explanation"
        elif any(w in lower_q for w in ("summarize", "overview", "state of the art", "across papers", "across all")):
            intent = "synthesis"
        elif len(keywords) <= 3 and any(ch in cleaned for ch in ("-", "/", "_")):
            intent = "exact_lookup"
        else:
            intent = "conceptual"

        # Soft section & source-type preference signals (used as boosts, NOT hard filters)
        target_sections: List[str] = []
        target_types: List[str] = []
        if any(w in lower_q for w in ("method", "approach", "algorithm", "architecture", "model", "framework", "proposed")):
            target_sections.append("method")
            target_types.extend(["methodology", "equation"])
        if any(w in lower_q for w in ("result", "experiment", "performance", "score", "metric", "accuracy", "f1", "auc", "table", "benchmark")):
            target_sections.append("result")
            target_types.extend(["results_discussion", "table_content"])
        if any(w in lower_q for w in ("figure", "diagram", "plot", "curve", "fig.")):
            target_types.append("figure_caption")
        if any(w in lower_q for w in ("equation", "loss function", "formula", "eq.")):
            target_types.append("equation")
        if any(w in lower_q for w in ("conclusion", "future work", "limitation")):
            target_sections.append("conclusion")
            target_types.append("conclusion")
        if "abstract" in lower_q:
            target_types.append("abstract")

        is_num = bool(re.search(r"\b(?:accuracy|f1|auc|ssim|psnr|eer|score|rate|percentage|mrr|ndcg|\d+\.?\d*%?)\b", lower_q))
        is_multi = intent in ("comparison", "synthesis") or any(
            w in lower_q for w in ("papers", "across papers", "all papers", "studies", "literature")
        )

        return QueryAnalysis(
            raw_query=query,
            cleaned_query=cleaned,
            intent=intent,
            keywords=keywords,
            exact_phrases=exact_phrases,
            abbreviations=abbreviations,
            target_sections=list(dict.fromkeys(target_sections)),
            target_source_types=list(dict.fromkeys(target_types)),
            detected_entities=entities,
            is_numerical_query=is_num,
            is_multi_paper_query=is_multi,
        )


class MultiQueryGenerator:
    """
    Generates a small, diverse set of retrieval queries reusing QueryAnalyzer
    and the existing QueryExpander (OpenRouter optional, offline fallback).
    Always preserves the original query as the first candidate.
    """

    def __init__(
        self,
        analyzer: Optional[QueryAnalyzer] = None,
        expander: Optional[QueryExpander] = None,
        max_queries: int = 4,
    ) -> None:
        self.analyzer = analyzer or QueryAnalyzer()
        self.expander = expander or QueryExpander(openrouter_client=None, num_expansions=3)
        self.max_queries = max(1, min(6, int(max_queries)))

    def generate(
        self,
        query: str,
        analysis: Optional[QueryAnalysis] = None,
        use_expansion: bool = True,
        enabled: bool = True,
    ) -> List[str]:
        cleaned = (query or "").strip()
        if not cleaned:
            return []
        if not enabled:
            return [cleaned]

        analysis = analysis or self.analyzer.analyze_query(cleaned)
        candidates: List[str] = [cleaned]

        # Entity-focused reformulations for comparative / technical queries
        methods = analysis.detected_entities.get("methods", [])
        datasets = analysis.detected_entities.get("datasets", [])

        if len(methods) >= 2:
            candidates.append(f"{methods[0]} methodology results")
            candidates.append(f"{methods[1]} methodology results")
        elif len(methods) == 1 and analysis.intent in ("comparison", "explanation"):
            candidates.append(f"{methods[0]} architecture methodology")
            candidates.append(f"{methods[0]} experimental evaluation")

        if datasets and analysis.intent in ("dataset_search", "metric_search"):
            candidates.append(f"{datasets[0]} benchmark evaluation")

        # Reuse existing QueryExpander (OpenRouter or deterministic local synonyms)
        if use_expansion:
            exp_result = self.expander.expand(cleaned)
            for variant in exp_result.expanded:
                if variant and variant.strip():
                    candidates.append(variant.strip())

        # Deduplicate preserving order and enforce small cap
        seen = set()
        out: List[str] = []
        for q in candidates:
            key = q.lower().strip()
            if key and key not in seen:
                seen.add(key)
                out.append(q.strip())
            if len(out) >= self.max_queries:
                break
        return out


class QueryEngine(QueryAnalyzer):
    """Backward-compatible facade combining QueryAnalyzer and MultiQueryGenerator."""

    def __init__(self, expander: Optional[QueryExpander] = None) -> None:
        super().__init__()
        self.multi_query = MultiQueryGenerator(analyzer=self, expander=expander)

    def generate_sub_queries(
        self,
        query: str,
        analysis: Optional[QueryAnalysis] = None,
        use_expansion: bool = True,
    ) -> List[str]:
        return self.multi_query.generate(query, analysis=analysis, use_expansion=use_expansion, enabled=True)
