from __future__ import annotations

import hashlib
import logging
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import numpy as np
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from anvesh.app.config.settings import Settings
from anvesh.app.models.document import Document
from anvesh.app.models.document_page import DocumentBlock, DocumentPage
from anvesh.app.models.retrieval_models import DocumentChunk, EmbeddingRecord, VectorMetadata
from anvesh.app.services.retrieval.chunking_engine import ChunkingEngine
from anvesh.app.services.retrieval.embedding_service import EmbeddingService
from anvesh.app.services.retrieval.keyword_search import KeywordSearchService
from anvesh.app.services.retrieval.vector_store import (
    FaissVectorStore,
    VectorMetadataManager,
)

logger = logging.getLogger(__name__)

# Process-wide lock protecting index writes/rebuilds per index path
_INDEX_LOCKS: Dict[str, threading.RLock] = {}
_INDEX_LOCKS_GUARD = threading.Lock()


def _get_index_lock(index_path: Path) -> threading.RLock:
    key = str(index_path.resolve())
    with _INDEX_LOCKS_GUARD:
        if key not in _INDEX_LOCKS:
            _INDEX_LOCKS[key] = threading.RLock()
        return _INDEX_LOCKS[key]


class IndexingStatus:
    NOT_INDEXED = "Not indexed"
    QUEUED = "Queued"
    EXTRACTING = "Extracting"
    CHUNKING = "Chunking"
    EMBEDDING = "Generating embeddings"
    UPDATING_VECTOR = "Updating vector index"
    UPDATING_KEYWORD = "Updating keyword index"
    COMPLETED = "Completed"
    PARTIALLY_FAILED = "Partially failed"
    FAILED = "Failed"
    NEEDS_REINDEXING = "Needs reindexing"


