from __future__ import annotations

import json
import logging
import os
import threading
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from anvesh.app.models.retrieval_models import ResearchCorpusDocument, VectorMetadata

logger = logging.getLogger(__name__)


class VectorMetadataManager:
    """Manages relational metadata filtering and mappings between FAISS vector IDs and document entities."""

    def __init__(self, session: Session) -> None:
        self.session = session

    def register_vector(
        self,
        vector_id: int,
        chunk_id: str,
        document_id: str,
        corpus_id: Optional[str] = None,
        section_id: Optional[str] = None,
        source_type: str = "paragraph",
        embedding_model: str = "default",
        embedding_version: str = "v1",
    ) -> VectorMetadata:
        self.session.execute(
            delete(VectorMetadata).where(
                (VectorMetadata.vector_id == vector_id) | (VectorMetadata.chunk_id == chunk_id)
            )
        )
        meta = VectorMetadata(
            vector_id=vector_id,
            chunk_id=chunk_id,
            document_id=document_id,
            corpus_id=corpus_id,
            section_id=section_id,
            source_type=source_type,
            embedding_model=embedding_model,
            embedding_version=embedding_version,
        )
        self.session.add(meta)
        return meta

    def get_metadata_for_vector_ids(self, vector_ids: List[int]) -> Dict[int, VectorMetadata]:
        if not vector_ids:
            return {}
        rows = self.session.scalars(
            select(VectorMetadata).where(VectorMetadata.vector_id.in_(vector_ids))
        ).all()
        return {r.vector_id: r for r in rows}

    def resolve_corpus_document_ids(self, corpus_id: str) -> List[str]:
        """Resolve all document IDs currently belonging to the given ResearchCorpus."""
        if not corpus_id:
            return []
        return list(
            self.session.scalars(
                select(ResearchCorpusDocument.document_id).where(
                    ResearchCorpusDocument.corpus_id == corpus_id
                )
            ).all()
        )

    def filter_vector_ids(
        self,
        candidate_vector_ids: List[int],
        scope_type: str = "all",
        document_ids: Optional[List[str]] = None,
        corpus_id: Optional[str] = None,
        source_types: Optional[List[str]] = None,
        embedding_model: Optional[str] = None,
    ) -> List[int]:
        """
        Strictly filters candidate vector IDs using relational metadata.
        NEVER widens scope silently when a corpus or selected document list is empty.
        """
        if not candidate_vector_ids:
            return []

        allowed_doc_ids: Optional[List[str]] = None
        if scope_type in ("current_paper", "selected_papers"):
            if not document_ids:
                return []
            allowed_doc_ids = list(document_ids)
        elif scope_type == "corpus":
            if not corpus_id:
                return []
            allowed_doc_ids = self.resolve_corpus_document_ids(corpus_id)
            if not allowed_doc_ids:
                return []

        query = select(VectorMetadata.vector_id).where(
            VectorMetadata.vector_id.in_(candidate_vector_ids)
        )
        if allowed_doc_ids is not None:
            query = query.where(VectorMetadata.document_id.in_(allowed_doc_ids))
        if source_types:
            query = query.where(VectorMetadata.source_type.in_(source_types))
        if embedding_model:
            query = query.where(VectorMetadata.embedding_model == embedding_model)

        allowed_set = set(self.session.scalars(query).all())
        return [vid for vid in candidate_vector_ids if vid in allowed_set]

    def remove_document(self, document_id: str) -> List[int]:
        rows = self.session.scalars(
            select(VectorMetadata.vector_id).where(VectorMetadata.document_id == document_id)
        ).all()
        vector_ids = list(rows)
        if vector_ids:
            self.session.execute(
                delete(VectorMetadata).where(VectorMetadata.document_id == document_id)
            )
        return vector_ids


class VectorStore(ABC):
    """Abstract vector index interface."""

    @abstractmethod
    def add_vectors(self, vectors: np.ndarray, ids: List[int]) -> None:
        pass

    @abstractmethod
    def search(self, query_vector: np.ndarray, top_k: int = 50) -> Tuple[List[int], List[float]]:
        pass

    @abstractmethod
    def remove_vectors(self, ids: List[int]) -> None:
        pass

    @abstractmethod
    def save(self, path: Path) -> None:
        pass

    @abstractmethod
    def load(self, path: Path) -> bool:
        pass

    @abstractmethod
    def count(self) -> int:
        pass


