from __future__ import annotations

import logging
import os
import subprocess
import sys
from typing import Optional

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from anvesh.app.auth.account_context import AccountContext, UserIdentity
from anvesh.app.auth.auth_manager import AuthManager
from anvesh.app.config.settings import Settings
from anvesh.app.database.account_database_manager import AccountDatabaseManager, LegacyMigrationService
from anvesh.app.database.session import init_database, session_scope
from anvesh.app.services.cloud.cloud_metadata_service import CloudMetadataService
from anvesh.app.services.cloud.storage_service import StorageService
from anvesh.app.services.cloud.supabase_client import SupabaseClient
from anvesh.app.services.cloud.sync_queue import SyncQueue
from anvesh.app.services.cloud.sync_service import SyncService
from anvesh.app.ui.auth.auth_dialog import AuthDialog
from anvesh.app.ui.components.toast import Toast
from anvesh.app.ui.pages.ai_research_page import AIResearchPage
from anvesh.app.ui.pages.discover_page import DiscoverPage
from anvesh.app.ui.pages.home_page import HomePage
from anvesh.app.ui.pages.library_page import LibraryPage
from anvesh.app.ui.pages.reader_page import ReaderPage
from anvesh.app.ui.pages.research_gap_page import ResearchGapPage
from anvesh.app.ui.pages.search_page import SearchPage
from anvesh.app.ui.pages.settings_page import SettingsPage
from anvesh.app.ui.settings.settings_repository import SettingsRepository
from anvesh.app.ui.styles.brand import (
    APP_AUTHOR,
    APP_BUILD_LABEL,
    APP_NAME,
    APP_REPO_URL,
    APP_SUBTITLE,
    APP_TAGLINE,
    APP_VERSION,
    get_logo_icon,
    get_logo_pixmap,
)
from anvesh.app.ui.styles.icons import get_icon
from anvesh.app.ui.styles.theme import COLORS, apply_theme
from anvesh.app.ui.workspace.workspace_manager import WorkspaceManager

logger = logging.getLogger(__name__)


class RebuildIndexWorker(QThread):
    progress = Signal(int, str)
    finished_ok = Signal(dict)
    failed = Signal(str)

    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        try:
            from anvesh.app.services.retrieval.indexing_service import IndexingService
            with session_scope() as session:
                idx = IndexingService(session, settings=self.settings, auto_sync=False)
                stats = idx.rebuild_all_indices(
                    progress_cb=lambda pct, msg: self.progress.emit(pct, msg),
                    cancel_check=lambda: self._cancelled,
                )
                session.commit()
            self.finished_ok.emit(stats)
        except Exception as exc:
            logger.exception("Index rebuild failed")
            self.failed.emit(str(exc))


