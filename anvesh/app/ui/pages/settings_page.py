from __future__ import annotations

import os
import subprocess
import sys

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from anvesh.app.auth.account_context import AccountContext
from anvesh.app.config.settings import Settings
from anvesh.app.database.session import session_scope
from anvesh.app.models.search_cache import SearchCache
from anvesh.app.models.sync_models import SyncPreference
from anvesh.app.services.cloud.sync_service import SyncService
from anvesh.app.services.retrieval.indexing_service import IndexingService
from anvesh.app.ui.animations.animation_manager import AnimationManager
from anvesh.app.ui.components.shared_widgets import PageHeader, StatusPill
from anvesh.app.ui.components.toast import Toast
from anvesh.app.ui.workspace.workspace_tab import WorkspaceTab


class SettingsPage(WorkspaceTab):
    rebuild_index_requested = Signal()
    sign_in_requested = Signal()
    sign_out_requested = Signal()
    sync_now_requested = Signal()
    migrate_legacy_requested = Signal()

    def __init__(
        self,
        tab_id: str,
        title: str,
        icon_name: str,
        settings: Settings,
        open_data_callback,
        account_context: AccountContext | None = None,
    ):
        super().__init__(tab_id, title, icon_name)
        self._settings = settings
        self._open_data_folder = open_data_callback
        self._account_context = account_context
        self._build()
        self.update_settings(settings)

    def _build(self) -> None:
        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(14)

        layout.addWidget(PageHeader("Settings", "Account, cloud sync, workspace configuration, and retrieval index status"))

        # Account & Cloud Synchronization Panel (Phase 4.5)
        acct_panel = QFrame()
        acct_panel.setObjectName("Panel")
        acct_layout = QVBoxLayout(acct_panel)
        acct_layout.setContentsMargins(18, 14, 18, 14)
        acct_layout.setSpacing(8)

        acct_hdr = QHBoxLayout()
        acct_hdr.addWidget(QLabel("Account & Cloud Synchronization", objectName="SectionTitle"))
        acct_hdr.addStretch()
        self.acct_status_pill = StatusPill("Local Only", "neutral")
        acct_hdr.addWidget(self.acct_status_pill)
        acct_layout.addLayout(acct_hdr)

        self.acct_info_label = QLabel("Not signed in — working in local offline workspace.", objectName="BodyText")
        self.acct_info_label.setWordWrap(True)
        acct_layout.addWidget(self.acct_info_label)

        self.sync_status_label = QLabel("", objectName="SmallLabel")
        self.sync_status_label.setWordWrap(True)
        acct_layout.addWidget(self.sync_status_label)

        self.cloud_backup_cb = QCheckBox("Enable cloud document backup (private Supabase Storage)")
        self.cloud_backup_cb.setChecked(True)
        self.cloud_backup_cb.toggled.connect(self._on_sync_pref_changed)
        acct_layout.addWidget(self.cloud_backup_cb)

        self.sync_search_cb = QCheckBox("Synchronize personal search history across devices")
        self.sync_search_cb.setChecked(False)
        self.sync_search_cb.toggled.connect(self._on_sync_pref_changed)
        acct_layout.addWidget(self.sync_search_cb)

        acct_btn_row = QHBoxLayout()
        self.sign_in_btn = QPushButton("Sign In / Switch Account")
        self.sign_in_btn.setObjectName("PrimaryButton")
        self.sign_in_btn.clicked.connect(self.sign_in_requested.emit)
        acct_btn_row.addWidget(self.sign_in_btn)

        self.sync_now_btn = QPushButton("Sync Now")
        self.sync_now_btn.clicked.connect(self.sync_now_requested.emit)
        acct_btn_row.addWidget(self.sync_now_btn)

        self.migrate_legacy_btn = QPushButton("Import Legacy Local Data")
        self.migrate_legacy_btn.setToolTip("Review and copy pre-account documents into this account's isolated workspace")
        self.migrate_legacy_btn.clicked.connect(self.migrate_legacy_requested.emit)
        acct_btn_row.addWidget(self.migrate_legacy_btn)

        self.sign_out_btn = QPushButton("Sign Out")
        self.sign_out_btn.setObjectName("DangerButton")
        self.sign_out_btn.clicked.connect(self.sign_out_requested.emit)
        acct_btn_row.addWidget(self.sign_out_btn)
        acct_btn_row.addStretch()
        acct_layout.addLayout(acct_btn_row)
        layout.addWidget(acct_panel)

        # Workspace Panel
        ws_panel = QFrame()
        ws_panel.setObjectName("Panel")
        ws_layout = QVBoxLayout(ws_panel)
        ws_layout.setContentsMargins(18, 14, 18, 14)
        ws_layout.setSpacing(8)
        ws_layout.addWidget(QLabel("Workspace", objectName="SectionTitle"))

        self.workspace_label = QLabel(objectName="BodyText")
        self.workspace_label.setWordWrap(True)
        ws_layout.addWidget(self.workspace_label)

        ws_btn_row = QHBoxLayout()
        open_btn = QPushButton("Open Data Folder")
        open_btn.clicked.connect(self._open_data_folder)
        ws_btn_row.addWidget(open_btn)

        self.logs_btn = QPushButton("View Application Log")
        self.logs_btn.clicked.connect(self._open_log)
        ws_btn_row.addWidget(self.logs_btn)

        self.clear_cache_btn = QPushButton("Clear Discovery Cache")
        self.clear_cache_btn.clicked.connect(self._clear_cache)
        ws_btn_row.addWidget(self.clear_cache_btn)
        ws_btn_row.addStretch()
        ws_layout.addLayout(ws_btn_row)
        layout.addWidget(ws_panel)

        # Phase 4 Retrieval Index Health Panel
        idx_panel = QFrame()
        idx_panel.setObjectName("Panel")
        idx_layout = QVBoxLayout(idx_panel)
        idx_layout.setContentsMargins(18, 14, 18, 14)
        idx_layout.setSpacing(8)

        idx_header = QHBoxLayout()
        idx_header.addWidget(QLabel("Retrieval Index Health (Phase 4)", objectName="SectionTitle"))
        idx_header.addStretch()
        self.index_health_pill = StatusPill("Checking…", "neutral")
        idx_header.addWidget(self.index_health_pill)
        idx_layout.addLayout(idx_header)

        self.index_stats_label = QLabel("Click 'Refresh Stats' to inspect FAISS and SQLite FTS5 counts.", objectName="BodyText")
        self.index_stats_label.setWordWrap(True)
        idx_layout.addWidget(self.index_stats_label)

        idx_btn_row = QHBoxLayout()
        refresh_stats_btn = QPushButton("Refresh Stats")
        refresh_stats_btn.clicked.connect(self.refresh_index_stats)
        idx_btn_row.addWidget(refresh_stats_btn)

        rebuild_btn = QPushButton("Rebuild All Indices")
        rebuild_btn.setObjectName("GoldButton")
        rebuild_btn.clicked.connect(self.rebuild_index_requested.emit)
        idx_btn_row.addWidget(rebuild_btn)
        idx_btn_row.addStretch()
        idx_layout.addLayout(idx_btn_row)
        layout.addWidget(idx_panel)

        # Interface & Accessibility Panel
        ui_panel = QFrame()
        ui_panel.setObjectName("Panel")
        ui_layout = QVBoxLayout(ui_panel)
        ui_layout.setContentsMargins(18, 14, 18, 14)
        ui_layout.setSpacing(8)
        ui_layout.addWidget(QLabel("Interface & Motion", objectName="SectionTitle"))

        self.reduced_motion_cb = QCheckBox("Reduce motion (disable subtle UI transitions and animations)")
        self.reduced_motion_cb.setChecked(AnimationManager.instance().reduced_motion)
        self.reduced_motion_cb.toggled.connect(self._on_reduced_motion_toggled)
        ui_layout.addWidget(self.reduced_motion_cb)
        layout.addWidget(ui_panel)

        # Scholarly APIs Panel
        api_panel = QFrame()
        api_panel.setObjectName("Panel")
        api_layout = QVBoxLayout(api_panel)
        api_layout.setContentsMargins(18, 14, 18, 14)
        api_layout.setSpacing(6)
        api_layout.addWidget(QLabel("Scholarly Research APIs", objectName="SectionTitle"))

        api_note = QLabel(
            "Local retrieval (FAISS + FTS5 + local cross-encoder) works fully offline without OpenRouter."
        )
        api_note.setObjectName("BodyText")
        api_note.setWordWrap(True)
        api_layout.addWidget(api_note)

        self.openalex_label = QLabel(objectName="SmallLabel")
        api_layout.addWidget(self.openalex_label)
        self.crossref_label = QLabel(objectName="SmallLabel")
        api_layout.addWidget(self.crossref_label)
        self.s2_label = QLabel(objectName="SmallLabel")
        api_layout.addWidget(self.s2_label)
        self.or_label = QLabel(objectName="SmallLabel")
        api_layout.addWidget(self.or_label)
        self.scopus_label = QLabel(objectName="SmallLabel")
        api_layout.addWidget(self.scopus_label)
        layout.addWidget(api_panel)

        # About Panel
        about_panel = QFrame()
        about_panel.setObjectName("PanelFlat")
        about_layout = QVBoxLayout(about_panel)
        about_layout.setContentsMargins(18, 14, 18, 14)
        about_layout.setSpacing(4)
        about_layout.addWidget(QLabel("About ANVESH", objectName="SectionTitle"))
        about_text = QLabel(
            "ANVESH — Research Intelligence Workspace\n"
            "Native PySide6 desktop research application · Phase 4 Deep Retrieval Infrastructure"
        )
        about_text.setObjectName("BodyText")
        about_text.setWordWrap(True)
        about_layout.addWidget(about_text)
        layout.addWidget(about_panel)

        layout.addStretch()
        scroll.setWidget(content)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

    def activate(self) -> None:
        self.refresh_account_status()
        self.refresh_index_stats()

    def _on_sync_pref_changed(self) -> None:
        uid = self._account_context.get_user_id() if self._account_context else None
        if not uid:
            return
        try:
            with session_scope() as session:
                pref = session.get(SyncPreference, uid)
                if pref is None:
                    pref = SyncPreference(owner_id=uid)
                    session.add(pref)
                pref.cloud_backup_enabled = self.cloud_backup_cb.isChecked()
                pref.sync_search_history = self.sync_search_cb.isChecked()
        except Exception:
            pass

    def refresh_account_status(self) -> None:
        user = self._account_context.get_current_user() if self._account_context else None
        if user:
            mode = "Offline Cached" if user.is_offline else "Signed In"
            variant = "warning" if user.is_offline else "success"
            self.acct_status_pill.set_status(mode, variant)
            self.acct_info_label.setText(
                f"Account: {user.email}  ·  Isolated workspace active ({user.user_id[:8]}…)"
            )
            self.sign_out_btn.setEnabled(True)
            self.sync_now_btn.setEnabled(self._settings.is_supabase_configured and not user.is_offline)
            self.migrate_legacy_btn.setEnabled(True)
            self.cloud_backup_cb.setEnabled(True)
            self.sync_search_cb.setEnabled(True)
            try:
                with session_scope() as session:
                    pref = session.get(SyncPreference, user.user_id)
                    if pref:
                        self.cloud_backup_cb.blockSignals(True)
                        self.sync_search_cb.blockSignals(True)
                        self.cloud_backup_cb.setChecked(bool(pref.cloud_backup_enabled))
                        self.sync_search_cb.setChecked(bool(pref.sync_search_history))
                        self.cloud_backup_cb.blockSignals(False)
                        self.sync_search_cb.blockSignals(False)
                    if self._account_context:
                        status = SyncService(session, self._settings, self._account_context).get_sync_status()
                        self.sync_status_label.setText(f"Sync status: {status['summary']}")
            except Exception:
                self.sync_status_label.setText("Sync status: Local workspace ready")
        else:
            self.acct_status_pill.set_status("Local Only", "neutral")
            supa_note = (
                "Supabase is configured — sign in to enable isolated accounts and cloud sync."
                if self._settings.is_supabase_configured
                else "Supabase is not configured (.env). Working in local offline mode."
            )
            self.acct_info_label.setText(f"Not signed in. {supa_note}")
            self.sync_status_label.setText("Local data remains strictly on this machine.")
            self.sign_out_btn.setEnabled(False)
            self.sync_now_btn.setEnabled(False)
            self.migrate_legacy_btn.setEnabled(False)
            self.cloud_backup_cb.setEnabled(False)
            self.sync_search_cb.setEnabled(False)

    def _on_reduced_motion_toggled(self, checked: bool) -> None:
        AnimationManager.instance().set_reduced_motion(checked, persist=True)
        state = "disabled" if checked else "enabled"
        Toast.show_message(self, f"Animations {state}", "info")

    def refresh_index_stats(self) -> None:
        try:
            with session_scope() as session:
                idx = IndexingService(session, settings=self._settings, auto_sync=False)
                stats = idx.get_index_stats()

            if stats["consistent"]:
                self.index_health_pill.set_status("Consistent", "success")
            else:
                self.index_health_pill.set_status("Needs sync", "warning")

            fb = " (hashing fallback)" if stats["is_fallback_embedder"] else ""
            lines = [
                f"Documents indexed: {stats['indexed_documents']} / {stats['total_documents']}",
                f"Chunks: {stats['total_chunks']}  ·  FAISS vectors: {stats['faiss_vectors']}  ·  FTS5 rows: {stats['fts5_rows']}",
                f"Embedding cache: {stats['cached_embeddings']} vectors  ·  Model: {stats['embedding_model']}{fb}",
                f"Dimension: {stats['embedding_dimension']}  ·  Device: {stats['embedding_device']}",
            ]
            self.index_stats_label.setText("\n".join(lines))
        except Exception as exc:
            self.index_health_pill.set_status("Unavailable", "danger")
            self.index_stats_label.setText(f"Could not read index statistics: {exc}")

    def update_settings(self, settings: Settings) -> None:
        self._settings = settings
        self.workspace_label.setText(f"Data directory: {settings.workspace_dir}")
        self.openalex_label.setText(f"OpenAlex Contact Email: {settings.openalex_email or '(not configured — standard pool)'}")
        self.crossref_label.setText(f"Crossref Polite Mailto: {settings.crossref_mailto or '(not configured — standard pool)'}")
        s2_status = "(configured)" if settings.semantic_scholar_api_key else "(not configured — public tier)"
        self.s2_label.setText(f"Semantic Scholar API Key: {s2_status}")
        or_status = "(configured)" if getattr(settings, "openrouter_api_key", None) else "(not configured — offline fallback active)"
        self.or_label.setText(f"OpenRouter API Key: {or_status}  ·  Model: {getattr(settings, 'openrouter_primary_model', '')}")
        scopus_status = "(configured)" if getattr(settings, "scopus_api_key", None) else "(not configured)"
        self.scopus_label.setText(f"Scopus API Key: {scopus_status}")
        self.refresh_account_status()
        self.refresh_index_stats()

    def _clear_cache(self) -> None:
        try:
            with session_scope() as session:
                session.query(SearchCache).delete()
            QMessageBox.information(self, "Cache Cleared", "Scholarly search cache has been cleared.")
        except Exception as exc:
            QMessageBox.warning(self, "Error", f"Failed to clear cache: {exc}")

    def _open_log(self) -> None:
        log_path = str(self._settings.logs_dir / "anvesh.log")
        try:
            if sys.platform.startswith("win"):
                os.startfile(log_path)  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", log_path])
            else:
                subprocess.Popen(["xdg-open", log_path])
        except Exception:
            pass
