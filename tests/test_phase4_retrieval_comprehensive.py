"""Comprehensive Phase 4 Deep Retrieval Infrastructure tests (unit, failure-case, migration, and real local-model integration)."""
from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np
import pytest
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker

from anvesh.app.config.settings import Settings
from anvesh.app.database.base import Base
from anvesh.app.database.session import _run_sqlite_migrations
from anvesh.app.models.document import Document
from anvesh.app.models.document_intelligence import DetectedEquation, DetectedFigure, DetectedTable
from anvesh.app.models.document_page import DocumentBlock, DocumentPage
from anvesh.app.models.retrieval_models import (
    DocumentChunk,
    EmbeddingRecord,
    ResearchCorpus,
    VectorMetadata,
)
from anvesh.app.services.research.corpus_service import CorpusService
from anvesh.app.services.research.query_expander import QueryExpander
from anvesh.app.services.retrieval.chunking_engine import ChunkingEngine, classify_source_type
from anvesh.app.services.retrieval.embedding_service import (
    EmbeddingService,
    HashingEmbeddingProvider,
    SentenceTransformerProvider,
)
from anvesh.app.services.retrieval.hybrid_retriever import HybridRetriever, reciprocal_rank_fusion
from anvesh.app.services.retrieval.indexing_service import IndexingService, IndexingStatus
from anvesh.app.services.retrieval.keyword_search import KeywordSearchService
from anvesh.app.services.retrieval.query_engine import MultiQueryGenerator, QueryAnalyzer
from anvesh.app.services.retrieval.reranker import CrossEncoderReranker, HeuristicReranker
from anvesh.app.services.retrieval.vector_store import FaissVectorStore, VectorMetadataManager


