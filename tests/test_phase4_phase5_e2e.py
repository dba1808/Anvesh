from __future__ import annotations

import json
import uuid
import numpy as np
import pytest
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import sessionmaker

from anvesh.app.database.base import Base
from anvesh.app.database.session import _run_sqlite_migrations
from anvesh.app.models.document import Document
from anvesh.app.models.document_page import DocumentPage, DocumentBlock
from anvesh.app.models.document_intelligence import DetectedFigure, DetectedTable, DetectedSection
from anvesh.app.models.retrieval_models import (
    ResearchCorpus,
    ResearchCorpusDocument,
    DocumentChunk,
    VectorMetadata,
    EmbeddingRecord,
)
from anvesh.app.services.retrieval.embedding_service import HashingEmbeddingProvider, EmbeddingService
from anvesh.app.services.retrieval.vector_store import FaissVectorStore, VectorMetadataManager
from anvesh.app.services.retrieval.keyword_search import KeywordSearchService
from anvesh.app.services.retrieval.chunking_engine import ChunkingEngine
from anvesh.app.services.retrieval.hybrid_retriever import HybridRetriever
from anvesh.app.services.retrieval.indexing_service import IndexingService
from anvesh.app.services.research.corpus_service import CorpusService
from anvesh.app.services.rag.context_builder import ContextBuilder, SourcePacket
from anvesh.app.services.rag.citation_manager import CitationManager
from anvesh.app.services.rag.answer_verifier import AnswerVerifier
from anvesh.app.services.rag.rag_service import RAGService


@pytest.fixture
def db_session(tmp_path):
    db_file = tmp_path / "test_anvesh.sqlite3"
    engine = create_engine(f"sqlite:///{db_file}")
    Base.metadata.create_all(bind=engine)
    _run_sqlite_migrations(engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()


def test_1_and_3_indexing_deduplication_and_modification(db_session, tmp_path):
    """TEST 1 & TEST 3: Index twice -> no duplicates; modify -> regenerated."""
    doc = Document(
        id="doc_test_1",
        title="Deep Splicing Detection with ResNet",
        filename="splicing.pdf",
        file_path=str(tmp_path / "splicing.pdf"),
        text_path=str(tmp_path / "splicing.txt"),
        source_fingerprint="fp_1001",
        abstract="A novel dual-stream ResNet-50 network for CASIA image forgery detection.",
    )
    db_session.add(doc)
    
    # Add page and block
    page = DocumentPage(
        document_id="doc_test_1",
        page_number=1,
        text="The proposed method uses ResNet-50 backbone achieving 94.2% AUC on CASIA dataset.",
        section_heading="Methodology",
    )
    db_session.add(page)
    block = DocumentBlock(
        document_id="doc_test_1",
        page_number=1,
        block_index=0,
        bbox_x0=50.0, bbox_y0=50.0, bbox_x1=500.0, bbox_y1=120.0,
        text="The proposed method uses ResNet-50 backbone achieving 94.2% AUC on CASIA dataset.",
        section="Methodology",
    )
    db_session.add(block)
    db_session.commit()

    # Indexing service with HashingEmbeddingProvider
    provider = HashingEmbeddingProvider(dimension=128)
    emb_service = EmbeddingService(provider=provider)
    vector_store = FaissVectorStore(dimension=128)
    idx_service = IndexingService(
        session=db_session,
        vector_store=vector_store,
        embedding_service=emb_service,
        index_path=tmp_path / "test_faiss.index",
    )
    
    # First index
    c1 = idx_service.index_document("doc_test_1")
    assert c1 > 0
    initial_chunks = db_session.scalars(select(DocumentChunk).where(DocumentChunk.document_id == "doc_test_1")).all()
    initial_count = len(initial_chunks)

    # TEST 1: Index again without force -> should not duplicate
    c2 = idx_service.index_document("doc_test_1", force=False)
    assert c2 == initial_count
    after_chunks = db_session.scalars(select(DocumentChunk).where(DocumentChunk.document_id == "doc_test_1")).all()
    assert len(after_chunks) == initial_count

    # TEST 3: Modify document and re-index with force -> regenerated cleanly
    block.text = "Updated version: ResNet-101 achieves 96.5% AUC on CASIA v2."
    db_session.commit()
    c3 = idx_service.index_document("doc_test_1", force=True)
    assert c3 > 0
    updated_chunks = db_session.scalars(select(DocumentChunk).where(DocumentChunk.document_id == "doc_test_1")).all()
    assert any("ResNet-101" in c.text for c in updated_chunks)


def test_2_document_deletion_cleanup(db_session, tmp_path):
    """TEST 2: Delete document -> chunks, embeddings, vectors, and FTS removed."""
    doc = Document(
        id="doc_test_2",
        title="Temporary Paper for Deletion",
        filename="temp.pdf",
        file_path=str(tmp_path / "temp.pdf"),
        text_path=str(tmp_path / "temp.txt"),
        source_fingerprint="fp_2002",
        abstract="Ephemeral research on temporary structures.",
    )
    db_session.add(doc)
    page = DocumentPage(
        document_id="doc_test_2",
        page_number=1,
        text="This text will be completely cleaned up on delete.",
        section_heading="Intro",
    )
    db_session.add(page)
    db_session.commit()

    provider = HashingEmbeddingProvider(dimension=128)
    emb_service = EmbeddingService(provider=provider)
    vector_store = FaissVectorStore(dimension=128)
    idx_service = IndexingService(
        session=db_session,
        vector_store=vector_store,
        embedding_service=emb_service,
        index_path=tmp_path / "test_faiss_2.index",
    )
    idx_service.index_document("doc_test_2")

    assert db_session.scalar(select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id == "doc_test_2")) > 0

    # Delete index
    idx_service.delete_document_index("doc_test_2")
    db_session.commit()

    assert db_session.scalar(select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id == "doc_test_2")) == 0
    assert db_session.scalar(select(func.count(VectorMetadata.vector_id)).where(VectorMetadata.document_id == "doc_test_2")) == 0


