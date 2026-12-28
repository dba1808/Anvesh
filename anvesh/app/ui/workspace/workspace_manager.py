from __future__ import annotations

import uuid
from typing import Dict, Optional, Type

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget

from anvesh.app.ui.workspace.tab_bar import AnimatedTabBar
from anvesh.app.ui.workspace.workspace_tab import WorkspaceTab


class WorkspaceManager(QWidget):
    """
    Manages the multi-tab workspace architecture.
    Spawns tabs, preserves tab state across switches, supports reordering,
    context-menu bulk close, and keyboard cycling.
    """

    no_tabs_open = Signal()
    active_tab_changed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        self.tab_bar = AnimatedTabBar()
        self.tab_bar.tab_selected.connect(self.activate_tab)
        self.tab_bar.tab_closed.connect(self.close_tab)
        self.tab_bar.close_others_requested.connect(self.close_other_tabs)
        self.tab_bar.close_right_requested.connect(self.close_tabs_to_right)
        layout.addWidget(self.tab_bar)

        self.stack = QStackedWidget()
        layout.addWidget(self.stack)

        self._workspaces: Dict[str, WorkspaceTab] = {}
        self._closable: Dict[str, bool] = {}
        self._history: list[str] = []

    def open_workspace(
        self,
        workspace_class: Type[WorkspaceTab],
        title: str,
        icon_name: str = "",
        tab_id: Optional[str] = None,
        is_closable: bool = True,
        activate: bool = True,
        **kwargs,
    ) -> str:
        if tab_id and tab_id in self._workspaces:
            if activate:
                self.activate_tab(tab_id)
            return tab_id

        if not tab_id:
            tab_id = str(uuid.uuid4())

        workspace = workspace_class(tab_id, title, icon_name, **kwargs)
        workspace.close_requested.connect(self.close_tab)
        workspace.tab_info_changed.connect(self._on_tab_info_changed)

        self._workspaces[tab_id] = workspace
        self._closable[tab_id] = is_closable
        self.stack.addWidget(workspace)

        self.tab_bar.add_tab(tab_id, title, icon_name, is_closable)

        if activate:
            self.activate_tab(tab_id)

        return tab_id

    def activate_tab(self, tab_id: str) -> None:
        if tab_id not in self._workspaces:
            return

        current = self.stack.currentWidget()
        workspace = self._workspaces[tab_id]

        if current == workspace:
            self.tab_bar.set_active_tab(tab_id)
            return

        if isinstance(current, WorkspaceTab):
            current.deactivate()

        self.stack.setCurrentWidget(workspace)
        self.tab_bar.set_active_tab(tab_id)
        workspace.activate()

        if tab_id in self._history:
            self._history.remove(tab_id)
        self._history.append(tab_id)
        self.active_tab_changed.emit(tab_id)

    def active_tab_id(self) -> Optional[str]:
        current = self.stack.currentWidget()
        if isinstance(current, WorkspaceTab):
            return current.tab_id
        return None

    def next_tab(self) -> None:
        ids = self.tab_bar.tab_ids()
        if len(ids) <= 1:
            return
        cur = self.active_tab_id()
        idx = ids.index(cur) if cur in ids else 0
        self.activate_tab(ids[(idx + 1) % len(ids)])

    def prev_tab(self) -> None:
        ids = self.tab_bar.tab_ids()
        if len(ids) <= 1:
            return
        cur = self.active_tab_id()
        idx = ids.index(cur) if cur in ids else 0
        self.activate_tab(ids[(idx - 1) % len(ids)])

    def close_active_tab(self) -> None:
        cur = self.active_tab_id()
        if cur and self._closable.get(cur, True):
            self.close_tab(cur)

    def close_other_tabs(self, keep_tab_id: str) -> None:
        for tid in list(self.tab_bar.tab_ids()):
            if tid != keep_tab_id and self._closable.get(tid, True):
                self.close_tab(tid)
        self.activate_tab(keep_tab_id)

    def close_tabs_to_right(self, anchor_tab_id: str) -> None:
        ids = self.tab_bar.tab_ids()
        if anchor_tab_id not in ids:
            return
        idx = ids.index(anchor_tab_id)
        for tid in list(ids[idx + 1 :]):
            if self._closable.get(tid, True):
                self.close_tab(tid)

    def close_tab(self, tab_id: str) -> None:
        if tab_id not in self._workspaces:
            return

        workspace = self._workspaces.pop(tab_id)
        self._closable.pop(tab_id, None)
        self.tab_bar.remove_tab(tab_id)
        self.stack.removeWidget(workspace)

        workspace.dispose()
        workspace.deleteLater()

        if tab_id in self._history:
            self._history.remove(tab_id)

        if self._history:
            self.activate_tab(self._history[-1])
        else:
            self.no_tabs_open.emit()

    def _on_tab_info_changed(self, tab_id: str, new_title: str) -> None:
        self.tab_bar.update_tab_title(tab_id, new_title)

    def get_workspace(self, tab_id: str) -> Optional[WorkspaceTab]:
        return self._workspaces.get(tab_id)
