from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from anvesh.app.models.sync_models import SyncJob


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def compute_backoff_seconds(attempts: int, base_seconds: float = 2.0, max_seconds: float = 300.0) -> float:
    return min(max_seconds, base_seconds * (2 ** max(0, attempts - 1)))


class SyncQueue:
    """
    Persistent, idempotent SQLite sync job queue with exponential backoff retries
    and safe account-scoped cancellation.
    """

    def __init__(self, session: Session) -> None:
        self.session = session

    def enqueue(
        self,
        owner_id: str,
        operation: str,
        entity_type: str,
        entity_id: str,
        payload: Optional[Dict[str, Any]] = None,
        idempotency_key: Optional[str] = None,
        max_attempts: int = 5,
    ) -> SyncJob:
        idem_key = idempotency_key or f"{owner_id}:{operation}:{entity_type}:{entity_id}"
        existing = self.session.scalars(
            select(SyncJob).where(SyncJob.idempotency_key == idem_key)
        ).first()
        if existing is not None:
            if existing.status in ("completed", "failed", "cancelled"):
                existing.status = "pending"
                existing.attempts = 0
                existing.next_retry_at = None
                existing.last_error = ""
                existing.payload_json = json.dumps(payload or {})
                existing.updated_at = _utcnow()
            return existing

        job = SyncJob(
            id=str(uuid.uuid4()),
            idempotency_key=idem_key,
            owner_id=owner_id,
            operation=operation,
            entity_type=entity_type,
            entity_id=entity_id,
            payload_json=json.dumps(payload or {}),
            status="pending",
            attempts=0,
            max_attempts=max_attempts,
        )
        self.session.add(job)
        self.session.flush()
        return job

    def list_ready_jobs(self, owner_id: str, limit: int = 25, now: Optional[datetime] = None) -> List[SyncJob]:
        current = now or _utcnow()
        jobs = self.session.scalars(
            select(SyncJob)
            .where(
                SyncJob.owner_id == owner_id,
                SyncJob.status.in_(("pending", "failed")),
            )
            .order_by(SyncJob.created_at.asc())
        ).all()
        ready = []
        for j in jobs:
            if j.status == "failed":
                if j.attempts >= j.max_attempts:
                    continue
                if j.next_retry_at is not None:
                    retry_dt = j.next_retry_at
                    if retry_dt.tzinfo is None:
                        retry_dt = retry_dt.replace(tzinfo=timezone.utc)
                    if retry_dt > current:
                        continue
            ready.append(j)
            if len(ready) >= limit:
                break
        return ready

    def mark_running(self, job: SyncJob) -> None:
        job.status = "running"
        job.attempts += 1
        job.updated_at = _utcnow()
        self.session.flush()

    def mark_completed(self, job: SyncJob) -> None:
        job.status = "completed"
        job.last_error = ""
        job.next_retry_at = None
        job.updated_at = _utcnow()
        self.session.flush()

    def mark_failed(self, job: SyncJob, error_message: str, base_backoff: float = 2.0) -> None:
        job.status = "failed"
        job.last_error = (error_message or "")[:500]
        delay = compute_backoff_seconds(job.attempts, base_seconds=base_backoff)
        job.next_retry_at = _utcnow() + timedelta(seconds=delay)
        job.updated_at = _utcnow()
        self.session.flush()

    def reset_failed_for_retry(self, owner_id: str) -> int:
        self.session.flush()
        jobs = self.session.scalars(
            select(SyncJob).where(SyncJob.owner_id == owner_id, SyncJob.status == "failed")
        ).all()
        for j in jobs:
            j.status = "pending"
            j.next_retry_at = None
            j.attempts = 0
        self.session.flush()
        return len(jobs)

    def cancel_running_for_account(self, owner_id: str) -> int:
        """Reset any in-flight jobs back to pending on logout/cancellation (preserves queued work!)."""
        self.session.flush()
        jobs = self.session.scalars(
            select(SyncJob).where(SyncJob.owner_id == owner_id, SyncJob.status == "running")
        ).all()
        for j in jobs:
            j.status = "pending"
        self.session.flush()
        return len(jobs)