class FaissVectorStore(VectorStore):
    """
    Thread-safe persistent FAISS vector store using exact cosine search (IndexFlatIP + IndexIDMap2).

    Features:
    - Atomic persistence (write temp file -> os.replace) to prevent corruption on crash
    - Sidecar JSON metadata recording dimension, model name, embedding version, and vector count
    - Duplicate ID prevention before insertion
    - Graceful recovery from missing or corrupted index files
    """

    def __init__(
        self,
        dimension: int = 384,
        model_name: str = "",
        embedding_version: str = "v1",
    ) -> None:
        self.dimension = int(dimension)
        self.model_name = model_name
        self.embedding_version = embedding_version
        self._lock = threading.RLock()
        self._index = None
        self._np_vectors: Dict[int, np.ndarray] = {}
        self.last_load_error: str = ""
        self._initialize_index()

    def _initialize_index(self) -> None:
        try:
            import faiss
            base_index = faiss.IndexFlatIP(self.dimension)
            self._index = faiss.IndexIDMap2(base_index)
            logger.debug("Initialized FAISS IndexIDMap2 (dim=%d)", self.dimension)
        except Exception as exc:
            logger.warning("FAISS initialization failed: %s. Using NumPy in-memory fallback.", exc)
            self._index = None
            self._np_vectors = {}

    @staticmethod
    def _meta_path(index_path: Path) -> Path:
        return index_path.with_suffix(index_path.suffix + ".meta.json")

    def reset(self, model_name: Optional[str] = None, embedding_version: Optional[str] = None) -> None:
        with self._lock:
            if model_name is not None:
                self.model_name = model_name
            if embedding_version is not None:
                self.embedding_version = embedding_version
            self._np_vectors.clear()
            self._initialize_index()

    def add_vectors(self, vectors: np.ndarray, ids: List[int]) -> None:
        if len(ids) == 0:
            return
        with self._lock:
            arr = np.ascontiguousarray(vectors, dtype=np.float32)
            if arr.ndim == 1:
                arr = arr.reshape(1, -1)
            if arr.shape[1] != self.dimension:
                raise ValueError(
                    f"Vector dimension mismatch: expected {self.dimension}, got {arr.shape[1]}"
                )
            norms = np.linalg.norm(arr, axis=1, keepdims=True)
            norms[norms == 0] = 1.0
            arr = arr / norms

            # Prevent duplicate IDs in IndexIDMap2
            self.remove_vectors(ids)

            if self._index is not None:
                id_arr = np.array(ids, dtype=np.int64)
                self._index.add_with_ids(arr, id_arr)
            else:
                for vid, vec in zip(ids, arr):
                    self._np_vectors[int(vid)] = vec

    def search(self, query_vector: np.ndarray, top_k: int = 50) -> Tuple[List[int], List[float]]:
        with self._lock:
            total = self.count()
            if total == 0:
                return [], []

            query = np.ascontiguousarray(query_vector, dtype=np.float32).reshape(1, -1)
            if query.shape[1] != self.dimension:
                raise ValueError(
                    f"Query dimension mismatch: expected {self.dimension}, got {query.shape[1]}"
                )
            norm = np.linalg.norm(query)
            if norm > 0:
                query = query / norm

            k = min(max(1, int(top_k)), total)

            if self._index is not None:
                distances, indices = self._index.search(query, k)
                ret_ids = [int(idx) for idx in indices[0] if idx >= 0]
                ret_scores = [float(dist) for dist, idx in zip(distances[0], indices[0]) if idx >= 0]
                return ret_ids, ret_scores

            vids = list(self._np_vectors.keys())
            matrix = np.array([self._np_vectors[vid] for vid in vids], dtype=np.float32)
            sims = np.dot(matrix, query.T).flatten()
            sorted_indices = np.argsort(-sims)[:k]
            return [vids[i] for i in sorted_indices], [float(sims[i]) for i in sorted_indices]

    def remove_vectors(self, ids: List[int]) -> None:
        if not ids:
            return
        with self._lock:
            if self._index is not None:
                if self._index.ntotal == 0:
                    return
                import faiss
                id_arr = np.array(ids, dtype=np.int64)
                self._index.remove_ids(faiss.IDSelectorArray(len(id_arr), faiss.swig_ptr(id_arr)))
            else:
                for vid in ids:
                    self._np_vectors.pop(int(vid), None)

    def save(self, path: Path) -> None:
        """Atomically persist FAISS index and sidecar metadata JSON."""
        with self._lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            if self._index is not None:
                import faiss
                tmp_path = path.with_suffix(path.suffix + ".tmp")
                faiss.write_index(self._index, str(tmp_path))
                os.replace(str(tmp_path), str(path))

                meta_tmp = self._meta_path(path).with_suffix(".json.tmp")
                meta_payload = {
                    "dimension": self.dimension,
                    "model_name": self.model_name,
                    "embedding_version": self.embedding_version,
                    "count": int(self._index.ntotal),
                }
                meta_tmp.write_text(json.dumps(meta_payload, indent=2), encoding="utf-8")
                os.replace(str(meta_tmp), str(self._meta_path(path)))
                logger.info("Atomically saved FAISS index to %s (count=%d)", path, self.count())

    def load(self, path: Path) -> bool:
        """Load FAISS index safely with dimension, model, and corruption checks."""
        with self._lock:
            self.last_load_error = ""
            if not path.exists():
                return False

            meta_path = self._meta_path(path)
            if meta_path.exists():
                try:
                    meta = json.loads(meta_path.read_text(encoding="utf-8"))
                    stored_model = meta.get("model_name", "")
                    if self.model_name and stored_model and stored_model != self.model_name:
                        self.last_load_error = (
                            f"Embedding model mismatch (stored='{stored_model}', requested='{self.model_name}')"
                        )
                        logger.warning("%s. Resetting vector store for safe reindexing.", self.last_load_error)
                        self._initialize_index()
                        return False
                except Exception as exc:
                    logger.warning("Could not parse FAISS metadata sidecar %s: %s", meta_path, exc)

            try:
                if self._index is not None:
                    import faiss
                    loaded = faiss.read_index(str(path))
                    if loaded.d != self.dimension:
                        self.last_load_error = (
                            f"FAISS dimension mismatch (stored={loaded.d}, requested={self.dimension})"
                        )
                        logger.warning("%s. Resetting index.", self.last_load_error)
                        self._initialize_index()
                        return False
                    self._index = loaded
                    logger.info("Loaded FAISS index from %s (count=%d, dim=%d)", path, self.count(), self.dimension)
                    return True
            except Exception as exc:
                self.last_load_error = f"Corrupted or unreadable FAISS index: {exc}"
                logger.warning("Failed to load FAISS index from %s: %s", path, exc)
                self._initialize_index()
            return False

    def count(self) -> int:
        with self._lock:
            if self._index is not None:
                return int(self._index.ntotal)
            return len(self._np_vectors)

    def read_metadata(self, path: Path) -> Dict[str, Any]:
        meta_path = self._meta_path(path)
        if not meta_path.exists():
            return {}
        try:
            return json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            return {}