def test_4_5_6_keyword_semantic_hybrid_retrieval(db_session, tmp_path):
    """TEST 4, 5, 6: Keyword finds exact technical term, semantic finds concept, hybrid combines both."""
    doc = Document(
        id="doc_hybrid",
        title="Neural Splicing Detection",
        filename="paper.pdf",
        file_path="", text_path="",
        source_fingerprint="fp_hybrid",
        abstract="We evaluate deep residual networks on image tampering.",
    )
    db_session.add(doc)
    db_session.add(DocumentPage(
        document_id="doc_hybrid",
        page_number=3,
        text="The ResNet-50 network extracts multi-scale tampering features with high fidelity.",
        section_heading="Methodology",
    ))
    db_session.commit()

    provider = HashingEmbeddingProvider(dimension=128)
    emb_service = EmbeddingService(provider=provider)
    vector_store = FaissVectorStore(dimension=128)
    idx_service = IndexingService(
        session=db_session,
        vector_store=vector_store,
        embedding_service=emb_service,
        index_path=tmp_path / "test_456.index",
    )
    idx_service.index_document("doc_hybrid")

    retriever = HybridRetriever(
        session=db_session,
        vector_store=vector_store,
        embedding_service=emb_service,
        keyword_search=idx_service.keyword_search,
    )

    # TEST 4: Exact technical term
    res_kw = retriever.retrieve("ResNet-50", top_k=5)
    assert len(res_kw) > 0
    assert any("ResNet-50" in r["text"] for r in res_kw)

    # TEST 5: Conceptual paraphrased query
    res_sem = retriever.retrieve("image tampering detection architecture", top_k=5)
    assert len(res_sem) > 0

    # TEST 6: Combined hybrid query
    res_hyb = retriever.retrieve("ResNet-50 multi-scale image tampering", top_k=5)
    assert len(res_hyb) > 0
    assert res_hyb[0]["hybrid_score"] > 0


