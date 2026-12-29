"""
Reusable shared UI components for DRISHTI desktop pages.
Provides consistent alignment, hierarchy, empty states, loading states, and status pills.
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from anvesh.app.ui.styles.icons import get_icon
from anvesh.app.ui.styles.theme import COLORS


class PageHeader(QWidget):
    """Consistent page title + subtitle + right-aligned action area."""

    def __init__(
        self,
        title: str,
        subtitle: str = "",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(16)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(2)

        self.title_label = QLabel(title)
        self.title_label.setObjectName("PageTitle")
        text_col.addWidget(self.title_label)

        self.subtitle_label = QLabel(subtitle)
        self.subtitle_label.setObjectName("Subtitle")
        self.subtitle_label.setWordWrap(True)
        self.subtitle_label.setVisible(bool(subtitle))
        text_col.addWidget(self.subtitle_label)

        root.addLayout(text_col, 1)

        self.actions_layout = QHBoxLayout()
        self.actions_layout.setContentsMargins(0, 0, 0, 0)
        self.actions_layout.setSpacing(8)
        root.addLayout(self.actions_layout)

    def add_action(self, widget: QWidget) -> None:
        self.actions_layout.addWidget(widget)


class StatusPill(QLabel):
    """Compact semantic status label with restrained colors."""

    _PALETTES = {
        "neutral": (COLORS["bg_subtle"], COLORS["text_secondary"], COLORS["border"]),
        "navy": (COLORS["navy_soft"], COLORS["navy"], COLORS["navy_border"]),
        "gold": (COLORS["gold_soft"], COLORS["gold_text"], COLORS["gold_border"]),
        "success": (COLORS["success_soft"], COLORS["success"], COLORS["success_border"]),
        "warning": (COLORS["warning_soft"], COLORS["warning"], COLORS["warning_border"]),
        "danger": (COLORS["danger_soft"], COLORS["danger"], COLORS["danger_border"]),
    }

    def __init__(self, text: str = "", variant: str = "neutral", parent: Optional[QWidget] = None) -> None:
        super().__init__(text, parent)
        self.setAlignment(Qt.AlignCenter)
        self.set_status(text, variant)

    def set_status(self, text: str, variant: str = "neutral") -> None:
        bg, fg, border = self._PALETTES.get(variant, self._PALETTES["neutral"])
        self.setText(text)
        self.setStyleSheet(
            f"background: {bg}; color: {fg}; border: 1px solid {border}; "
            f"border-radius: 4px; padding: 2px 7px; font-size: 8pt; font-weight: 600;"
        )


class EmptyStateWidget(QFrame):
    """Clean, centered empty/info/error state panel with optional icon and action."""

    def __init__(
        self,
        title: str,
        description: str = "",
        icon_name: str = "reader",
        icon_color: str = "",
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("PanelFlat")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 32, 28, 32)
        layout.setSpacing(8)
        layout.setAlignment(Qt.AlignCenter)

        self.icon_label = QLabel()
        self.icon_label.setAlignment(Qt.AlignCenter)
        icon = get_icon(icon_name, icon_color or COLORS["text_subtle"], size=28)
        if not icon.isNull():
            self.icon_label.setPixmap(icon.pixmap(28, 28))
            layout.addWidget(self.icon_label, 0, Qt.AlignHCenter)

        self.title_label = QLabel(title)
        self.title_label.setAlignment(Qt.AlignCenter)
        self.title_label.setWordWrap(True)
        self.title_label.setStyleSheet(
            f"font-size: 11pt; font-weight: 600; color: {COLORS['text_primary']};"
        )
        layout.addWidget(self.title_label)

        self.desc_label = QLabel(description)
        self.desc_label.setAlignment(Qt.AlignCenter)
        self.desc_label.setWordWrap(True)
        self.desc_label.setMaximumWidth(520)
        self.desc_label.setStyleSheet(
            f"font-size: 9pt; color: {COLORS['text_muted']};"
        )
        self.desc_label.setVisible(bool(description))
        layout.addWidget(self.desc_label, 0, Qt.AlignHCenter)

        self.actions_layout = QHBoxLayout()
        self.actions_layout.setSpacing(8)
        self.actions_layout.setAlignment(Qt.AlignCenter)
        layout.addLayout(self.actions_layout)

    def set_content(self, title: str, description: str = "", icon_name: Optional[str] = None, icon_color: str = "") -> None:
        self.title_label.setText(title)
        self.desc_label.setText(description)
        self.desc_label.setVisible(bool(description))
        if icon_name:
            icon = get_icon(icon_name, icon_color or COLORS["text_subtle"], size=28)
            self.icon_label.setPixmap(icon.pixmap(28, 28))

    def add_action(self, widget: QWidget) -> None:
        self.actions_layout.addWidget(widget)


class SectionDivider(QFrame):
    """Consistent horizontal 1px hairline divider."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("Separator")
        self.setFrameShape(QFrame.HLine)
