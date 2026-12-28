from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from anvesh.app.models.document import Document
from anvesh.app.models.retrieval_models import DocumentChunk, ResearchCorpusDocument
from anvesh.app.services.research.query_expander import QueryExpander
from anvesh.app.services.retrieval.embedding_service import EmbeddingService
from anvesh.app.services.retrieval.keyword_search import KeywordSearchService
from anvesh.app.services.retrieval.query_engine import MultiQueryGenerator, QueryAnalyzer
from anvesh.app.services.retrieval.reranker import (
    CrossEncoderReranker,
    EvidenceDiversityFilter,
    HeuristicReranker,
    Reranker,
)
from anvesh.app.services.retrieval.vector_store import (
    FaissVectorStore,
    VectorMetadataManager,
)

logger = logging.getLogger(__name__)


def reciprocal_rank_fusion(rank: int, k: int = 60) -> float:
    """Standard Reciprocal Rank Fusion contribution: 1 / (k + rank) with 1-based rank."""
    return 1.0 / (float(k) + float(rank))


class HybridRetriever:
    """
    Phase 4 hybrid retrieval engine combining:
    - FAISS dense semantic similarity retrieval
    - SQLite FTS5 BM25 keyword retrieval
    - Principled Reciprocal Rank Fusion (RRF)
    - Optional query expansion & multi-query generation
    - Optional local cross-encoder reranking with heuristic fallback
    - Strict relational scope filtering (library / corpus / selected papers)
    - Full source provenance on every returned result
    """

    def __init__(
        self,
        session: Session,
        vector_store: FaissVectorStore,
        embedding_service: EmbeddingService,
        keyword_search: Optional[KeywordSearchService] = None,
        reranker: Optional[Reranker] = None,
        fallback_reranker: Optional[Reranker] = None,
        query_expander: Optional[QueryExpander] = None,
        rrf_k: int = 60,
        enable_cross_encoder: bool = True,
        reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2",
    ) -> None:
        self.session = session
        self.vector_store = vector_store
        self.embedding_service = embedding_service
        self.keyword_search = keyword_search or KeywordSearchService(session)
        self.metadata_mgr = VectorMetadataManager(session)
        self.query_analyzer = QueryAnalyzer()
        self.query_expander = query_expander or QueryExpander(openrouter_client=None, num_expansions=3)
        self.multi_query = MultiQueryGenerator(analyzer=self.query_analyzer, expander=self.query_expander)
        self.rrf_k = max(1, int(rrf_k))
        self.fallback_reranker = fallback_reranker or HeuristicReranker()
        if reranker is not None:
            self.reranker = reranker
        elif enable_cross_encoder:
            self.reranker = CrossEncoderReranker(model_name=reranker_model, lazy=True)
        else:
            self.reranker = self.fallback_reranker
        self.diversity_filter = EvidenceDiversityFilter()

    def _validate_scope(
        self,
        scope_type: str,
        document_ids: Optional[List[str]],
        corpus_id: Optional[str],
    ) -> Tuple[bool, Optional[List[str]], str]:
        """Strictly resolves and validates scope. Never silently widens an empty scope."""
        if scope_type in ("current_paper", "selected_papers"):
            if not document_ids:
                return False, [], "No documents selected in the requested scope."
            return True, list(document_ids), ""
        if scope_type == "corpus":
            if not corpus_id:
                return False, [], "No research corpus selected."
            doc_ids = list(
                self.session.scalars(
                    select(ResearchCorpusDocument.document_id).where(
                        ResearchCorpusDocument.corpus_id == corpus_id
                    )
                ).all()
            )
            if not doc_ids:
                return False, [], "Selected research corpus contains no documents."
            return True, doc_ids, ""
        return True, None, ""

    def retrieve(
        self,
        query: str,
        scope_type: str = "all",
        document_ids: Optional[List[str]] = None,
        corpus_id: Optional[str] = None,
        retrieval_mode: str = "STANDARD",  # legacy: STANDARD, RESEARCH, DEEP
        method: Optional[str] = None,      # explicit: "hybrid", "semantic", "keyword"
        top_k: int = 10,
        candidate_pool_size: int = 40,
        use_reranker: Optional[bool] = None,
        use_query_expansion: Optional[bool] = None,
        source_types: Optional[List[str]] = None,
        apply_diversity: bool = True,
    ) -> List[Dict[str, Any]]:
        results, _ = self.retrieve_with_diagnostics(
            query=query,
            scope_type=scope_type,
            document_ids=document_ids,
            corpus_id=corpus_id,
            retrieval_mode=retrieval_mode,
            method=method,
            top_k=top_k,
            candidate_pool_size=candidate_pool_size,
            use_reranker=use_reranker,
            use_query_expansion=use_query_expansion,
            source_types=source_types,
            apply_diversity=apply_diversity,
        )
        return results

    def retrieve_with_diagnostics(
        self,
        query: str,
        scope_type: str = "all",
        document_ids: Optional[List[str]] = None,
        corpus_id: Optional[str] = None,
        retrieval_mode: str = "STANDARD",
        method: Optional[str] = None,
        top_k: int = 10,
        candidate_pool_size: int = 40,
        use_reranker: Optional[bool] = None,
        use_query_expansion: Optional[bool] = None,
        source_types: Optional[List[str]] = None,
        apply_diversity: bool = True,
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """Execute retrieval and return (ranked_results, diagnostics_dict)."""
        t0 = time.perf_counter()
        raw_query = (query or "").strip()
        diagnostics: Dict[str, Any] = {
            "query": raw_query,
            "method": (method or "hybrid").lower(),
            "retrieval_mode": retrieval_mode,
            "scope_type": scope_type,
            "corpus_id": corpus_id,
            "rrf_k": self.rrf_k,
            "queries_executed": [],
            "reranker_requested": False,
            "reranker_used": None,
            "status_message": "",
            "candidate_count": 0,
            "elapsed_ms": 0.0,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "analysis": {},
        }

        if not raw_query:
            diagnostics["status_message"] = "Empty query."
            return [], diagnostics

        # 1. Validate scope strictly
        scope_ok, resolved_doc_ids, scope_msg = self._validate_scope(scope_type, document_ids, corpus_id)
        if not scope_ok:
            diagnostics["status_message"] = scope_msg
            return [], diagnostics

        effective_method = (method or "hybrid").lower()
        if effective_method not in ("hybrid", "semantic", "keyword"):
            effective_method = "hybrid"
        diagnostics["method"] = effective_method

        do_rerank = (
            use_reranker
            if use_reranker is not None
            else (retrieval_mode in ("RESEARCH", "DEEP"))
        )
        do_expand = (
            use_query_expansion
            if use_query_expansion is not None
            else (retrieval_mode == "DEEP")
        )
        diagnostics["reranker_requested"] = bool(do_rerank)

        # 2. Query analysis & optional multi-query expansion
        analysis = self.query_analyzer.analyze_query(raw_query)
        diagnostics["analysis"] = analysis.to_dict()

        queries = self.multi_query.generate(
            raw_query,
            analysis=analysis,
            use_expansion=bool(do_expand),
            enabled=bool(do_expand),
        )
        diagnostics["queries_executed"] = queries

        pool_k = max(int(candidate_pool_size), int(top_k) * 3)
        # Only apply explicit user-selected source_types as a hard filter.
        # Inferred target_source_types from QueryAnalyzer are applied as gentle soft boosts.
        hard_source_types = source_types or None

        candidate_data: Dict[str, Dict[str, Any]] = {}
        active_model = self.embedding_service.get_provider_name()

        def _ensure(cid: str) -> Dict[str, Any]:
            if cid not in candidate_data:
                candidate_data[cid] = {
                    "semantic_score": 0.0,
                    "keyword_score": 0.0,
                    "semantic_rank": None,
                    "keyword_rank": None,
                    "rrf_score": 0.0,
                    "matched_methods": set(),
                    "matched_query": raw_query,
                }
            return candidate_data[cid]

        for q_idx, sub_q in enumerate(queries):
            # Weight the original query slightly higher than expanded reformulations
            q_weight = 1.0 if q_idx == 0 else 0.7

            # Keyword retrieval (FTS5 BM25)
            if effective_method in ("hybrid", "keyword"):
                kw_results = self.keyword_search.search(
                    query_str=sub_q,
                    scope_type="selected_papers" if resolved_doc_ids is not None else "all",
                    document_ids=resolved_doc_ids,
                    source_types=hard_source_types,
                    limit=pool_k,
                )
                for rank_0, (cid, bm25_score) in enumerate(kw_results):
                    rank_1 = rank_0 + 1
                    entry = _ensure(cid)
                    entry["keyword_score"] = max(entry["keyword_score"], float(bm25_score))
                    if entry["keyword_rank"] is None or rank_1 < entry["keyword_rank"]:
                        entry["keyword_rank"] = rank_1
                    entry["rrf_score"] += q_weight * reciprocal_rank_fusion(rank_1, self.rrf_k)
                    entry["matched_methods"].add("keyword")

            # Semantic retrieval (FAISS cosine similarity)
            if effective_method in ("hybrid", "semantic"):
                try:
                    q_vec = self.embedding_service.provider.embed_text(sub_q)
                    # Oversample before relational metadata filtering so scoped queries retain recall
                    search_k = max(pool_k * 3, 120) if resolved_doc_ids is not None else pool_k * 2
                    vids, sem_scores = self.vector_store.search(
                        np.array(q_vec, dtype=np.float32), top_k=search_k
                    )
                    filtered_vids = self.metadata_mgr.filter_vector_ids(
                        candidate_vector_ids=vids,
                        scope_type="selected_papers" if resolved_doc_ids is not None else "all",
                        document_ids=resolved_doc_ids,
                        source_types=hard_source_types,
                    )
                    vid_to_meta = self.metadata_mgr.get_metadata_for_vector_ids(filtered_vids)
                    vid_score_map = dict(zip(vids, sem_scores))

                    rank_1 = 0
                    for vid in filtered_vids:
                        meta = vid_to_meta.get(vid)
                        if not meta:
                            continue
                        rank_1 += 1
                        cid = meta.chunk_id
                        # Preserve actual cosine similarity (normalized vectors -> [-1, 1])
                        cos_sim = float(vid_score_map.get(vid, 0.0))
                        entry = _ensure(cid)
                        entry["semantic_score"] = max(entry["semantic_score"], cos_sim)
                        if entry["semantic_rank"] is None or rank_1 < entry["semantic_rank"]:
                            entry["semantic_rank"] = rank_1
                        entry["rrf_score"] += q_weight * reciprocal_rank_fusion(rank_1, self.rrf_k)
                        entry["matched_methods"].add("semantic")
                        if rank_1 >= pool_k:
                            break
                except Exception as exc:
                    logger.warning("Semantic retrieval failed for query '%s': %s", sub_q, exc)

        if not candidate_data:
            diagnostics["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
            diagnostics["status_message"] = "No matching evidence found in the selected scope."
            return [], diagnostics

        # 3. Load chunk & document records for full provenance
        chunk_ids = list(candidate_data.keys())
        chunks = self.session.scalars(
            select(DocumentChunk).where(DocumentChunk.id.in_(chunk_ids))
        ).all()
        chunk_map = {c.id: c for c in chunks}

        doc_ids = list({c.document_id for c in chunks})
        docs = self.session.scalars(
            select(Document).where(Document.id.in_(doc_ids))
        ).all()
        doc_map = {d.id: d for d in docs}

        # 4. Assemble candidates with principled RRF fusion scores & full provenance
        max_possible_rrf = 2.0 * reciprocal_rank_fusion(1, self.rrf_k)
        candidates: List[Dict[str, Any]] = []
        now_iso = diagnostics["timestamp"]

        for cid, entry in candidate_data.items():
            chunk = chunk_map.get(cid)
            if not chunk:
                continue
            doc = doc_map.get(chunk.document_id)

            rrf_raw = entry["rrf_score"]
            # Gentle soft boost for section/source-type alignment (does NOT override RRF order harshly)
            soft_boost = 0.0
            lower_sec = (chunk.section_path or "").lower()
            if any(ts in lower_sec for ts in analysis.target_sections):
                soft_boost += 0.0012
            if chunk.source_type in analysis.target_source_types:
                soft_boost += 0.0008
            if chunk.source_type == "reference" and analysis.intent not in ("exact_lookup",):
                soft_boost -= 0.002

            fusion_score = max(0.0, rrf_raw + soft_boost)
            # Keep a readable 0..1 relative display score for legacy callers (not a calibrated probability!)
            relative_score = min(1.0, fusion_score / max(1e-6, max_possible_rrf))

            if effective_method == "keyword":
                sort_score = entry["keyword_score"]
            elif effective_method == "semantic":
                sort_score = entry["semantic_score"]
            else:
                sort_score = fusion_score

            matched = sorted(entry["matched_methods"])
            if len(matched) == 2:
                method_label = "hybrid"
            elif matched:
                method_label = matched[0]
            else:
                method_label = effective_method

            candidates.append({
                "chunk_id": chunk.id,
                "chunk_index": getattr(chunk, "chunk_index", 0),
                "document_id": chunk.document_id,
                "document_title": doc.title if doc else "Unknown Paper",
                "document_version": getattr(chunk, "document_version", "v1") or (getattr(doc, "document_version", "v1") if doc else "v1"),
                "page_number": chunk.page_number,
                "section_path": chunk.section_path,
                "evidence_id": chunk.evidence_id,
                "source_type": chunk.source_type,
                "text": chunk.text,
                "bbox": chunk.get_bbox(),
                "char_start": getattr(chunk, "char_start", None),
                "char_end": getattr(chunk, "char_end", None),
                "entity_signals": chunk.get_entity_signals(),
                "retrieval_method": method_label,
                "semantic_score": round(entry["semantic_score"], 4),
                "keyword_score": round(entry["keyword_score"], 4),
                "semantic_rank": entry["semantic_rank"],
                "keyword_rank": entry["keyword_rank"],
                "rrf_score": round(rrf_raw, 6),
                "fusion_score": round(fusion_score, 6),
                "hybrid_score": round(relative_score, 4),
                "_sort_score": sort_score,
                "embedding_model": active_model,
                "query": raw_query,
                "retrieved_at": now_iso,
            })

        candidates.sort(key=lambda c: c["_sort_score"], reverse=True)
        for rank_idx, c in enumerate(candidates, start=1):
            c["source_rank"] = rank_idx
            c.pop("_sort_score", None)

        top_candidates = candidates[:pool_k]
        diagnostics["candidate_count"] = len(top_candidates)

        # 5. Optional Reranking with graceful fallback
        final_pool = top_candidates
        if do_rerank and top_candidates:
            active_reranker: Reranker = self.reranker
            if not active_reranker.is_available():
                logger.info("Primary reranker unavailable; using fallback '%s'.", self.fallback_reranker.get_name())
                active_reranker = self.fallback_reranker
            rerank_in = top_candidates[: min(len(top_candidates), max(25, top_k * 3))]
            final_pool = active_reranker.rerank(raw_query, rerank_in, top_k=max(top_k * 2, top_k))
            diagnostics["reranker_used"] = active_reranker.get_name()

        # 6. Evidence diversity balancing
        if apply_diversity:
            results = self.diversity_filter.balance_diversity(final_pool, top_k=top_k)
        else:
            results = final_pool[:top_k]

        diagnostics["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
        rerank_note = f", reranked ({diagnostics['reranker_used']})" if diagnostics["reranker_used"] else ""
        diagnostics["status_message"] = (
            f"{len(results)} result(s) via {effective_method}{rerank_note} in {diagnostics['elapsed_ms']:.0f} ms."
        )
        return results, diagnostics