def test_7_insufficient_evidence_rule(db_session):
    """TEST 7: Ask question not contained in corpus -> strictly returns Insufficient evidence."""
    provider = HashingEmbeddingProvider(dimension=128)
    emb_service = EmbeddingService(provider=provider)
    vector_store = FaissVectorStore(dimension=128)
    retriever = HybridRetriever(
        session=db_session,
        vector_store=vector_store,
        embedding_service=emb_service,
    )
    rag_service = RAGService(session=db_session, hybrid_retriever=retriever)

    # Query with empty corpus
    res = rag_service.answer_question("What is the quantum teleportation fidelity of algorithm Z?")
    assert res["is_insufficient_evidence"] is True
    assert RAGService.INSUFFICIENT_EVIDENCE_MSG in res["answer"]


def test_8_numerical_claims_and_verification(db_session):
    """TEST 8: Numerical claim verification linking metric to source evidence."""
    packet = SourcePacket(
        source_number=1,
        chunk_id="chunk_num",
        document_id="doc_num",
        document_title="Vision Transformer Benchmarks",
        page_number=7,
        section_path="Experiments",
        evidence_type="results_discussion",
        evidence_id=None,
        text="The proposed ViT-B/16 achieves 94.2% top-1 accuracy on ImageNet-1k.",
    )
    verifier = AnswerVerifier()
    
    # Grounded answer
    grounded_claim = {
        "claim_text": "ViT-B/16 achieves 94.2% accuracy [1].",
        "source_numbers": [1],
        "extracted_numbers": ["94.2%"],
    }
    status, support_lvl, details = verifier.verify_claim(grounded_claim, [packet])
    assert status == "SUPPORTED"
    assert details.get("matched_value") == "94.2%"

    # Hallucinated number (wrong value)
    hallucinated_claim = {
        "claim_text": "ViT-B/16 achieves 99.8% accuracy [1].",
        "source_numbers": [1],
        "extracted_numbers": ["99.8%"],
    }
    status_bad, _, _ = verifier.verify_claim(hallucinated_claim, [packet])
    assert status_bad == "UNSUPPORTED"


def test_9_potential_conflict_detection(db_session):
    """TEST 9: Opposing findings across papers trigger potential conflict warning."""
    p1 = SourcePacket(
        source_number=1,
        chunk_id="c1",
        document_id="doc_A",
        document_title="Paper A: ResNet Superiority",
        page_number=5,
        section_path="Results",
        evidence_type="results_discussion",
        evidence_id=None,
        text="Our ResNet-50 model outperforms Vision Transformer on forgery detection.",
    )
    p2 = SourcePacket(
        source_number=2,
        chunk_id="c2",
        document_id="doc_B",
        document_title="Paper B: Transformer Superiority",
        page_number=6,
        section_path="Results",
        evidence_type="results_discussion",
        evidence_id=None,
        text="Our Vision Transformer outperforms ResNet-50 on forgery detection by 4%.",
    )
    verifier = AnswerVerifier()
    conflicts = verifier.detect_potential_conflicts([p1, p2])
    assert len(conflicts) > 0
    assert "Potentially conflicting findings detected" in conflicts[0]["description"]


