from __future__ import annotations

import hashlib
import logging
import os
import threading
import uuid
from abc import ABC, abstractmethod
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from anvesh.app.models.retrieval_models import EmbeddingRecord

logger = logging.getLogger(__name__)

# Process-wide thread-safe cache so SentenceTransformer weights are loaded ONCE per model
_MODEL_CACHE: Dict[str, Tuple[Any, int, str]] = {}
_MODEL_CACHE_LOCK = threading.Lock()


class EmbeddingProvider(ABC):
    """Abstract interface for pluggable dense embedding providers."""

    @abstractmethod
    def embed_text(self, text: str) -> List[float]:
        pass

    @abstractmethod
    def embed_batch(self, texts: List[str], batch_size: int = 32) -> List[List[float]]:
        pass

    @abstractmethod
    def get_model_name(self) -> str:
        pass

    @abstractmethod
    def get_dimension(self) -> int:
        pass

    @abstractmethod
    def is_available(self) -> bool:
        pass

    def get_model_revision(self) -> str:
        return ""

    def get_device(self) -> str:
        return "cpu"


class SentenceTransformerProvider(EmbeddingProvider):
    """
    Local embedding provider using sentence-transformers (default: all-MiniLM-L6-v2).
    Uses process-wide thread-safe caching, CPU compatibility, and optional CUDA acceleration.
    """

    def __init__(
        self,
        model_name: str = "sentence-transformers/all-MiniLM-L6-v2",
        batch_size: int = 32,
        device: Optional[str] = None,
        local_files_only: bool = False,
    ) -> None:
        self.model_name = model_name
        self.batch_size = max(1, int(batch_size))
        self._model = None
        self._dimension = 384
        self._revision = ""
        self._device = device or self._detect_device()
        self._available = False
        self._local_files_only = local_files_only
        self._encode_lock = threading.Lock()
        self._initialize()

    @staticmethod
    def _detect_device() -> str:
        try:
            import torch
            if torch.cuda.is_available():
                return "cuda"
        except Exception:
            pass
        return "cpu"

    def _initialize(self) -> None:
        cache_key = f"{self.model_name}@{self._device}"
        with _MODEL_CACHE_LOCK:
            if cache_key in _MODEL_CACHE:
                self._model, self._dimension, self._revision = _MODEL_CACHE[cache_key]
                self._available = True
                return

            try:
                from sentence_transformers import SentenceTransformer

                kwargs: Dict[str, Any] = {"device": self._device}
                if self._local_files_only:
                    kwargs["local_files_only"] = True

                try:
                    self._model = SentenceTransformer(self.model_name, **kwargs)
                except TypeError:
                    # Older sentence-transformers without local_files_only kwarg
                    kwargs.pop("local_files_only", None)
                    self._model = SentenceTransformer(self.model_name, **kwargs)

                if hasattr(self._model, "get_embedding_dimension"):
                    self._dimension = int(self._model.get_embedding_dimension())
                else:
                    self._dimension = int(self._model.get_sentence_embedding_dimension())
                self._revision = self._extract_revision(self._model)
                _MODEL_CACHE[cache_key] = (self._model, self._dimension, self._revision)
                self._available = True
                logger.info(
                    "SentenceTransformer loaded: %s (dim=%d, device=%s, rev=%s)",
                    self.model_name,
                    self._dimension,
                    self._device,
                    self._revision or "local",
                )
            except Exception as exc:
                logger.warning("Failed to initialize SentenceTransformer '%s': %s", self.model_name, exc)
                self._available = False

    @staticmethod
    def _extract_revision(model: Any) -> str:
        try:
            first_mod = model._first_module()
            cfg = getattr(getattr(first_mod, "auto_model", None), "config", None)
            commit = getattr(cfg, "_commit_hash", None)
            return str(commit)[:16] if commit else ""
        except Exception:
            return ""

    def embed_text(self, text: str) -> List[float]:
        if not self._available or self._model is None:
            raise RuntimeError(f"Embedding model '{self.model_name}' is not available.")
        with self._encode_lock:
            emb = self._model.encode(text, normalize_embeddings=True, show_progress_bar=False)
        return emb.tolist()

    def embed_batch(self, texts: List[str], batch_size: Optional[int] = None) -> List[List[float]]:
        if not self._available or self._model is None:
            raise RuntimeError(f"Embedding model '{self.model_name}' is not available.")
        if not texts:
            return []
        bs = batch_size or self.batch_size
        with self._encode_lock:
            embs = self._model.encode(
                texts, batch_size=bs, normalize_embeddings=True, show_progress_bar=False
            )
        return embs.tolist()

    def get_model_name(self) -> str:
        return self.model_name

    def get_dimension(self) -> int:
        return self._dimension

    def get_model_revision(self) -> str:
        return self._revision

    def get_device(self) -> str:
        return self._device

    def is_available(self) -> bool:
        return self._available


