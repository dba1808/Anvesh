from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session, sessionmaker

from anvesh.app.database.base import Base

# Import all models so their tables are registered with Base.metadata
from anvesh.app.models.document import Document  # noqa: F401
from anvesh.app.models.author import Author, DocumentAuthor  # noqa: F401
from anvesh.app.models.document_page import DocumentPage, DocumentBlock  # noqa: F401
from anvesh.app.models.metadata_provenance import MetadataField, PaperIdentifier  # noqa: F401
from anvesh.app.models.paper_relationship import PaperRelationship  # noqa: F401
from anvesh.app.models.collection import Collection, CollectionPaper  # noqa: F401
from anvesh.app.models.research_trail import ResearchTrailEntry  # noqa: F401
from anvesh.app.models.search_cache import SearchCache  # noqa: F401
from anvesh.app.models.document_intelligence import (
    DocumentIntelligence,
    DetectedSection,
    DetectedFigure,
    DetectedTable,
    DetectedEquation,
    DetectedReference,
    PageAnalysis,
    AIEnrichment,
)  # noqa: F401
from anvesh.app.models.retrieval_models import (
    ResearchCorpus,
    ResearchCorpusDocument,
    DocumentChunk,
    VectorMetadata,
    EmbeddingRecord,
    QueryHistoryRecord,
)  # noqa: F401
from anvesh.app.models.rag_models import (
    RAGSession,
    RAGMessage,
    RAGSourcePacket,
    AnswerClaim,
)  # noqa: F401
from anvesh.app.models.gap_analysis_models import (
    GapAnalysisSession,
    GapCorpusPaper,
    GapEvidence,
    GapRecord,
    GapReport,
)  # noqa: F401
from anvesh.app.models.project_models import (
    ResearchProject,
    ProjectInput,
    ProjectReference,
    ProjectCorpusPaper,
    PaperEvidenceItem,
    ResearchTimelineNode,
    ResearchEvidenceMatrix,
    ResearchGapRecord,
    LiteratureReviewDraft,
    ProjectExportRecord,
)  # noqa: F401
from anvesh.app.models.sync_models import (
    SyncRecord,
    SyncJob,
    SyncPreference,
    ResearchNote,
    DocumentAnnotation,
    DocumentBookmark,
)  # noqa: F401

logger = logging.getLogger(__name__)

_engine = None
_SessionLocal: sessionmaker[Session] | None = None


