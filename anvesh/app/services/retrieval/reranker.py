from __future__ import annotations

import logging
import re
import threading
from abc import ABC, abstractmethod
from collections import defaultdict
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

_RERANKER_CACHE: Dict[str, Any] = {}
_RERANKER_LOCK = threading.Lock()


class Reranker(ABC):
    """Abstract reranker interface."""

    @abstractmethod
    def rerank(
        self, query: str, candidate_chunks: List[Dict[str, Any]], top_k: int = 10
    ) -> List[Dict[str, Any]]:
        pass

    def get_name(self) -> str:
        return self.__class__.__name__

    def is_available(self) -> bool:
        return True


class CrossEncoderReranker(Reranker):
    """
    Thread-safe local cross-encoder reranker (default: cross-encoder/ms-marco-MiniLM-L-6-v2).
    Caches model weights process-wide and falls back gracefully if unavailable.
    """

    def __init__(
        self,
        model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2",
        lazy: bool = True,
        local_files_only: bool = False,
    ) -> None:
        self.model_name = model_name
        self._model = None
        self._available = False
        self._initialized = False
        self._local_files_only = local_files_only
        self._predict_lock = threading.Lock()
        self.last_error: str = ""
        if not lazy:
            self._initialize()

    def _initialize(self) -> None:
        if self._initialized:
            return
        with _RERANKER_LOCK:
            if self._initialized:
                return
            self._initialized = True
            if self.model_name in _RERANKER_CACHE:
                self._model = _RERANKER_CACHE[self.model_name]
                self._available = self._model is not None
                return

            try:
                from sentence_transformers import CrossEncoder

                kwargs: Dict[str, Any] = {}
                if self._local_files_only:
                    kwargs["local_files_only"] = True
                try:
                    self._model = CrossEncoder(self.model_name, **kwargs)
                except TypeError:
                    kwargs.pop("local_files_only", None)
                    self._model = CrossEncoder(self.model_name, **kwargs)

                _RERANKER_CACHE[self.model_name] = self._model
                self._available = True
                logger.info("CrossEncoder reranker loaded: %s", self.model_name)
            except Exception as exc:
                self.last_error = str(exc)
                _RERANKER_CACHE[self.model_name] = None
                self._available = False
                logger.warning("CrossEncoder unavailable (%s): %s", self.model_name, exc)

    def is_available(self) -> bool:
        if not self._initialized:
            self._initialize()
        return self._available

    def get_name(self) -> str:
        return self.model_name

    def rerank(
        self, query: str, candidate_chunks: List[Dict[str, Any]], top_k: int = 10
    ) -> List[Dict[str, Any]]:
        if not candidate_chunks:
            return []
        if not self._initialized:
            self._initialize()
        if not self._available or self._model is None:
            return candidate_chunks[:top_k]

        pairs = [[query, (chunk.get("text") or "")[:1200]] for chunk in candidate_chunks]
        try:
            with self._predict_lock:
                scores = self._model.predict(pairs, show_progress_bar=False)
            for chunk, score in zip(candidate_chunks, scores):
                chunk["rerank_score"] = round(float(score), 4)
                chunk["reranker_used"] = self.model_name
            sorted_chunks = sorted(
                candidate_chunks,
                key=lambda c: c.get("rerank_score", float("-inf")),
                reverse=True,
            )
            return sorted_chunks[:top_k]
        except Exception as exc:
            self.last_error = str(exc)
            logger.warning("CrossEncoder prediction failed: %s", exc)
            return candidate_chunks[:top_k]


class HeuristicReranker(Reranker):
    """Deterministic offline fallback reranker combining fusion score, term overlap, and phrase match."""

    def get_name(self) -> str:
        return "heuristic-fallback"

    def rerank(
        self, query: str, candidate_chunks: List[Dict[str, Any]], top_k: int = 10
    ) -> List[Dict[str, Any]]:
        if not candidate_chunks:
            return []

        q_lower = (query or "").lower().strip()
        query_terms = {t for t in re.findall(r"\w+", q_lower) if len(t) > 1}
        for chunk in candidate_chunks:
            text_lower = (chunk.get("text") or "").lower()
            text_terms = set(re.findall(r"\w+", text_lower))

            overlap = (
                len(query_terms.intersection(text_terms)) / max(1, len(query_terms))
                if query_terms
                else 0.0
            )
            base_score = float(chunk.get("fusion_score", chunk.get("hybrid_score", 0.0)))
            phrase_boost = 0.15 if (q_lower and q_lower in text_lower) else 0.0
            source_type = chunk.get("source_type", "")
            type_boost = 0.03 if source_type in ("abstract", "table_content", "methodology") else 0.0

            final_score = base_score + (0.25 * overlap) + phrase_boost + type_boost
            chunk["rerank_score"] = round(final_score, 4)
            chunk["reranker_used"] = "heuristic-fallback"

        sorted_chunks = sorted(
            candidate_chunks,
            key=lambda c: c.get("rerank_score", float("-inf")),
            reverse=True,
        )
        return sorted_chunks[:top_k]


class EvidenceDiversityFilter:
    """Balances evidence across distinct research papers while preserving clear top hits."""

    def balance_diversity(
        self, ranked_chunks: List[Dict[str, Any]], top_k: int = 10, max_per_doc: int = 4
    ) -> List[Dict[str, Any]]:
        if not ranked_chunks:
            return []
        if len(ranked_chunks) <= top_k:
            return ranked_chunks

        score_key = "rerank_score" if any("rerank_score" in c for c in ranked_chunks) else "fusion_score"

        def _score(c: Dict[str, Any]) -> float:
            return float(c.get(score_key, c.get("hybrid_score", 0.0)))

        doc_scores: Dict[str, float] = defaultdict(lambda: float("-inf"))
        for c in ranked_chunks:
            d_id = c.get("document_id", "")
            sc = _score(c)
            if sc > doc_scores[d_id]:
                doc_scores[d_id] = sc

        if len(doc_scores) <= 1:
            return ranked_chunks[:top_k]

        sorted_doc_ids = sorted(doc_scores.keys(), key=lambda d: doc_scores[d], reverse=True)
        doc_chunks: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for c in ranked_chunks:
            doc_chunks[c.get("document_id", "")].append(c)

        selected: List[Dict[str, Any]] = []
        doc_counts: Dict[str, int] = defaultdict(int)

        # Keep the top-ranked item first unconditionally
        top_item = ranked_chunks[0]
        top_doc = top_item.get("document_id", "")
        selected.append(top_item)
        doc_counts[top_doc] += 1
        doc_chunks[top_doc].remove(top_item)

        # Ensure other relevant papers get fair representation
        for d_id in sorted_doc_ids:
            if d_id == top_doc or len(selected) >= top_k:
                continue
            if doc_chunks[d_id]:
                selected.append(doc_chunks[d_id].pop(0))
                doc_counts[d_id] += 1

        remaining_pool = [c for c_list in doc_chunks.values() for c in c_list]
        remaining_pool.sort(key=_score, reverse=True)

        for c in remaining_pool:
            if len(selected) >= top_k:
                break
            d_id = c.get("document_id", "")
            if doc_counts[d_id] < max_per_doc:
                selected.append(c)
                doc_counts[d_id] += 1

        if len(selected) < top_k:
            for c in remaining_pool:
                if c not in selected and len(selected) < top_k:
                    selected.append(c)

        selected.sort(key=_score, reverse=True)
        return selected[:top_k]
