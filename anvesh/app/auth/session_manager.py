from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from typing import Optional

logger = logging.getLogger(__name__)

_KEYRING_SERVICE = "DRISHTI.ResearchWorkspace"
_LEGACY_KEYRING_SERVICE = "ANVESH.ResearchWorkspace"
_KEYRING_ACCOUNT = "active_supabase_session"


@dataclass
class SessionData:
    """In-memory representation of an active auth session. Never logged or printed with secrets."""

    access_token: str
    refresh_token: str
    expires_at: float
    user_id: str
    email: str
    display_name: str = ""
    email_verified: bool = False

    def is_expired(self, skew_seconds: int = 45) -> bool:
        return time.time() >= (self.expires_at - skew_seconds)

    def to_secret_json(self) -> str:
        return json.dumps({
            "access_token": self.access_token,
            "refresh_token": self.refresh_token,
            "expires_at": self.expires_at,
            "user_id": self.user_id,
            "email": self.email,
            "display_name": self.display_name,
            "email_verified": self.email_verified,
        })

    @classmethod
    def from_secret_json(cls, raw: str) -> Optional["SessionData"]:
        try:
            data = json.loads(raw)
            uid = str(data.get("user_id") or "").strip()
            rt = str(data.get("refresh_token") or "").strip()
            at = str(data.get("access_token") or "").strip()
            email = str(data.get("email") or "").strip()
            if not uid or not rt:
                return None
            return cls(
                access_token=at,
                refresh_token=rt,
                expires_at=float(data.get("expires_at") or 0.0),
                user_id=uid,
                email=email,
                display_name=str(data.get("display_name") or ""),
                email_verified=bool(data.get("email_verified", False)),
            )
        except Exception:
            return None

    def __repr__(self) -> str:
        # Redact tokens in any accidental repr/traceback
        return f"SessionData(user_id={self.user_id!r}, email={self.email!r}, expires_at={self.expires_at:.0f})"


class SessionManager:
    """
    Secure session persistence backed by the OS credential store (Windows Credential Manager
    via `keyring`). If a secure OS keyring is unavailable, fails safely by keeping session
    secrets in memory ONLY — never writing plaintext tokens to disk.
    """

    def __init__(self, service_name: str = _KEYRING_SERVICE, account_name: str = _KEYRING_ACCOUNT, backend=None) -> None:
        self._service_name = service_name
        self._account_name = account_name
        self._backend = backend  # optional injection for testing
        self._memory_session: Optional[SessionData] = None
        self.persistent_storage_available = self._probe_keyring()

    def _get_keyring(self):
        if self._backend is not None:
            return self._backend
        import keyring
        return keyring

    def _probe_keyring(self) -> bool:
        try:
            kr = self._get_keyring()
            kr_obj = kr.get_keyring() if hasattr(kr, "get_keyring") else kr
            # Refuse insecure fail/null backends silently masquerading as storage
            mod_name = kr_obj.__class__.__module__.lower()
            cls_name = kr_obj.__class__.__name__.lower()
            if "fail" in mod_name or "null" in cls_name or "plaintext" in cls_name:
                logger.warning("Insecure or unavailable keyring backend (%s); tokens will remain in-memory only.", cls_name)
                return False
            return True
        except Exception as exc:
            logger.warning("OS credential store unavailable (%s); tokens will remain in-memory only.", type(exc).__name__)
            return False

    def save(self, session: SessionData) -> bool:
        """Persist session in OS credential store (or in-memory only if keyring unavailable)."""
        self._memory_session = session
        if not self.persistent_storage_available:
            logger.info("Session kept in memory only (no secure OS credential store available).")
            return False
        try:
            self._get_keyring().set_password(self._service_name, self._account_name, session.to_secret_json())
            return True
        except Exception as exc:
            logger.warning("Failed to persist session in OS credential store (%s); kept in memory only.", type(exc).__name__)
            return False

    def load(self) -> Optional[SessionData]:
        """Load active session from memory or OS credential store."""
        if self._memory_session is not None:
            return self._memory_session
        if not self.persistent_storage_available:
            return None
        try:
            kr = self._get_keyring()
            raw = kr.get_password(self._service_name, self._account_name)
            if not raw and self._service_name == _KEYRING_SERVICE:
                raw = kr.get_password(_LEGACY_KEYRING_SERVICE, self._account_name)
            if not raw:
                return None
            sess = SessionData.from_secret_json(raw)
            self._memory_session = sess
            return sess
        except Exception as exc:
            logger.warning("Failed to read session from OS credential store (%s).", type(exc).__name__)
            return None

    def clear(self) -> None:
        """Clear both in-memory and OS credential store session entries."""
        self._memory_session = None
        if not self.persistent_storage_available:
            return
        try:
            kr = self._get_keyring()
            kr.delete_password(self._service_name, self._account_name)
        except Exception:
            pass
        if self._service_name == _KEYRING_SERVICE:
            try:
                self._get_keyring().delete_password(_LEGACY_KEYRING_SERVICE, self._account_name)
            except Exception:
                pass

    def get_access_token(self) -> Optional[str]:
        sess = self.load()
        return sess.access_token if sess else None