def _run_sqlite_migrations(engine) -> None:
    """Safely migrate existing SQLite database tables to include new columns and virtual tables."""
    try:
        with engine.connect() as conn:
            # Check documents table columns
            cursor = conn.execute(text("PRAGMA table_info(documents)"))
            existing_columns = {row[1] for row in cursor.fetchall()}

            if existing_columns:
                columns_to_add = [
                    ("reading_status", "VARCHAR(32) DEFAULT 'Unread' NOT NULL"),
                    ("priority", "VARCHAR(16) DEFAULT 'Medium' NOT NULL"),
                    ("canonical_work_id", "VARCHAR(64) DEFAULT '' NOT NULL"),
                    ("version_label", "VARCHAR(64) DEFAULT 'Main' NOT NULL"),
                    ("work_id", "VARCHAR(64) DEFAULT '' NOT NULL"),
                    ("document_version", "VARCHAR(32) DEFAULT 'v1' NOT NULL"),
                    ("source_identifier", "VARCHAR(256) DEFAULT '' NOT NULL"),
                    ("parent_document_id", "VARCHAR(36)"),
                    ("detected_images_count", "INTEGER DEFAULT 0 NOT NULL"),
                    ("detected_tables_count", "INTEGER DEFAULT 0 NOT NULL"),
                    ("has_references_section", "INTEGER DEFAULT 0 NOT NULL"),
                    ("format_support_status", "VARCHAR(64) DEFAULT 'Fully supported' NOT NULL"),
                    ("doi", "VARCHAR(256) DEFAULT '' NOT NULL"),
                    ("year", "INTEGER"),
                    ("journal", "VARCHAR(512) DEFAULT '' NOT NULL"),
                    ("abstract", "TEXT DEFAULT '' NOT NULL"),
                    ("source", "VARCHAR(64) DEFAULT 'local' NOT NULL"),
                    ("source_url", "TEXT DEFAULT '' NOT NULL"),
                    ("research_area", "VARCHAR(256) DEFAULT '' NOT NULL"),
                    ("concepts", "TEXT DEFAULT '' NOT NULL"),
                    ("cited_by_count", "INTEGER DEFAULT 0 NOT NULL"),
                    # Phase 4 indexing metadata
                    ("indexing_status", "VARCHAR(32) DEFAULT 'Not indexed' NOT NULL"),
                    ("indexed_content_hash", "VARCHAR(64) DEFAULT '' NOT NULL"),
                    ("indexed_embedding_model", "VARCHAR(128) DEFAULT '' NOT NULL"),
                    ("indexing_error", "TEXT DEFAULT '' NOT NULL"),
                    ("last_indexed_at", "DATETIME"),
                ]

                for col_name, col_def in columns_to_add:
                    if col_name not in existing_columns:
                        logger.info("Migrating table 'documents': adding column '%s'", col_name)
                        conn.execute(text(f"ALTER TABLE documents ADD COLUMN {col_name} {col_def}"))

            # Migrate document_chunks table (non-destructive)
            chunk_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(document_chunks)")).fetchall()}
            if chunk_cols:
                chunk_additions = [
                    ("chunk_index", "INTEGER DEFAULT 0 NOT NULL"),
                    ("document_version", "VARCHAR(32) DEFAULT 'v1' NOT NULL"),
                    ("char_start", "INTEGER"),
                    ("char_end", "INTEGER"),
                    ("parent_chunk_id", "VARCHAR(36)"),
                    ("extraction_metadata_json", "TEXT DEFAULT '{}' NOT NULL"),
                ]
                for col_name, col_def in chunk_additions:
                    if col_name not in chunk_cols:
                        logger.info("Migrating table 'document_chunks': adding column '%s'", col_name)
                        conn.execute(text(f"ALTER TABLE document_chunks ADD COLUMN {col_name} {col_def}"))

            # Migrate embedding_records table (non-destructive)
            emb_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(embedding_records)")).fetchall()}
            if emb_cols:
                emb_additions = [
                    ("model_revision", "VARCHAR(64) DEFAULT '' NOT NULL"),
                    ("document_id", "VARCHAR(36)"),
                ]
                for col_name, col_def in emb_additions:
                    if col_name not in emb_cols:
                        logger.info("Migrating table 'embedding_records': adding column '%s'", col_name)
                        conn.execute(text(f"ALTER TABLE embedding_records ADD COLUMN {col_name} {col_def}"))

            # Helpful non-destructive index for corpus lookup
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS idx_corpus_docs_lookup ON research_corpus_documents (corpus_id, document_id)"
            ))

            # Create FTS5 virtual table for keyword search
            conn.execute(text("""
                CREATE VIRTUAL TABLE IF NOT EXISTS chunk_fts USING fts5(
                    chunk_id UNINDEXED,
                    document_id UNINDEXED,
                    section_path,
                    source_type,
                    text,
                    tokenize='porter unicode61'
                );
            """))
            conn.commit()
    except Exception as exc:
        logger.warning("SQLite migration check encountered: %s", exc)


def init_database(database_url: str) -> None:
    global _engine, _SessionLocal
    if _engine is not None:
        try:
            _engine.dispose()
        except Exception:
            pass
    _engine = create_engine(database_url, connect_args={"check_same_thread": False})
    _SessionLocal = sessionmaker(bind=_engine, autoflush=False, autocommit=False, expire_on_commit=False)
    Base.metadata.create_all(bind=_engine)
    _run_sqlite_migrations(_engine)


def dispose_database() -> None:
    """Dispose active SQLAlchemy engine cleanly (used on logout / account switch)."""
    global _engine, _SessionLocal
    if _engine is not None:
        try:
            _engine.dispose()
        except Exception:
            pass
    _engine = None
    _SessionLocal = None


def get_session() -> Session:
    if _SessionLocal is None:
        raise RuntimeError("Database has not been initialized.")
    return _SessionLocal()


@contextmanager
def session_scope() -> Iterator[Session]:
    session = get_session()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


__all__ = ["init_database", "dispose_database", "get_session", "session_scope"]
