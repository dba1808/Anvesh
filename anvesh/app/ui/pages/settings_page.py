"""DRISHTI Settings Control Centre — Two-panel searchable, lazy-loaded configuration hub."""
from __future__ import annotations

from typing import Any, Dict, Optional

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from anvesh.app.auth.account_context import AccountContext
from anvesh.app.config.settings import Settings
from anvesh.app.ui.animations.animation_manager import AnimationManager
from anvesh.app.ui.components.toast import Toast
from anvesh.app.ui.settings.settings_controller import SettingsController
from anvesh.app.ui.settings.settings_repository import SettingsRepository
from anvesh.app.ui.settings.settings_schema import SECTIONS, search_settings
from anvesh.app.ui.settings.settings_sections import SECTION_CLASSES, BaseSettingsSection
from anvesh.app.ui.styles.icons import get_icon
from anvesh.app.ui.styles.theme import COLORS
from anvesh.app.ui.workspace.workspace_tab import WorkspaceTab


class SettingsPage(WorkspaceTab):
    """
    Two-panel DRISHTI Settings Control Centre with:
    - Compact left navigation rail covering all 14 configuration sections
    - Top live search finding & navigating directly to any setting across sections
    - Lazy-loaded section widgets with subtle fade transitions (reduced-motion aware)
    - Section reset & full reset with confirmation
    """

    rebuild_index_requested = Signal()
    sign_in_requested = Signal()
    sign_out_requested = Signal()
    sync_now_requested = Signal()
    migrate_legacy_requested = Signal()
    theme_changed = Signal()
    setting_changed = Signal(str, object)

    def __init__(
        self,
        tab_id: str,
        title: str,
        icon_name: str,
        settings: Settings,
        open_data_callback,
        account_context: Optional[AccountContext] = None,
        settings_repo: Optional[SettingsRepository] = None,
    ):
        super().__init__(tab_id, title, icon_name)
        self._settings = settings
        self._open_data_folder = open_data_callback
        self._account_context = account_context
        self.repo = settings_repo or SettingsRepository()
        self.controller = SettingsController(settings, self.repo, account_context=account_context)
        self._sections: Dict[str, BaseSettingsSection] = {}
        self._section_order = [s.id for s in SECTIONS]
        self._callbacks = {
            "navigate": self.navigate_to_section,
            "open_data_folder": lambda: self._open_data_folder(),
            "rebuild_index": lambda: self.rebuild_index_requested.emit(),
            "sign_in": lambda: self.sign_in_requested.emit(),
            "sign_out": lambda: self.sign_out_requested.emit(),
            "sync_now": lambda: self.sync_now_requested.emit(),
            "migrate_legacy": lambda: self.migrate_legacy_requested.emit(),
            "apply_theme": lambda: self.theme_changed.emit(),
            "on_setting_changed": self._on_setting_changed,
        }
        self._build_ui()
        self.navigate_to_section("overview")

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(10)

        # Top Control Header
        top = QFrame()
        top.setObjectName("Panel")
        tl = QHBoxLayout(top)
        tl.setContentsMargins(14, 9, 14, 9)
        tl.setSpacing(10)

        title = QLabel("Settings")
        title.setObjectName("PageTitle")
        tl.addWidget(title)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search settings across all 14 sections (e.g. theme, chunk, ollama, backup)…")
        self.search_input.textChanged.connect(self._on_search_changed)
        tl.addWidget(self.search_input, 1)

        reset_sec_btn = QPushButton("Reset Section")
        reset_sec_btn.setToolTip("Restore default values for the currently open section")
        reset_sec_btn.clicked.connect(self._reset_current_section)
        tl.addWidget(reset_sec_btn)

        reset_all_btn = QPushButton("Reset All")
        reset_all_btn.setObjectName("DangerButton")
        reset_all_btn.setToolTip("Restore all DRISHTI preferences to defaults (never deletes documents)")
        reset_all_btn.clicked.connect(self._reset_all_settings)
        tl.addWidget(reset_all_btn)
        root.addWidget(top)

        # Instant Search Results Popout Bar (hidden unless typing)
        self.search_results_list = QListWidget()
        self.search_results_list.setMaximumHeight(165)
        self.search_results_list.itemClicked.connect(self._on_search_hit_clicked)
        self.search_results_list.hide()
        root.addWidget(self.search_results_list)

        # Two-Panel Body: Compact Sidebar + Lazy Section Stack
        body = QHBoxLayout()
        body.setSpacing(12)

        sidebar = QFrame()
        sidebar.setObjectName("SettingsSidebar")
        sidebar.setFixedWidth(252)
        sl = QVBoxLayout(sidebar)
        sl.setContentsMargins(6, 6, 6, 6)
        sl.setSpacing(2)

        self.nav_list = QListWidget()
        self.nav_list.setObjectName("SettingsNav")
        self.nav_list.setIconSize(QSize(15, 15))
        self.nav_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        for spec in SECTIONS:
            item = QListWidgetItem(get_icon(spec.icon, COLORS["text_secondary"], 15), spec.title)
            item.setData(Qt.UserRole, spec.id)
            item.setToolTip(spec.subtitle)
            self.nav_list.addItem(item)
        self.nav_list.currentRowChanged.connect(self._on_nav_row_changed)
        sl.addWidget(self.nav_list, 1)
        body.addWidget(sidebar)

        self.stack = QStackedWidget()
        body.addWidget(self.stack, 1)
        root.addLayout(body, 1)

    def _ensure_section(self, section_id: str) -> BaseSettingsSection:
        if section_id not in self._sections:
            cls = SECTION_CLASSES[section_id]
            widget = cls(self.controller, self.repo, self._callbacks)
            self._sections[section_id] = widget
            self.stack.addWidget(widget)
        return self._sections[section_id]

    def navigate_to_section(self, section_id: str) -> None:
        if section_id not in self._section_order:
            return
        idx = self._section_order.index(section_id)
        self.nav_list.blockSignals(True)
        self.nav_list.setCurrentRow(idx)
        self.nav_list.blockSignals(False)

        widget = self._ensure_section(section_id)
        widget.refresh()
        self.stack.setCurrentWidget(widget)
        AnimationManager.instance().fade_in(widget, duration=110)

    def _on_nav_row_changed(self, row: int) -> None:
        if 0 <= row < len(self._section_order):
            self.navigate_to_section(self._section_order[row])

    def _on_search_changed(self, text: str) -> None:
        q = text.strip()
        self.search_results_list.clear()
        if not q:
            self.search_results_list.hide()
            return
        hits = search_settings(q)
        if not hits:
            empty = QListWidgetItem(f"No settings matching '{q}'")
            empty.setFlags(Qt.NoItemFlags)
            self.search_results_list.addItem(empty)
        else:
            for spec in hits[:12]:
                it = QListWidgetItem(f"{spec.label}  —  {spec.section.title()}")
                it.setData(Qt.UserRole, (spec.section, spec.key))
                it.setToolTip(spec.description)
                self.search_results_list.addItem(it)
        self.search_results_list.show()

    def _on_search_hit_clicked(self, item: QListWidgetItem) -> None:
        data = item.data(Qt.UserRole)
        if not data:
            return
        section_id, _key = data
        self.search_results_list.hide()
        self.navigate_to_section(section_id)

    def _on_setting_changed(self, key: str, value: Any) -> None:
        self.setting_changed.emit(key, value)

    def _reset_current_section(self) -> None:
        row = self.nav_list.currentRow()
        if row < 0:
            return
        sec_id = self._section_order[row]
        count = self.repo.reset_section(sec_id)
        if sec_id in self._sections:
            self._sections[sec_id].reload_controls()
        if sec_id == "appearance":
            self.controller.apply_motion_setting()
            self.theme_changed.emit()
        Toast.show_message(self, f"Reset {count} setting(s) in '{sec_id.title()}'", "info")

    def _reset_all_settings(self) -> None:
        ans = QMessageBox.question(
            self,
            "Reset All Settings",
            "Reset all DRISHTI preferences to their default values?\nYour documents, databases, and cloud account will NOT be affected.",
            QMessageBox.Yes | QMessageBox.No,
        )
        if ans != QMessageBox.Yes:
            return
        count = self.repo.reset_all()
        for sec in self._sections.values():
            sec.reload_controls()
        self.controller.apply_motion_setting()
        self.theme_changed.emit()
        Toast.show_message(self, f"Reset {count} settings to defaults", "info")

    # ─── Compatibility helpers called by MainWindow ───

    def activate(self) -> None:
        cur = self.stack.currentWidget()
        if isinstance(cur, BaseSettingsSection):
            cur.refresh()

    def update_settings(self, settings: Settings) -> None:
        self._settings = settings
        self.controller.update_settings_ref(settings)
        cur = self.stack.currentWidget()
        if isinstance(cur, BaseSettingsSection):
            cur.refresh()

    def refresh_theme(self) -> None:
        for i, spec in enumerate(SECTIONS):
            item = self.nav_list.item(i)
            if item is not None:
                item.setIcon(get_icon(spec.icon, COLORS["text_secondary"], 15))
        for sec in self._sections.values():
            if hasattr(sec, "refresh_theme"):
                sec.refresh_theme()

    def refresh_index_stats(self) -> None:
        for sid in ("overview", "retrieval", "workspace"):
            if sid in self._sections:
                self._sections[sid].refresh()

    def refresh_account_status(self) -> None:
        for sid in ("overview", "account", "sync"):
            if sid in self._sections:
                self._sections[sid].refresh()