class HashingEmbeddingProvider(EmbeddingProvider):
    """Deterministic hash-based dense embedding fallback (zero dependency, zero network)."""

    def __init__(self, dimension: int = 384, model_name: str = "hashing-projection-v1") -> None:
        self.dimension = dimension
        self.model_name = model_name

    def _hash_vector(self, text: str) -> List[float]:
        words = text.lower().split()
        vec = np.zeros(self.dimension, dtype=np.float32)
        if not words:
            return vec.tolist()
        for w in words:
            idx = int(hashlib.md5(w.encode("utf-8")).hexdigest(), 16) % self.dimension
            val = ((int(hashlib.sha1(w.encode("utf-8")).hexdigest(), 16) % 1000) / 500.0) - 1.0
            vec[idx] += float(val)
        norm = np.linalg.norm(vec)
        if norm > 1e-6:
            vec /= norm
        return vec.tolist()

    def embed_text(self, text: str) -> List[float]:
        return self._hash_vector(text)

    def embed_batch(self, texts: List[str], batch_size: int = 32) -> List[List[float]]:
        return [self._hash_vector(t) for t in texts]

    def get_model_name(self) -> str:
        return self.model_name

    def get_dimension(self) -> int:
        return self.dimension

    def is_available(self) -> bool:
        return True


