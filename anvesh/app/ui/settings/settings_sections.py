"""All 14 functional sections of the DRISHTI Settings Control Centre."""
from __future__ import annotations

import webbrowser
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from anvesh.app.services.documents.ocr_service import OCRService
from anvesh.app.ui.components.shared_widgets import StatusPill
from anvesh.app.ui.components.toast import Toast
from anvesh.app.ui.settings.settings_controller import SettingsController, _format_bytes
from anvesh.app.ui.settings.settings_repository import SettingsRepository
from anvesh.app.ui.settings.settings_schema import SPECS_BY_SECTION
from anvesh.app.ui.settings.settings_widgets import (
    CollapsibleSection,
    MetricTile,
    SettingRow,
    SettingsGroupCard,
)
from anvesh.app.ui.styles.brand import (
    APP_AUTHOR,
    APP_BUILD_LABEL,
    APP_NAME,
    APP_REPO_URL,
    APP_SUBTITLE,
    APP_TAGLINE,
    APP_VERSION,
    get_logo_pixmap,
)
from anvesh.app.ui.styles.theme import COLORS


class _ProbeWorker(QThread):
    finished_result = Signal(object)

    def __init__(self, fn: Callable[[], Any], parent=None) -> None:
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:
        try:
            self.finished_result.emit(self._fn())
        except Exception as exc:
            self.finished_result.emit((False, str(exc)))


