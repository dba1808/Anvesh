from __future__ import annotations

import hashlib
import logging
import shutil
import sqlite3
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional

from sqlalchemy import select

from anvesh.app.config.settings import Settings
from anvesh.app.database.session import dispose_database, init_database, session_scope
from anvesh.app.models.collection import Collection, CollectionPaper
from anvesh.app.models.document import Document
from anvesh.app.models.document_page import DocumentBlock, DocumentPage
from anvesh.app.models.retrieval_models import ResearchCorpus, ResearchCorpusDocument
from anvesh.app.models.sync_models import SyncRecord, SyncState

logger = logging.getLogger(__name__)


@dataclass
class LegacyWorkspaceSummary:
    legacy_dir: Path
    db_path: Path
    document_count: int
    collection_count: int
    corpus_count: int
    total_file_bytes: int
    has_data: bool


@dataclass
class LegacyMigrationResult:
    migrated_documents: int = 0
    skipped_duplicates: int = 0
    migrated_collections: int = 0
    migrated_corpora: int = 0
    errors: List[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.errors is None:
            self.errors = []


class AccountDatabaseManager:
    """
    Manages physically isolated per-account local workspaces:
      <base_dir>/profiles/<USER_UUID>/{database,documents,extracted_text,index,embeddings,cache,thumbnails}

    Switching accounts disposes the previous SQLAlchemy engine and binds strictly
    to the target account's directory so zero SQLite, FAISS, FTS5, cache, or thumbnail
    data can leak across accounts.
    """

    def __init__(self, base_settings: Settings) -> None:
        self.base_settings = base_settings
        self.active_settings: Settings = base_settings
        self.active_user_id: Optional[str] = None
        self._cleanup_hooks: List[Callable[[], None]] = []

    def register_cleanup_hook(self, hook: Callable[[], None]) -> None:
        if hook not in self._cleanup_hooks:
            self._cleanup_hooks.append(hook)

    def _run_cleanup_hooks(self) -> None:
        for hook in list(self._cleanup_hooks):
            try:
                hook()
            except Exception as exc:
                logger.debug("Cleanup hook failed during account switch: %s", exc)

    def activate_account(self, user_id: str) -> Settings:
        """Switch active local workspace and database strictly to `user_id`."""
        self._run_cleanup_hooks()
        dispose_database()

        account_settings = self.base_settings.for_account(user_id)
        init_database(account_settings.database_url)
        self.active_settings = account_settings
        self.active_user_id = account_settings.active_user_id
        logger.info("Activated isolated local workspace for user_id=%s", self.active_user_id)
        return account_settings

    def deactivate_account(self, fallback_to_base: bool = False) -> Optional[Settings]:
        """Clear active account workspace on logout."""
        self._run_cleanup_hooks()
        dispose_database()
        self.active_user_id = None
        if fallback_to_base:
            init_database(self.base_settings.database_url)
            self.active_settings = self.base_settings
            return self.base_settings
        return None


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


class LegacyMigrationService:
    """
    Safely detects and (ONLY on explicit user confirmation) copies legacy single-user
    data from `<base_dir>/database/anvesh.sqlite3` into a specific account's isolated
    workspace. Never deletes legacy files and never auto-uploads to cloud.
    """

    def __init__(self, base_settings: Settings) -> None:
        self.base_dir = base_settings.base_workspace_dir or base_settings.workspace_dir
        self.legacy_db_path = self.base_dir / "database" / "anvesh.sqlite3"
        self.legacy_docs_dir = self.base_dir / "documents"
        self.legacy_text_dir = self.base_dir / "extracted_text"

    def inspect_legacy_data(self) -> LegacyWorkspaceSummary:
        if not self.legacy_db_path.exists():
            return LegacyWorkspaceSummary(
                legacy_dir=self.base_dir,
                db_path=self.legacy_db_path,
                document_count=0,
                collection_count=0,
                corpus_count=0,
                total_file_bytes=0,
                has_data=False,
            )
        doc_count = 0
        coll_count = 0
        corp_count = 0
        total_bytes = 0
        try:
            conn = sqlite3.connect(f"file:{self.legacy_db_path}?mode=ro", uri=True)
            cur = conn.cursor()
            tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "documents" in tables:
                doc_count = int(cur.execute("SELECT count(*) FROM documents").fetchone()[0])
                for (fp,) in cur.execute("SELECT file_path FROM documents").fetchall():
                    if fp and Path(fp).exists():
                        total_bytes += Path(fp).stat().st_size
            if "collections" in tables:
                coll_count = int(cur.execute("SELECT count(*) FROM collections").fetchone()[0])
            if "research_corpora" in tables:
                corp_count = int(cur.execute("SELECT count(*) FROM research_corpora").fetchone()[0])
            conn.close()
        except Exception as exc:
            logger.warning("Failed to inspect legacy workspace: %s", exc)

        return LegacyWorkspaceSummary(
            legacy_dir=self.base_dir,
            db_path=self.legacy_db_path,
            document_count=doc_count,
            collection_count=coll_count,
            corpus_count=corp_count,
            total_file_bytes=total_bytes,
            has_data=(doc_count > 0 or coll_count > 0 or corp_count > 0),
        )

    def migrate_to_active_account(self, account_settings: Settings, owner_id: str) -> LegacyMigrationResult:
        """
        Copy legacy documents, pages, blocks, collections, and corpora into the currently
        initialized isolated account database. Preserves original legacy data untouched.
        Marks migrated records as Local Only (never silently uploaded to cloud).
        """
        result = LegacyMigrationResult()
        if not self.legacy_db_path.exists():
            return result

        src_conn = sqlite3.connect(f"file:{self.legacy_db_path}?mode=ro", uri=True)
        src_conn.row_factory = sqlite3.Row
        try:
            cur = src_conn.cursor()
            tables = {r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if "documents" not in tables:
                return result

            migrated_doc_ids = set()
            legacy_docs = cur.execute("SELECT * FROM documents").fetchall()

            with session_scope() as session:
                existing_fps = {
                    fp for (fp,) in session.execute(select(Document.source_fingerprint)).all()
                }
                existing_ids = {
                    did for (did,) in session.execute(select(Document.id)).all()
                }

                for row in legacy_docs:
                    d = dict(row)
                    orig_fp = d.get("source_fingerprint") or ""
                    if orig_fp in existing_fps or d["id"] in existing_ids:
                        result.skipped_duplicates += 1
                        continue

                    try:
                        new_file_path = ""
                        src_file = Path(d["file_path"]) if d.get("file_path") else None
                        if src_file and src_file.exists():
                            dst_file = account_settings.documents_dir / src_file.name
                            shutil.copy2(src_file, dst_file)
                            # Verify integrity hash matches if available
                            if orig_fp and len(orig_fp) == 64:
                                copied_hash = _sha256_file(dst_file)
                                if copied_hash != orig_fp:
                                    dst_file.unlink(missing_ok=True)
                                    result.errors.append(f"Hash mismatch copying {src_file.name}; skipped.")
                                    continue
                            new_file_path = str(dst_file)

                        new_text_path = ""
                        src_text = Path(d["text_path"]) if d.get("text_path") else None
                        if src_text and src_text.exists():
                            dst_text = account_settings.extracted_text_dir / src_text.name
                            shutil.copy2(src_text, dst_text)
                            new_text_path = str(dst_text)

                        doc_obj = Document(
                            id=d["id"],
                            title=d.get("title") or "Untitled",
                            authors=d.get("authors") or "",
                            filename=d.get("filename") or "",
                            file_path=new_file_path,
                            text_path=new_text_path,
                            page_count=int(d.get("page_count") or 0),
                            file_size=int(d.get("file_size") or 0),
                            status=d.get("status") or "Ready",
                            source_fingerprint=orig_fp or str(uuid.uuid4()),
                            error_message=d.get("error_message") or "",
                            doi=d.get("doi") or "",
                            year=d.get("year"),
                            journal=d.get("journal") or "",
                            abstract=d.get("abstract") or "",
                            source=d.get("source") or "local",
                            source_url=d.get("source_url") or "",
                            research_area=d.get("research_area") or "",
                            concepts=d.get("concepts") or "",
                            cited_by_count=int(d.get("cited_by_count") or 0),
                            reading_status=d.get("reading_status") or "Unread",
                            priority=d.get("priority") or "Medium",
                            canonical_work_id=d.get("canonical_work_id") or d["id"],
                            version_label=d.get("version_label") or "Main",
                            document_version=d.get("document_version") or "v1",
                            indexing_status="Needs reindexing",
                        )
                        session.add(doc_obj)
                        session.add(SyncRecord(
                            id=str(uuid.uuid4()),
                            entity_type="document",
                            entity_id=doc_obj.id,
                            owner_id=owner_id,
                            content_hash=doc_obj.source_fingerprint,
                            sync_state=SyncState.LOCAL_ONLY,
                        ))
                        existing_fps.add(doc_obj.source_fingerprint)
                        existing_ids.add(doc_obj.id)
                        migrated_doc_ids.add(doc_obj.id)
                        result.migrated_documents += 1
                    except Exception as exc:
                        result.errors.append(f"Failed migrating '{d.get('title', d['id'])}': {exc}")

                # Copy pages & blocks for migrated docs so reader & reindexing work immediately
                if "document_pages" in tables and migrated_doc_ids:
                    for prow in cur.execute("SELECT * FROM document_pages").fetchall():
                        pd = dict(prow)
                        if pd.get("document_id") in migrated_doc_ids:
                            session.add(DocumentPage(
                                document_id=pd["document_id"],
                                page_number=int(pd.get("page_number") or 1),
                                text=pd.get("text") or "",
                                detected_images_count=int(pd.get("detected_images_count") or 0),
                                detected_tables_count=int(pd.get("detected_tables_count") or 0),
                                section_heading=pd.get("section_heading") or "",
                            ))

                if "document_blocks" in tables and migrated_doc_ids:
                    for brow in cur.execute("SELECT * FROM document_blocks").fetchall():
                        bd = dict(brow)
                        if bd.get("document_id") in migrated_doc_ids:
                            session.add(DocumentBlock(
                                document_id=bd["document_id"],
                                page_number=int(bd.get("page_number") or 1),
                                block_index=int(bd.get("block_index") or 0),
                                bbox_x0=float(bd.get("bbox_x0") or 0.0),
                                bbox_y0=float(bd.get("bbox_y0") or 0.0),
                                bbox_x1=float(bd.get("bbox_x1") or 0.0),
                                bbox_y1=float(bd.get("bbox_y1") or 0.0),
                                text=bd.get("text") or "",
                                block_type=bd.get("block_type") or "text",
                                section=bd.get("section") or "",
                                source_type=bd.get("source_type") or "pdf_block",
                            ))

                # Copy collections
                if "collections" in tables:
                    coll_id_map = {}
                    existing_colls = {c.name: c.id for c in session.scalars(select(Collection)).all()}
                    for crow in cur.execute("SELECT * FROM collections").fetchall():
                        cd = dict(crow)
                        if cd["name"] in existing_colls:
                            coll_id_map[cd["id"]] = existing_colls[cd["name"]]
                        else:
                            new_c = Collection(name=cd["name"], description=cd.get("description") or "", color=cd.get("color") or "#0F1E36")
                            session.add(new_c)
                            session.flush()
                            coll_id_map[cd["id"]] = new_c.id
                            result.migrated_collections += 1
                    if "collection_papers" in tables:
                        for cprow in cur.execute("SELECT * FROM collection_papers").fetchall():
                            cpd = dict(cprow)
                            if cpd.get("document_id") in migrated_doc_ids and cpd.get("collection_id") in coll_id_map:
                                session.add(CollectionPaper(collection_id=coll_id_map[cpd["collection_id"]], document_id=cpd["document_id"]))

                # Copy research corpora
                if "research_corpora" in tables:
                    existing_corps = {c.name: c.id for c in session.scalars(select(ResearchCorpus)).all()}
                    corp_id_map = {}
                    for rrow in cur.execute("SELECT * FROM research_corpora").fetchall():
                        rd = dict(rrow)
                        if rd["name"] in existing_corps:
                            corp_id_map[rd["id"]] = existing_corps[rd["name"]]
                        else:
                            new_r = ResearchCorpus(id=rd["id"], name=rd["name"], description=rd.get("description") or "")
                            session.add(new_r)
                            session.flush()
                            corp_id_map[rd["id"]] = new_r.id
                            result.migrated_corpora += 1
                    if "research_corpus_documents" in tables:
                        for rcdrow in cur.execute("SELECT * FROM research_corpus_documents").fetchall():
                            rcdd = dict(rcdrow)
                            if rcdd.get("document_id") in migrated_doc_ids and rcdd.get("corpus_id") in corp_id_map:
                                session.add(ResearchCorpusDocument(id=str(uuid.uuid4()), corpus_id=corp_id_map[rcdd["corpus_id"]], document_id=rcdd["document_id"]))
        finally:
            src_conn.close()

        return result