class EmbeddingService:
    """Orchestrates embedding generation with cached local providers and SQLite persistence."""

    VERSION = "v1"

    def __init__(
        self,
        provider: Optional[EmbeddingProvider] = None,
        model_name: Optional[str] = None,
        batch_size: int = 32,
    ) -> None:
        self.batch_size = max(1, int(batch_size))
        self.is_fallback = False

        if provider is not None:
            self.provider = provider
            self.is_fallback = isinstance(provider, HashingEmbeddingProvider)
            return

        provider_type = os.getenv("ANVESH_EMBEDDING_PROVIDER", "").lower()
        if provider_type == "hashing":
            self.provider = HashingEmbeddingProvider()
            self.is_fallback = True
            return

        model = model_name or os.getenv("ANVESH_EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
        try:
            st_provider = SentenceTransformerProvider(model, batch_size=self.batch_size)
            if st_provider.is_available():
                self.provider = st_provider
            else:
                logger.warning("SentenceTransformer unavailable. Using HashingEmbeddingProvider fallback.")
                self.provider = HashingEmbeddingProvider()
                self.is_fallback = True
        except Exception as exc:
            logger.warning("Embedding provider error (%s). Using HashingEmbeddingProvider fallback.", exc)
            self.provider = HashingEmbeddingProvider()
            self.is_fallback = True

    def get_provider_name(self) -> str:
        return self.provider.get_model_name()

    def get_dimension(self) -> int:
        return self.provider.get_dimension()

    def get_model_revision(self) -> str:
        return self.provider.get_model_revision()

    def get_device(self) -> str:
        return self.provider.get_device()

    def get_cached_embedding(
        self, session: Session, fingerprint: str
    ) -> Optional[List[float]]:
        """Look up cached embedding vector matching fingerprint, model, version, and dimension."""
        rec = session.scalars(
            select(EmbeddingRecord).where(
                EmbeddingRecord.fingerprint == fingerprint,
                EmbeddingRecord.embedding_model == self.provider.get_model_name(),
                EmbeddingRecord.embedding_version == self.VERSION,
            )
        ).first()

        if rec and rec.embedding_blob and rec.embedding_dimension == self.get_dimension():
            arr = np.frombuffer(rec.embedding_blob, dtype=np.float32)
            if len(arr) == self.get_dimension():
                return arr.tolist()
        return None

    def store_cached_embedding(
        self,
        session: Session,
        fingerprint: str,
        vector: List[float],
        document_id: Optional[str] = None,
    ) -> EmbeddingRecord:
        """Persist embedding vector safely (avoids duplicate constraint failures)."""
        existing = session.scalars(
            select(EmbeddingRecord).where(
                EmbeddingRecord.fingerprint == fingerprint,
                EmbeddingRecord.embedding_model == self.provider.get_model_name(),
                EmbeddingRecord.embedding_version == self.VERSION,
            )
        ).first()

        arr = np.array(vector, dtype=np.float32)
        blob = arr.tobytes()

        if existing is not None:
            existing.embedding_dimension = len(vector)
            existing.embedding_blob = blob
            existing.model_revision = self.get_model_revision()
            if document_id:
                existing.document_id = document_id
            return existing

        rec = EmbeddingRecord(
            id=str(uuid.uuid4()),
            fingerprint=fingerprint,
            embedding_model=self.provider.get_model_name(),
            embedding_dimension=len(vector),
            embedding_version=self.VERSION,
            model_revision=self.get_model_revision(),
            document_id=document_id,
            embedding_blob=blob,
        )
        session.add(rec)
        return rec

    def embed_chunk(
        self,
        session: Session,
        fingerprint: str,
        text: str,
        document_id: Optional[str] = None,
    ) -> List[float]:
        """Embed a single chunk, returning cached vector when compatible."""
        cached = self.get_cached_embedding(session, fingerprint)
        if cached is not None:
            return cached
        vec = self.provider.embed_text(text)
        self.store_cached_embedding(session, fingerprint, vec, document_id=document_id)
        return vec

    def embed_chunks_batch(
        self,
        session: Session,
        items: List[tuple[str, str]],
        document_id: Optional[str] = None,
        progress_cb: Optional[Callable[[int, int], None]] = None,
    ) -> List[List[float]]:
        """
        Embed a batch of (fingerprint, text) items, reusing compatible cached vectors
        and batching only missing texts.
        """
        results: List[Optional[List[float]]] = [None] * len(items)
        missing_indices: List[int] = []
        missing_texts: List[str] = []

        for i, (fp, text) in enumerate(items):
            cached = self.get_cached_embedding(session, fp)
            if cached is not None:
                results[i] = cached
            else:
                missing_indices.append(i)
                missing_texts.append(text)

        if missing_texts:
            logger.info(
                "Computing %d new embeddings (model=%s, batch_size=%d, device=%s)...",
                len(missing_texts),
                self.get_provider_name(),
                self.batch_size,
                self.get_device(),
            )
            computed: List[List[float]] = []
            for start in range(0, len(missing_texts), self.batch_size):
                sub = missing_texts[start : start + self.batch_size]
                computed.extend(self.provider.embed_batch(sub))
                if progress_cb:
                    progress_cb(min(start + self.batch_size, len(missing_texts)), len(missing_texts))

            for idx, vec in zip(missing_indices, computed):
                fp = items[idx][0]
                self.store_cached_embedding(session, fp, vec, document_id=document_id)
                results[idx] = vec

        return [r for r in results if r is not None]
