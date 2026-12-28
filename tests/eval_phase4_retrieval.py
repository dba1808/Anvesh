"""
Standalone Phase 4 Retrieval Evaluation Benchmark.
Compares:
  1. Keyword (SQLite FTS5 BM25)
  2. Semantic (FAISS + sentence-transformers/all-MiniLM-L6-v2)
  3. Hybrid (Reciprocal Rank Fusion, k=60)
  4. Hybrid + Cross-Encoder Reranking (cross-encoder/ms-marco-MiniLM-L-6-v2)

Run with:
  .\\.venv\\Scripts\\python.exe tests/eval_phase4_retrieval.py
"""
from __future__ import annotations

import math
import sys
import tempfile
import time
from pathlib import Path
from typing import Dict, List, Set, Tuple

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from anvesh.app.config.settings import Settings
from anvesh.app.database.base import Base
from anvesh.app.database.session import _run_sqlite_migrations
from anvesh.app.models.document import Document
from anvesh.app.models.document_page import DocumentPage
from anvesh.app.services.retrieval.embedding_service import EmbeddingService, SentenceTransformerProvider
from anvesh.app.services.retrieval.hybrid_retriever import HybridRetriever
from anvesh.app.services.retrieval.indexing_service import IndexingService
from anvesh.app.services.retrieval.keyword_search import KeywordSearchService
from anvesh.app.services.retrieval.reranker import CrossEncoderReranker
from anvesh.app.services.retrieval.vector_store import FaissVectorStore

# Realistic multi-domain academic evaluation corpus
EVAL_DOCS: List[Tuple[str, str, str, str]] = [
    ("doc_srm", "Dual-Branch SRM Forgery Localization", "Methodology",
     "We extract Spatial Rich Model (SRM) high-pass noise residuals alongside RGB features in a dual-branch ResNet-50 architecture for image splicing detection. Evaluated on CASIA v2.0 and Columbia datasets, the method achieves 0.942 ROC-AUC and 0.871 F1-score."),
    ("doc_copy", "Dense Keypoint Copy-Move Detection", "Results",
     "Our copy-move forgery detector matches DenseNet-121 patch descriptors across image regions using patch-match correspondence. On CoMoFoD and COVERAGE benchmarks, precision reaches 91.4% and recall reaches 84.8%."),
    ("doc_vit", "Vision Transformers for Document Tampering", "Experiments",
     "A hierarchical Vision Transformer (ViT-B/16) captures long-range self-attention inconsistencies in scanned receipts and invoices. Cross-dataset evaluation shows superior generalization over CNN baselines under JPEG compression artifacts."),
    ("doc_rag", "Hybrid Dense-Sparse Retrieval for Scholarly QA", "Methodology",
     "We combine dense bi-encoder embeddings indexed in FAISS IndexFlatIP with sparse SQLite FTS5 BM25 lexical matching using Reciprocal Rank Fusion (RRF, k=60). Cross-encoder reranking with ms-marco-MiniLM-L-6-v2 further lifts MRR and nDCG@10."),
    ("doc_chunk", "Structure-Aware Chunking of Scientific PDFs", "Methodology",
     "Respecting academic section boundaries, paragraph breaks, tables, and figure captions yields higher retrieval faithfulness than arbitrary fixed-length character splitting. Sentence-boundary overlap of 80-120 tokens preserves cross-sentence context."),
    ("doc_gnn", "Citation Graph Neural Networks for Trend Analysis", "Experiments",
     "Graph Attention Networks (GAT) model scholarly citation graphs to predict emerging research topics. Evaluated on OpenAlex snapshots, the approach outperforms static TF-IDF baselines by 12.3% F1-score."),
    ("doc_ocr", "Robust OCR Post-Correction for Historical Archives", "Results",
     "Seq2seq transformer post-correction reduces character error rate (CER) on degraded 19th-century scanned documents from 18.6% to 5.4%, especially for mathematical symbols and ligatures."),
    ("doc_quant", "Post-Training Quantization of Language Models", "Conclusion",
     "INT4 weight-only quantization reduces memory footprint of 7B parameter transformers by 3.7x on consumer CPUs while retaining 98.2% perplexity parity on WikiText-2."),
]

# Queries covering exact technical terms, conceptual questions, metrics, datasets, and abbreviations
EVAL_QUERIES: List[Tuple[str, Set[str], str]] = [
    ('"Spatial Rich Model"', {"doc_srm"}, "exact_phrase"),
    ("CASIA v2.0 splicing detection ROC-AUC", {"doc_srm"}, "dataset_metric"),
    ("finding duplicated regions pasted inside the same picture", {"doc_copy"}, "conceptual"),
    ("attention inconsistencies in altered scanned invoices", {"doc_vit"}, "conceptual"),
    ("Reciprocal Rank Fusion FAISS BM25", {"doc_rag"}, "technical"),
    ("splitting research papers along headings and tables instead of fixed length", {"doc_chunk"}, "conceptual"),
    ("predicting emerging academic topics from citation networks", {"doc_gnn"}, "conceptual"),
    ("CoMoFoD COVERAGE precision recall", {"doc_copy"}, "dataset_metric"),
    ("fixing optical character recognition mistakes on old scans", {"doc_ocr"}, "conceptual"),
    ("shrinking transformer memory usage on CPU with INT4", {"doc_quant"}, "technical"),
    ("ViT-B/16 JPEG compression", {"doc_vit"}, "exact_tech"),
    ("ms-marco-MiniLM-L-6-v2 reranking", {"doc_rag"}, "exact_tech"),
]


