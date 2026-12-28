"""Phase 4.5 cloud storage, metadata, sharing, sync queue, conflict, and offline tests."""
from __future__ import annotations

import hashlib
import json
import time

import httpx
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from anvesh.app.auth.account_context import AccountContext, UserIdentity
from anvesh.app.auth.auth_manager import AuthManager
from anvesh.app.auth.session_manager import SessionData, SessionManager
from anvesh.app.config.settings import Settings
from anvesh.app.database.base import Base
from anvesh.app.models.document import Document
from anvesh.app.models.sync_models import ResearchNote, SyncRecord, SyncState
from anvesh.app.services.cloud.cloud_metadata_service import CloudMetadataService
from anvesh.app.services.cloud.storage_service import StorageService, build_safe_object_path
from anvesh.app.services.cloud.supabase_client import CloudError, SupabaseClient
from anvesh.app.services.cloud.sync_queue import SyncQueue, compute_backoff_seconds
from anvesh.app.services.cloud.sync_service import SyncService

USER_A = "11111111-1111-1111-1111-111111111111"
USER_B = "22222222-2222-2222-2222-222222222222"
DOC_1 = "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa"


@pytest.fixture
def db_session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'sync.sqlite3'}")
    Base.metadata.create_all(bind=engine)
    SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    sess = SessionLocal()
    try:
        yield sess
    finally:
        sess.close()
        engine.dispose()


def _make_cloud(tmp_path, monkeypatch, handler):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_test")
    settings = Settings.load(tmp_path / "ws")
    ctx = AccountContext()
    ctx.set_user(UserIdentity(USER_A, "alice@example.edu"))
    sm = SessionManager(backend=None)
    sm.persistent_storage_available = False
    sm.save(SessionData("jwt_a", "ref_a", time.time() + 3600, USER_A, "alice@example.edu"))
    auth = AuthManager(settings, account_context=ctx, session_manager=sm, transport=httpx.MockTransport(handler))
    client = SupabaseClient(settings, auth, transport=httpx.MockTransport(handler))
    return settings, ctx, client, StorageService(client), CloudMetadataService(client)


def test_build_safe_object_path_rejects_traversal_and_invalid_uuids():
    assert build_safe_object_path(USER_A, DOC_1, "my paper.pdf") == f"{USER_A}/{DOC_1}/my_paper.pdf"
    # Strips directory components safely
    assert build_safe_object_path(USER_A, DOC_1, "../../etc/passwd.pdf") == f"{USER_A}/{DOC_1}/passwd.pdf"
    with pytest.raises(ValueError):
        build_safe_object_path("../bad", DOC_1, "a.pdf")
    with pytest.raises(ValueError):
        build_safe_object_path(USER_A, "not-a-uuid", "a.pdf")


def test_storage_upload_download_and_integrity_verification(tmp_path, monkeypatch):
    stored_objects: dict[str, bytes] = {}
    tamper_next_download = {"flag": False}

    def handler(req: httpx.Request) -> httpx.Response:
        path = req.url.path
        if req.method == "POST" and "/object/private-documents/" in path:
            obj_key = path.split("/object/private-documents/", 1)[1]
            stored_objects[obj_key] = req.content
            return httpx.Response(200, json={"Key": obj_key})
        if req.method == "GET" and "/object/authenticated/private-documents/" in path:
            obj_key = path.split("/object/authenticated/private-documents/", 1)[1]
            data = stored_objects.get(obj_key, b"")
            if tamper_next_download["flag"]:
                data = b"CORRUPTED_BYTES"
            return httpx.Response(200, content=data)
        if req.method == "POST" and "/object/sign/private-documents/" in path:
            return httpx.Response(200, json={"signedURL": "/object/sign/private-documents/x?token=short"})
        if req.method == "DELETE" and "/object/private-documents/" in path:
            obj_key = path.split("/object/private-documents/", 1)[1]
            stored_objects.pop(obj_key, None)
            return httpx.Response(200, json={})
        return httpx.Response(404)

    _, _, _, storage, _ = _make_cloud(tmp_path, monkeypatch, handler)

    pdf = tmp_path / "sample.pdf"
    pdf_bytes = b"%PDF-1.4 valid academic pdf content"
    pdf.write_bytes(pdf_bytes)
    expected_hash = hashlib.sha256(pdf_bytes).hexdigest()

    obj_path, sha = storage.upload_document(pdf, USER_A, DOC_1, expected_hash=expected_hash)
    assert sha == expected_hash
    assert obj_path.startswith(f"{USER_A}/{DOC_1}/")

    # Download verifies hash cleanly
    dest = tmp_path / "downloaded.pdf"
    dl_hash = storage.download_document(obj_path, dest, expected_hash=expected_hash)
    assert dl_hash == expected_hash and dest.read_bytes() == pdf_bytes

    # Tampered download is rejected and leaves no partial file
    tamper_next_download["flag"] = True
    bad_dest = tmp_path / "bad.pdf"
    with pytest.raises(CloudError, match="integrity"):
        storage.download_document(obj_path, bad_dest, expected_hash=expected_hash)
    assert not bad_dest.exists()

    # Short-lived signed URL
    signed = storage.create_signed_url(obj_path, expires_in_seconds=90)
    assert signed.startswith("https://example.supabase.co/storage/v1/")


