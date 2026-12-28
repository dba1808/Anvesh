"""Phase 4.5 authentication, session security, and keyring tests."""
from __future__ import annotations

import json
import time

import httpx
import pytest

from anvesh.app.auth.account_context import AccountContext
from anvesh.app.auth.auth_manager import AuthManager
from anvesh.app.auth.session_manager import SessionData, SessionManager
from anvesh.app.config.settings import Settings


class _FakeKeyring:
    def __init__(self) -> None:
        self.store: dict[tuple[str, str], str] = {}

    def get_keyring(self):
        return self

    def set_password(self, service: str, account: str, secret: str) -> None:
        self.store[(service, account)] = secret

    def get_password(self, service: str, account: str):
        return self.store.get((service, account))

    def delete_password(self, service: str, account: str) -> None:
        self.store.pop((service, account), None)


class _FailKeyring:
    """Simulates unavailable/fail keyring backend."""
    __module__ = "keyring.backends.fail"

    def get_keyring(self):
        return self


def _supabase_settings(tmp_path, monkeypatch) -> Settings:
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_PUBLISHABLE_KEY", "sb_publishable_test_key")
    return Settings.load(tmp_path / "ws")


def _session_payload(user_id="11111111-1111-1111-1111-111111111111", email="alice@example.edu", expires_in=3600):
    return {
        "access_token": f"access_tok_{user_id[:6]}",
        "refresh_token": f"refresh_tok_{user_id[:6]}",
        "expires_in": expires_in,
        "user": {
            "id": user_id,
            "email": email,
            "email_confirmed_at": "2026-01-01T00:00:00Z",
            "user_metadata": {"display_name": "Alice"},
        },
    }


def test_session_data_redacts_tokens_in_repr():
    s = SessionData(
        access_token="SECRET_ACCESS_TOKEN",
        refresh_token="SECRET_REFRESH_TOKEN",
        expires_at=time.time() + 3600,
        user_id="11111111-1111-1111-1111-111111111111",
        email="alice@example.edu",
    )
    rendered = repr(s)
    assert "SECRET_ACCESS_TOKEN" not in rendered
    assert "SECRET_REFRESH_TOKEN" not in rendered


def test_session_manager_fails_safely_without_os_keyring():
    sm = SessionManager(backend=_FailKeyring())
    assert sm.persistent_storage_available is False
    sess = SessionData("at", "rt", time.time() + 3600, "uid-1", "a@b.com")
    # Saves in memory only, returns False indicating NOT persisted
    assert sm.save(sess) is False
    assert sm.load() is sess
    sm.clear()
    assert sm.load() is None


def test_signup_login_refresh_restore_reset_and_logout(tmp_path, monkeypatch):
    settings = _supabase_settings(tmp_path, monkeypatch)
    fake_kr = _FakeKeyring()
    ctx = AccountContext()
    sm = SessionManager(backend=fake_kr)

    def handler(req: httpx.Request) -> httpx.Response:
        path = req.url.path
        q = req.url.query.decode()
        if path == "/auth/v1/signup":
            body = json.loads(req.content)
            if body["email"] == "verify@example.edu":
                return httpx.Response(200, json={"user": {"id": "22222222-2222-2222-2222-222222222222", "email": body["email"]}})
            return httpx.Response(200, json=_session_payload(email=body["email"]))
        if path == "/auth/v1/token" and "grant_type=password" in q:
            body = json.loads(req.content)
            if body["password"] == "wrongpass":
                return httpx.Response(400, json={"error_description": "Invalid login credentials"})
            if body["email"] == "unconfirmed@example.edu":
                return httpx.Response(400, json={"msg": "Email not confirmed"})
            return httpx.Response(200, json=_session_payload(email=body["email"]))
        if path == "/auth/v1/token" and "grant_type=refresh_token" in q:
            return httpx.Response(200, json=_session_payload(expires_in=7200))
        if path == "/auth/v1/user":
            return httpx.Response(200, json=_session_payload()["user"])
        if path == "/auth/v1/recover":
            return httpx.Response(200, json={})
        if path == "/auth/v1/logout":
            return httpx.Response(204)
        return httpx.Response(404)

    auth = AuthManager(settings, account_context=ctx, session_manager=sm, transport=httpx.MockTransport(handler))

    # Validation
    assert not auth.sign_up("bad", "12345678").success
    assert not auth.sign_up("a@b.com", "short").success

    # Email verification required flow
    r_ver = auth.sign_up("verify@example.edu", "StrongPass1!", "Verifier")
    assert r_ver.success and r_ver.requires_email_verification

    # Invalid & unconfirmed login
    assert not auth.sign_in("alice@example.edu", "wrongpass").success
    r_unconf = auth.sign_in("unconfirmed@example.edu", "StrongPass1!")
    assert not r_unconf.success and r_unconf.requires_email_verification

    # Valid login persists to keyring and populates AccountContext
    r_in = auth.sign_in("alice@example.edu", "StrongPass1!")
    assert r_in.success and ctx.is_authenticated()
    assert len(fake_kr.store) == 1
    gen_after_login = ctx.get_generation()

    # Restore session from fresh SessionManager reading same keyring
    ctx2 = AccountContext()
    sm2 = SessionManager(backend=fake_kr)
    auth2 = AuthManager(settings, account_context=ctx2, session_manager=sm2, transport=httpx.MockTransport(handler))
    r_rest = auth2.restore_session()
    assert r_rest.success and ctx2.get_user_id() == "11111111-1111-1111-1111-111111111111"

    # Expired session triggers refresh automatically
    expired = sm2.load()
    expired.expires_at = time.time() - 10
    sm2.save(expired)
    r_ref = auth2.restore_session()
    assert r_ref.success and not sm2.load().is_expired()

    # Password reset
    assert auth.reset_password("alice@example.edu").success

    # Logout clears keyring + bumps generation counter
    assert auth.sign_out().success
    assert not ctx.is_authenticated()
    assert ctx.get_generation() > gen_after_login
    assert len(fake_kr.store) == 0


def test_offline_network_error_preserves_session_safely(tmp_path, monkeypatch):
    settings = _supabase_settings(tmp_path, monkeypatch)
    fake_kr = _FakeKeyring()
    ctx = AccountContext()
    sm = SessionManager(backend=fake_kr)
    sm.save(SessionData("at", "rt", time.time() + 3600, "11111111-1111-1111-1111-111111111111", "alice@example.edu"))

    def offline_handler(req: httpx.Request):
        raise httpx.ConnectError("No internet", request=req)

    auth = AuthManager(settings, account_context=ctx, session_manager=sm, transport=httpx.MockTransport(offline_handler))
    res = auth.restore_session()
    assert res.success and res.is_offline is True
    assert ctx.get_user_id() == "11111111-1111-1111-1111-111111111111"
    # Keyring entry must NOT be wiped by temporary network outage
    assert len(fake_kr.store) == 1
