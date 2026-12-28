"""Phase 4.5 local physical account isolation and safe legacy migration tests."""
from __future__ import annotations

import hashlib
from pathlib import Path

from sqlalchemy import func, select

from anvesh.app.auth.account_context import AccountContext, UserIdentity
from anvesh.app.config.settings import Settings
from anvesh.app.database.account_database_manager import AccountDatabaseManager, LegacyMigrationService
from anvesh.app.database.session import init_database, session_scope
from anvesh.app.models.collection import Collection
from anvesh.app.models.document import Document
from anvesh.app.models.document_page import DocumentPage
from anvesh.app.models.sync_models import SyncRecord, SyncState

USER_A = "11111111-1111-1111-1111-111111111111"
USER_B = "22222222-2222-2222-2222-222222222222"


def test_account_context_generation_guards_stale_workers():
    ctx = AccountContext()
    gen_a = ctx.set_user(UserIdentity(USER_A, "a@example.edu"))
    assert ctx.is_generation_current(gen_a, USER_A) is True
    # Switch account to User B
    gen_b = ctx.set_user(UserIdentity(USER_B, "b@example.edu"))
    assert ctx.is_generation_current(gen_a, USER_A) is False
    assert ctx.is_generation_current(gen_b, USER_B) is True
    # Logout invalidates User B generation too
    ctx.clear()
    assert ctx.is_generation_current(gen_b, USER_B) is False


def test_physical_workspace_isolation_between_users(tmp_path):
    base = Settings.load(tmp_path / "anvesh_root")
    mgr = AccountDatabaseManager(base)

    # User A workspace
    settings_a = mgr.activate_account(USER_A)
    with session_scope() as session:
        session.add(Document(
            id="doc_a", title="User A Secret Paper", filename="a.pdf",
            file_path="", text_path="", source_fingerprint="fp_a", status="Ready",
        ))
        session.add(DocumentPage(document_id="doc_a", page_number=1, text="Confidential User A content"))
        session.commit()

    # Switch to User B workspace
    settings_b = mgr.activate_account(USER_B)
    assert settings_a.database_url != settings_b.database_url
    assert settings_a.index_dir != settings_b.index_dir
    assert settings_a.documents_dir != settings_b.documents_dir
    assert settings_a.cache_dir != settings_b.cache_dir

    with session_scope() as session:
        assert session.scalar(select(func.count(Document.id))) == 0
        assert session.scalar(select(func.count(DocumentPage.id))) == 0
        session.add(Document(
            id="doc_b", title="User B Paper", filename="b.pdf",
            file_path="", text_path="", source_fingerprint="fp_b", status="Ready",
        ))
        session.commit()

    # Switch back to User A — User A sees only User A's data
    mgr.activate_account(USER_A)
    with session_scope() as session:
        titles = [t for (t,) in session.execute(select(Document.title)).all()]
        assert titles == ["User A Secret Paper"]

    mgr.deactivate_account(fallback_to_base=False)


def test_legacy_migration_preserves_original_verifies_hash_and_deduplicates(tmp_path):
    base = Settings.load(tmp_path / "legacy_root")
    init_database(base.database_url)

    # Seed legacy single-user workspace with real file + SHA-256 fingerprint
    pdf_bytes = b"%PDF-1.4 fake academic paper bytes for migration test"
    pdf_hash = hashlib.sha256(pdf_bytes).hexdigest()
    legacy_pdf = base.documents_dir / "leg_1_paper.pdf"
    legacy_pdf.write_bytes(pdf_bytes)

    with session_scope() as session:
        session.add(Document(
            id="leg_1", title="Legacy Research Paper", filename="paper.pdf",
            file_path=str(legacy_pdf), text_path="", source_fingerprint=pdf_hash, status="Ready",
        ))
        session.add(DocumentPage(document_id="leg_1", page_number=1, text="Legacy extracted page text"))
        session.add(Collection(name="Legacy Collection"))
        session.commit()

    mig = LegacyMigrationService(base)
    summary = mig.inspect_legacy_data()
    assert summary.has_data is True
    assert summary.document_count == 1
    assert summary.collection_count == 1

    # Activate new account workspace and migrate explicitly
    mgr = AccountDatabaseManager(base)
    acct_settings = mgr.activate_account(USER_A)
    res1 = mig.migrate_to_active_account(acct_settings, USER_A)
    assert res1.migrated_documents == 1
    assert res1.migrated_collections == 1
    assert res1.errors == []

    # Migrated record must be marked Local Only (never auto-uploaded!)
    with session_scope() as session:
        sr = session.scalars(select(SyncRecord).where(SyncRecord.entity_id == "leg_1")).first()
        assert sr is not None and sr.sync_state == SyncState.LOCAL_ONLY

    # Original legacy file still exists untouched
    assert legacy_pdf.exists()
    assert legacy_pdf.read_bytes() == pdf_bytes

    # Re-running migration skips duplicates cleanly
    res2 = mig.migrate_to_active_account(acct_settings, USER_A)
    assert res2.migrated_documents == 0
    assert res2.skipped_duplicates == 1

    mgr.deactivate_account(fallback_to_base=False)
