from __future__ import annotations

from typing import Dict, List, Optional

from PySide6.QtCore import (
    QEasingCurve,
    QMimeData,
    QPoint,
    QPropertyAnimation,
    QRect,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QCursor, QDrag, QFontMetrics
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QWidget,
)

from anvesh.app.ui.animations.animation_manager import AnimationManager
from anvesh.app.ui.styles.icons import get_icon
from anvesh.app.ui.styles.theme import COLORS

TAB_MIME_TYPE = "application/x-anvesh-tab"


class TabButton(QFrame):
    clicked = Signal(str)          # tab_id
    close_clicked = Signal(str)    # tab_id
    context_menu_requested = Signal(str, QPoint)  # tab_id, global_pos
    reorder_requested = Signal(str, str, bool)    # dragged_id, target_id, insert_after

    def __init__(self, tab_id: str, title: str, icon_name: str = "", is_closable: bool = True):
        super().__init__()
        self.tab_id = tab_id
        self.raw_title = title
        self.icon_name = icon_name
        self.is_closable = is_closable
        self.is_active = False
        self._is_hovered = False
        self._drag_start_pos: Optional[QPoint] = None

        self.setObjectName("TabButton")
        self.setFixedHeight(32)
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self.setAcceptDrops(True)
        self.setToolTip(title)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(11, 3, 7, 3)
        layout.setSpacing(7)

        self.icon_label = QLabel()
        self.icon_label.setFixedSize(15, 15)
        self.icon_label.setAlignment(Qt.AlignCenter)
        if icon_name:
            self._update_icon(COLORS["text_muted"])
        else:
            self.icon_label.hide()
        layout.addWidget(self.icon_label)

        self.title_label = QLabel(self._elide_text(title))
        self.title_label.setStyleSheet(f"color: {COLORS['text_muted']}; font-weight: 500; font-size: 9pt; background: transparent;")
        layout.addWidget(self.title_label)

        self.close_btn = QPushButton()
        self.close_btn.setIcon(get_icon("close", COLORS["text_muted"], size=12))
        self.close_btn.setFixedSize(18, 18)
        self.close_btn.setToolTip("Close Tab (Ctrl+W)")
        self.close_btn.setStyleSheet(
            f"""
            QPushButton {{
                border: none;
                background: transparent;
                border-radius: 4px;
                padding: 0;
                min-height: 14px;
            }}
            QPushButton:hover {{
                background: {COLORS['bg_hover']};
            }}
            """
        )
        self.close_btn.clicked.connect(self._on_close_clicked)
        if not is_closable:
            self.close_btn.hide()
        else:
            self.close_btn.setVisible(False)
        layout.addWidget(self.close_btn)

        self._apply_style()

    def _elide_text(self, text: str) -> str:
        base_font = self.title_label.font() if hasattr(self, "title_label") else self.font()
        fm = QFontMetrics(base_font)
        return fm.elidedText(text, Qt.ElideRight, 165)

    def set_title(self, new_title: str) -> None:
        self.raw_title = new_title
        self.setToolTip(new_title)
        self.title_label.setText(self._elide_text(new_title))

    def _update_icon(self, color_hex: str) -> None:
        if self.icon_name:
            self.icon_label.setPixmap(get_icon(self.icon_name, color_hex, size=14).pixmap(14, 14))

    def _apply_style(self, drop_highlight: str = "") -> None:
        border_accent = ""
        if drop_highlight == "left":
            border_accent = f"border-left: 2px solid {COLORS['gold']};"
        elif drop_highlight == "right":
            border_accent = f"border-right: 2px solid {COLORS['gold']};"

        if self.is_active:
            self.title_label.setStyleSheet(
                f"color: {COLORS['navy']}; font-weight: 600; font-size: 9pt; background: transparent;"
            )
            self.setStyleSheet(
                f"""
                QFrame#TabButton {{
                    background: {COLORS['bg_surface']};
                    border: 1px solid {COLORS['border']};
                    border-top: 2px solid {COLORS['gold']};
                    border-bottom: none;
                    border-top-left-radius: 6px;
                    border-top-right-radius: 6px;
                    {border_accent}
                }}
                """
            )
            self._update_icon(COLORS["navy"])
            self.close_btn.setIcon(get_icon("close", COLORS["text_secondary"], size=12))
            if self.is_closable:
                self.close_btn.setVisible(True)
        elif self._is_hovered:
            self.title_label.setStyleSheet(
                f"color: {COLORS['text_primary']}; font-weight: 500; font-size: 9pt; background: transparent;"
            )
            self.setStyleSheet(
                f"""
                QFrame#TabButton {{
                    background: {COLORS['bg_hover']};
                    border: 1px solid {COLORS['border_subtle']};
                    border-bottom: none;
                    border-top-left-radius: 6px;
                    border-top-right-radius: 6px;
                    {border_accent}
                }}
                """
            )
            self._update_icon(COLORS["text_primary"])
            self.close_btn.setIcon(get_icon("close", COLORS["text_muted"], size=12))
            if self.is_closable:
                self.close_btn.setVisible(True)
        else:
            self.title_label.setStyleSheet(
                f"color: {COLORS['text_muted']}; font-weight: 500; font-size: 9pt; background: transparent;"
            )
            self.setStyleSheet(
                f"""
                QFrame#TabButton {{
                    background: transparent;
                    border: 1px solid transparent;
                    border-bottom: none;
                    {border_accent}
                }}
                """
            )
            self._update_icon(COLORS["text_muted"])
            if self.is_closable:
                self.close_btn.setVisible(False)

    def set_active(self, active: bool) -> None:
        self.is_active = active
        self._apply_style()

    def enterEvent(self, event) -> None:
        self._is_hovered = True
        self._apply_style()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._is_hovered = False
        self._apply_style()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._drag_start_pos = event.position().toPoint()
            self.clicked.emit(self.tab_id)
        elif event.button() == Qt.MiddleButton and self.is_closable:
            self.close_clicked.emit(self.tab_id)
        elif event.button() == Qt.RightButton:
            self.context_menu_requested.emit(self.tab_id, event.globalPosition().toPoint())
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if (
            self._drag_start_pos is not None
            and event.buttons() & Qt.LeftButton
            and (event.position().toPoint() - self._drag_start_pos).manhattanLength()
            >= QApplication.startDragDistance()
        ):
            drag = QDrag(self)
            mime = QMimeData()
            mime.setData(TAB_MIME_TYPE, self.tab_id.encode("utf-8"))
            drag.setMimeData(mime)
            drag.setPixmap(self.grab())
            drag.setHotSpot(event.position().toPoint())
            self._drag_start_pos = None
            drag.exec(Qt.MoveAction)
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_start_pos = None
        super().mouseReleaseEvent(event)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasFormat(TAB_MIME_TYPE):
            dragged_id = bytes(event.mimeData().data(TAB_MIME_TYPE)).decode("utf-8")
            if dragged_id != self.tab_id:
                event.acceptProposedAction()
                pos = "right" if event.position().x() > self.width() / 2 else "left"
                self._apply_style(drop_highlight=pos)
                return
        event.ignore()

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasFormat(TAB_MIME_TYPE):
            pos = "right" if event.position().x() > self.width() / 2 else "left"
            self._apply_style(drop_highlight=pos)
            event.acceptProposedAction()
            return
        event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self._apply_style()
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        self._apply_style()
        if event.mimeData().hasFormat(TAB_MIME_TYPE):
            dragged_id = bytes(event.mimeData().data(TAB_MIME_TYPE)).decode("utf-8")
            if dragged_id != self.tab_id:
                insert_after = event.position().x() > self.width() / 2
                self.reorder_requested.emit(dragged_id, self.tab_id, insert_after)
                event.acceptProposedAction()
                return
        event.ignore()

    def _on_close_clicked(self) -> None:
        self.close_clicked.emit(self.tab_id)


