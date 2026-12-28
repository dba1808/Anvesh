from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Any, Dict, Optional

import httpx

from anvesh.app.auth.account_context import AccountContext, UserIdentity
from anvesh.app.auth.session_manager import SessionData, SessionManager
from anvesh.app.config.settings import Settings

logger = logging.getLogger(__name__)


class AuthError(Exception):
    """Safe, user-facing authentication error (never contains tokens or passwords)."""


@dataclass
class AuthResult:
    success: bool
    user: Optional[UserIdentity] = None
    message: str = ""
    requires_email_verification: bool = False
    is_offline: bool = False


class AuthManager:
    """
    Supabase GoTrue REST authentication manager.
    Uses only the Supabase publishable/anon key + user JWT.
    Never logs passwords, access tokens, or refresh tokens.
    """

    def __init__(
        self,
        settings: Settings,
        account_context: Optional[AccountContext] = None,
        session_manager: Optional[SessionManager] = None,
        transport: Optional[httpx.BaseTransport] = None,
        timeout: float = 15.0,
    ) -> None:
        self.settings = settings
        self.context = account_context or AccountContext()
        self.sessions = session_manager or SessionManager()
        self._transport = transport
        self._timeout = timeout

    @property
    def is_configured(self) -> bool:
        return self.settings.is_supabase_configured

    def _base_headers(self, access_token: Optional[str] = None) -> Dict[str, str]:
        headers = {
            "apikey": self.settings.supabase_publishable_key,
            "Content-Type": "application/json",
        }
        if access_token:
            headers["Authorization"] = f"Bearer {access_token}"
        return headers

    def _auth_url(self, path: str) -> str:
        return f"{self.settings.supabase_url.rstrip('/')}/auth/v1{path}"

    def _client(self) -> httpx.Client:
        return httpx.Client(timeout=self._timeout, transport=self._transport)

    def _parse_session(self, payload: Dict[str, Any]) -> SessionData:
        user_obj = payload.get("user") or {}
        user_id = str(user_obj.get("id") or "").strip()
        email = str(user_obj.get("email") or "").strip()
        meta = user_obj.get("user_metadata") or {}
        display_name = str(meta.get("display_name") or (email.split("@")[0] if "@" in email else "")).strip()
        email_verified = bool(user_obj.get("email_confirmed_at") or user_obj.get("confirmed_at"))
        expires_in = float(payload.get("expires_in") or 3600.0)
        expires_at = float(payload.get("expires_at") or (time.time() + expires_in))

        access_token = str(payload.get("access_token") or "").strip()
        refresh_token = str(payload.get("refresh_token") or "").strip()
        if not user_id or not access_token or not refresh_token:
            raise AuthError("Authentication response was missing required session fields.")

        return SessionData(
            access_token=access_token,
            refresh_token=refresh_token,
            expires_at=expires_at,
            user_id=user_id,
            email=email,
            display_name=display_name,
            email_verified=email_verified,
        )

    @staticmethod
    def _extract_error(response: httpx.Response, fallback: str) -> str:
        try:
            data = response.json()
            for key in ("error_description", "msg", "message", "error"):
                val = data.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
        except Exception:
            pass
        return fallback

    def _identity_from_session(self, sess: SessionData, is_offline: bool = False) -> UserIdentity:
        return UserIdentity(
            user_id=sess.user_id,
            email=sess.email,
            display_name=sess.display_name,
            email_verified=sess.email_verified,
            is_offline=is_offline,
        )

    def sign_up(self, email: str, password: str, display_name: str = "") -> AuthResult:
        if not self.is_configured:
            return AuthResult(False, message="Supabase is not configured. Set SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY in .env.")
        email_clean = (email or "").strip().lower()
        if not email_clean or "@" not in email_clean:
            return AuthResult(False, message="Please enter a valid email address.")
        if len(password or "") < 8:
            return AuthResult(False, message="Password must be at least 8 characters long.")

        try:
            with self._client() as client:
                resp = client.post(
                    self._auth_url("/signup"),
                    headers=self._base_headers(),
                    json={
                        "email": email_clean,
                        "password": password,
                        "data": {"display_name": (display_name or "").strip()},
                    },
                )
        except httpx.RequestError:
            return AuthResult(False, message="Network unavailable. Could not reach authentication service.", is_offline=True)

        if resp.status_code >= 400:
            return AuthResult(False, message=self._extract_error(resp, "Account registration failed."))

        data = resp.json()
        # If email confirmation is required, Supabase returns user without access_token
        if not data.get("access_token"):
            user_obj = data.get("user") or data
            uid = str(user_obj.get("id") or "")
            logger.info("Registration succeeded; email verification required for account.")
            return AuthResult(
                success=True,
                user=UserIdentity(user_id=uid, email=email_clean, display_name=display_name.strip(), email_verified=False) if uid else None,
                message="Account created. Please check your email to verify your account before signing in.",
                requires_email_verification=True,
            )

        sess = self._parse_session(data)
        self.sessions.save(sess)
        identity = self._identity_from_session(sess)
        self.context.set_user(identity)
        logger.info("User registered and signed in (user_id=%s).", sess.user_id)
        return AuthResult(True, user=identity, message="Account created and signed in.")

    def sign_in(self, email: str, password: str) -> AuthResult:
        if not self.is_configured:
            return AuthResult(False, message="Supabase is not configured. Set SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY in .env.")
        email_clean = (email or "").strip().lower()
        if not email_clean or not password:
            return AuthResult(False, message="Email and password are required.")

        try:
            with self._client() as client:
                resp = client.post(
                    self._auth_url("/token?grant_type=password"),
                    headers=self._base_headers(),
                    json={"email": email_clean, "password": password},
                )
        except httpx.RequestError:
            return AuthResult(False, message="Network unavailable. Could not sign in online.", is_offline=True)

        if resp.status_code >= 400:
            msg = self._extract_error(resp, "Invalid email or password.")
            if "email not confirmed" in msg.lower():
                return AuthResult(False, message="Please verify your email address before signing in.", requires_email_verification=True)
            return AuthResult(False, message=msg)

        sess = self._parse_session(resp.json())
        self.sessions.save(sess)
        identity = self._identity_from_session(sess)
        self.context.set_user(identity)
        logger.info("User signed in (user_id=%s).", sess.user_id)
        return AuthResult(True, user=identity, message="Signed in successfully.")

    def refresh_session(self) -> AuthResult:
        if not self.is_configured:
            return AuthResult(False, message="Supabase is not configured.")
        existing = self.sessions.load()
        if not existing or not existing.refresh_token:
            return AuthResult(False, message="No active session to refresh.")

        try:
            with self._client() as client:
                resp = client.post(
                    self._auth_url("/token?grant_type=refresh_token"),
                    headers=self._base_headers(),
                    json={"refresh_token": existing.refresh_token},
                )
        except httpx.RequestError:
            # Preserve existing session for offline work without corrupting it
            offline_id = self._identity_from_session(existing, is_offline=True)
            self.context.set_user(offline_id)
            return AuthResult(True, user=offline_id, message="Offline: using local account session.", is_offline=True)

        if resp.status_code >= 400:
            self.sessions.clear()
            self.context.clear()
            return AuthResult(False, message="Your session has expired. Please sign in again.")

        sess = self._parse_session(resp.json())
        self.sessions.save(sess)
        identity = self._identity_from_session(sess)
        self.context.set_user(identity)
        logger.info("Session refreshed (user_id=%s).", sess.user_id)
        return AuthResult(True, user=identity, message="Session refreshed.")

    def restore_session(self) -> AuthResult:
        """Restore session from OS credential store, refreshing if expired."""
        existing = self.sessions.load()
        if not existing:
            return AuthResult(False, message="No saved session found.")

        if not self.is_configured:
            # Allow offline access only if no cloud endpoint is configured
            identity = self._identity_from_session(existing, is_offline=True)
            self.context.set_user(identity)
            return AuthResult(True, user=identity, message="Offline session restored.", is_offline=True)

        if existing.is_expired():
            return self.refresh_session()

        try:
            with self._client() as client:
                resp = client.get(
                    self._auth_url("/user"),
                    headers=self._base_headers(existing.access_token),
                )
        except httpx.RequestError:
            identity = self._identity_from_session(existing, is_offline=True)
            self.context.set_user(identity)
            return AuthResult(True, user=identity, message="Offline: restored local account workspace.", is_offline=True)

        if resp.status_code == 401:
            return self.refresh_session()
        if resp.status_code >= 400:
            self.sessions.clear()
            self.context.clear()
            return AuthResult(False, message="Saved session is no longer valid. Please sign in again.")

        user_obj = resp.json()
        existing.email = str(user_obj.get("email") or existing.email)
        existing.email_verified = bool(user_obj.get("email_confirmed_at") or existing.email_verified)
        meta = user_obj.get("user_metadata") or {}
        if meta.get("display_name"):
            existing.display_name = str(meta["display_name"])
        self.sessions.save(existing)

        identity = self._identity_from_session(existing)
        self.context.set_user(identity)
        return AuthResult(True, user=identity, message="Session restored.")

    def reset_password(self, email: str) -> AuthResult:
        if not self.is_configured:
            return AuthResult(False, message="Supabase is not configured.")
        email_clean = (email or "").strip().lower()
        if not email_clean or "@" not in email_clean:
            return AuthResult(False, message="Please enter a valid email address.")
        try:
            with self._client() as client:
                resp = client.post(
                    self._auth_url("/recover"),
                    headers=self._base_headers(),
                    json={"email": email_clean},
                )
        except httpx.RequestError:
            return AuthResult(False, message="Network unavailable. Could not send password reset email.", is_offline=True)

        if resp.status_code >= 400:
            return AuthResult(False, message=self._extract_error(resp, "Password reset request failed."))
        return AuthResult(True, message="If an account exists for that email, a password reset link has been sent.")

    def sign_out(self) -> AuthResult:
        """Revoke active remote session (best-effort), clear keyring, and clear identity context."""
        existing = self.sessions.load()
        if self.is_configured and existing and existing.access_token:
            try:
                with self._client() as client:
                    client.post(
                        self._auth_url("/logout"),
                        headers=self._base_headers(existing.access_token),
                    )
            except httpx.RequestError:
                logger.info("Offline during sign-out; clearing local session securely.")
            except Exception:
                pass
        self.sessions.clear()
        self.context.clear()
        logger.info("User signed out and local session cleared.")
        return AuthResult(True, message="Signed out.")

    def get_valid_access_token(self) -> Optional[str]:
        """Return a valid JWT access token, refreshing automatically if near expiry."""
        sess = self.sessions.load()
        if not sess:
            return None
        if sess.is_expired():
            res = self.refresh_session()
            if not res.success or res.is_offline:
                return None
            sess = self.sessions.load()
        return sess.access_token if sess else None

    def get_current_user(self) -> Optional[UserIdentity]:
        return self.context.get_current_user()

    def is_authenticated(self) -> bool:
        return self.context.is_authenticated()
