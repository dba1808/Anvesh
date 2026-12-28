from __future__ import annotations

import logging
from typing import Any, Dict, Optional

import httpx

from anvesh.app.auth.auth_manager import AuthManager
from anvesh.app.config.settings import Settings

logger = logging.getLogger(__name__)


class CloudError(Exception):
    """Generic cloud service error (safe to surface to UI, never leaks tokens)."""

    def __init__(self, message: str, status_code: int = 0) -> None:
        super().__init__(message)
        self.status_code = status_code


class CloudAuthError(CloudError):
    """Raised when no valid user JWT is available or server returns 401/403."""


class CloudOfflineError(CloudError):
    """Raised when network connectivity to Supabase is unavailable."""


class SupabaseClient:
    """
    Thin authenticated HTTPX client for Supabase PostgREST (/rest/v1) and Storage (/storage/v1).
    ALWAYS authenticates using the publishable key + active user JWT (never a service_role key).
    """

    def __init__(
        self,
        settings: Settings,
        auth_manager: AuthManager,
        transport: Optional[httpx.BaseTransport] = None,
        timeout: float = 25.0,
    ) -> None:
        self.settings = settings
        self.auth = auth_manager
        self._transport = transport
        self._timeout = timeout

    def _require_token(self) -> str:
        if not self.settings.is_supabase_configured:
            raise CloudError("Supabase is not configured. Add SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY to .env.")
        token = self.auth.get_valid_access_token()
        if not token:
            raise CloudAuthError("Authentication required for cloud operations.", status_code=401)
        return token

    def _headers(self, extra: Optional[Dict[str, str]] = None) -> Dict[str, str]:
        token = self._require_token()
        headers = {
            "apikey": self.settings.supabase_publishable_key,
            "Authorization": f"Bearer {token}",
        }
        if extra:
            headers.update(extra)
        return headers

    def _url(self, prefix: str, path: str) -> str:
        base = self.settings.supabase_url.rstrip("/")
        clean = path.lstrip("/")
        return f"{base}{prefix}/{clean}"

    def _handle_response(self, resp: httpx.Response) -> httpx.Response:
        if resp.status_code in (401, 403):
            raise CloudAuthError(f"Access denied by server policy (HTTP {resp.status_code}).", status_code=resp.status_code)
        if resp.status_code >= 400:
            msg = f"Cloud request failed (HTTP {resp.status_code})."
            try:
                body = resp.json()
                detail = body.get("message") or body.get("error") or body.get("msg")
                if isinstance(detail, str) and detail.strip():
                    msg = detail.strip()
            except Exception:
                pass
            raise CloudError(msg, status_code=resp.status_code)
        return resp

    def rest_request(
        self,
        method: str,
        table: str,
        params: Optional[Dict[str, str]] = None,
        json_body: Optional[Any] = None,
        prefer: Optional[str] = None,
    ) -> Any:
        extra: Dict[str, str] = {"Content-Type": "application/json"}
        if prefer:
            extra["Prefer"] = prefer
        try:
            with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                resp = client.request(
                    method=method,
                    url=self._url("/rest/v1", table),
                    headers=self._headers(extra),
                    params=params,
                    json=json_body,
                )
        except httpx.RequestError as exc:
            raise CloudOfflineError(f"Network unavailable: {type(exc).__name__}") from exc

        self._handle_response(resp)
        if resp.status_code == 204 or not resp.content:
            return None
        return resp.json()

    def storage_request(
        self,
        method: str,
        path: str,
        content: Optional[bytes] = None,
        content_type: Optional[str] = None,
        json_body: Optional[Any] = None,
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> httpx.Response:
        extra: Dict[str, str] = {}
        if content_type:
            extra["Content-Type"] = content_type
        if extra_headers:
            extra.update(extra_headers)
        try:
            with httpx.Client(timeout=max(self._timeout, 60.0), transport=self._transport) as client:
                resp = client.request(
                    method=method,
                    url=self._url("/storage/v1", path),
                    headers=self._headers(extra),
                    content=content,
                    json=json_body,
                )
        except httpx.RequestError as exc:
            raise CloudOfflineError(f"Network unavailable during storage transfer: {type(exc).__name__}") from exc
        return self._handle_response(resp)