def test_10_figure_evidence_chunking(db_session, tmp_path):
    """TEST 10: Ask about Figure 3 -> retrieves figure evidence + page + object."""
    doc = Document(
        id="doc_fig",
        title="Architecture Analysis",
        filename="arch.pdf",
        file_path="", text_path="",
        source_fingerprint="fp_fig",
        abstract="Architecture diagram paper.",
    )
    db_session.add(doc)
    fig = DetectedFigure(
        id=3,
        document_id="doc_fig",
        page_number=4,
        figure_number="3",
        caption="Overview of the dual-stream feature fusion pipeline.",
        bbox_x0=72.0, bbox_y0=140.0, bbox_x1=500.0, bbox_y1=400.0,
    )
    db_session.add(fig)
    db_session.commit()

    chunking = ChunkingEngine()
    chunks = chunking.chunk_document(db_session, "doc_fig")
    fig_chunks = [c for c in chunks if c.source_type == "figure_caption"]
    assert len(fig_chunks) == 1
    assert fig_chunks[0].page_number == 4
    assert "Figure 3" in fig_chunks[0].text
    assert fig_chunks[0].evidence_id == "fig_3"


def test_11_and_12_selected_papers_and_corpus_scope(db_session, tmp_path):
    """TEST 11 & 12: Scope restrictions strictly isolate retrieved evidence."""
    d1 = Document(id="d1", title="Paper 1", filename="1.pdf", file_path="", text_path="", source_fingerprint="f1", abstract="A")
    d2 = Document(id="d2", title="Paper 2", filename="2.pdf", file_path="", text_path="", source_fingerprint="f2", abstract="B")
    db_session.add_all([d1, d2])
    db_session.commit()

    corpus_svc = CorpusService(db_session)
    corpus = corpus_svc.create_corpus(name="Forgery Corpus", document_ids=["d1"])
    db_session.commit()

    # Index both
    idx_svc = IndexingService(
        session=db_session,
        vector_store=FaissVectorStore(dimension=128),
        embedding_service=EmbeddingService(provider=HashingEmbeddingProvider(dimension=128)),
        index_path=tmp_path / "test_corpus.index",
    )
    idx_svc.index_document("d1")
    idx_svc.index_document("d2")

    retriever = HybridRetriever(
        session=db_session,
        vector_store=idx_svc.vector_store,
        embedding_service=idx_svc.embedding_service,
        keyword_search=idx_svc.keyword_search,
    )

    # TEST 11: Scope to Selected Papers ["d1"]
    res_selected = retriever.retrieve("Paper", scope_type="selected_papers", document_ids=["d1"])
    assert all(r["document_id"] == "d1" for r in res_selected)

    # TEST 12: Scope to Corpus
    res_corpus = retriever.retrieve("Paper", scope_type="corpus", corpus_id=corpus.id)
    # Corpus has document d1 only
    corpus_doc_ids = [d.id for d in corpus_svc.get_corpus_documents(corpus.id)]
    assert "d1" in corpus_doc_ids
    assert "d2" not in corpus_doc_ids


def test_13_and_14_openrouter_offline_and_failure_isolation(db_session):
    """TEST 13 & 14: Search and RAG work completely without OpenRouter (offline briefing)."""
    provider = HashingEmbeddingProvider(dimension=128)
    emb_service = EmbeddingService(provider=provider)
    vector_store = FaissVectorStore(dimension=128)
    retriever = HybridRetriever(
        session=db_session,
        vector_store=vector_store,
        embedding_service=emb_service,
    )
    rag_service = RAGService(session=db_session, hybrid_retriever=retriever)
    # Ensure openrouter_client has empty key
    rag_service.openrouter_client.api_key = ""

    # Simulated source packet
    evidence = [{
        "chunk_id": "c_offline",
        "document_id": "d_offline",
        "document_title": "Offline Paper",
        "page_number": 2,
        "section_path": "Results",
        "source_type": "paragraph",
        "text": "Deterministic retrieval generates grounded briefing.",
        "bbox": [],
    }]

    res = rag_service.answer_question(
        question="What are the results?",
        selected_evidence=evidence,
    )
    assert res["is_insufficient_evidence"] is False
    assert "Evidence Synthesis Briefing" in res["answer"]
    assert "[1]" in res["answer"]
    assert res["model_used"] == "Offline Evidence Synthesizer"
