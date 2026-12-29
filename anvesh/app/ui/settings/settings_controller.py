"""Controller wiring DRISHTI Settings controls to real services, diagnostics, and backups."""
from __future__ import annotations

import csv
import ctypes
import hashlib
import json
import logging
import os
import platform
import shutil
import sqlite3
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import httpx
from sqlalchemy import func, select

from anvesh.app.auth.account_context import AccountContext
from anvesh.app.config.settings import Settings
from anvesh.app.database.session import session_scope
from anvesh.app.models.document import Document
from anvesh.app.models.retrieval_models import DocumentChunk
from anvesh.app.models.search_cache import SearchCache
from anvesh.app.services.cloud.sync_service import SyncService
from anvesh.app.services.research.citation_formatter import CitationFormatter
from anvesh.app.services.retrieval.indexing_service import IndexingService
from anvesh.app.ui.animations.animation_manager import AnimationManager
from anvesh.app.ui.settings.settings_repository import SettingsRepository

logger = logging.getLogger(__name__)

_SECRET_SERVICE = "DRISHTI.Secrets"


def _dir_size_bytes(path: Optional[Path]) -> int:
    if not path or not path.exists():
        return 0
    total = 0
    try:
        for p in path.rglob("*"):
            if p.is_file():
                try:
                    total += p.stat().st_size
                except OSError:
                    pass
    except OSError:
        pass
    return total


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _format_bytes(n: int) -> str:
    if n < 1024:
        return f"{n} B"
    if n < 1024 ** 2:
        return f"{n / 1024:.1f} KiB"
    if n < 1024 ** 3:
        return f"{n / (1024 ** 2):.2f} MiB"
    return f"{n / (1024 ** 3):.2f} GiB"


def _get_process_memory_mb() -> Optional[float]:
    """Read real current process RSS memory without requiring psutil on Windows."""
    try:
        if os.name == "nt":
            class _PMC(ctypes.Structure):
                _fields_ = [
                    ("cb", ctypes.c_ulong),
                    ("PageFaultCount", ctypes.c_ulong),
                    ("PeakWorkingSetSize", ctypes.c_size_t),
                    ("WorkingSetSize", ctypes.c_size_t),
                    ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                    ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                    ("PagefileUsage", ctypes.c_size_t),
                    ("PeakPagefileUsage", ctypes.c_size_t),
                ]
            pmc = _PMC()
            pmc.cb = ctypes.sizeof(_PMC)
            handle = ctypes.windll.kernel32.GetCurrentProcess()
            if ctypes.windll.psapi.GetProcessMemoryInfo(handle, ctypes.byref(pmc), pmc.cb):
                return pmc.WorkingSetSize / (1024.0 * 1024.0)
    except Exception:
        pass
    return None