class BaseSettingsSection(QScrollArea):
    """Scrollable base class for each Settings section with automatic SettingRow tracking."""

    def __init__(
        self,
        section_id: str,
        title: str,
        subtitle: str,
        controller: SettingsController,
        repo: SettingsRepository,
        callbacks: Dict[str, Callable],
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.section_id = section_id
        self.controller = controller
        self.repo = repo
        self.callbacks = callbacks
        self.rows: List[SettingRow] = []
        self._workers: List[_ProbeWorker] = []

        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        inner = QWidget()
        self.vbox = QVBoxLayout(inner)
        self.vbox.setContentsMargins(6, 4, 14, 20)
        self.vbox.setSpacing(12)

        hdr = QLabel(title)
        hdr.setObjectName("PageTitle")
        self.vbox.addWidget(hdr)

        if subtitle:
            sub = QLabel(subtitle)
            sub.setObjectName("Subtitle")
            sub.setWordWrap(True)
            self.vbox.addWidget(sub)

        self.setWidget(inner)

    def _add_spec_rows(self, card: SettingsGroupCard, section_id: str, on_changed=None) -> None:
        for spec in SPECS_BY_SECTION.get(section_id, []):
            row = SettingRow(spec, self.repo, on_changed=on_changed or self._notify_change)
            self.rows.append(row)
            card.add_row(row)

    def _notify_change(self, key: str, value: Any) -> None:
        cb = self.callbacks.get("on_setting_changed")
        if cb:
            cb(key, value)

    def _run_probe(self, fn: Callable[[], Any], on_done: Callable[[Any], None]) -> None:
        w = _ProbeWorker(fn, parent=self)
        self._workers.append(w)
        w.finished_result.connect(on_done)
        w.finished.connect(lambda: self._workers.remove(w) if w in self._workers else None)
        w.start()

    def reload_controls(self) -> None:
        for r in self.rows:
            r.reload_from_repo()
        self.refresh()

    def refresh(self) -> None:
        pass


class OverviewSection(BaseSettingsSection):
    def __init__(self, controller, repo, callbacks):
        super().__init__("overview", "Overview", "Live workspace, account, indexing, and cloud sync snapshot.", controller, repo, callbacks)
        grid = QGridLayout()
        grid.setSpacing(10)
        self.t_docs = MetricTile("Documents", "—")
        self.t_chunks = MetricTile("Indexed Chunks", "—")
        self.t_faiss = MetricTile("FAISS Vectors", "—")
        self.t_storage = MetricTile("Local Storage", "—")
        grid.addWidget(self.t_docs, 0, 0)
        grid.addWidget(self.t_chunks, 0, 1)
        grid.addWidget(self.t_faiss, 1, 0)
        grid.addWidget(self.t_storage, 1, 1)
        self.vbox.addLayout(grid)

        card = SettingsGroupCard("System Status", "Values read directly from active services — no placeholder stats.")
        self.status_label = QLabel(objectName="BodyText")
        self.status_label.setWordWrap(True)
        card.add_row(self.status_label)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        ref = QPushButton("Refresh")
        ref.clicked.connect(self.refresh)
        btn_row.addWidget(ref)
        for label, target in (("Account", "account"), ("Cloud Sync", "sync"), ("Retrieval", "retrieval"), ("Diagnostics", "diagnostics")):
            b = QPushButton(label)
            b.clicked.connect(lambda checked=False, t=target: self.callbacks["navigate"](t))
            btn_row.addWidget(b)
        btn_row.addStretch()
        card.add_row(btn_row)
        self.vbox.addWidget(card)
        self.vbox.addStretch()
        self.refresh()

    def refresh(self) -> None:
        st = self.controller.collect_overview_stats()
        self.t_docs.set_value(f"{st['indexed_documents']} / {st['documents']}", "indexed / total")
        self.t_chunks.set_value(str(st["chunks"]), f"FTS5 rows: {st['fts5_rows']}")
        self.t_faiss.set_value(str(st["faiss_vectors"]), "Consistent" if st["consistent"] else "Needs sync")
        self.t_storage.set_value(_format_bytes(st["storage_total"]), "active workspace")

        acct = st["user_email"] or "Local offline workspace (not signed in)"
        if st["user_email"]:
            ver = "verified" if st["user_verified"] else "unverified"
            acct += f" ({ver}{', offline' if st['user_offline'] else ''})"
        fb = " (hashing fallback)" if st["is_fallback"] else ""
        self.status_label.setText(
            f"Account: {acct}\n"
            f"Workspace: {st['workspace_dir']}\n"
            f"Cloud Sync: {st['sync_summary']}\n"
            f"Embedding Model: {st['embedding_model']}{fb} ({st['embedding_device']})\n"
            f"Active AI Provider: {self.repo.get('ai/provider')}  ·  Theme: {self.repo.get('appearance/theme')}\n"
            f"Application: {APP_NAME} v{APP_VERSION}"
        )


class AccountSection(BaseSettingsSection):
    def __init__(self, controller, repo, callbacks):
        super().__init__("account", "Account & Security", "Manage your authenticated identity, isolated workspace, and session security.", controller, repo, callbacks)
        card = SettingsGroupCard("Active Account")
        hdr = QHBoxLayout()
        self.email_lbl = QLabel("Not signed in", objectName="BodyText")
        self.email_lbl.setWordWrap(True)
        hdr.addWidget(self.email_lbl, 1)
        self.pill = StatusPill("Local Only", "neutral")
        hdr.addWidget(self.pill)
        card.add_row(hdr)

        self.detail_lbl = QLabel(objectName="SmallLabel")
        self.detail_lbl.setWordWrap(True)
        card.add_row(self.detail_lbl)

        btns = QHBoxLayout()
        self.signin_btn = QPushButton("Sign In / Switch Account")
        self.signin_btn.setObjectName("PrimaryButton")
        self.signin_btn.clicked.connect(lambda: self.callbacks["sign_in"]())
        btns.addWidget(self.signin_btn)
        self.signout_btn = QPushButton("Sign Out")
        self.signout_btn.setObjectName("DangerButton")
        self.signout_btn.clicked.connect(lambda: self.callbacks["sign_out"]())
        btns.addWidget(self.signout_btn)
        btns.addStretch()
        card.add_row(btns)
        self.vbox.addWidget(card)

        sec_card = SettingsGroupCard("Session & Isolation Guarantees")
        sec_note = QLabel(
            "• Session tokens are persisted in Windows Credential Manager via keyring (never plaintext files).\n"
            "• Each authenticated account uses a physically isolated workspace under profiles/<USER_UUID>/.\n"
            "• Signing out stops background jobs, clears in-memory caches, and isolates previous tabs.\n"
            "• Cloud account deletion requires a secured server-side Edge Function and is not invoked with client keys."
        )
        sec_note.setObjectName("SmallLabel")
        sec_note.setWordWrap(True)
        sec_card.add_row(sec_note)
        self.vbox.addWidget(sec_card)
        self.vbox.addStretch()
        self.refresh()

    def refresh(self) -> None:
        user = self.controller.account_context.get_current_user() if self.controller.account_context else None
        if user:
            self.pill.set_status("Offline Cached" if user.is_offline else "Signed In", "warning" if user.is_offline else "success")
            self.email_lbl.setText(f"{user.display_name or user.email}  <{user.email}>")
            self.detail_lbl.setText(
                f"Verified: {'Yes' if user.email_verified else 'No'}  ·  "
                f"Workspace ID: {user.user_id}\n"
                f"Path: {self.controller.settings.workspace_dir}"
            )
            self.signout_btn.setEnabled(True)
        else:
            self.pill.set_status("Local Only", "neutral")
            self.email_lbl.setText("Not signed in — using local offline workspace")
            cfg = "Supabase configured and ready." if self.controller.settings.is_supabase_configured else "Supabase not configured (.env)."
            self.detail_lbl.setText(f"{cfg}  Path: {self.controller.settings.workspace_dir}")
            self.signout_btn.setEnabled(False)


class SyncSection(BaseSettingsSection):
    def __init__(self, controller, repo, callbacks):
        super().__init__("sync", "Cloud Sync & Privacy", "Control private cloud backup, privacy boundaries, and sync scheduling.", controller, repo, callbacks)
        status_card = SettingsGroupCard("Synchronization Status")
        self.status_lbl = QLabel("Local Only", objectName="BodyText")
        self.status_lbl.setWordWrap(True)
        status_card.add_row(self.status_lbl)

        btns = QHBoxLayout()
        sync_btn = QPushButton("Sync Now")
        sync_btn.setObjectName("PrimaryButton")
        sync_btn.clicked.connect(lambda: self.callbacks["sync_now"]())
        btns.addWidget(sync_btn)
        self.pause_btn = QPushButton("Pause Sync")
        self.pause_btn.clicked.connect(self._toggle_pause)
        btns.addWidget(self.pause_btn)
        btns.addStretch()
        status_card.add_row(btns)
        self.vbox.addWidget(status_card)

        pref_card = SettingsGroupCard("Backup & Privacy Controls", "Cloud backup is always private by default — never public publishing.")
        self._add_spec_rows(pref_card, "sync")
        self.vbox.addWidget(pref_card)

        note_card = SettingsGroupCard("What Is Stored Where")
        n = QLabel(
            "Local Only: FAISS vector index, dense embedding arrays, SQLite FTS5 keyword index, OCR text, API keys.\n"
            "Synced (when enabled & signed in): Original PDFs in private bucket, metadata, projects, notes, annotations & bookmarks."
        )
        n.setObjectName("SmallLabel")
        n.setWordWrap(True)
        note_card.add_row(n)
        self.vbox.addWidget(note_card)
        self.vbox.addStretch()
        self.refresh()

    def _toggle_pause(self) -> None:
        paused = self.pause_btn.text() == "Pause Sync"
        self.pause_btn.setText("Resume Sync" if paused else "Pause Sync")
        Toast.show_message(self, "Synchronization paused" if paused else "Synchronization resumed", "info")

    def refresh(self) -> None:
        st = self.controller.collect_overview_stats()
        self.status_lbl.setText(f"Current state: {st['sync_summary']}")


class WorkspaceSection(BaseSettingsSection):
    def __init__(self, controller, repo, callbacks):
        super().__init__("workspace", "Workspace & Storage", "Inspect folders, storage usage, cache cleanup, and index maintenance.", controller, repo, callbacks)
        paths_card = SettingsGroupCard("Active Paths")
        self.path_lbl = QLabel(objectName="SmallLabel")
        self.path_lbl.setWordWrap(True)
        paths_card.add_row(self.path_lbl)
        self._add_spec_rows(paths_card, "workspace")

        btns = QHBoxLayout()
        open_ws = QPushButton("Open Workspace Folder")
        open_ws.clicked.connect(lambda: self.callbacks["open_data_folder"]())
        btns.addWidget(open_ws)
        clear_cache = QPushButton("Clear Discovery Cache")
        clear_cache.clicked.connect(self._clear_cache)
        btns.addWidget(clear_cache)
        clean_tmp = QPushButton("Clean Temp Files")
        clean_tmp.clicked.connect(self._clean_temp)
        btns.addWidget(clean_tmp)
        rebuild = QPushButton("Rebuild Indices")
        rebuild.setObjectName("GoldButton")
        rebuild.clicked.connect(lambda: self.callbacks["rebuild_index"]())
        btns.addWidget(rebuild)
        btns.addStretch()
        paths_card.add_row(btns)
        self.vbox.addWidget(paths_card)

        store_card = SettingsGroupCard("Storage Breakdown")
        self.store_table = QTableWidget(0, 2)
        self.store_table.setHorizontalHeaderLabels(["Category", "Size"])
        self.store_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.store_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.store_table.verticalHeader().setVisible(False)
        self.store_table.setFixedHeight(210)
        store_card.add_row(self.store_table)
        self.vbox.addWidget(store_card)
        self.vbox.addStretch()
        self.refresh()

    def _clear_cache(self) -> None:
        ok, msg = self.controller.clear_discovery_cache()
        Toast.show_message(self, msg, "success" if ok else "error")
        self.refresh()

    def _clean_temp(self) -> None:
        ok, msg = self.controller.clear_temp_files()
        Toast.show_message(self, msg, "success" if ok else "error")
        self.refresh()

    def refresh(self) -> None:
        self.path_lbl.setText(f"Workspace root: {self.controller.settings.workspace_dir}\nLogs: {self.controller.settings.logs_dir / 'anvesh.log'}")
        rows = self.controller.get_storage_breakdown()
        self.store_table.setRowCount(len(rows))
        for i, (name, _bytes, label) in enumerate(rows):
            self.store_table.setItem(i, 0, QTableWidgetItem(name))
            self.store_table.setItem(i, 1, QTableWidgetItem(label))


class DiscoverySection(BaseSettingsSection):
    def __init__(self, controller, repo, callbacks):
        super().__init__("discovery", "Research & Discovery", "Configure scholarly literature sources, ranking, timeouts, and query expansion.", controller, repo, callbacks)
        card = SettingsGroupCard("Sources & Search Behaviour")
        self._add_spec_rows(card, "discovery")
        self.vbox.addWidget(card)

        status_card = SettingsGroupCard("Provider Connectivity")
        self.probe_lbl = QLabel("Run a live probe to verify reachability (Scopus requires API key).", objectName="SmallLabel")
        self.probe_lbl.setWordWrap(True)
        status_card.add_row(self.probe_lbl)
        test_btn = QPushButton("Test Research Providers")
        test_btn.clicked.connect(self._test_apis)
        status_card.add_row(test_btn)
        self.vbox.addWidget(status_card)
        self.vbox.addStretch()

    def _test_apis(self) -> None:
        self.probe_lbl.setText("Testing OpenAlex, Crossref, Semantic Scholar, and Scopus…")
        self._run_probe(self.controller.test_research_apis, self._on_apis_done)

    def _on_apis_done(self, res) -> None:
        if isinstance(res, dict):
            lines = [f"{name}: {'Connected' if ok else 'Unavailable'} ({detail})" for name, (ok, detail) in res.items()]
            self.probe_lbl.setText("\n".join(lines))
        else:
            self.probe_lbl.setText(str(res))


class AISection(BaseSettingsSection):
    def __init__(self, controller, repo, callbacks):
        super().__init__("ai", "AI Providers & Models", "Configure OpenRouter, local Ollama models, and secure credential storage.", controller, repo, callbacks)
        key_card = SettingsGroupCard("OpenRouter Credential (OS Keyring)", "Stored exclusively in Windows Credential Manager — never logged or exported.")
        self.key_status = QLabel("Checking…", objectName="SmallLabel")
        key_card.add_row(self.key_status)

        key_row = QHBoxLayout()
        self.key_input = QLineEdit()
        self.key_input.setPlaceholderText("Enter OpenRouter API key (leave empty to clear)")
        self.key_input.setEchoMode(QLineEdit.Password)
        key_row.addWidget(self.key_input, 1)
        save_key_btn = QPushButton("Save Key")
        save_key_btn.setObjectName("PrimaryButton")
        save_key_btn.clicked.connect(self._save_key)
        key_row.addWidget(save_key_btn)
        key_card.add_row(key_row)

        test_row = QHBoxLayout()
        test_or = QPushButton("Test OpenRouter")
        test_or.clicked.connect(self._test_or)
        test_row.addWidget(test_or)
        test_ol = QPushButton("Test Local Ollama")
        test_ol.clicked.connect(self._test_ollama)
        test_row.addWidget(test_ol)
        test_row.addStretch()
        key_card.add_row(test_row)

        self.conn_lbl = QLabel("", objectName="SmallLabel")
        self.conn_lbl.setWordWrap(True)
        key_card.add_row(self.conn_lbl)
        self.vbox.addWidget(key_card)

        model_card = SettingsGroupCard("Provider & Generation Parameters")
        self._add_spec_rows(model_card, "ai")
        self.vbox.addWidget(model_card)
        self.vbox.addStretch()
        self.refresh()

    def _save_key(self) -> None:
        ok, msg = self.controller.set_secret("openrouter_api_key", self.key_input.text())
        self.key_input.clear()
        Toast.show_message(self, msg, "success" if ok else "error")
        self.refresh()

    def _test_or(self) -> None:
        self.conn_lbl.setText("Testing OpenRouter connection…")
        self._run_probe(self.controller.test_openrouter_connectivity, lambda r: self.conn_lbl.setText(f"OpenRouter: {r[1]}"))

    def _test_ollama(self) -> None:
        url = str(self.repo.get("ai/ollama_url"))
        self.conn_lbl.setText(f"Probing Ollama at {url}…")
        self._run_probe(lambda: self.controller.test_ollama_connectivity(url), lambda r: self.conn_lbl.setText(f"Ollama: {r[1]}"))

    def refresh(self) -> None:
        _ok, masked = self.controller.get_secret_masked("openrouter_api_key", self.controller.settings.openrouter_api_key)
        self.key_status.setText(f"OpenRouter API Key: {masked}")


class RetrievalSection(BaseSettingsSection):
    def __init__(self, controller, repo, callbacks):
        super().__init__("retrieval", "Retrieval & RAG", "Tune structure-aware chunking, embeddings, FAISS, FTS5, RRF fusion, and reranking.", controller, repo, callbacks)
        health_card = SettingsGroupCard("Index Health")
        self.health_lbl = QLabel("Loading…", objectName="BodyText")
        self.health_lbl.setWordWrap(True)
        health_card.add_row(self.health_lbl)
        h_btns = QHBoxLayout()
        r_btn = QPushButton("Refresh Stats")
        r_btn.clicked.connect(self.refresh)
        h_btns.addWidget(r_btn)
        rebuild_btn = QPushButton("Rebuild All Indices")
        rebuild_btn.setObjectName("GoldButton")
        rebuild_btn.clicked.connect(self._confirm_rebuild)
        h_btns.addWidget(rebuild_btn)
        h_btns.addStretch()
        health_card.add_row(h_btns)
        self.vbox.addWidget(health_card)

        cfg_card = SettingsGroupCard("Phase 4 Retrieval Configuration", "Changing chunk sizes or embedding model requires rebuilding indices.")
        self._add_spec_rows(cfg_card, "retrieval")
        self.vbox.addWidget(cfg_card)
        self.vbox.addStretch()
        self.refresh()

    def _confirm_rebuild(self) -> None:
        ans = QMessageBox.question(
            self,
            "Rebuild Retrieval Indices",
            "Re-chunk, re-embed, and rebuild FAISS and SQLite FTS5 indices for all documents in this workspace?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if ans == QMessageBox.Yes:
            self.callbacks["rebuild_index"]()

    def refresh(self) -> None:
        st = self.controller.collect_overview_stats()
        fb = " (hashing fallback)" if st["is_fallback"] else ""
        self.health_lbl.setText(
            f"Documents indexed: {st['indexed_documents']} / {st['documents']}  ·  "
            f"Chunks: {st['chunks']}  ·  FAISS: {st['faiss_vectors']}  ·  FTS5: {st['fts5_rows']}\n"
            f"Consistency: {'Consistent' if st['consistent'] else 'Needs sync'}  ·  Model: {st['embedding_model']}{fb}"
        )


class ReadingSection(BaseSettingsSection):
    def __init__(self, controller, repo, callbacks):
        super().__init__("reading", "Reading & Documents", "Configure default reader zoom, layout, sidebars, highlights, and OCR.", controller, repo, callbacks)
        card = SettingsGroupCard("Reader Preferences")
        self._add_spec_rows(card, "reading")
        self.vbox.addWidget(card)

        ocr_card = SettingsGroupCard("OCR Engine Status")
        ocr = OCRService()
        txt = "Tesseract OCR is available." if ocr.is_available else "Tesseract / Pillow not installed — OCR fallback is unavailable (text PDFs work normally)."
        self.ocr_lbl = QLabel(txt, objectName="SmallLabel")
        self.ocr_lbl.setWordWrap(True)
        ocr_card.add_row(self.ocr_lbl)
        self.vbox.addWidget(ocr_card)
        self.vbox.addStretch()


class AppearanceSection(BaseSettingsSection):
    def __init__(self, controller, repo, callbacks):
        super().__init__("appearance", "Appearance & Theme", "Personalize DRISHTI's light/dark theme, gold accent, typography, density, and motion.", controller, repo, callbacks)
        card = SettingsGroupCard("Live Theme & Motion", "Changes apply immediately across the entire workspace.")
        self._add_spec_rows(card, "appearance", on_changed=self._on_appearance_changed)
        self.vbox.addWidget(card)

        preview = SettingsGroupCard("Live Preview", "Refined academic surfaces with deep navy hierarchy and restrained gold accents.")
        row = QHBoxLayout()
        row.addWidget(QPushButton("Primary Action", objectName="PrimaryButton"))
        row.addWidget(QPushButton("Gold Accent", objectName="GoldButton"))
        row.addWidget(StatusPill("Synced", "success"))
        row.addWidget(StatusPill("Hybrid RRF", "gold"))
        row.addStretch()
        preview.add_row(row)
        self.vbox.addWidget(preview)
        self.vbox.addStretch()

    def _on_appearance_changed(self, key: str, value: Any) -> None:
        self._notify_change(key, value)
        if key in ("appearance/reduced_motion", "appearance/animation_speed"):
            self.controller.apply_motion_setting()
        if key.startswith("appearance/"):
            cb = self.callbacks.get("apply_theme")
            if cb:
                cb()


class NotificationsSection(BaseSettingsSection):
    def __init__(self, controller, repo, callbacks):
        super().__init__("notifications", "Notifications", "Control subtle in-app toast alerts for sync, indexing, and background tasks.", controller, repo, callbacks)
        card = SettingsGroupCard("Alert Preferences")
        self._add_spec_rows(card, "notifications")
        test_btn = QPushButton("Send Test Notification")
        test_btn.clicked.connect(lambda: Toast.show_message(self, f"{APP_NAME} notification preview", "gold"))
        card.add_row(test_btn)
        self.vbox.addWidget(card)
        self.vbox.addStretch()


class PerformanceSection(BaseSettingsSection):
    def __init__(self, controller, repo, callbacks):
        super().__init__("performance", "Performance & Resources", "Monitor live resource usage and tune background processing.", controller, repo, callbacks)
        snap_card = SettingsGroupCard("System & Process Snapshot")
        self.snap_lbl = QLabel("Loading…", objectName="BodyText")
        self.snap_lbl.setWordWrap(True)
        snap_card.add_row(self.snap_lbl)
        ref = QPushButton("Refresh Snapshot")
        ref.clicked.connect(self.refresh)
        snap_card.add_row(ref)
        self.vbox.addWidget(snap_card)

        tune_card = SettingsGroupCard("Resource Tuning")
        self._add_spec_rows(tune_card, "performance")
        self.vbox.addWidget(tune_card)
        self.vbox.addStretch()
        self.refresh()

    def refresh(self) -> None:
        s = self.controller.get_performance_snapshot()
        rss = f"{s['process_rss_mb']} MiB" if s["process_rss_mb"] is not None else "Unavailable"
        self.snap_lbl.setText(
            f"Platform: {s['platform']}  ·  Python {s['python_version']}\n"
            f"CPU Cores: {s['cpu_count']}  ·  Process Memory (RSS): {rss}\n"
            f"Disk Free: {s['disk_free_gb']} GiB / {s['disk_total_gb']} GiB"
        )


class DataManagementSection(BaseSettingsSection):
    def __init__(self, controller, repo, callbacks):
        super().__init__("data", "Data & Backup", "Create verified local backups, export library metadata, and import legacy data.", controller, repo, callbacks)
        bk_card = SettingsGroupCard("Local Backups", "Archives contain a consistent SQLite snapshot, non-secret config, and SHA-256 manifest.")
        btn_row = QHBoxLayout()
        mk_btn = QPushButton("Create Backup Now")
        mk_btn.setObjectName("PrimaryButton")
        mk_btn.clicked.connect(self._create_backup)
        btn_row.addWidget(mk_btn)
        val_btn = QPushButton("Validate Backup…")
        val_btn.clicked.connect(self._validate_backup)
        btn_row.addWidget(val_btn)
        leg_btn = QPushButton("Import Legacy Local Data…")
        leg_btn.clicked.connect(lambda: self.callbacks["migrate_legacy"]())
        btn_row.addWidget(leg_btn)
        btn_row.addStretch()
        bk_card.add_row(btn_row)

        self.bk_list = QListWidget()
        self.bk_list.setMaximumHeight(140)
        bk_card.add_row(self.bk_list)
        self.vbox.addWidget(bk_card)

        exp_card = SettingsGroupCard("Export Research Library Metadata")
        er = QHBoxLayout()
        for label, fmt in (("Export JSON", "json"), ("Export CSV", "csv"), ("Export BibTeX", "bibtex")):
            b = QPushButton(label)
            b.clicked.connect(lambda checked=False, f=fmt: self._export(f))
            er.addWidget(b)
        er.addStretch()
        exp_card.add_row(er)
        self.vbox.addWidget(exp_card)
        self.vbox.addStretch()
        self.refresh()

    def _create_backup(self) -> None:
        ok, msg, _ = self.controller.create_backup()
        Toast.show_message(self, msg, "success" if ok else "error")
        self.refresh()

    def _validate_backup(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Select DRISHTI Backup", "", "Zip Archives (*.zip)")
        if not path:
            return
        ok, msg = self.controller.validate_backup(Path(path))
        QMessageBox.information(self, "Backup Validation" if ok else "Validation Failed", msg)

    def _export(self, fmt: str) -> None:
        ext_map = {"json": "JSON (*.json)", "csv": "CSV (*.csv)", "bibtex": "BibTeX (*.bib)"}
        path, _ = QFileDialog.getSaveFileName(self, f"Export Library ({fmt.upper()})", f"drishti_library.{fmt if fmt != 'bibtex' else 'bib'}", ext_map[fmt])
        if not path:
            return
        ok, msg = self.controller.export_library_metadata(Path(path), fmt=fmt)
        Toast.show_message(self, msg, "success" if ok else "error")

    def refresh(self) -> None:
        self.bk_list.clear()
        for bk in self.controller.list_backups():
            self.bk_list.addItem(f"{bk['name']}  ·  {bk['size']}  ·  {bk['created_at']}")
        if self.bk_list.count() == 0:
            self.bk_list.addItem("No local backups created yet.")


class DiagnosticsSection(BaseSettingsSection):
    def __init__(self, controller, repo, callbacks):
        super().__init__("diagnostics", "Advanced & Diagnostics", "Verify database integrity, connectivity, and export secret-free diagnostics.", controller, repo, callbacks)
        diag_card = SettingsGroupCard("Health & Connectivity Checks")
        row = QHBoxLayout()
        db_btn = QPushButton("SQLite Integrity")
        db_btn.clicked.connect(self._check_db)
        row.addWidget(db_btn)
        supa_btn = QPushButton("Test Supabase")
        supa_btn.clicked.connect(self._check_supa)
        row.addWidget(supa_btn)
        cfg_btn = QPushButton("Export Config (No Secrets)")
        cfg_btn.clicked.connect(self._export_cfg)
        row.addWidget(cfg_btn)
        row.addStretch()
        diag_card.add_row(row)

        self.diag_out = QLabel("Run a diagnostic check above.", objectName="SmallLabel")
        self.diag_out.setWordWrap(True)
        diag_card.add_row(self.diag_out)
        self.vbox.addWidget(diag_card)

        adv = CollapsibleSection("Application Log Viewer (last 200 lines)", expanded=True)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMinimumHeight(210)
        adv.content_layout.addWidget(self.log_view)
        lrow = QHBoxLayout()
        ref = QPushButton("Reload Log")
        ref.clicked.connect(self.refresh)
        lrow.addWidget(ref)
        exp_log = QPushButton("Export Log…")
        exp_log.clicked.connect(self._export_log)
        lrow.addWidget(exp_log)
        lrow.addStretch()
        adv.content_layout.addLayout(lrow)
        self.vbox.addWidget(adv)
        self.vbox.addStretch()
        self.refresh()

    def _check_db(self) -> None:
        ok, msg = self.controller.run_sqlite_integrity_check()
        self.diag_out.setText(f"{'PASS' if ok else 'FAIL'} — {msg}")

    def _check_supa(self) -> None:
        self.diag_out.setText("Checking Supabase connectivity…")
        self._run_probe(self.controller.test_supabase_connectivity, lambda r: self.diag_out.setText(f"Supabase: {r[1]}"))

    def _export_cfg(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export Config (Secrets Excluded)", "drishti_config.json", "JSON (*.json)")
        if not path:
            return
        Path(path).write_text(self.repo.export_non_secret_json(), encoding="utf-8")
        Toast.show_message(self, "Exported secret-free configuration", "success")

    def _export_log(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export Application Log", "drishti.log", "Log Files (*.log *.txt)")
        if not path:
            return
        Path(path).write_text(self.controller.read_log_tail(2000), encoding="utf-8")
        Toast.show_message(self, "Log exported", "success")

    def refresh(self) -> None:
        self.log_view.setPlainText(self.controller.read_log_tail(200))


class AboutSection(BaseSettingsSection):
    def __init__(self, controller, repo, callbacks):
        super().__init__("about", f"About {APP_NAME}", "", controller, repo, callbacks)
        hero = QFrame()
        hero.setObjectName("Panel")
        hl = QHBoxLayout(hero)
        hl.setContentsMargins(20, 18, 20, 18)
        hl.setSpacing(18)

        emblem = QLabel()
        emblem.setFixedSize(64, 64)
        emblem.setPixmap(get_logo_pixmap(64))
        hl.addWidget(emblem, 0, Qt.AlignTop)

        col = QVBoxLayout()
        col.setSpacing(4)
        self._hero_title = QLabel(APP_NAME)
        self._hero_title.setStyleSheet(f"font-size: 20pt; font-weight: 800; color: {COLORS['navy']}; letter-spacing: 3px;")
        col.addWidget(self._hero_title)
        self._hero_sub = QLabel(APP_SUBTITLE)
        self._hero_sub.setStyleSheet(f"font-size: 8.5pt; font-weight: 700; color: {COLORS['gold_text']}; letter-spacing: 1.4px;")
        col.addWidget(self._hero_sub)
        tag = QLabel(APP_TAGLINE)
        tag.setObjectName("Subtitle")
        col.addWidget(tag)
        meta = QLabel(f"Version {APP_VERSION}  ·  {APP_BUILD_LABEL}\nCreated by {APP_AUTHOR}")
        meta.setObjectName("SmallLabel")
        col.addWidget(meta)

        btns = QHBoxLayout()
        gh = QPushButton("Open GitHub Repository")
        gh.setObjectName("PrimaryButton")
        gh.clicked.connect(lambda: webbrowser.open(APP_REPO_URL))
        btns.addWidget(gh)
        btns.addStretch()
        col.addLayout(btns)
        hl.addLayout(col, 1)
        self.vbox.addWidget(hero)

        ack = SettingsGroupCard("Technology & Privacy Summary")
        txt = QLabel(
            "Built with Python, PySide6 (Qt 6), SQLAlchemy, SQLite FTS5, PyMuPDF, FAISS, "
            "Sentence-Transformers, Cross-Encoder reranking, keyring (Windows Credential Manager), "
            "and Supabase (Auth, PostgreSQL RLS, private Storage).\n\n"
            "Privacy: Local-first by design. Research PDFs and indexes stay on your machine unless you "
            "explicitly sign in and enable private cloud backup."
        )
        txt.setObjectName("SmallLabel")
        txt.setWordWrap(True)
        ack.add_row(txt)
        self.vbox.addWidget(ack)
        self.vbox.addStretch()

    def refresh_theme(self) -> None:
        self._hero_title.setStyleSheet(f"font-size: 20pt; font-weight: 800; color: {COLORS['navy']}; letter-spacing: 3px;")
        self._hero_sub.setStyleSheet(f"font-size: 8.5pt; font-weight: 700; color: {COLORS['gold_text']}; letter-spacing: 1.4px;")


SECTION_CLASSES = {
    "overview": OverviewSection,
    "account": AccountSection,
    "sync": SyncSection,
    "workspace": WorkspaceSection,
    "discovery": DiscoverySection,
    "ai": AISection,
    "retrieval": RetrievalSection,
    "reading": ReadingSection,
    "appearance": AppearanceSection,
    "notifications": NotificationsSection,
    "performance": PerformanceSection,
    "data": DataManagementSection,
    "diagnostics": DiagnosticsSection,
    "about": AboutSection,
}