class AnimatedTabBar(QWidget):
    tab_selected = Signal(str)
    tab_closed = Signal(str)
    close_others_requested = Signal(str)
    close_right_requested = Signal(str)
    tabs_reordered = Signal(list)  # ordered list of tab_ids

    def __init__(self) -> None:
        super().__init__()
        self.setFixedHeight(36)
        self.setObjectName("AnimatedTabBar")
        self.setStyleSheet(
            f"""
            QWidget#AnimatedTabBar {{
                background: {COLORS['bg_subtle']};
                border-bottom: 1px solid {COLORS['border']};
            }}
            """
        )

        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(8, 3, 8, 0)
        main_layout.setSpacing(2)

        self.scroll_left_btn = QPushButton()
        self.scroll_left_btn.setObjectName("IconButton")
        self.scroll_left_btn.setIcon(get_icon("chevron_left", COLORS["text_secondary"], size=14))
        self.scroll_left_btn.setFixedSize(22, 26)
        self.scroll_left_btn.setToolTip("Scroll tabs left")
        self.scroll_left_btn.clicked.connect(lambda: self._scroll_by(-160))
        self.scroll_left_btn.hide()
        main_layout.addWidget(self.scroll_left_btn)

        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setStyleSheet("border: none; background: transparent;")
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        self.tab_container = QWidget()
        self.tab_container.setStyleSheet("background: transparent;")
        self.tab_layout = QHBoxLayout(self.tab_container)
        self.tab_layout.setContentsMargins(0, 0, 0, 0)
        self.tab_layout.setSpacing(3)
        self.tab_layout.setAlignment(Qt.AlignLeft | Qt.AlignBottom)

        self.scroll_area.setWidget(self.tab_container)
        main_layout.addWidget(self.scroll_area, 1)

        self.scroll_right_btn = QPushButton()
        self.scroll_right_btn.setObjectName("IconButton")
        self.scroll_right_btn.setIcon(get_icon("chevron_right", COLORS["text_secondary"], size=14))
        self.scroll_right_btn.setFixedSize(22, 26)
        self.scroll_right_btn.setToolTip("Scroll tabs right")
        self.scroll_right_btn.clicked.connect(lambda: self._scroll_by(160))
        self.scroll_right_btn.hide()
        main_layout.addWidget(self.scroll_right_btn)

        # Sliding navy/gold accent underline indicator
        self.indicator = QFrame(self.tab_container)
        self.indicator.setObjectName("TabIndicator")
        self.indicator.setFixedHeight(2)
        self.indicator.setStyleSheet(f"background: {COLORS['gold']};")
        self.indicator.raise_()
        self.indicator.hide()

        self._indicator_anim: Optional[QPropertyAnimation] = None
        self._tabs: Dict[str, TabButton] = {}
        self._tab_order: List[str] = []
        self._active_tab_id: Optional[str] = None

    def _scroll_by(self, delta: int) -> None:
        bar = self.scroll_area.horizontalScrollBar()
        bar.setValue(bar.value() + delta)

    def _update_overflow_buttons(self) -> None:
        bar = self.scroll_area.horizontalScrollBar()
        overflowing = bar.maximum() > 2
        self.scroll_left_btn.setVisible(overflowing)
        self.scroll_right_btn.setVisible(overflowing)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        QTimer.singleShot(10, self._update_overflow_buttons)
        QTimer.singleShot(10, self._sync_indicator)

    def tab_ids(self) -> List[str]:
        return list(self._tab_order)

    def add_tab(self, tab_id: str, title: str, icon_name: str = "", is_closable: bool = True) -> None:
        if tab_id in self._tabs:
            return

        btn = TabButton(tab_id, title, icon_name, is_closable)
        btn.clicked.connect(self.tab_selected.emit)
        btn.close_clicked.connect(self.tab_closed.emit)
        btn.context_menu_requested.connect(self._show_tab_context_menu)
        btn.reorder_requested.connect(self.reorder_tab)

        self.tab_layout.addWidget(btn)
        self._tabs[tab_id] = btn
        self._tab_order.append(tab_id)

        QTimer.singleShot(15, self._update_overflow_buttons)
        QTimer.singleShot(15, self._sync_indicator)

    def reorder_tab(self, dragged_id: str, target_id: str, insert_after: bool = False) -> None:
        if dragged_id not in self._tab_order or target_id not in self._tab_order or dragged_id == target_id:
            return
        self._tab_order.remove(dragged_id)
        target_idx = self._tab_order.index(target_id)
        if insert_after:
            target_idx += 1
        self._tab_order.insert(target_idx, dragged_id)

        # Rebuild layout order cleanly without destroying widgets
        for tid in self._tab_order:
            self.tab_layout.removeWidget(self._tabs[tid])
        for tid in self._tab_order:
            self.tab_layout.addWidget(self._tabs[tid])

        self.tabs_reordered.emit(list(self._tab_order))
        QTimer.singleShot(10, self._sync_indicator)

    def remove_tab(self, tab_id: str) -> None:
        if tab_id in self._tabs:
            btn = self._tabs.pop(tab_id)
            if tab_id in self._tab_order:
                self._tab_order.remove(tab_id)
            btn.hide()
            self.tab_layout.removeWidget(btn)
            btn.deleteLater()
            QTimer.singleShot(15, self._update_overflow_buttons)
            QTimer.singleShot(15, self._sync_indicator)

    def set_active_tab(self, tab_id: str) -> None:
        self._active_tab_id = tab_id
        for tid, btn in self._tabs.items():
            btn.set_active(tid == tab_id)

        if tab_id in self._tabs:
            target_btn = self._tabs[tab_id]
            self.scroll_area.ensureWidgetVisible(target_btn)
            QTimer.singleShot(15, lambda: self._animate_indicator_to(target_btn))

    def _show_tab_context_menu(self, tab_id: str, global_pos: QPoint) -> None:
        btn = self._tabs.get(tab_id)
        if not btn:
            return
        menu = QMenu(self)
        close_act = menu.addAction("Close Tab")
        close_act.setEnabled(btn.is_closable)
        close_others_act = menu.addAction("Close Other Tabs")
        close_right_act = menu.addAction("Close Tabs to the Right")

        idx = self._tab_order.index(tab_id) if tab_id in self._tab_order else -1
        has_closable_others = any(
            self._tabs[t].is_closable for t in self._tab_order if t != tab_id
        )
        has_closable_right = (
            idx >= 0 and any(self._tabs[t].is_closable for t in self._tab_order[idx + 1 :])
        )
        close_others_act.setEnabled(has_closable_others)
        close_right_act.setEnabled(has_closable_right)

        chosen = menu.exec(global_pos)
        if chosen == close_act:
            self.tab_closed.emit(tab_id)
        elif chosen == close_others_act:
            self.close_others_requested.emit(tab_id)
        elif chosen == close_right_act:
            self.close_right_requested.emit(tab_id)

    def _sync_indicator(self) -> None:
        if self._active_tab_id in self._tabs:
            self._animate_indicator_to(self._tabs[self._active_tab_id], immediate=True)
        else:
            self.indicator.hide()

    def _animate_indicator_to(self, btn: TabButton, immediate: bool = False) -> None:
        if not btn or not btn.isVisible():
            self.indicator.hide()
            return

        target_rect = QRect(btn.x() + 1, self.tab_container.height() - 2, max(0, btn.width() - 2), 2)

        if not self.indicator.isVisible() or immediate or AnimationManager.instance().reduced_motion:
            self.indicator.setGeometry(target_rect)
            self.indicator.show()
            self.indicator.raise_()
            return

        self.indicator.show()
        self.indicator.raise_()

        if self._indicator_anim:
            self._indicator_anim.stop()

        self._indicator_anim = QPropertyAnimation(self.indicator, b"geometry", self)
        self._indicator_anim.setDuration(150)
        self._indicator_anim.setStartValue(self.indicator.geometry())
        self._indicator_anim.setEndValue(target_rect)
        self._indicator_anim.setEasingCurve(QEasingCurve.OutCubic)
        self._indicator_anim.start()

    def refresh_theme(self) -> None:
        self.setStyleSheet(
            f"""
            QWidget#AnimatedTabBar {{
                background: {COLORS['bg_subtle']};
                border-bottom: 1px solid {COLORS['border']};
            }}
            """
        )
        self.scroll_left_btn.setIcon(get_icon("chevron_left", COLORS["text_secondary"], size=14))
        self.scroll_right_btn.setIcon(get_icon("chevron_right", COLORS["text_secondary"], size=14))
        if hasattr(self, "indicator"):
            self.indicator.setStyleSheet(f"background: {COLORS['gold']}; border-radius: 1px;")
        for btn in self._tabs.values():
            btn._apply_style()

    def update_tab_title(self, tab_id: str, new_title: str) -> None:
        if tab_id in self._tabs:
            self._tabs[tab_id].set_title(new_title)
            QTimer.singleShot(15, self._sync_indicator)
            QTimer.singleShot(15, self._update_overflow_buttons)