@pytest.fixture
def db_session(tmp_path):
    db_file = tmp_path / "phase4_test.sqlite3"
    engine = create_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(bind=engine)
    _run_sqlite_migrations(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def _make_doc(doc_id: str, title: str, abstract: str = "", version: str = "v1", fp: str = "") -> Document:
    return Document(
        id=doc_id,
        title=title,
        filename=f"{doc_id}.pdf",
        file_path="",
        text_path="",
        source_fingerprint=fp or f"fp_{doc_id}",
        abstract=abstract,
        document_version=version,
        status="Ready",
    )


def _make_idx_service(session, tmp_path, dim: int = 128, index_name: str = "test.index"):
    provider = HashingEmbeddingProvider(dimension=dim)
    emb = EmbeddingService(provider=provider)
    vs = FaissVectorStore(dimension=dim, model_name=provider.get_model_name())
    settings = Settings.load(tmp_path / "ws")
    return IndexingService(
        session=session,
        settings=settings,
        vector_store=vs,
        embedding_service=emb,
        index_path=tmp_path / index_name,
        auto_sync=False,
    )


# ── 1. Structure-Aware Chunking ──

def test_chunking_preserves_provenance_sections_and_splits_long_text(db_session):
    doc = _make_doc("d_chunk", "Long Academic Paper", abstract="Short abstract describing Transformer forgery detection.", version="v2")
    db_session.add(doc)

    # Very long methodology paragraph (~700 words) forcing sentence-boundary splitting
    long_sentences = [
        f"Sentence {i} explains how the dual-branch ResNet-50 encoder processes forensic noise residuals on CASIA v2.0 achieving strong F1-score metrics."
        for i in range(1, 55)
    ]
    long_para = " ".join(long_sentences)
    db_session.add(DocumentPage(document_id="d_chunk", page_number=1, text=long_para, section_heading="3. Methodology"))
    db_session.add(DocumentPage(document_id="d_chunk", page_number=2, text="[1] Vaswani et al. Attention is all you need. NeurIPS 2017. [2] He et al. Deep residual learning. CVPR 2016.", section_heading="References"))
    db_session.add(DetectedFigure(id=1, document_id="d_chunk", page_number=3, figure_number="1", caption="Pipeline overview diagram.", bbox_x0=0, bbox_y0=0, bbox_x1=100, bbox_y1=100))
    db_session.add(DetectedTable(id=1, document_id="d_chunk", page_number=4, table_number="1", caption="Benchmark comparison", extracted_data_json='[["Model","AUC"],["ResNet-50","0.94"]]', bbox_x0=0, bbox_y0=0, bbox_x1=100, bbox_y1=100))
    db_session.add(DetectedEquation(id=1, document_id="d_chunk", page_number=2, equation_number="1", extracted_text="L = L_ce + lambda * L_dice", bbox_x0=0, bbox_y0=0, bbox_x1=100, bbox_y1=100))
    db_session.commit()

    engine = ChunkingEngine(target_tokens=300, overlap_tokens=60)
    chunks = engine.chunk_document(db_session, "d_chunk")

    assert len(chunks) >= 6
    source_types = {c.source_type for c in chunks}
    assert {"abstract", "methodology", "reference", "figure_caption", "table_content", "equation"}.issubset(source_types)

    # All chunks have stable order, version, provenance, and links
    for i, c in enumerate(chunks):
        assert c.document_id == "d_chunk"
        assert c.document_version == "v2"
        assert c.chunk_index == i
        assert c.page_number >= 1
        if i > 0:
            assert c.previous_chunk_id == chunks[i - 1].id
        if i < len(chunks) - 1:
            assert c.next_chunk_id == chunks[i + 1].id

    # Long methodology text was split into multiple overlapping chunks
    method_chunks = [c for c in chunks if c.source_type == "methodology"]
    assert len(method_chunks) >= 2
    assert all(c.char_start is not None and c.char_end is not None and c.char_end > c.char_start for c in method_chunks)


def test_classify_source_type():
    assert classify_source_type("Abstract") == "abstract"
    assert classify_source_type("2. Methodology") == "methodology"
    assert classify_source_type("4. Experimental Results") == "results_discussion"
    assert classify_source_type("6. Conclusion and Future Work") == "conclusion"
    assert classify_source_type("References") == "reference"


# ── 2. Embedding Metadata & Caching ──

def test_embedding_caching_and_no_duplicates(db_session):
    provider = HashingEmbeddingProvider(dimension=64)
    svc = EmbeddingService(provider=provider, batch_size=2)

    items = [("fp1", "alpha beta gamma"), ("fp2", "delta epsilon"), ("fp3", "zeta eta")]
    vecs1 = svc.embed_chunks_batch(db_session, items, document_id="d1")
    db_session.commit()
    assert len(vecs1) == 3
    assert all(len(v) == 64 for v in vecs1)

    # Second call reuses cached records without creating duplicates
    vecs2 = svc.embed_chunks_batch(db_session, items, document_id="d1")
    db_session.commit()
    assert np.allclose(vecs1[0], vecs2[0])
    assert db_session.scalar(select(func.count(EmbeddingRecord.id))) == 3

    # Overwriting same fingerprint updates instead of throwing IntegrityError
    svc.store_cached_embedding(db_session, "fp1", vecs1[0], document_id="d1")
    db_session.commit()
    assert db_session.scalar(select(func.count(EmbeddingRecord.id))) == 3


# ── 3. FAISS Persistence, Duplicate Prevention & Corruption Recovery ──

def test_faiss_atomic_persistence_dedup_and_recovery(tmp_path):
    idx_path = tmp_path / "vec.index"
    store = FaissVectorStore(dimension=8, model_name="test-model-a")

    v1 = np.array([[1, 0, 0, 0, 0, 0, 0, 0], [0, 1, 0, 0, 0, 0, 0, 0]], dtype=np.float32)
    store.add_vectors(v1, [10, 20])
    # Re-adding duplicate ID must replace rather than duplicate
    store.add_vectors(v1[:1], [10])
    assert store.count() == 2

    store.save(idx_path)
    assert idx_path.exists()
    meta = store.read_metadata(idx_path)
    assert meta["dimension"] == 8
    assert meta["model_name"] == "test-model-a"
    assert meta["count"] == 2

    # Reload with matching model
    reloaded = FaissVectorStore(dimension=8, model_name="test-model-a")
    assert reloaded.load(idx_path) is True
    assert reloaded.count() == 2
    ids, _ = reloaded.search(v1[0], top_k=2)
    assert ids[0] == 10

    # Model mismatch triggers safe reset
    mismatched = FaissVectorStore(dimension=8, model_name="test-model-b")
    assert mismatched.load(idx_path) is False
    assert mismatched.count() == 0
    assert "mismatch" in mismatched.last_load_error.lower()

    # Corrupted file recovers cleanly without crashing
    corrupt_path = tmp_path / "corrupt.index"
    corrupt_path.write_bytes(b"NOT_A_VALID_FAISS_INDEX_PAYLOAD")
    rec = FaissVectorStore(dimension=8, model_name="test-model-a")
    assert rec.load(corrupt_path) is False
    assert rec.count() == 0
    assert rec.last_load_error != ""


# ── 4. FTS5 Keyword Search Edge Cases ──

def test_fts5_phrases_special_chars_and_corpus_scope(db_session):
    d1 = _make_doc("d1", "Paper 1")
    d2 = _make_doc("d2", "Paper 2")
    db_session.add_all([d1, d2])
    db_session.commit()

    corpus = CorpusService(db_session).create_corpus("Scope Test", document_ids=["d1"])
    db_session.commit()

    kw = KeywordSearchService(db_session)
    kw.index_chunk("c1", "d1", "Methodology", "methodology", "We use ResNet-50 and ViT-B/16 with cross-attention mechanism on CASIA v2.0.")
    kw.index_chunk("c2", "d2", "Methodology", "methodology", "We use ResNet-50 and BERT for text classification.")
    db_session.commit()

    # Exact phrase
    hits = kw.search('"cross-attention mechanism"')
    assert len(hits) == 1 and hits[0][0] == "c1"

    # Special chars / malformed FTS5 syntax never raises
    for bad_q in ["", "   ", '"""((***)))', "AND OR NOT", "C++ ??? :::", "a"]:
        res = kw.search(bad_q)
        assert isinstance(res, list)

    # Corpus scope strictly isolates d1
    scoped = kw.search("ResNet-50", scope_type="corpus", corpus_id=corpus.id)
    assert len(scoped) == 1 and scoped[0][0] == "c1"

    # Empty corpus returns empty (never widens!)
    empty_corpus = CorpusService(db_session).create_corpus("Empty Corpus")
    db_session.commit()
    assert kw.search("ResNet-50", scope_type="corpus", corpus_id=empty_corpus.id) == []

    # Deletion cleanup
    kw.remove_document_chunks("d1")
    db_session.commit()
    assert kw.count() == 1


# ── 5. Query Analyzer, Expansion Fallback & Multi-Query Generator ──

def test_query_analyzer_and_multi_query_offline():
    analyzer = QueryAnalyzer()
    a1 = analyzer.analyze_query('Compare ResNet-50 vs ViT-B/16 accuracy on CASIA dataset')
    assert a1.intent == "comparison"
    assert a1.is_numerical_query is True
    assert a1.is_multi_paper_query is True
    assert "ResNet-50" in a1.detected_entities["methods"]

    a2 = analyzer.analyze_query('"Reciprocal Rank Fusion"')
    assert a2.intent == "exact_lookup"
    assert "Reciprocal Rank Fusion" in a2.exact_phrases

    expander = QueryExpander(openrouter_client=None, num_expansions=3)
    mq = MultiQueryGenerator(analyzer=analyzer, expander=expander, max_queries=4)
    queries = mq.generate("forgery detection with GAN", use_expansion=True, enabled=True)
    assert queries[0] == "forgery detection with GAN"
    assert 1 <= len(queries) <= 4
    # Disabled mode returns only the original query
    assert mq.generate("forgery detection", enabled=False) == ["forgery detection"]


# ── 6. Strict Hybrid Retrieval, Corpus Scope & Provenance ──

def test_hybrid_retrieval_modes_scope_and_rrf(db_session, tmp_path):
    d1 = _make_doc("d1", "Image Forgery Paper", abstract="Dual-branch CNN for image splicing detection on CASIA.")
    d2 = _make_doc("d2", "Graph Retrieval Paper", abstract="Quantum graph embeddings for protein folding prediction.")
    db_session.add_all([d1, d2])
    db_session.add(DocumentPage(document_id="d1", page_number=2, text="The SRM filter extracts noise residuals achieving 95.1% AUC on CASIA v2.0.", section_heading="Results"))
    db_session.add(DocumentPage(document_id="d2", page_number=3, text="Protein folding achieves low RMSE using equivariant message passing.", section_heading="Results"))
    db_session.commit()

    corpus_svc = CorpusService(db_session)
    c_forgery = corpus_svc.create_corpus("Forgery Only", document_ids=["d1"])
    c_empty = corpus_svc.create_corpus("Empty Scope")
    db_session.commit()

    idx = _make_idx_service(db_session, tmp_path, index_name="rrf.index")
    assert idx.index_document("d1") > 0
    assert idx.index_document("d2") > 0
    db_session.commit()

    retriever = HybridRetriever(
        session=db_session,
        vector_store=idx.vector_store,
        embedding_service=idx.embedding_service,
        keyword_search=idx.keyword_search,
        reranker=HeuristicReranker(),
    )

    # Keyword only
    kw_res, kw_diag = retriever.retrieve_with_diagnostics("SRM filter CASIA", method="keyword", top_k=5)
    assert kw_diag["method"] == "keyword"
    assert len(kw_res) >= 1 and kw_res[0]["document_id"] == "d1"

    # Semantic only
    sem_res, sem_diag = retriever.retrieve_with_diagnostics("protein folding prediction", method="semantic", top_k=5)
    assert sem_diag["method"] == "semantic"
    assert len(sem_res) >= 1 and sem_res[0]["document_id"] == "d2"

    # Hybrid (RRF) with full provenance
    hyb_res, hyb_diag = retriever.retrieve_with_diagnostics("CASIA image splicing AUC", method="hybrid", use_reranker=True, top_k=5)
    assert hyb_diag["reranker_used"] == "heuristic-fallback"
    assert hyb_res[0]["document_id"] == "d1"
    required_keys = {
        "chunk_id", "document_id", "document_title", "document_version",
        "page_number", "section_path", "text", "retrieval_method",
        "semantic_score", "keyword_score", "rrf_score", "fusion_score",
        "rerank_score", "source_rank", "query", "retrieved_at",
    }
    assert required_keys.issubset(hyb_res[0].keys())

    # Corpus isolation: querying protein folding inside Forgery Only corpus MUST NOT return d2
    scoped_res = retriever.retrieve("protein folding", scope_type="corpus", corpus_id=c_forgery.id, top_k=5)
    assert all(r["document_id"] == "d1" for r in scoped_res)

    # Empty corpus MUST return [] with explicit status message
    empty_res, empty_diag = retriever.retrieve_with_diagnostics("CASIA", scope_type="corpus", corpus_id=c_empty.id)
    assert empty_res == []
    assert "no documents" in empty_diag["status_message"].lower()

    # Empty selected_papers MUST return []
    empty_sel, _ = retriever.retrieve_with_diagnostics("CASIA", scope_type="selected_papers", document_ids=[])
    assert empty_sel == []

    # Empty query
    eq_res, eq_diag = retriever.retrieve_with_diagnostics("   ")
    assert eq_res == []
    assert eq_diag["status_message"] == "Empty query."


def test_incremental_indexing_change_detection_and_rebuild(db_session, tmp_path):
    doc = _make_doc("d_inc", "Incremental Paper", abstract="Initial abstract content.")
    db_session.add(doc)
    db_session.add(DocumentPage(document_id="d_inc", page_number=1, text="Initial body paragraph about neural retrieval.", section_heading="Intro"))
    db_session.commit()

    idx = _make_idx_service(db_session, tmp_path, index_name="inc.index")
    c1 = idx.index_document("d_inc")
    db_session.commit()
    assert c1 > 0
    assert doc.indexing_status == IndexingStatus.COMPLETED
    assert not idx.needs_reindexing(doc)

    # Modify text -> change detector flags needs_reindexing and skips duplicate without modification
    page = db_session.scalars(select(DocumentPage).where(DocumentPage.document_id == "d_inc")).first()
    page.text = "Completely revised paragraph introducing FAISS hybrid search."
    db_session.commit()
    assert idx.needs_reindexing(doc)

    idx.index_document("d_inc", force=False)
    db_session.commit()
    texts = [c.text for c in db_session.scalars(select(DocumentChunk).where(DocumentChunk.document_id == "d_inc")).all()]
    assert any("FAISS hybrid search" in t for t in texts)

    # Index health stats match across all stores
    stats = idx.get_index_stats()
    assert stats["consistent"] is True
    assert stats["indexed_documents"] == 1

    # Rebuild from scratch stays consistent
    r_stats = idx.rebuild_all_indices()
    db_session.commit()
    assert r_stats["documents_indexed"] == 1
    assert idx.get_index_stats()["consistent"] is True

    # Delete removes from chunks, vector_metadata, FAISS, and FTS5
    idx.delete_document_index("d_inc")
    db_session.commit()
    del_stats = idx.get_index_stats()
    assert del_stats["total_chunks"] == 0
    assert del_stats["faiss_vectors"] == 0
    assert del_stats["fts5_rows"] == 0


# ── 7. Non-Destructive Migration on Copy of Real Database ──

def test_non_destructive_migration_on_real_db_copy(tmp_path):
    real_db = Path("data/database/anvesh.sqlite3")
    if not real_db.exists():
        pytest.skip("No existing workspace database present.")

    copy_db = tmp_path / "anvesh_copy.sqlite3"
    shutil.copy2(real_db, copy_db)

    engine = create_engine(f"sqlite:///{copy_db}")
    with engine.connect() as conn:
        before_docs = conn.execute(select(func.count()).select_from(Document.__table__)).scalar()

    _run_sqlite_migrations(engine)

    with engine.connect() as conn:
        from sqlalchemy import text
        after_docs = conn.execute(text("SELECT count(*) FROM documents")).scalar()
        chunk_cols = {r[1] for r in conn.execute(text("PRAGMA table_info(document_chunks)")).fetchall()}
        doc_cols = {r[1] for r in conn.execute(text("PRAGMA table_info(documents)")).fetchall()}
        emb_cols = {r[1] for r in conn.execute(text("PRAGMA table_info(embedding_records)")).fetchall()}

    engine.dispose()
    assert after_docs == before_docs
    assert {"chunk_index", "document_version", "char_start", "char_end", "extraction_metadata_json"}.issubset(chunk_cols)
    assert {"indexing_status", "indexed_content_hash", "indexed_embedding_model", "last_indexed_at"}.issubset(doc_cols)
    assert {"model_revision", "document_id"}.issubset(emb_cols)


# ── 8. Real Local Model Integration Test (all-MiniLM-L6-v2 + CrossEncoder) ──

def test_real_local_models_semantic_and_rerank_integration(db_session, tmp_path):
    st_provider = SentenceTransformerProvider("sentence-transformers/all-MiniLM-L6-v2", local_files_only=True)
    if not st_provider.is_available():
        pytest.skip("Local all-MiniLM-L6-v2 model not cached.")

    ce_reranker = CrossEncoderReranker("cross-encoder/ms-marco-MiniLM-L-6-v2", lazy=False, local_files_only=True)

    docs = [
        ("r1", "Forgery Detection", "Detects tampered regions in photographs using forensic noise analysis and convolutional networks."),
        ("r2", "Database Optimization", "B-tree indexing and query plan cost estimation in relational SQL engines."),
        ("r3", "Reinforcement Learning", "Policy gradient optimization for robotic locomotion and continuous control tasks."),
    ]
    for did, title, text_body in docs:
        db_session.add(_make_doc(did, title, abstract=text_body))
        db_session.add(DocumentPage(document_id=did, page_number=1, text=text_body, section_heading="Abstract"))
    db_session.commit()

    emb = EmbeddingService(provider=st_provider)
    vs = FaissVectorStore(dimension=st_provider.get_dimension(), model_name=st_provider.get_model_name())
    idx_path = tmp_path / "real_faiss.index"
    idx = IndexingService(session=db_session, vector_store=vs, embedding_service=emb, index_path=idx_path, auto_sync=False)
    for did, _, _ in docs:
        idx.index_document(did)
    db_session.commit()

    # Simulate restart: reload index from disk
    vs_reloaded = FaissVectorStore(dimension=st_provider.get_dimension(), model_name=st_provider.get_model_name())
    assert vs_reloaded.load(idx_path) is True
    assert vs_reloaded.count() == vs.count()

    retriever = HybridRetriever(
        session=db_session,
        vector_store=vs_reloaded,
        embedding_service=emb,
        keyword_search=KeywordSearchService(db_session),
        reranker=ce_reranker if ce_reranker.is_available() else HeuristicReranker(),
    )
    # Conceptual query with ZERO keyword overlap with doc r1 ("manipulated images" vs "tampered photographs")
    results, diag = retriever.retrieve_with_diagnostics(
        "finding manipulated areas inside digital pictures",
        method="hybrid",
        use_reranker=True,
        top_k=3,
    )
    assert len(results) > 0
    assert results[0]["document_id"] == "r1"
    if ce_reranker.is_available():
        assert diag["reranker_used"] == "cross-encoder/ms-marco-MiniLM-L-6-v2"
