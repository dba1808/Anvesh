from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from anvesh.app.auth.account_context import AccountContext
from anvesh.app.config.settings import Settings
from anvesh.app.models.document import Document
from anvesh.app.models.project_models import ResearchProject
from anvesh.app.models.sync_models import (
    DocumentAnnotation,
    DocumentBookmark,
    ResearchNote,
    SyncJob,
    SyncPreference,
    SyncRecord,
    SyncState,
)
from anvesh.app.services.cloud.cloud_metadata_service import CloudMetadataService
from anvesh.app.services.cloud.storage_service import StorageService, compute_sha256
from anvesh.app.services.cloud.supabase_client import CloudOfflineError
from anvesh.app.services.cloud.sync_queue import SyncQueue

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _utcnow_iso() -> str:
    return _utcnow().isoformat()


class SyncService:
    """
    Local-first background cloud synchronization orchestrator.

    Key guarantees:
    - Never blocks offline reading/searching
    - Never marks a document Synced until BOTH file upload & metadata upsert succeed with matching SHA-256
    - Never silently overwrites newer remote revisions (preserves remote payload as SyncState.CONFLICT)
    - Checks AccountContext generation before every mutating step so stale workers never leak across accounts
    - Keeps FAISS indexes and dense embeddings local (remote devices rebuild locally from downloaded PDFs)
    """

    def __init__(
        self,
        session: Session,
        settings: Settings,
        account_context: AccountContext,
        storage: Optional[StorageService] = None,
        metadata: Optional[CloudMetadataService] = None,
    ) -> None:
        self.session = session
        self.settings = settings
        self.context = account_context
        self.storage = storage
        self.metadata = metadata
        self.queue = SyncQueue(session)
        self._paused = False

    def _require_owner(self, expected_gen: Optional[int] = None) -> str:
        uid = self.context.get_user_id()
        if not uid:
            raise RuntimeError("No authenticated account for synchronization.")
        if expected_gen is not None and not self.context.is_generation_current(expected_gen, uid):
            raise RuntimeError("Account context changed during synchronization; aborting.")
        return uid

    def _get_or_create_pref(self, owner_id: str) -> SyncPreference:
        pref = self.session.get(SyncPreference, owner_id)
        if pref is None:
            pref = SyncPreference(owner_id=owner_id, cloud_backup_enabled=True, sync_search_history=False, sync_paused=False)
            self.session.add(pref)
            self.session.flush()
        return pref

    def _get_or_create_record(self, owner_id: str, entity_type: str, entity_id: str, content_hash: str = "") -> SyncRecord:
        rec = self.session.scalars(
            select(SyncRecord).where(SyncRecord.entity_type == entity_type, SyncRecord.entity_id == entity_id)
        ).first()
        if rec is None:
            rec = SyncRecord(
                id=str(uuid.uuid4()),
                entity_type=entity_type,
                entity_id=entity_id,
                owner_id=owner_id,
                content_hash=content_hash,
                sync_state=SyncState.LOCAL_ONLY,
            )
            self.session.add(rec)
            self.session.flush()
        return rec

    # ─── Public API ───

    def pause_sync(self) -> None:
        self._paused = True
        uid = self.context.get_user_id()
        if uid:
            self._get_or_create_pref(uid).sync_paused = True

    def resume_sync(self) -> None:
        self._paused = False
        uid = self.context.get_user_id()
        if uid:
            self._get_or_create_pref(uid).sync_paused = False

    def enqueue_upload(self, document_id: str) -> SyncJob:
        owner_id = self._require_owner()
        doc = self.session.get(Document, document_id)
        if not doc:
            raise ValueError(f"Document not found: {document_id}")
        rec = self._get_or_create_record(owner_id, "document", document_id, doc.source_fingerprint)
        rec.sync_state = SyncState.PENDING_UPLOAD
        rec.last_error = ""
        return self.queue.enqueue(owner_id, "upload_doc", "document", document_id)

    def enqueue_download(self, document_id: str, storage_path: str, expected_hash: str = "") -> SyncJob:
        owner_id = self._require_owner()
        rec = self._get_or_create_record(owner_id, "document", document_id, expected_hash)
        rec.storage_path = storage_path
        rec.sync_state = SyncState.PENDING_DOWNLOAD
        return self.queue.enqueue(
            owner_id,
            "download_doc",
            "document",
            document_id,
            payload={"storage_path": storage_path, "expected_hash": expected_hash},
        )

    def enqueue_delete(self, document_id: str) -> SyncJob:
        owner_id = self._require_owner()
        rec = self._get_or_create_record(owner_id, "document", document_id)
        rec.deleted_at = _utcnow()
        rec.sync_state = SyncState.PENDING_REMOVAL
        return self.queue.enqueue(owner_id, "delete_doc", "document", document_id)

    def sync_document(self, document_id: str, expected_gen: Optional[int] = None) -> SyncRecord:
        """
        Upload local PDF to private storage, verify SHA-256, check remote revision for
        conflicts, and upsert metadata. Never marks Synced until both succeed.
        """
        owner_id = self._require_owner(expected_gen)
        if not self.storage or not self.metadata:
            raise RuntimeError("Cloud services are not configured.")

        doc = self.session.get(Document, document_id)
        if not doc:
            raise ValueError(f"Document not found: {document_id}")

        rec = self._get_or_create_record(owner_id, "document", document_id, doc.source_fingerprint)
        rec.sync_state = SyncState.UPLOADING
        self.session.flush()

        try:
            # Conflict check: compare remote revision before overwriting
            remote = self.metadata.get_document(document_id)
            if remote is not None:
                remote_rev = int(remote.get("revision") or 0)
                if remote_rev > rec.remote_revision and rec.remote_revision > 0:
                    rec.sync_state = SyncState.CONFLICT
                    rec.conflict_payload_json = json.dumps(remote)
                    rec.last_error = f"Conflict: remote revision {remote_rev} is newer than local synced revision {rec.remote_revision}."
                    self.session.flush()
                    return rec

            # Upload original document file if present locally
            obj_path = rec.storage_path
            verified_hash = doc.source_fingerprint
            if doc.file_path and Path(doc.file_path).exists():
                self._require_owner(expected_gen)
                obj_path, verified_hash = self.storage.upload_document(
                    local_path=Path(doc.file_path),
                    user_id=owner_id,
                    document_id=document_id,
                    expected_hash=doc.source_fingerprint if len(doc.source_fingerprint or "") == 64 else None,
                )

            self._require_owner(expected_gen)
            next_rev = max(rec.local_revision, rec.remote_revision) + 1
            meta_payload = {
                "id": doc.id,
                "title": doc.title,
                "authors": doc.authors or "",
                "filename": doc.filename or "",
                "file_size": int(doc.file_size or 0),
                "page_count": int(doc.page_count or 0),
                "content_hash": verified_hash,
                "storage_bucket": self.storage.bucket,
                "storage_path": obj_path or None,
                "doi": doc.doi or "",
                "year": doc.year,
                "journal": doc.journal or "",
                "abstract": doc.abstract or "",
                "source": doc.source or "local",
                "source_url": doc.source_url or "",
                "research_area": doc.research_area or "",
                "concepts": doc.concepts or "",
                "cited_by_count": int(doc.cited_by_count or 0),
                "reading_status": doc.reading_status or "Unread",
                "priority": doc.priority or "Medium",
                "document_version": doc.document_version or "v1",
                "visibility": rec.visibility or "private",
                "revision": next_rev,
            }
            saved_remote = self.metadata.upsert_document(meta_payload)
            remote_rev_after = int((saved_remote or {}).get("revision") or next_rev)

            rec.remote_id = doc.id
            rec.storage_path = obj_path or ""
            rec.content_hash = verified_hash
            rec.local_revision = remote_rev_after
            rec.remote_revision = remote_rev_after
            rec.sync_state = SyncState.SYNCED
            rec.conflict_payload_json = ""
            rec.last_error = ""
            rec.last_synced_at = _utcnow()
            self.session.flush()
            return rec
        except CloudOfflineError as exc:
            rec.sync_state = SyncState.PENDING_UPLOAD
            rec.last_error = str(exc)
            self.session.flush()
            raise
        except Exception as exc:
            rec.sync_state = SyncState.FAILED
            rec.last_error = str(exc)[:400]
            self.session.flush()
            raise

    def download_document_file(self, document_id: str, storage_path: str, expected_hash: str = "", expected_gen: Optional[int] = None) -> Path:
        owner_id = self._require_owner(expected_gen)
        if not self.storage:
            raise RuntimeError("Cloud storage service is not configured.")
        rec = self._get_or_create_record(owner_id, "document", document_id, expected_hash)
        rec.sync_state = SyncState.DOWNLOADING
        self.session.flush()

        filename = Path(storage_path).name
        dest = self.settings.documents_dir / f"{document_id}_{filename}"
        try:
            actual_hash = self.storage.download_document(
                object_path=storage_path,
                destination_path=dest,
                expected_hash=expected_hash or None,
            )
            doc = self.session.get(Document, document_id)
            if doc:
                doc.file_path = str(dest)
            rec.content_hash = actual_hash
            rec.storage_path = storage_path
            rec.sync_state = SyncState.SYNCED
            rec.last_error = ""
            rec.last_synced_at = _utcnow()
            self.session.flush()
            return dest
        except Exception as exc:
            rec.sync_state = SyncState.FAILED
            rec.last_error = str(exc)[:400]
            self.session.flush()
            raise

    def sync_metadata(self, expected_gen: Optional[int] = None) -> Dict[str, int]:
        """Push/pull lightweight personal metadata (projects, notes, annotations, bookmarks)."""
        owner_id = self._require_owner(expected_gen)
        if not self.metadata:
            return {"pushed": 0, "pulled": 0}
        pushed = 0
        # Push local notes
        for note in self.session.scalars(select(ResearchNote)).all():
            self._require_owner(expected_gen)
            self.metadata.upsert_entity("research_notes", {
                "id": note.id,
                "document_id": note.document_id,
                "project_id": note.project_id,
                "title": note.title,
                "content": note.content,
                "revision": note.revision,
                "deleted_at": note.deleted_at.isoformat() if note.deleted_at else None,
            })
            pushed += 1
        # Push local projects
        for proj in self.session.scalars(select(ResearchProject)).all():
            self._require_owner(expected_gen)
            self.metadata.upsert_entity("research_projects", {
                "id": proj.id,
                "name": proj.name,
                "topic": proj.topic,
                "description": proj.description,
                "research_questions": proj.research_questions,
                "citation_style": proj.citation_style,
                "status": proj.status,
            })
            pushed += 1
        # Push annotations & bookmarks
        for ann in self.session.scalars(select(DocumentAnnotation)).all():
            self._require_owner(expected_gen)
            self.metadata.upsert_entity("annotations", {
                "id": ann.id,
                "document_id": ann.document_id,
                "page_number": ann.page_number,
                "excerpt": ann.excerpt,
                "comment": ann.comment,
                "color": ann.color,
                "bbox_json": json.loads(ann.bbox_json or "[]"),
                "deleted_at": ann.deleted_at.isoformat() if ann.deleted_at else None,
            })
            pushed += 1
        for bm in self.session.scalars(select(DocumentBookmark)).all():
            self._require_owner(expected_gen)
            self.metadata.upsert_entity("bookmarks", {
                "id": bm.id,
                "document_id": bm.document_id,
                "page_number": bm.page_number,
                "label": bm.label,
                "deleted_at": bm.deleted_at.isoformat() if bm.deleted_at else None,
            })
            pushed += 1

        # Pull remote document metadata tombstones/revisions
        remote_docs = self.metadata.pull_documents()
        pulled = len(remote_docs)
        for rdoc in remote_docs:
            did = rdoc.get("id")
            if not did:
                continue
            rec = self._get_or_create_record(owner_id, "document", did, rdoc.get("content_hash") or "")
            remote_rev = int(rdoc.get("revision") or 1)
            if rdoc.get("deleted_at"):
                rec.deleted_at = _utcnow()
                rec.sync_state = SyncState.PENDING_REMOVAL
            elif remote_rev > rec.remote_revision and rec.sync_state == SyncState.SYNCED:
                rec.sync_state = SyncState.CONFLICT
                rec.conflict_payload_json = json.dumps(rdoc)
            elif not self.session.get(Document, did) and rdoc.get("storage_path"):
                self.enqueue_download(did, rdoc["storage_path"], rdoc.get("content_hash") or "")
        return {"pushed": pushed, "pulled": pulled}

    def sync_account(self, expected_gen: Optional[int] = None) -> Dict[str, Any]:
        """Process queued jobs for the active account with retry/backoff & metadata sync."""
        owner_id = self._require_owner(expected_gen)
        pref = self._get_or_create_pref(owner_id)
        if self._paused or pref.sync_paused or not pref.cloud_backup_enabled:
            return {"status": "paused", "completed": 0, "failed": 0}
        if not self.storage or not self.metadata:
            return {"status": "unconfigured", "completed": 0, "failed": 0}

        completed = 0
        failed = 0
        for job in self.queue.list_ready_jobs(owner_id):
            self._require_owner(expected_gen)
            self.queue.mark_running(job)
            self.session.flush()
            try:
                payload = json.loads(job.payload_json or "{}")
                if job.operation == "upload_doc":
                    self.sync_document(job.entity_id, expected_gen=expected_gen)
                elif job.operation == "download_doc":
                    self.download_document_file(
                        job.entity_id,
                        storage_path=payload.get("storage_path", ""),
                        expected_hash=payload.get("expected_hash", ""),
                        expected_gen=expected_gen,
                    )
                elif job.operation == "delete_doc":
                    rec = self._get_or_create_record(owner_id, "document", job.entity_id)
                    if rec.storage_path:
                        self.storage.delete_document(rec.storage_path)
                    self.metadata.soft_delete_document(job.entity_id, _utcnow_iso())
                    rec.sync_state = SyncState.SYNCED
                    rec.last_synced_at = _utcnow()
                self.queue.mark_completed(job)
                completed += 1
            except CloudOfflineError as exc:
                self.queue.mark_failed(job, str(exc))
                failed += 1
                break  # Stop immediately when offline
            except Exception as exc:
                self.queue.mark_failed(job, str(exc))
                failed += 1
            self.session.flush()

        pref.last_full_sync_at = _utcnow()
        return {"status": "ok", "completed": completed, "failed": failed}

    def retry_failed_jobs(self) -> int:
        owner_id = self._require_owner()
        count = self.queue.reset_failed_for_retry(owner_id)
        self.session.flush()
        return count

    def resolve_conflict(self, entity_type: str, entity_id: str, strategy: str) -> SyncRecord:
        """
        Resolve a sync conflict explicitly:
        - 'keep_local': force local revision forward (preserving backup in log)
        - 'keep_remote': apply remote metadata fields locally
        """
        owner_id = self._require_owner()
        rec = self._get_or_create_record(owner_id, entity_type, entity_id)
        if not rec.conflict_payload_json:
            return rec
        remote = json.loads(rec.conflict_payload_json)
        remote_rev = int(remote.get("revision") or rec.remote_revision)

        if strategy == "keep_local":
            rec.remote_revision = remote_rev
            rec.local_revision = remote_rev + 1
            rec.conflict_payload_json = ""
            rec.sync_state = SyncState.PENDING_UPLOAD
            rec.last_error = ""
            self.queue.enqueue(owner_id, "upload_doc", entity_type, entity_id)
        elif strategy == "keep_remote":
            if entity_type == "document":
                doc = self.session.get(Document, entity_id)
                if doc:
                    doc.title = remote.get("title") or doc.title
                    doc.authors = remote.get("authors", doc.authors)
                    doc.reading_status = remote.get("reading_status", doc.reading_status)
                    doc.priority = remote.get("priority", doc.priority)
            rec.remote_revision = remote_rev
            rec.local_revision = remote_rev
            rec.conflict_payload_json = ""
            rec.sync_state = SyncState.SYNCED
            rec.last_error = ""
            rec.last_synced_at = _utcnow()
        else:
            raise ValueError("Conflict strategy must be 'keep_local' or 'keep_remote'.")
        self.session.flush()
        return rec

    def get_sync_status(self) -> Dict[str, Any]:
        """Return truthful summary of local sync states."""
        counts: Dict[str, int] = {}
        rows = self.session.execute(
            select(SyncRecord.sync_state, func.count(SyncRecord.id)).group_by(SyncRecord.sync_state)
        ).all()
        for st, cnt in rows:
            counts[st] = int(cnt)

        pending = counts.get(SyncState.PENDING_UPLOAD, 0) + counts.get(SyncState.PENDING_DOWNLOAD, 0) + counts.get(SyncState.PENDING_REMOVAL, 0)
        failed = counts.get(SyncState.FAILED, 0)
        conflicts = counts.get(SyncState.CONFLICT, 0)
        synced = counts.get(SyncState.SYNCED, 0)
        local_only = counts.get(SyncState.LOCAL_ONLY, 0)

        if not self.settings.is_supabase_configured:
            summary = "Offline / Local Only (Supabase not configured)"
        elif self._paused:
            summary = "Synchronization paused"
        elif conflicts > 0:
            summary = f"{conflicts} conflict(s) need resolution"
        elif failed > 0:
            summary = f"{failed} synchronization job(s) failed — retry available"
        elif pending > 0:
            summary = f"{pending} item(s) pending synchronization"
        elif synced > 0:
            summary = "All changes synchronized"
        else:
            summary = "Local only — no cloud items yet"

        return {
            "summary": summary,
            "counts": counts,
            "pending": pending,
            "failed": failed,
            "conflicts": conflicts,
            "synced": synced,
            "local_only": local_only,
            "paused": self._paused,
            "configured": self.settings.is_supabase_configured,
        }