class SettingsController:
    """Connects DRISHTI Settings Control Centre to live app services securely."""

    def __init__(
        self,
        settings: Settings,
        repo: SettingsRepository,
        account_context: Optional[AccountContext] = None,
    ) -> None:
        self.settings = settings
        self.repo = repo
        self.account_context = account_context

    def update_settings_ref(self, settings: Settings) -> None:
        self.settings = settings

    # ─── Secure API Key Store (OS Keyring — never logged, never exported) ───

    def set_secret(self, name: str, value: str) -> Tuple[bool, str]:
        clean = (value or "").strip()
        try:
            import keyring
            if not clean:
                try:
                    keyring.delete_password(_SECRET_SERVICE, name)
                except Exception:
                    pass
                return True, "Credential removed from OS Credential Store."
            keyring.set_password(_SECRET_SERVICE, name, clean)
            return True, "Credential saved securely in OS Credential Store."
        except Exception as exc:
            return False, f"OS Credential Store unavailable ({type(exc).__name__})."

    def get_secret_masked(self, name: str, env_fallback: str = "") -> Tuple[bool, str]:
        val = ""
        try:
            import keyring
            val = keyring.get_password(_SECRET_SERVICE, name) or ""
        except Exception:
            val = ""
        if not val and env_fallback:
            val = env_fallback
        if not val:
            return False, "Not configured"
        tail = val[-4:] if len(val) >= 4 else "••••"
        return True, f"Configured (••••{tail})"

    # ─── Overview & Storage Stats (all real data) ───

    def collect_overview_stats(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {
            "user_email": None,
            "user_verified": False,
            "user_offline": False,
            "workspace_dir": str(self.settings.workspace_dir),
            "sync_summary": "Local Only",
            "documents": 0,
            "indexed_documents": 0,
            "chunks": 0,
            "faiss_vectors": 0,
            "fts5_rows": 0,
            "consistent": True,
            "embedding_model": self.settings.embedding_model,
            "embedding_device": "cpu",
            "is_fallback": False,
            "storage_total": _dir_size_bytes(self.settings.workspace_dir),
        }
        if self.account_context:
            u = self.account_context.get_current_user()
            if u:
                out["user_email"] = u.email
                out["user_verified"] = u.email_verified
                out["user_offline"] = u.is_offline
        try:
            with session_scope() as session:
                idx = IndexingService(session, settings=self.settings, auto_sync=False)
                st = idx.get_index_stats()
                out["documents"] = st["total_documents"]
                out["indexed_documents"] = st["indexed_documents"]
                out["chunks"] = st["total_chunks"]
                out["faiss_vectors"] = st["faiss_vectors"]
                out["fts5_rows"] = st["fts5_rows"]
                out["consistent"] = st["consistent"]
                out["embedding_model"] = st["embedding_model"]
                out["embedding_device"] = st["embedding_device"]
                out["is_fallback"] = st["is_fallback_embedder"]
                if self.account_context:
                    sync_st = SyncService(session, self.settings, self.account_context).get_sync_status()
                    out["sync_summary"] = sync_st["summary"]
        except Exception as exc:
            logger.debug("Overview stats check warning: %s", exc)
        return out

    def get_storage_breakdown(self) -> List[Tuple[str, int, str]]:
        db_file = self.settings.database_dir / "anvesh.sqlite3"
        items = [
            ("Original Documents", _dir_size_bytes(self.settings.documents_dir)),
            ("Extracted Text", _dir_size_bytes(self.settings.extracted_text_dir)),
            ("SQLite Database", db_file.stat().st_size if db_file.exists() else 0),
            ("FAISS Vector Index", _dir_size_bytes(self.settings.index_dir)),
            ("Embedding Cache", _dir_size_bytes(self.settings.embeddings_dir)),
            ("Discovery Cache", _dir_size_bytes(self.settings.cache_dir)),
            ("Logs", _dir_size_bytes(self.settings.logs_dir)),
        ]
        return [(name, size, _format_bytes(size)) for name, size in items]

    def get_performance_snapshot(self) -> Dict[str, Any]:
        rss = _get_process_memory_mb()
        disk = shutil.disk_usage(self.settings.workspace_dir)
        return {
            "python_version": platform.python_version(),
            "platform": f"{platform.system()} {platform.release()}",
            "cpu_count": os.cpu_count() or 1,
            "process_rss_mb": round(rss, 1) if rss is not None else None,
            "disk_free_gb": round(disk.free / (1024 ** 3), 2),
            "disk_total_gb": round(disk.total / (1024 ** 3), 2),
        }

    # ─── Cache & Maintenance ───

    def clear_discovery_cache(self) -> Tuple[bool, str]:
        try:
            with session_scope() as session:
                deleted = session.query(SearchCache).delete()
            return True, f"Cleared {deleted} cached scholarly search response(s)."
        except Exception as exc:
            return False, f"Failed to clear cache: {exc}"

    def clear_temp_files(self) -> Tuple[bool, str]:
        removed = 0
        for folder in (self.settings.cache_dir, self.settings.index_dir, self.settings.documents_dir):
            if not folder.exists():
                continue
            for p in folder.rglob("*"):
                if p.is_file() and p.suffix.lower() in (".tmp", ".part"):
                    try:
                        p.unlink()
                        removed += 1
                    except OSError:
                        pass
        return True, f"Removed {removed} temporary file(s)."

    # ─── Diagnostics & Integrity Checks ───

    def run_sqlite_integrity_check(self) -> Tuple[bool, str]:
        db_file = self.settings.database_dir / "anvesh.sqlite3"
        if not db_file.exists():
            return False, "Database file does not exist."
        try:
            conn = sqlite3.connect(f"file:{db_file}?mode=ro", uri=True)
            row = conn.execute("PRAGMA integrity_check").fetchone()
            conn.close()
            result = str(row[0]) if row else "unknown"
            return (result.lower() == "ok"), f"SQLite integrity_check: {result}"
        except Exception as exc:
            return False, f"Integrity check error: {exc}"

    def test_supabase_connectivity(self) -> Tuple[bool, str]:
        if not self.settings.is_supabase_configured:
            return False, "Not configured (add SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY to .env)."
        try:
            r = httpx.get(
                f"{self.settings.supabase_url.rstrip('/')}/auth/v1/settings",
                headers={"apikey": self.settings.supabase_publishable_key},
                timeout=10.0,
            )
            if r.status_code == 200:
                return True, "Connected (Supabase Auth reachable, HTTP 200)."
            return False, f"Failed (HTTP {r.status_code})."
        except httpx.RequestError as exc:
            return False, f"Unreachable ({type(exc).__name__})."

    def test_openrouter_connectivity(self) -> Tuple[bool, str]:
        key = self._resolve_openrouter_key()
        if not key:
            return False, "Not configured (no OpenRouter API key)."
        try:
            r = httpx.get(
                "https://openrouter.ai/api/v1/models",
                headers={"Authorization": f"Bearer {key}"},
                timeout=10.0,
            )
            if r.status_code == 200:
                return True, "Connected (OpenRouter API responded HTTP 200)."
            if r.status_code in (401, 403):
                return False, f"Authentication failed (HTTP {r.status_code}). Check your API key."
            return False, f"Failed (HTTP {r.status_code})."
        except httpx.RequestError as exc:
            return False, f"Unreachable ({type(exc).__name__})."

    def test_ollama_connectivity(self, base_url: str = "http://localhost:11434") -> Tuple[bool, str]:
        url = (base_url or "http://localhost:11434").rstrip("/") + "/api/tags"
        try:
            r = httpx.get(url, timeout=4.0)
            if r.status_code == 200:
                models = [m.get("name", "") for m in r.json().get("models", [])]
                return True, f"Connected ({len(models)} local model(s) available)."
            return False, f"Responded HTTP {r.status_code}."
        except httpx.RequestError:
            return False, "Not running locally (could not connect to Ollama)."

    def test_research_apis(self) -> Dict[str, Tuple[bool, str]]:
        out: Dict[str, Tuple[bool, str]] = {}
        checks = [
            ("OpenAlex", "https://api.openalex.org/works?per-page=1"),
            ("Crossref", "https://api.crossref.org/works?rows=1"),
            ("Semantic Scholar", "https://api.semanticscholar.org/graph/v1/paper/search?query=rag&limit=1"),
        ]
        for name, url in checks:
            try:
                r = httpx.get(url, timeout=8.0, headers={"User-Agent": "DRISHTI-Research/0.5"})
                out[name] = (r.status_code == 200, f"HTTP {r.status_code}")
            except httpx.RequestError as exc:
                out[name] = (False, f"Offline ({type(exc).__name__})")
        scopus_ok = bool(self.settings.scopus_api_key)
        out["Scopus"] = (scopus_ok, "API key present" if scopus_ok else "Not configured")
        return out

    def _resolve_openrouter_key(self) -> str:
        try:
            import keyring
            k = keyring.get_password(_SECRET_SERVICE, "openrouter_api_key")
            if k:
                return k
        except Exception:
            pass
        return self.settings.openrouter_api_key or ""

    # ─── Backup, Restore & Library Export ───

    def _backups_dir(self) -> Path:
        custom = self.repo.get("workspace/backup_dir")
        bdir = Path(custom) if custom else (self.settings.workspace_dir / "backups")
        bdir.mkdir(parents=True, exist_ok=True)
        return bdir

    def list_backups(self) -> List[Dict[str, Any]]:
        bdir = self._backups_dir()
        rows = []
        for zp in sorted(bdir.glob("drishti_backup_*.zip"), reverse=True):
            st = zp.stat()
            rows.append({
                "path": str(zp),
                "name": zp.name,
                "size": _format_bytes(st.st_size),
                "created_at": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            })
        return rows

    def create_backup(self) -> Tuple[bool, str, Optional[Path]]:
        """Create a validated local zip backup with SHA-256 manifest (excludes secrets)."""
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        zip_path = self._backups_dir() / f"drishti_backup_{ts}.zip"
        db_file = self.settings.database_dir / "anvesh.sqlite3"
        manifest: Dict[str, Any] = {
            "product": "DRISHTI",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "files": {},
        }
        try:
            with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                if db_file.exists():
                    # Safe consistent SQLite backup snapshot
                    tmp_db = zip_path.with_suffix(".sqlite3.tmp")
                    src = sqlite3.connect(str(db_file))
                    dst = sqlite3.connect(str(tmp_db))
                    src.backup(dst)
                    dst.close()
                    src.close()
                    data = tmp_db.read_bytes()
                    tmp_db.unlink(missing_ok=True)
                    zf.writestr("database/anvesh.sqlite3", data)
                    manifest["files"]["database/anvesh.sqlite3"] = _sha256_bytes(data)

                cfg_bytes = self.repo.export_non_secret_json().encode("utf-8")
                zf.writestr("config/settings.json", cfg_bytes)
                manifest["files"]["config/settings.json"] = _sha256_bytes(cfg_bytes)

                zf.writestr("manifest.json", json.dumps(manifest, indent=2))
            return True, f"Backup created: {zip_path.name}", zip_path
        except Exception as exc:
            zip_path.unlink(missing_ok=True)
            return False, f"Backup failed: {exc}", None

    def validate_backup(self, zip_path: Path) -> Tuple[bool, str]:
        if not zip_path.exists():
            return False, "Backup archive not found."
        try:
            with zipfile.ZipFile(zip_path, "r") as zf:
                if "manifest.json" not in zf.namelist():
                    return False, "Backup is missing manifest.json."
                manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
                if manifest.get("product") != "DRISHTI":
                    return False, "Backup archive is not a valid DRISHTI backup."
                for rel, expected in manifest.get("files", {}).items():
                    if rel not in zf.namelist():
                        return False, f"Missing file in backup: {rel}"
                    actual = _sha256_bytes(zf.read(rel))
                    if actual != expected:
                        return False, f"Integrity check failed for {rel}."
            return True, f"Backup valid ({len(manifest.get('files', {}))} file(s) verified)."
        except Exception as exc:
            return False, f"Invalid backup archive: {exc}"

    def export_library_metadata(self, target_path: Path, fmt: str = "json") -> Tuple[bool, str]:
        try:
            with session_scope() as session:
                docs = [d.to_dict() for d in session.scalars(select(Document).order_by(Document.title)).all()]

            if fmt == "json":
                safe_docs = []
                for d in docs:
                    safe_docs.append({
                        k: (v.isoformat() if isinstance(v, datetime) else v)
                        for k, v in d.items()
                    })
                target_path.write_text(json.dumps(safe_docs, indent=2), encoding="utf-8")
            elif fmt == "csv":
                cols = ["id", "title", "authors", "year", "journal", "doi", "status", "reading_status", "page_count"]
                with target_path.open("w", newline="", encoding="utf-8") as fh:
                    writer = csv.DictWriter(fh, fieldnames=cols)
                    writer.writeheader()
                    for d in docs:
                        writer.writerow({c: d.get(c, "") for c in cols})
            elif fmt == "bibtex":
                entries = []
                for d in docs:
                    authors_raw = d.get("authors") or ""
                    authors_list = [a.strip() for a in authors_raw.split(",") if a.strip()]
                    entries.append(CitationFormatter.format_bibtex({
                        "title": d.get("title", ""),
                        "authors": authors_list,
                        "year": d.get("year"),
                        "journal": d.get("journal", ""),
                        "doi": d.get("doi", ""),
                        "abstract": d.get("abstract", ""),
                    }))
                target_path.write_text("\n\n".join(entries), encoding="utf-8")
            else:
                return False, f"Unsupported export format: {fmt}"
            return True, f"Exported {len(docs)} record(s) to {target_path.name}."
        except Exception as exc:
            return False, f"Export failed: {exc}"

    def read_log_tail(self, max_lines: int = 200) -> str:
        log_file = self.settings.logs_dir / "anvesh.log"
        if not log_file.exists():
            return "No log entries recorded yet."
        try:
            lines = log_file.read_text(encoding="utf-8", errors="ignore").splitlines()
            return "\n".join(lines[-max_lines:])
        except Exception as exc:
            return f"Could not read log file: {exc}"

    def apply_motion_setting(self) -> None:
        reduced = bool(self.repo.get("appearance/reduced_motion"))
        speed = str(self.repo.get("appearance/animation_speed"))
        AnimationManager.instance().set_reduced_motion(reduced or speed == "Off", persist=True)
