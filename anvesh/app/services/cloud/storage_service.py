from __future__ import annotations

import hashlib
import logging
import mimetypes
import os
import re
from pathlib import Path
from typing import Optional, Tuple

from anvesh.app.services.cloud.supabase_client import CloudError, SupabaseClient

logger = logging.getLogger(__name__)

_UUID_RE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
_MAX_UPLOAD_BYTES = 100 * 1024 * 1024  # 100 MiB (matches private-documents bucket policy)
_ALLOWED_MIME_TYPES = {
    "application/pdf",
    "text/plain",
    "text/markdown",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def compute_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_filename(filename: str) -> str:
    base = Path(filename or "document.pdf").name
    cleaned = re.sub(r"[^A-Za-z0-9._\-]", "_", base).strip("._")
    if not cleaned:
        cleaned = "document.pdf"
    return cleaned[:100]


def build_safe_object_path(user_id: str, document_id: str, filename: str) -> str:
    """
    Build validated private storage path: <USER_UUID>/<DOCUMENT_UUID>/<safe_filename>.
    Prevents path traversal and non-UUID prefix injection.
    """
    uid = (user_id or "").strip()
    did = (document_id or "").strip()
    if not _UUID_RE.match(uid):
        raise ValueError("Invalid user_id UUID for storage path.")
    if not _UUID_RE.match(did):
        raise ValueError("Invalid document_id UUID for storage path.")
    safe_name = _safe_filename(filename)
    path = f"{uid}/{did}/{safe_name}"
    if ".." in path or path.startswith("/") or "\\" in path:
        raise ValueError("Unsafe storage path rejected.")
    return path


def _resolve_mime(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".pdf":
        return "application/pdf"
    if ext == ".md":
        return "text/markdown"
    if ext == ".txt":
        return "text/plain"
    if ext == ".docx":
        return "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    guessed, _ = mimetypes.guess_type(str(path))
    return guessed or "application/octet-stream"


class StorageService:
    """
    Manages private Supabase Storage uploads/downloads with strict path validation,
    MIME/size checks, atomic downloads, and SHA-256 content-hash verification.
    """

    def __init__(self, client: SupabaseClient, bucket: Optional[str] = None) -> None:
        self.client = client
        self.bucket = bucket or client.settings.supabase_documents_bucket

    def _validate_object_path(self, object_path: str) -> str:
        clean = (object_path or "").strip()
        if not clean or ".." in clean or clean.startswith("/") or "\\" in clean:
            raise CloudError("Invalid or unsafe storage object path.")
        parts = clean.split("/")
        if len(parts) < 3 or not _UUID_RE.match(parts[0]) or not _UUID_RE.match(parts[1]):
            raise CloudError("Object path must follow <user_uuid>/<document_uuid>/<filename>.")
        return clean

    def upload_document(
        self,
        local_path: Path,
        user_id: str,
        document_id: str,
        expected_hash: Optional[str] = None,
    ) -> Tuple[str, str]:
        """
        Upload a file into the user's private storage prefix and return (object_path, sha256_hash).
        Validates file existence, size, MIME type, and integrity hash.
        """
        if not local_path.exists() or not local_path.is_file():
            raise CloudError(f"Local document file not found: {local_path.name}")
        size = local_path.stat().st_size
        if size <= 0:
            raise CloudError("Cannot upload an empty file.")
        if size > _MAX_UPLOAD_BYTES:
            raise CloudError("File exceeds the 100 MiB storage limit.")

        mime = _resolve_mime(local_path)
        if mime not in _ALLOWED_MIME_TYPES:
            raise CloudError(f"Unsupported MIME type for private storage: {mime}")

        sha256 = compute_sha256(local_path)
        if expected_hash and sha256 != expected_hash:
            raise CloudError("Local file integrity check failed (SHA-256 mismatch before upload).")

        obj_path = build_safe_object_path(user_id, document_id, local_path.name)
        data = local_path.read_bytes()
        self.client.storage_request(
            method="POST",
            path=f"object/{self.bucket}/{obj_path}",
            content=data,
            content_type=mime,
            extra_headers={"x-upsert": "true"},
        )
        logger.info("Uploaded private document object (doc_id=%s, bytes=%d)", document_id, size)
        return obj_path, sha256

    def download_document(
        self,
        object_path: str,
        destination_path: Path,
        expected_hash: Optional[str] = None,
    ) -> str:
        """
        Download a file from private storage atomically (temp file -> os.replace)
        and verify SHA-256 integrity before committing.
        """
        safe_path = self._validate_object_path(object_path)
        resp = self.client.storage_request(
            method="GET",
            path=f"object/authenticated/{self.bucket}/{safe_path}",
        )
        destination_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = destination_path.with_suffix(destination_path.suffix + ".part")
        try:
            tmp_path.write_bytes(resp.content)
            actual_hash = compute_sha256(tmp_path)
            if expected_hash and actual_hash != expected_hash:
                tmp_path.unlink(missing_ok=True)
                raise CloudError("Downloaded file failed SHA-256 integrity verification.")
            os.replace(str(tmp_path), str(destination_path))
            return actual_hash
        except Exception:
            tmp_path.unlink(missing_ok=True)
            raise

    def delete_document(self, object_path: str) -> None:
        safe_path = self._validate_object_path(object_path)
        self.client.storage_request(
            method="DELETE",
            path=f"object/{self.bucket}/{safe_path}",
        )
        logger.info("Deleted private document object.")

    def create_signed_url(self, object_path: str, expires_in_seconds: int = 120) -> str:
        """Generate a short-lived signed URL (default 2 min; max 1 hour)."""
        safe_path = self._validate_object_path(object_path)
        ttl = max(30, min(3600, int(expires_in_seconds)))
        resp = self.client.storage_request(
            method="POST",
            path=f"object/sign/{self.bucket}/{safe_path}",
            json_body={"expiresIn": ttl},
        )
        data = resp.json()
        signed = data.get("signedURL") or data.get("signedUrl") or ""
        if not signed:
            raise CloudError("Server did not return a signed URL.")
        if signed.startswith("/"):
            return f"{self.client.settings.supabase_url.rstrip('/')}/storage/v1{signed}"
        return signed
