from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from anvesh.app.database.base import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class SyncState:
    LOCAL_ONLY = "Local Only"
    PENDING_UPLOAD = "Pending Upload"
    UPLOADING = "Uploading"
    SYNCED = "Synced"
    PENDING_DOWNLOAD = "Pending Download"
    DOWNLOADING = "Downloading"
    FAILED = "Failed"
    CONFLICT = "Conflict"
    PENDING_REMOVAL = "Pending Removal"


class VisibilityLevel:
    PRIVATE = "private"
    SHARED = "shared"
    PUBLISHED = "published"


class SyncRecord(Base):
    """Tracks local-to-cloud synchronization state, revisions, integrity hash, and conflicts."""

    __tablename__ = "sync_records"
    __table_args__ = (
        UniqueConstraint("entity_type", "entity_id", name="uq_sync_record_entity"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    entity_type: Mapped[str] = mapped_column(String(48), nullable=False, index=True)  # document, project, collection, note, annotation, bookmark, search_history
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    remote_id: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    owner_id: Mapped[str] = mapped_column(String(64), default="", nullable=False, index=True)
    local_revision: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    remote_revision: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    storage_path: Mapped[str] = mapped_column(String(512), default="", nullable=False)
    visibility: Mapped[str] = mapped_column(String(24), default=VisibilityLevel.PRIVATE, nullable=False)
    sync_state: Mapped[str] = mapped_column(String(32), default=SyncState.LOCAL_ONLY, nullable=False, index=True)
    conflict_payload_json: Mapped[str] = mapped_column(Text, default="", nullable=False)
    last_error: Mapped[str] = mapped_column(Text, default="", nullable=False)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "entity_type": self.entity_type,
            "entity_id": self.entity_id,
            "remote_id": self.remote_id,
            "local_revision": self.local_revision,
            "remote_revision": self.remote_revision,
            "content_hash": self.content_hash,
            "storage_path": self.storage_path,
            "visibility": self.visibility,
            "sync_state": self.sync_state,
            "has_conflict": bool(self.conflict_payload_json),
            "last_error": self.last_error,
            "deleted_at": self.deleted_at.isoformat() if self.deleted_at else None,
            "last_synced_at": self.last_synced_at.isoformat() if self.last_synced_at else None,
        }


class SyncJob(Base):
    """Persistent, idempotent background synchronization queue with exponential backoff."""

    __tablename__ = "sync_jobs"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_sync_job_idempotency"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    idempotency_key: Mapped[str] = mapped_column(String(160), nullable=False)
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    operation: Mapped[str] = mapped_column(String(32), nullable=False)  # upload_doc, download_doc, push_meta, delete_doc, push_note, ...
    entity_type: Mapped[str] = mapped_column(String(48), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    payload_json: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="pending", nullable=False, index=True)  # pending, running, completed, failed, cancelled
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    next_retry_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class SyncPreference(Base):
    """Per-account local sync & privacy preferences."""

    __tablename__ = "sync_preferences"

    owner_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    cloud_backup_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sync_search_history: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sync_paused: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    last_full_sync_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class ResearchNote(Base):
    """Owner-private research note linked optionally to a document or project."""

    __tablename__ = "research_notes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    document_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    project_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(256), default="", nullable=False)
    content: Mapped[str] = mapped_column(Text, default="", nullable=False)
    revision: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class DocumentAnnotation(Base):
    """Owner-private document annotation."""

    __tablename__ = "annotations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    document_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    page_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    excerpt: Mapped[str] = mapped_column(Text, default="", nullable=False)
    comment: Mapped[str] = mapped_column(Text, default="", nullable=False)
    color: Mapped[str] = mapped_column(String(16), default="#C9A227", nullable=False)
    bbox_json: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    revision: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)


class DocumentBookmark(Base):
    """Owner-private page bookmark."""

    __tablename__ = "bookmarks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    document_id: Mapped[str] = mapped_column(String(36), nullable=False, index=True)
    page_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    label: Mapped[str] = mapped_column(String(256), default="", nullable=False)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, onupdate=_utcnow, nullable=False)