def _metrics_for_query(retrieved_doc_ids: List[str], relevant: Set[str]) -> Dict[str, float]:
    seen: List[str] = []
    for d in retrieved_doc_ids:
        if d not in seen:
            seen.append(d)

    def recall_at(k: int) -> float:
        return len(set(seen[:k]).intersection(relevant)) / len(relevant)

    def precision_at(k: int) -> float:
        return len(set(seen[:k]).intersection(relevant)) / k

    rr = 0.0
    for i, d in enumerate(seen, start=1):
        if d in relevant:
            rr = 1.0 / i
            break

    dcg = 0.0
    for i, d in enumerate(seen[:5], start=1):
        if d in relevant:
            dcg += 1.0 / math.log2(i + 1)
    idcg = sum(1.0 / math.log2(i + 1) for i in range(1, min(len(relevant), 5) + 1))
    ndcg5 = dcg / idcg if idcg > 0 else 0.0

    # Average Precision
    ap_sum = 0.0
    hits = 0
    for i, d in enumerate(seen, start=1):
        if d in relevant:
            hits += 1
            ap_sum += hits / i
    ap = ap_sum / len(relevant) if relevant else 0.0

    return {
        "r5": recall_at(5),
        "r10": recall_at(10),
        "p1": precision_at(1),
        "mrr": rr,
        "map": ap,
        "ndcg5": ndcg5,
    }


def main() -> None:
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        settings = Settings.load(tmp / "ws")
        engine = create_engine(f"sqlite:///{tmp / 'eval.sqlite3'}")
        Base.metadata.create_all(bind=engine)
        _run_sqlite_migrations(engine)
        SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)

        st = SentenceTransformerProvider("sentence-transformers/all-MiniLM-L6-v2", local_files_only=True)
        if not st.is_available():
            print("Local all-MiniLM-L6-v2 not cached; cannot run real-model evaluation.")
            return
        ce = CrossEncoderReranker("cross-encoder/ms-marco-MiniLM-L-6-v2", lazy=False, local_files_only=True)

        with SessionLocal() as session:
            for doc_id, title, sec, body in EVAL_DOCS:
                session.add(Document(
                    id=doc_id, title=title, filename=f"{doc_id}.pdf",
                    file_path="", text_path="", source_fingerprint=f"fp_{doc_id}",
                    status="Ready",
                ))
                session.add(DocumentPage(document_id=doc_id, page_number=1, text=body, section_heading=sec))
            session.commit()

            emb = EmbeddingService(provider=st)
            vs = FaissVectorStore(dimension=st.get_dimension(), model_name=st.get_model_name())
            idx = IndexingService(
                session=session, settings=settings, vector_store=vs,
                embedding_service=emb, index_path=tmp / "eval.index", auto_sync=False,
            )

            t_idx0 = time.perf_counter()
            total_chunks = sum(idx.index_document(d[0], force=True) for d in EVAL_DOCS)
            session.commit()
            idx_ms = (time.perf_counter() - t_idx0) * 1000.0
            print(f"Indexed {len(EVAL_DOCS)} documents ({total_chunks} chunks) in {idx_ms:.1f} ms "
                  f"({total_chunks / max(0.001, idx_ms / 1000.0):.1f} chunks/s)\n")

            retriever = HybridRetriever(
                session=session, vector_store=vs, embedding_service=emb,
                keyword_search=KeywordSearchService(session), reranker=ce,
            )

            configs = [
                ("Keyword (FTS5 BM25)", "keyword", False),
                ("Semantic (MiniLM-L6)", "semantic", False),
                ("Hybrid (RRF k=60)", "hybrid", False),
                ("Hybrid + CrossEncoder", "hybrid", True),
            ]

            print(f"{'Method':<24} {'P@1':>6} {'R@5':>6} {'R@10':>6} {'MRR':>6} {'MAP':>6} {'nDCG@5':>7} {'Avg ms':>8}")
            print("-" * 76)
            for label, method, rerank in configs:
                totals = {"p1": 0.0, "r5": 0.0, "r10": 0.0, "mrr": 0.0, "map": 0.0, "ndcg5": 0.0}
                latencies = []
                for q, rel, _qtype in EVAL_QUERIES:
                    res, diag = retriever.retrieve_with_diagnostics(
                        q, method=method, use_reranker=rerank, top_k=10, apply_diversity=False
                    )
                    latencies.append(diag["elapsed_ms"])
                    doc_ids = [r["document_id"] for r in res]
                    m = _metrics_for_query(doc_ids, rel)
                    for k in totals:
                        totals[k] += m[k]
                n = len(EVAL_QUERIES)
                avg_lat = sum(latencies) / n
                print(
                    f"{label:<24} {totals['p1']/n:>6.3f} {totals['r5']/n:>6.3f} {totals['r10']/n:>6.3f} "
                    f"{totals['mrr']/n:>6.3f} {totals['map']/n:>6.3f} {totals['ndcg5']/n:>7.3f} {avg_lat:>8.1f}"
                )

        engine.dispose()


if __name__ == "__main__":
    main()