def test_sync_queue_idempotency_backoff_and_logout_reset(db_session):
    q = SyncQueue(db_session)
    j1 = q.enqueue(USER_A, "upload_doc", "document", DOC_1)
    j2 = q.enqueue(USER_A, "upload_doc", "document", DOC_1)
    assert j1.id == j2.id  # idempotent!

    assert compute_backoff_seconds(1, base_seconds=2) == 2.0
    assert compute_backoff_seconds(3, base_seconds=2) == 8.0

    q.mark_running(j1)
    db_session.flush()
    assert q.cancel_running_for_account(USER_A) == 1
    assert j1.status == "pending"

    q.mark_running(j1)
    q.mark_failed(j1, "temporary error", base_backoff=60.0)
    # Not immediately ready due to backoff
    assert q.list_ready_jobs(USER_A) == []
    assert q.reset_failed_for_retry(USER_A) == 1
    assert len(q.list_ready_jobs(USER_A)) == 1


def test_sync_service_upload_conflict_detection_resolution_and_sharing(db_session, tmp_path, monkeypatch):
    remote_docs: dict[str, dict] = {}
    remote_shares: list[dict] = []
    remote_objects: dict[str, bytes] = {}
    forged_owner_seen = {"flag": False}

    def handler(req: httpx.Request) -> httpx.Response:
        path = req.url.path
        if "/object/private-documents/" in path and req.method == "POST":
            remote_objects[path] = req.content
            return httpx.Response(200, json={"Key": path})
        if path == "/rest/v1/documents":
            if req.method == "GET":
                q = req.url.params.get("id", "")
                if q.startswith("eq."):
                    did = q[3:]
                    return httpx.Response(200, json=[remote_docs[did]] if did in remote_docs else [])
                return httpx.Response(200, json=list(remote_docs.values()))
            if req.method == "POST":
                body = json.loads(req.content)
                if "owner_id" in body:
                    forged_owner_seen["flag"] = True
                remote_docs[body["id"]] = body
                return httpx.Response(201, json=[body])
        if path == "/rest/v1/document_shares":
            if req.method == "POST":
                body = json.loads(req.content)
                remote_shares.append(body)
                return httpx.Response(201, json=[body])
            if req.method == "PATCH":
                for s in remote_shares:
                    s["revoked_at"] = "2026-12-28T00:00:00Z"
                return httpx.Response(204)
            if req.method == "GET":
                active = [s for s in remote_shares if not s.get("revoked_at")]
                return httpx.Response(200, json=active)
        if path.startswith("/rest/v1/"):
            return httpx.Response(201, json=[])
        return httpx.Response(404)

    settings, ctx, _, storage, meta = _make_cloud(tmp_path, monkeypatch, handler)

    pdf = tmp_path / "sync_paper.pdf"
    pdf_bytes = b"%PDF-1.4 synced paper"
    pdf.write_bytes(pdf_bytes)
    sha = hashlib.sha256(pdf_bytes).hexdigest()

    db_session.add(Document(
        id=DOC_1, title="Synced Paper", filename="sync_paper.pdf",
        file_path=str(pdf), text_path="", source_fingerprint=sha, status="Ready",
    ))
    db_session.add(ResearchNote(id="note_1", document_id=DOC_1, title="Private Note", content="Only owner"))
    db_session.commit()

    sync = SyncService(db_session, settings, ctx, storage=storage, metadata=meta)
    sync.enqueue_upload(DOC_1)
    res = sync.sync_account(expected_gen=ctx.get_generation())
    db_session.commit()
    assert res["completed"] == 1 and res["failed"] == 0
    assert forged_owner_seen["flag"] is False
    assert sync.get_sync_status()["summary"] == "All changes synchronized"

    # Simulate newer remote revision -> MUST detect Conflict rather than silently overwrite
    remote_docs[DOC_1]["revision"] = 9
    remote_docs[DOC_1]["title"] = "Edited On Device 2"
    conflict_rec = sync.sync_document(DOC_1)
    assert conflict_rec.sync_state == SyncState.CONFLICT
    assert "Edited On Device 2" in conflict_rec.conflict_payload_json

    # Resolve explicitly keeping remote metadata
    resolved = sync.resolve_conflict("document", DOC_1, "keep_remote")
    assert resolved.sync_state == SyncState.SYNCED
    assert db_session.get(Document, DOC_1).title == "Edited On Device 2"

    # Metadata push (notes)
    meta_res = sync.sync_metadata()
    assert meta_res["pushed"] >= 1

    # Explicit sharing & revocation
    meta.share_document(DOC_1, USER_B, role="viewer")
    assert len(meta.list_document_shares(DOC_1)) == 1
    meta.revoke_document_share(DOC_1, USER_B, "2026-12-28T00:00:00Z")
    assert len(meta.list_document_shares(DOC_1)) == 0
