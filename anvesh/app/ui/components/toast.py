from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QWidget

from anvesh.app.ui.animations.animation_manager import AnimationManager
from anvesh.app.ui.styles.icons import get_icon
from anvesh.app.ui.styles.theme import COLORS


class Toast(QFrame):
    """
    Subtle, non-intrusive floating toast notification for research actions.
    Appears at the bottom-right of the parent window and auto-dismisses.
    """

    def __init__(self, parent: QWidget, message: str, toast_type: str = "info", duration_ms: int = 2500):
        super().__init__(parent)
        self.duration_ms = duration_ms
        self.setObjectName("Toast")
        self.setAttribute(Qt.WA_DeleteOnClose)

        if toast_type == "success":
            icon_name, icon_color, border_color, bg_color = (
                "check", COLORS["success"], COLORS["success_border"], COLORS["bg_surface"]
            )
        elif toast_type == "gold":
            icon_name, icon_color, border_color, bg_color = (
                "layers", COLORS["gold"], COLORS["gold_border"], COLORS["gold_soft"]
            )
        elif toast_type == "error":
            icon_name, icon_color, border_color, bg_color = (
                "warning", COLORS["danger"], COLORS["danger_border"], COLORS["bg_surface"]
            )
        else:
            icon_name, icon_color, border_color, bg_color = (
                "info", COLORS["navy"], COLORS["border"], COLORS["bg_surface"]
            )

        self.setStyleSheet(
            f"""
            QFrame#Toast {{
                background-color: {bg_color};
                border: 1px solid {border_color};
                border-left: 3px solid {icon_color};
                border-radius: 6px;
            }}
            """
        )

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 8, 14, 8)
        layout.setSpacing(8)

        icon_lbl = QLabel()
        icon_lbl.setPixmap(get_icon(icon_name, icon_color, size=15).pixmap(15, 15))
        layout.addWidget(icon_lbl)

        msg_lbl = QLabel(message)
        msg_lbl.setStyleSheet(f"color: {COLORS['text_primary']}; font-size: 9pt; font-weight: 500;")
        layout.addWidget(msg_lbl)

        self.adjustSize()
        self._reposition()

        AnimationManager.instance().fade_in(self, 130)
        QTimer.singleShot(self.duration_ms, self._dismiss)

    def _reposition(self) -> None:
        if self.parent():
            pw = self.parent().width()
            ph = self.parent().height()
            self.move(max(12, pw - self.width() - 20), max(12, ph - self.height() - 36))

    def _dismiss(self) -> None:
        try:
            anim = AnimationManager.instance().fade_out(self, 130)
            if anim:
                anim.finished.connect(self.close)
            else:
                self.close()
        except RuntimeError:
            pass

    @classmethod
    def show_message(
        cls,
        parent: Optional[QWidget],
        message: str,
        toast_type: str = "info",
        duration_ms: int = 2500,
    ):
        if not parent:
            return None
        top_window = parent.window() if hasattr(parent, "window") else parent
        toast = cls(top_window, message, toast_type, duration_ms)
        toast.show()
        toast.raise_()
        return toast
