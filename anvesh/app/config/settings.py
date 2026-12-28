from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv


PROJECT_ROOT = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class Settings:
    workspace_dir: Path
    documents_dir: Path
    extracted_text_dir: Path
    database_dir: Path
    logs_dir: Path
    cache_dir: Path
    database_url: str
    openalex_email: str
    crossref_mailto: str
    semantic_scholar_api_key: str
    openrouter_api_key: str
    openrouter_primary_model: str
    openrouter_fallback_models: str
    index_dir: Path
    embeddings_dir: Path
    embedding_model: str
    scopus_api_key: str
    scopus_inst_token: str
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    embedding_batch_size: int = 32
    chunk_target_tokens: int = 550
    chunk_overlap_tokens: int = 90
    rrf_k: int = 60
    # Phase 4.5: Supabase cloud configuration (publishable/anon key ONLY — never service_role)
    supabase_url: str = ""
    supabase_publishable_key: str = ""
    supabase_documents_bucket: str = "private-documents"
    base_workspace_dir: Optional[Path] = None
    active_user_id: Optional[str] = None
    thumbnails_dir: Optional[Path] = None

    @property
    def is_supabase_configured(self) -> bool:
        return bool(self.supabase_url.strip() and self.supabase_publishable_key.strip())

    @classmethod
    def load(cls, workspace_dir: Path | str | None = None) -> "Settings":
        load_dotenv(PROJECT_ROOT / ".env")
        raw = workspace_dir or os.getenv("ANVESH_WORKSPACE_DIR", str(PROJECT_ROOT / "data"))
        root = Path(raw).expanduser().resolve()
        documents_dir = root / "documents"
        extracted_text_dir = root / "extracted_text"
        database_dir = root / "database"
        logs_dir = root / "logs"
        cache_dir = root / "cache"
        index_dir = root / "index"
        embeddings_dir = root / "embeddings"
        thumbnails_dir = root / "thumbnails"

        for directory in (
            documents_dir,
            extracted_text_dir,
            database_dir,
            logs_dir,
            cache_dir,
            index_dir,
            embeddings_dir,
            thumbnails_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)

        database_url = f"sqlite:///{database_dir / 'anvesh.sqlite3'}"
        supabase_url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
        # Support both official SUPABASE_PUBLISHABLE_KEY and legacy SUPABASE_ANON_KEY env names
        supabase_key = (
            os.getenv("SUPABASE_PUBLISHABLE_KEY", "").strip()
            or os.getenv("SUPABASE_ANON_KEY", "").strip()
        )
        return cls(
            workspace_dir=root,
            documents_dir=documents_dir,
            extracted_text_dir=extracted_text_dir,
            database_dir=database_dir,
            logs_dir=logs_dir,
            cache_dir=cache_dir,
            index_dir=index_dir,
            embeddings_dir=embeddings_dir,
            thumbnails_dir=thumbnails_dir,
            base_workspace_dir=root,
            active_user_id=None,
            database_url=database_url,
            openalex_email=os.getenv("OPENALEX_EMAIL", ""),
            crossref_mailto=os.getenv("CROSSREF_MAILTO", ""),
            semantic_scholar_api_key=os.getenv("SEMANTIC_SCHOLAR_API_KEY", ""),
            openrouter_api_key=os.getenv("OPENROUTER_API_KEY", ""),
            openrouter_primary_model=os.getenv("OPENROUTER_PRIMARY_MODEL", os.getenv("OPENROUTER_MODEL", "google/gemini-2.0-flash-001")),
            openrouter_fallback_models=os.getenv("OPENROUTER_FALLBACK_MODELS", "meta-llama/llama-3.3-70b-instruct,anthropic/claude-3.5-haiku"),
            embedding_model=os.getenv("ANVESH_EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2"),
            scopus_api_key=os.getenv("SCOPUS_API_KEY", ""),
            scopus_inst_token=os.getenv("SCOPUS_INST_TOKEN", ""),
            reranker_model=os.getenv("ANVESH_RERANKER_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2"),
            embedding_batch_size=int(os.getenv("ANVESH_EMBEDDING_BATCH_SIZE", "32")),
            chunk_target_tokens=int(os.getenv("ANVESH_CHUNK_TARGET_TOKENS", "550")),
            chunk_overlap_tokens=int(os.getenv("ANVESH_CHUNK_OVERLAP_TOKENS", "90")),
            rrf_k=int(os.getenv("ANVESH_RRF_K", "60")),
            supabase_url=supabase_url,
            supabase_publishable_key=supabase_key,
            supabase_documents_bucket=os.getenv("SUPABASE_DOCUMENTS_BUCKET", "private-documents").strip() or "private-documents",
        )

    def for_account(self, user_id: str) -> "Settings":
        """
        Return a physically isolated Settings instance rooted at:
          <base_workspace_dir>/profiles/<safe_user_id>/
        Each account gets its own SQLite DB, documents, extracted text, FAISS index,
        FTS5 table, embedding cache, search cache, and thumbnails.
        """
        import re as _re
        safe_id = _re.sub(r"[^A-Za-z0-9_\-]", "", (user_id or "").strip())
        if not safe_id:
            raise ValueError("Invalid account user_id for workspace isolation.")
        base = self.base_workspace_dir or self.workspace_dir
        profile_root = (base / "profiles" / safe_id).resolve()
        # Prevent path escape
        profiles_parent = (base / "profiles").resolve()
        if not str(profile_root).startswith(str(profiles_parent)):
            raise ValueError("Account workspace path traversal rejected.")

        dirs = {
            "documents_dir": profile_root / "documents",
            "extracted_text_dir": profile_root / "extracted_text",
            "database_dir": profile_root / "database",
            "logs_dir": self.logs_dir,  # shared diagnostic log (never contains tokens/secrets)
            "cache_dir": profile_root / "cache",
            "index_dir": profile_root / "index",
            "embeddings_dir": profile_root / "embeddings",
            "thumbnails_dir": profile_root / "thumbnails",
        }
        for d in dirs.values():
            d.mkdir(parents=True, exist_ok=True)

        return Settings(
            workspace_dir=profile_root,
            database_url=f"sqlite:///{dirs['database_dir'] / 'anvesh.sqlite3'}",
            openalex_email=self.openalex_email,
            crossref_mailto=self.crossref_mailto,
            semantic_scholar_api_key=self.semantic_scholar_api_key,
            openrouter_api_key=self.openrouter_api_key,
            openrouter_primary_model=self.openrouter_primary_model,
            openrouter_fallback_models=self.openrouter_fallback_models,
            embedding_model=self.embedding_model,
            scopus_api_key=self.scopus_api_key,
            scopus_inst_token=self.scopus_inst_token,
            reranker_model=self.reranker_model,
            embedding_batch_size=self.embedding_batch_size,
            chunk_target_tokens=self.chunk_target_tokens,
            chunk_overlap_tokens=self.chunk_overlap_tokens,
            rrf_k=self.rrf_k,
            supabase_url=self.supabase_url,
            supabase_publishable_key=self.supabase_publishable_key,
            supabase_documents_bucket=self.supabase_documents_bucket,
            base_workspace_dir=base,
            active_user_id=safe_id,
            **dirs,
        )