class SyncWorker(QThread):
    finished_ok = Signal(dict, int)  # result, generation
    failed = Signal(str, int)        # error, generation

    def __init__(self, settings: Settings, auth_manager: AuthManager, account_context: AccountContext, generation: int, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.auth_manager = auth_manager
        self.account_context = account_context
        self.generation = generation

    def run(self) -> None:
        try:
            client = SupabaseClient(self.settings, self.auth_manager)
            storage = StorageService(client)
            meta = CloudMetadataService(client)
            with session_scope() as session:
                svc = SyncService(session, self.settings, self.account_context, storage=storage, metadata=meta)
                res = svc.sync_account(expected_gen=self.generation)
                session.commit()
            self.finished_ok.emit(res, self.generation)
        except Exception as exc:
            self.failed.emit(str(exc), self.generation)


class MainWindow(QMainWindow):
    def __init__(self, settings: Settings):
        super().__init__()
        self.base_settings = settings
        self.settings = settings
        self.account_context = AccountContext()
        self.auth_manager = AuthManager(settings, account_context=self.account_context)
        self.account_db_manager = AccountDatabaseManager(settings)
        self._rebuild_worker: Optional[RebuildIndexWorker] = None
        self._sync_worker: Optional[SyncWorker] = None
        self.settings_repo = SettingsRepository()
        self.setWindowTitle(f"{APP_NAME} — Research Intelligence Workspace")
        self.setWindowIcon(get_logo_icon(64))
        self.resize(1280, 820)
        self.setMinimumSize(900, 600)

        self._build_actions()
        self._build_menu()
        self._build_ui()
        self._build_shortcuts()
        self._apply_saved_theme()

        self.statusBar().showMessage(f"Workspace: {self.settings.workspace_dir}")
        self._update_account_button()
        self._open_home()

    # ── Actions & Shortcuts ──

    def _build_actions(self) -> None:
        self.import_action = QAction("Import Papers", self)
        self.import_action.setShortcut(QKeySequence.Open)
        self.import_action.triggered.connect(self._open_import)

        self.search_action = QAction("Search Evidence", self)
        self.search_action.setShortcut(QKeySequence.Find)
        self.search_action.triggered.connect(self._open_search)

        self.new_workspace_action = QAction("New Workspace", self)
        self.new_workspace_action.setShortcut(QKeySequence.New)
        self.new_workspace_action.triggered.connect(self.select_workspace)

        self.open_workspace_action = QAction("Open Workspace", self)
        self.open_workspace_action.triggered.connect(self.select_workspace)

        self.open_data_action = QAction("Open Data Folder", self)
        self.open_data_action.triggered.connect(self.open_data_folder)

        self.exit_action = QAction("Exit", self)
        self.exit_action.triggered.connect(self.close)

        self.preferences_action = QAction("Preferences", self)
        self.preferences_action.setShortcut("Ctrl+,")
        self.preferences_action.triggered.connect(self._open_settings)

        self.logs_action = QAction("Application Logs", self)
        self.logs_action.triggered.connect(self._open_log)

        self.rebuild_index_action = QAction("Rebuild Retrieval Index", self)
        self.rebuild_index_action.triggered.connect(self._rebuild_index)

    def _build_shortcuts(self) -> None:
        QShortcut(QKeySequence("Ctrl+W"), self, activated=self.workspace_manager.close_active_tab)
        QShortcut(QKeySequence("Ctrl+Tab"), self, activated=self.workspace_manager.next_tab)
        QShortcut(QKeySequence("Ctrl+Shift+Tab"), self, activated=self.workspace_manager.prev_tab)

    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu("File")
        file_menu.addAction(self.new_workspace_action)
        file_menu.addAction(self.open_workspace_action)
        file_menu.addSeparator()
        file_menu.addAction(self.import_action)
        file_menu.addAction(self.open_data_action)
        file_menu.addSeparator()
        file_menu.addAction(self.exit_action)

        edit_menu = self.menuBar().addMenu("Edit")
        edit_menu.addAction(self.search_action)
        edit_menu.addAction(self.preferences_action)

        tools_menu = self.menuBar().addMenu("Tools")
        tools_menu.addAction(self.rebuild_index_action)
        tools_menu.addAction(self.logs_action)

        help_menu = self.menuBar().addMenu("Help")
        about_action = QAction(f"About {APP_NAME}", self)
        about_action.triggered.connect(self.about)
        help_menu.addAction(about_action)

    # ── UI ──

    def _build_ui(self) -> None:
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        top_bar = QFrame()
        top_bar.setObjectName("TopBar")
        top_layout = QHBoxLayout(top_bar)
        top_layout.setContentsMargins(16, 8, 16, 8)
        top_layout.setSpacing(12)

        brand_layout = QHBoxLayout()
        brand_layout.setSpacing(8)
        self.brand_logo_lbl = QLabel()
        self.brand_logo_lbl.setFixedSize(26, 26)
        self.brand_logo_lbl.setPixmap(get_logo_pixmap(26, variant="badge"))
        brand_layout.addWidget(self.brand_logo_lbl)

        self.brand_label = QLabel(APP_NAME)
        self.brand_label.setObjectName("BrandWordmark")
        brand_layout.addWidget(self.brand_label)
        top_layout.addLayout(brand_layout)

        top_layout.addStretch()

        self.global_search = QLineEdit()
        self.global_search.setObjectName("GlobalSearch")
        self.global_search.setPlaceholderText("Search evidence, methods, datasets... (Enter)")
        self.global_search.returnPressed.connect(self._global_search)
        top_layout.addWidget(self.global_search, 1)

        self.gap_btn = QPushButton("Research Workspace")
        self.gap_btn.setObjectName("TopBarActionPrimary")
        self.gap_btn.setToolTip("Open Bibliography & Research Workspace")
        self.gap_btn.clicked.connect(self._open_research_gap)
        top_layout.addWidget(self.gap_btn)

        self.import_btn = QPushButton("Import")
        self.import_btn.setObjectName("TopBarActionSecondary")
        self.import_btn.setToolTip("Import PDF or research documents")
        self.import_btn.clicked.connect(self._open_import)
        top_layout.addWidget(self.import_btn)

        self.account_btn = QPushButton("Sign In")
        self.account_btn.setObjectName("TopBarActionSecondary")
        self.account_btn.setToolTip(f"Manage {APP_NAME} account and cloud synchronization")
        self.account_btn.clicked.connect(self._on_account_btn_clicked)
        top_layout.addWidget(self.account_btn)

        self.settings_btn = QPushButton()
        self.settings_btn.setObjectName("TopBarActionIcon")
        self.settings_btn.setToolTip("Preferences (Ctrl+,)")
        self.settings_btn.setFixedSize(32, 32)
        self.settings_btn.clicked.connect(self._open_settings)
        top_layout.addWidget(self.settings_btn)

        root.addWidget(top_bar)

        self.workspace_manager = WorkspaceManager()
        self.workspace_manager.no_tabs_open.connect(self._open_home)
        root.addWidget(self.workspace_manager, 1)
        self.setCentralWidget(central)

    # ── Workspace Spawning & Cross-Tab Routing ──

    def _open_home(self) -> None:
        self.workspace_manager.open_workspace(
            HomePage,
            title="Home",
            icon_name="overview",
            tab_id="home_tab",
            is_closable=False,
        )
        home_tab = self.workspace_manager.get_workspace("home_tab")
        if home_tab and not getattr(home_tab, "_signals_connected", False):
            home_tab.open_discover_requested.connect(self._open_discover)
            home_tab.open_search_requested.connect(self._open_search)
            home_tab.open_reader_requested.connect(self._open_library_for_reader)
            home_tab.open_document_requested.connect(self._open_document_in_reader)
            home_tab.open_ai_requested.connect(self._open_ai_research)
            home_tab.open_gap_requested.connect(self._open_research_gap)
            home_tab._signals_connected = True

    def _open_research_gap(self) -> None:
        self.workspace_manager.open_workspace(
            ResearchGapPage,
            title="Research Workspace",
            icon_name="workspace",
            tab_id="research_gap_tab",
            settings=self.settings,
        )

    def _open_discover(self) -> None:
        self.workspace_manager.open_workspace(
            DiscoverPage,
            title="Discover Research",
            icon_name="discover",
            tab_id="discover_tab",
            settings=self.settings,
        )

    def _open_search(self) -> str:
        tab_id = self.workspace_manager.open_workspace(
            SearchPage,
            title="Search Evidence",
            icon_name="search",
            settings=self.settings,
        )
        page = self.workspace_manager.get_workspace(tab_id)
        if page and not getattr(page, "_signals_connected", False):
            page.open_evidence_requested.connect(self._open_evidence_in_reader)
            page.evidence_selected_for_rag.connect(self._send_evidence_to_ai)
            page._signals_connected = True
        return tab_id

    def _open_library_for_reader(self) -> str:
        tab_id = self.workspace_manager.open_workspace(
            LibraryPage,
            title="Research Library",
            icon_name="library",
            tab_id="library_tab",
            settings=self.settings,
        )
        page = self.workspace_manager.get_workspace(tab_id)
        if page and not getattr(page, "_signals_connected", False):
            page.status_message.connect(self.statusBar().showMessage)
            page.open_document_requested.connect(self._open_document_in_reader)
            page._signals_connected = True
        return tab_id

    def _open_reader(self) -> ReaderPage:
        tab_id = self.workspace_manager.open_workspace(
            ReaderPage,
            title="Reader",
            icon_name="reader",
            tab_id="reader_tab",
            settings=self.settings,
        )
        return self.workspace_manager.get_workspace(tab_id)  # type: ignore[return-value]

    def _open_document_in_reader(self, document_id: str) -> None:
        reader = self._open_reader()
        if reader and hasattr(reader, "open_document"):
            reader.open_document(document_id)

    def _open_evidence_in_reader(self, doc_id: str, page: int, section: str, text: str) -> None:
        reader = self._open_reader()
        if reader and hasattr(reader, "navigate_to_evidence"):
            reader.navigate_to_evidence(doc_id, page, section, text)

    def _send_evidence_to_ai(self, evidence_items: list) -> None:
        tab_id = self._open_ai_research()
        page = self.workspace_manager.get_workspace(tab_id)
        if page and hasattr(page, "load_selected_evidence"):
            page.load_selected_evidence(evidence_items)
        else:
            Toast.show_message(self, f"Opened AI Research ({len(evidence_items)} evidence selected)", "info")

    def _open_import(self) -> None:
        tab_id = self._open_library_for_reader()
        page = self.workspace_manager.get_workspace(tab_id)
        if page and hasattr(page, "import_papers"):
            page.import_papers()

    def _open_ai_research(self) -> str:
        return self.workspace_manager.open_workspace(
            AIResearchPage,
            title="AI Research",
            icon_name="ai",
            settings=self.settings,
        )

    def _apply_saved_theme(self) -> None:
        theme_mode = str(self.settings_repo.get("appearance/theme") or "light").lower()
        font_family = str(self.settings_repo.get("appearance/font_family") or "Segoe UI")
        font_size = float(self.settings_repo.get("appearance/font_size_pt") or 9.5)
        density = str(self.settings_repo.get("appearance/density") or "comfortable").lower()
        gold_intensity = str(self.settings_repo.get("appearance/gold_intensity") or "standard").lower()

        apply_theme(
            self,
            theme_mode=theme_mode,
            font_family=font_family,
            font_size_pt=font_size,
            density=density,
            gold_intensity=gold_intensity,
        )
        # Keep top bar wordmark & icons synchronized with the active palette
        if hasattr(self, "brand_label"):
            self.brand_label.setStyleSheet(
                f"font-size: 12pt; font-weight: 800; color: {COLORS['navy']}; letter-spacing: 2.5px;"
            )
        if hasattr(self, "brand_logo_lbl"):
            self.brand_logo_lbl.setPixmap(get_logo_pixmap(26, variant="badge"))
        if hasattr(self, "gap_btn"):
            self.gap_btn.setIcon(get_icon("workspace", COLORS["text_on_navy"], 14))
        if hasattr(self, "import_btn"):
            self.import_btn.setIcon(get_icon("import", COLORS["navy"], 14))
        if hasattr(self, "settings_btn"):
            self.settings_btn.setIcon(get_icon("settings", COLORS["text_secondary"], 16))
        if hasattr(self, "workspace_manager") and hasattr(self.workspace_manager.tab_bar, "refresh_theme"):
            self.workspace_manager.tab_bar.refresh_theme()
        if hasattr(self, "workspace_manager"):
            st = self.workspace_manager.get_workspace("settings_tab")
            if st and hasattr(st, "refresh_theme"):
                st.refresh_theme()

        # Apply reduced motion preference
        from anvesh.app.ui.animations.animation_manager import AnimationManager
        reduced = bool(self.settings_repo.get("appearance/reduced_motion"))
        AnimationManager.instance().set_reduced_motion(reduced, persist=False)

    def _open_settings(self) -> None:
        tab_id = self.workspace_manager.open_workspace(
            SettingsPage,
            title="Settings",
            icon_name="settings",
            tab_id="settings_tab",
            settings=self.settings,
            open_data_callback=self.open_data_folder,
            account_context=self.account_context,
            settings_repo=self.settings_repo,
        )
        page = self.workspace_manager.get_workspace(tab_id)
        if page and not getattr(page, "_signals_connected", False):
            page.rebuild_index_requested.connect(self._rebuild_index)
            page.sign_in_requested.connect(self._open_auth_dialog)
            page.sign_out_requested.connect(self._sign_out)
            page.sync_now_requested.connect(self._sync_now)
            page.migrate_legacy_requested.connect(self._migrate_legacy_data)
            page.theme_changed.connect(self._apply_saved_theme)
            page._signals_connected = True

    # ── Account, Isolation & Sync Controls ──

    def _update_account_button(self) -> None:
        user = self.account_context.get_current_user()
        if user:
            label = user.display_name or user.email.split("@")[0]
            prefix = "Offline · " if user.is_offline else ""
            self.account_btn.setText(f"{prefix}{label}")
            self.account_btn.setToolTip(f"Signed in as {user.email}")
        else:
            self.account_btn.setText("Sign In" if self.settings.is_supabase_configured else "Local Account")
            self.account_btn.setToolTip("Sign in or configure Supabase cloud sync")

    def _on_account_btn_clicked(self) -> None:
        if self.account_context.is_authenticated():
            self._open_settings()
        else:
            self._open_auth_dialog()

    def _open_auth_dialog(self) -> None:
        dlg = AuthDialog(self.auth_manager, parent=self, allow_offline=True)
        dlg.authenticated.connect(self._switch_to_authenticated_user)
        dlg.exec()

    def _stop_account_workers(self) -> None:
        if self._sync_worker and self._sync_worker.isRunning():
            self._sync_worker.wait(1500)
        self._sync_worker = None
        if self._rebuild_worker and self._rebuild_worker.isRunning():
            self._rebuild_worker.cancel()
            self._rebuild_worker.wait(1500)
        self._rebuild_worker = None

    def _reset_open_tabs(self) -> None:
        for tid in list(self.workspace_manager.tab_bar.tab_ids()):
            ws = self.workspace_manager.get_workspace(tid)
            if ws:
                ws.dispose()
                self.workspace_manager.stack.removeWidget(ws)
                self.workspace_manager.tab_bar.remove_tab(tid)
                ws.deleteLater()
        self.workspace_manager._workspaces.clear()
        self.workspace_manager._closable.clear()
        self.workspace_manager._history.clear()

    def _switch_to_authenticated_user(self, user: UserIdentity) -> None:
        self._stop_account_workers()
        self._reset_open_tabs()
        self.settings = self.account_db_manager.activate_account(user.user_id)
        self._update_account_button()
        self.statusBar().showMessage(f"Signed in as {user.email} · Isolated workspace active")
        self._open_home()
        Toast.show_message(self, f"Switched to {user.email}", "success")

    def _sign_out(self) -> None:
        user_id = self.account_context.get_user_id()
        self._stop_account_workers()
        if user_id:
            try:
                with session_scope() as session:
                    SyncQueue(session).cancel_running_for_account(user_id)
            except Exception:
                pass
        self._reset_open_tabs()
        self.auth_manager.sign_out()
        self.settings = self.account_db_manager.deactivate_account(fallback_to_base=True) or self.base_settings
        self._update_account_button()
        self.statusBar().showMessage("Signed out · Local offline workspace active")
        self._open_home()
        Toast.show_message(self, "Signed out securely", "info")

    def _sync_now(self) -> None:
        if not self.account_context.is_authenticated() or not self.settings.is_supabase_configured:
            Toast.show_message(self, "Sign in with Supabase configured to sync", "info")
            return
        if self._sync_worker and self._sync_worker.isRunning():
            Toast.show_message(self, "Synchronization already running", "info")
            return
        gen = self.account_context.get_generation()
        self.statusBar().showMessage("Synchronizing with Supabase...")
        self._sync_worker = SyncWorker(self.settings, self.auth_manager, self.account_context, gen, parent=self)
        self._sync_worker.finished_ok.connect(self._on_sync_done)
        self._sync_worker.failed.connect(self._on_sync_failed)
        self._sync_worker.start()

    def _on_sync_done(self, res: dict, gen: int) -> None:
        if not self.account_context.is_generation_current(gen):
            return
        msg = f"Sync complete: {res.get('completed', 0)} synced, {res.get('failed', 0)} failed ({res.get('status')})."
        self.statusBar().showMessage(msg)
        Toast.show_message(self, msg, "success" if res.get("failed", 0) == 0 else "warning")
        settings_tab = self.workspace_manager.get_workspace("settings_tab")
        if settings_tab and hasattr(settings_tab, "refresh_account_status"):
            settings_tab.refresh_account_status()

    def _on_sync_failed(self, err: str, gen: int) -> None:
        if not self.account_context.is_generation_current(gen):
            return
        self.statusBar().showMessage(f"Sync failed: {err}")
        Toast.show_message(self, f"Sync failed: {err[:60]}", "error")

    def _migrate_legacy_data(self) -> None:
        uid = self.account_context.get_user_id()
        if not uid:
            QMessageBox.information(self, "Sign In Required", "Sign in to an account before importing legacy local data.")
            return
        mig = LegacyMigrationService(self.base_settings)
        summary = mig.inspect_legacy_data()
        if not summary.has_data:
            QMessageBox.information(self, "No Legacy Data", "No pre-account documents were found in the legacy workspace.")
            return
        mb = summary.total_file_bytes / (1024 * 1024)
        confirm = QMessageBox.question(
            self,
            "Import Legacy Local Data",
            f"Found in legacy workspace ({summary.legacy_dir}):\n"
            f"• Documents: {summary.document_count} ({mb:.1f} MiB)\n"
            f"• Collections: {summary.collection_count}\n"
            f"• Research Corpora: {summary.corpus_count}\n\n"
            "Copy these into your active account's isolated local workspace?\n"
            "Original files will be preserved untouched and nothing will be uploaded to the cloud automatically.",
            QMessageBox.Yes | QMessageBox.No,
        )
        if confirm != QMessageBox.Yes:
            return
        res = mig.migrate_to_active_account(self.settings, uid)
        msg = (
            f"Copied {res.migrated_documents} document(s), {res.migrated_collections} collection(s), "
            f"{res.migrated_corpora} corpus/corpora ({res.skipped_duplicates} duplicate(s) skipped)."
        )
        if res.errors:
            msg += f"\n\nWarnings ({len(res.errors)}):\n" + "\n".join(res.errors[:5])
        QMessageBox.information(self, "Migration Complete", msg)
        settings_tab = self.workspace_manager.get_workspace("settings_tab")
        if settings_tab and hasattr(settings_tab, "refresh_index_stats"):
            settings_tab.refresh_index_stats()

    def _global_search(self) -> None:
        text = self.global_search.text().strip()
        if not text:
            return
        tab_id = self._open_search()
        page = self.workspace_manager.get_workspace(tab_id)
        if page and hasattr(page, "search_input"):
            page.search_input.setText(text)
            page.execute_search()

    # ── Background Indexing ──

    def _rebuild_index(self) -> None:
        if self._rebuild_worker and self._rebuild_worker.isRunning():
            Toast.show_message(self, "Index rebuild already running", "info")
            return
        self.statusBar().showMessage("Rebuilding FAISS & FTS5 retrieval indices...")
        self.rebuild_index_action.setEnabled(False)
        self._rebuild_worker = RebuildIndexWorker(self.settings, parent=self)
        self._rebuild_worker.progress.connect(lambda pct, msg: self.statusBar().showMessage(f"[{pct}%] {msg}"))
        self._rebuild_worker.finished_ok.connect(self._on_rebuild_done)
        self._rebuild_worker.failed.connect(self._on_rebuild_failed)
        self._rebuild_worker.start()

    def _on_rebuild_done(self, stats: dict) -> None:
        self.rebuild_index_action.setEnabled(True)
        msg = (
            f"Index rebuilt: {stats['chunks_indexed']} chunks across "
            f"{stats['documents_indexed']} papers ({stats['documents_failed']} failed)."
        )
        self.statusBar().showMessage(msg)
        Toast.show_message(self, msg, "success", duration_ms=4000)
        settings_tab = self.workspace_manager.get_workspace("settings_tab")
        if settings_tab and hasattr(settings_tab, "refresh_index_stats"):
            settings_tab.refresh_index_stats()
        lib_tab = self.workspace_manager.get_workspace("library_tab")
        if lib_tab and hasattr(lib_tab, "refresh"):
            lib_tab.refresh()

    def _on_rebuild_failed(self, err: str) -> None:
        self.rebuild_index_action.setEnabled(True)
        self.statusBar().showMessage(f"Index rebuild failed: {err}")
        Toast.show_message(self, f"Index rebuild failed: {err[:60]}", "error", duration_ms=4000)

    # ── Utilities ──

    def open_data_folder(self) -> None:
        path = str(self.settings.workspace_dir)
        try:
            if sys.platform.startswith("win"):
                os.startfile(path)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception:
            QMessageBox.warning(self, "Could not open folder", "The data folder could not be opened.")

    def _open_log(self) -> None:
        log_path = str(self.settings.logs_dir / "anvesh.log")
        try:
            if sys.platform.startswith("win"):
                os.startfile(log_path)
            elif sys.platform == "darwin":
                subprocess.Popen(["open", log_path])
            else:
                subprocess.Popen(["xdg-open", log_path])
        except Exception:
            pass

    def select_workspace(self) -> None:
        directory = QFileDialog.getExistingDirectory(
            self,
            "Select or Create Research Workspace",
            str(self.settings.workspace_dir),
            QFileDialog.ShowDirsOnly,
        )
        if not directory:
            return
        self.settings = Settings.load(directory)
        init_database(self.settings.database_url)
        self.statusBar().showMessage(f"Workspace: {self.settings.workspace_dir}")

    def closeEvent(self, event) -> None:
        self._stop_account_workers()
        for tid in list(self.workspace_manager.tab_bar.tab_ids()):
            ws = self.workspace_manager.get_workspace(tid)
            if ws:
                ws.dispose()
        super().closeEvent(event)

    def about(self) -> None:
        QMessageBox.about(
            self,
            f"About {APP_NAME}",
            f"{APP_NAME} — {APP_SUBTITLE}\n"
            f"{APP_TAGLINE}\n\n"
            "Native PySide6 desktop research workspace with local-first\n"
            "Phase 4 Deep Retrieval Infrastructure & Supabase cloud sync.\n\n"
            f"Version {APP_VERSION} ({APP_BUILD_LABEL})\n"
            f"Created by {APP_AUTHOR}\n"
            f"Repository: {APP_REPO_URL}",
        )