class IndexingService:
    """
    Coordinates structure-aware chunking, embedding generation, FAISS vector indexing,
    and SQLite FTS5 keyword indexing with change detection, recovery, and status tracking.
    """

    def __init__(
        self,
        session: Session,
        settings: Optional[Settings] = None,
        vector_store: Optional[FaissVectorStore] = None,
        embedding_service: Optional[EmbeddingService] = None,
        index_path: Optional[Path] = None,
        auto_sync: bool = True,
    ) -> None:
        self.session = session
        self.settings = settings or Settings.load()
        self.index_path = index_path or (self.settings.index_dir / "faiss.index")
        self._index_lock = _get_index_lock(self.index_path)

        self.embedding_service = embedding_service or EmbeddingService(
            model_name=self.settings.embedding_model,
            batch_size=getattr(self.settings, "embedding_batch_size", 32),
        )
        dim = self.embedding_service.get_dimension()
        model_name = self.embedding_service.get_provider_name()

        self.vector_store = vector_store or FaissVectorStore(
            dimension=dim,
            model_name=model_name,
            embedding_version=EmbeddingService.VERSION,
        )
        with self._index_lock:
            self.vector_store.load(self.index_path)

        self.chunking_engine = ChunkingEngine(
            target_tokens=getattr(self.settings, "chunk_target_tokens", 550),
            overlap_tokens=getattr(self.settings, "chunk_overlap_tokens", 90),
        )
        self.keyword_search = KeywordSearchService(session)
        self.metadata_mgr = VectorMetadataManager(session)

        if auto_sync:
            with self._index_lock:
                chunk_count = self.session.scalar(select(func.count(DocumentChunk.id))) or 0
                if self.vector_store.count() == 0 and chunk_count > 0:
                    self.sync_vector_store_from_db()
                elif chunk_count > 0 and self.keyword_search.count() == 0:
                    self.keyword_search.reindex_from_db()

    def compute_content_hash(self, doc: Document) -> str:
        """Compute deterministic hash of indexable document content for change detection."""
        h = hashlib.sha256()
        h.update((doc.title or "").encode("utf-8"))
        h.update((doc.abstract or "").encode("utf-8"))
        h.update((doc.document_version or "v1").encode("utf-8"))
        h.update((doc.source_fingerprint or "").encode("utf-8"))

        pages = self.session.execute(
            select(DocumentPage.page_number, DocumentPage.text)
            .where(DocumentPage.document_id == doc.id)
            .order_by(DocumentPage.page_number)
        ).all()
        for pn, ptext in pages:
            h.update(f"p{pn}:".encode("utf-8"))
            h.update((ptext or "").encode("utf-8"))

        blocks = self.session.execute(
            select(DocumentBlock.page_number, DocumentBlock.block_index, DocumentBlock.text)
            .where(DocumentBlock.document_id == doc.id)
            .order_by(DocumentBlock.page_number, DocumentBlock.block_index)
        ).all()
        for pn, bi, btext in blocks:
            h.update(f"b{pn}_{bi}:".encode("utf-8"))
            h.update((btext or "").encode("utf-8"))
        return h.hexdigest()

    def sync_vector_store_from_db(self) -> int:
        """Rebuild FAISS index from existing DocumentChunk rows (safe recovery for missing/corrupt/mismatched index)."""
        with self._index_lock:
            chunks = self.session.scalars(select(DocumentChunk).order_by(DocumentChunk.document_id, DocumentChunk.chunk_index)).all()
            if not chunks:
                return 0

            active_model = self.embedding_service.get_provider_name()
            logger.info("Synchronizing %d database chunks into FAISS (model=%s)...", len(chunks), active_model)
            self.vector_store.reset(model_name=active_model, embedding_version=EmbeddingService.VERSION)

            meta_rows = self.session.scalars(select(VectorMetadata)).all()
            chunk_to_vid = {m.chunk_id: m.vector_id for m in meta_rows}
            used_vids = set()

            items = [(c.fingerprint, c.text) for c in chunks]
            vectors = self.embedding_service.embed_chunks_batch(self.session, items)

            vids: List[int] = []
            vec_list: List[List[float]] = []
            next_vid = (max(chunk_to_vid.values()) + 1) if chunk_to_vid else 1

            for chunk, vec in zip(chunks, vectors):
                vid = chunk_to_vid.get(chunk.id)
                if vid is None or vid in used_vids:
                    vid = next_vid
                    next_vid += 1
                used_vids.add(vid)
                vids.append(vid)
                vec_list.append(vec)

                self.metadata_mgr.register_vector(
                    vector_id=vid,
                    chunk_id=chunk.id,
                    document_id=chunk.document_id,
                    section_id=chunk.section_id,
                    source_type=chunk.source_type,
                    embedding_model=active_model,
                    embedding_version=EmbeddingService.VERSION,
                )

            if vec_list:
                self.vector_store.add_vectors(np.array(vec_list, dtype=np.float32), vids)
                self.vector_store.save(self.index_path)
                self.session.flush()
                logger.info("Synced %d vectors into FAISS index (%s)", len(vids), self.index_path)
            return len(vids)

    def is_document_indexed(self, document_id: str) -> bool:
        count = (
            self.session.scalar(
                select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id == document_id)
            )
            or 0
        )
        return count > 0

    def needs_reindexing(self, doc: Document) -> bool:
        if not self.is_document_indexed(doc.id):
            return True
        if doc.indexed_embedding_model and doc.indexed_embedding_model != self.embedding_service.get_provider_name():
            return True
        current_hash = self.compute_content_hash(doc)
        if doc.indexed_content_hash and doc.indexed_content_hash != current_hash:
            return True
        return False

    def _set_doc_status(self, doc: Document, status: str, error: str = "") -> None:
        doc.indexing_status = status
        doc.indexing_error = error
        if status == IndexingStatus.COMPLETED:
            doc.last_indexed_at = datetime.now(timezone.utc)

    def index_document(
        self,
        document_id: str,
        force: bool = False,
        progress_cb: Optional[Callable[[int, str], None]] = None,
    ) -> int:
        """
        Index or reindex a single document across DocumentChunk, EmbeddingRecord, FAISS, and FTS5.
        Skips unchanged documents when force=False.
        """
        doc = self.session.get(Document, document_id)
        if not doc:
            logger.warning("Document not found for indexing: %s", document_id)
            return 0

        existing_chunk_count = (
            self.session.scalar(
                select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id == document_id)
            )
            or 0
        )
        content_hash = self.compute_content_hash(doc)
        active_model = self.embedding_service.get_provider_name()

        if existing_chunk_count > 0 and not force:
            unchanged = (
                (not doc.indexed_content_hash or doc.indexed_content_hash == content_hash)
                and (not doc.indexed_embedding_model or doc.indexed_embedding_model == active_model)
            )
            if unchanged:
                if doc.indexing_status in ("", IndexingStatus.NOT_INDEXED):
                    doc.indexing_status = IndexingStatus.COMPLETED
                    doc.indexed_content_hash = content_hash
                    doc.indexed_embedding_model = active_model
                    self.session.flush()
                logger.info(
                    "Document %s already indexed and unchanged (%d chunks). Skipping.",
                    document_id,
                    existing_chunk_count,
                )
                return existing_chunk_count

        with self._index_lock:
            try:
                self._set_doc_status(doc, IndexingStatus.CHUNKING)
                if progress_cb:
                    progress_cb(10, f"Chunking: {doc.title}")

                if existing_chunk_count > 0:
                    self._cleanup_document_data(document_id)

                chunks = self.chunking_engine.chunk_document(self.session, document_id)
                if not chunks:
                    self._set_doc_status(doc, IndexingStatus.FAILED, "No extractable text available for chunking.")
                    self.session.flush()
                    return 0

                for chunk in chunks:
                    self.session.add(chunk)
                self.session.flush()

                # Embeddings
                self._set_doc_status(doc, IndexingStatus.EMBEDDING)
                if progress_cb:
                    progress_cb(35, f"Generating embeddings for {len(chunks)} chunks...")

                items = [(c.fingerprint, c.text) for c in chunks]
                vectors = self.embedding_service.embed_chunks_batch(
                    self.session, items, document_id=document_id
                )

                # Vector & Keyword updates tracked independently so partial failure is reported honestly
                faiss_ok = False
                fts_ok = False
                errors: List[str] = []

                max_vid = self.session.scalar(select(func.max(VectorMetadata.vector_id))) or 0
                next_vid = int(max_vid) + 1
                vector_ids: List[int] = []
                vec_matrix: List[List[float]] = []

                self._set_doc_status(doc, IndexingStatus.UPDATING_KEYWORD)
                if progress_cb:
                    progress_cb(70, "Updating keyword index (FTS5)...")
                try:
                    for i, chunk in enumerate(chunks):
                        self.keyword_search.index_chunk(
                            chunk_id=chunk.id,
                            document_id=document_id,
                            section_path=chunk.section_path,
                            source_type=chunk.source_type,
                            text_content=chunk.text,
                        )
                    fts_ok = True
                except Exception as exc:
                    errors.append(f"FTS5 update failed: {exc}")
                    logger.exception("FTS5 update failed for document %s", document_id)

                self._set_doc_status(doc, IndexingStatus.UPDATING_VECTOR)
                if progress_cb:
                    progress_cb(85, "Updating vector index (FAISS)...")
                try:
                    for i, (chunk, vec) in enumerate(zip(chunks, vectors)):
                        vid = next_vid + i
                        vector_ids.append(vid)
                        vec_matrix.append(vec)
                        self.metadata_mgr.register_vector(
                            vector_id=vid,
                            chunk_id=chunk.id,
                            document_id=document_id,
                            section_id=chunk.section_id,
                            source_type=chunk.source_type,
                            embedding_model=active_model,
                            embedding_version=EmbeddingService.VERSION,
                        )
                    if vec_matrix:
                        self.vector_store.add_vectors(np.array(vec_matrix, dtype=np.float32), vector_ids)
                        self.vector_store.save(self.index_path)
                    faiss_ok = True
                except Exception as exc:
                    errors.append(f"FAISS update failed: {exc}")
                    logger.exception("FAISS update failed for document %s", document_id)

                doc.indexed_content_hash = content_hash
                doc.indexed_embedding_model = active_model

                if faiss_ok and fts_ok:
                    self._set_doc_status(doc, IndexingStatus.COMPLETED, "")
                elif faiss_ok or fts_ok:
                    self._set_doc_status(doc, IndexingStatus.PARTIALLY_FAILED, "; ".join(errors))
                else:
                    self._set_doc_status(doc, IndexingStatus.FAILED, "; ".join(errors))

                self.session.flush()
                if progress_cb:
                    progress_cb(100, f"{doc.indexing_status}: {len(chunks)} chunks.")
                logger.info(
                    "Indexed %d chunks for document %s (%s) — status=%s",
                    len(chunks),
                    document_id,
                    doc.title,
                    doc.indexing_status,
                )
                return len(chunks)
            except Exception as exc:
                self._set_doc_status(doc, IndexingStatus.FAILED, str(exc))
                self.session.flush()
                logger.exception("Indexing failed for document %s", document_id)
                raise

    def delete_document_index(self, document_id: str) -> None:
        """Cleanly remove chunks, vector metadata, FAISS entries, and FTS5 rows for a document."""
        with self._index_lock:
            self._cleanup_document_data(document_id)
            doc = self.session.get(Document, document_id)
            if doc:
                doc.indexing_status = IndexingStatus.NOT_INDEXED
                doc.indexed_content_hash = ""
                doc.indexed_embedding_model = ""
                doc.indexing_error = ""
            self.session.flush()
        logger.info("Deleted index records for document %s", document_id)

    def _cleanup_document_data(self, document_id: str) -> None:
        deleted_vids = self.metadata_mgr.remove_document(document_id)
        if deleted_vids:
            self.vector_store.remove_vectors(deleted_vids)
            self.vector_store.save(self.index_path)

        self.keyword_search.remove_document_chunks(document_id)
        self.session.execute(
            delete(DocumentChunk).where(DocumentChunk.document_id == document_id)
        )

    def rebuild_all_indices(
        self,
        progress_cb: Optional[Callable[[int, str], None]] = None,
        cancel_check: Optional[Callable[[], bool]] = None,
    ) -> Dict[str, Any]:
        """Rebuild FAISS and FTS5 indices from scratch for all documents."""
        with self._index_lock:
            docs = self.session.scalars(select(Document).order_by(Document.created_at)).all()
            total = len(docs)
            stats: Dict[str, Any] = {
                "documents_total": total,
                "documents_indexed": 0,
                "documents_skipped": 0,
                "documents_failed": 0,
                "chunks_indexed": 0,
                "cancelled": False,
            }

            self.vector_store.reset(
                model_name=self.embedding_service.get_provider_name(),
                embedding_version=EmbeddingService.VERSION,
            )
            self.keyword_search.clear_all()
            self.session.execute(delete(VectorMetadata))
            self.session.execute(delete(DocumentChunk))
            self.session.flush()

            for idx, doc in enumerate(docs):
                if cancel_check and cancel_check():
                    stats["cancelled"] = True
                    break
                if progress_cb:
                    pct = int((idx / max(1, total)) * 100)
                    progress_cb(pct, f"Indexing ({idx + 1}/{total}): {doc.title}")
                try:
                    c_count = self.index_document(doc.id, force=True)
                    if c_count > 0:
                        stats["documents_indexed"] += 1
                        stats["chunks_indexed"] += c_count
                    else:
                        stats["documents_skipped"] += 1
                except Exception as exc:
                    stats["documents_failed"] += 1
                    logger.warning("Failed to reindex document %s: %s", doc.id, exc)

            # Ensure empty index file is still saved cleanly if all docs had 0 chunks
            self.vector_store.save(self.index_path)

            if progress_cb and not stats["cancelled"]:
                progress_cb(100, f"Indexed {stats['chunks_indexed']} chunks across {stats['documents_indexed']} papers.")
            return stats

    def get_index_stats(self) -> Dict[str, Any]:
        """Return factual retrieval index health and coverage stats."""
        total_docs = self.session.scalar(select(func.count(Document.id))) or 0
        chunk_count = self.session.scalar(select(func.count(DocumentChunk.id))) or 0
        indexed_docs = (
            self.session.scalar(select(func.count(func.distinct(DocumentChunk.document_id)))) or 0
        )
        vec_meta_count = self.session.scalar(select(func.count(VectorMetadata.vector_id))) or 0
        emb_cache_count = self.session.scalar(select(func.count(EmbeddingRecord.id))) or 0
        fts_count = self.keyword_search.count()
        faiss_count = self.vector_store.count()

        return {
            "total_documents": int(total_docs),
            "indexed_documents": int(indexed_docs),
            "total_chunks": int(chunk_count),
            "faiss_vectors": int(faiss_count),
            "vector_metadata_rows": int(vec_meta_count),
            "fts5_rows": int(fts_count),
            "cached_embeddings": int(emb_cache_count),
            "embedding_model": self.embedding_service.get_provider_name(),
            "embedding_dimension": self.embedding_service.get_dimension(),
            "embedding_device": self.embedding_service.get_device(),
            "is_fallback_embedder": self.embedding_service.is_fallback,
            "index_path": str(self.index_path),
            "index_exists": self.index_path.exists(),
            "consistent": (faiss_count == chunk_count == fts_count == vec_meta_count),
        }
