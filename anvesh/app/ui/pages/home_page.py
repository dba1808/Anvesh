from __future__ import annotations

import logging

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from anvesh.app.database.session import session_scope
from anvesh.app.repositories.document_repository import DocumentRepository
from anvesh.app.ui.styles.brand import APP_NAME, APP_SUBTITLE, APP_TAGLINE, get_logo_pixmap
from anvesh.app.ui.styles.icons import get_icon
from anvesh.app.ui.styles.theme import COLORS
from anvesh.app.ui.workspace.workspace_tab import WorkspaceTab

logger = logging.getLogger(__name__)


class LauncherCard(QFrame):
    clicked = Signal()

    def __init__(
        self,
        tag: str,
        title: str,
        description: str,
        icon_name: str,
        accent_color: str = "",
        badge_bg: str = "",
        badge_fg: str = "",
        action_prompt: str = "Open workspace →",
        use_gold: bool = False,
    ):
        super().__init__()
        self.accent_color = accent_color or (COLORS["gold"] if use_gold else COLORS["navy"])
        self.badge_bg = badge_bg or (COLORS["gold_soft"] if use_gold else COLORS["navy_soft"])
        self.badge_fg = badge_fg or (COLORS["gold_text"] if use_gold else COLORS["navy"])
        self.action_prompt = action_prompt

        self.setObjectName("LauncherCard")
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumHeight(144)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(8)

        top_row = QHBoxLayout()
        top_row.setSpacing(10)

        self.icon_box = QLabel()
        self.icon_box.setFixedSize(32, 32)
        self.icon_box.setAlignment(Qt.AlignCenter)
        self.icon_box.setStyleSheet(
            f"background: {self.badge_bg}; border: 1px solid {COLORS['border_subtle']}; border-radius: 6px;"
        )
        self.icon_box.setPixmap(get_icon(icon_name, self.badge_fg, size=17).pixmap(17, 17))
        top_row.addWidget(self.icon_box)

        self.tag_label = QLabel(tag.upper())
        self.tag_label.setStyleSheet(
            f"font-size: 7.5pt; font-weight: 700; color: {self.badge_fg}; "
            f"background: {self.badge_bg}; border: 1px solid {COLORS['border_subtle']}; "
            f"border-radius: 4px; padding: 2px 7px; letter-spacing: 0.6px;"
        )
        top_row.addWidget(self.tag_label)
        top_row.addStretch()
        layout.addLayout(top_row)

        self.title_label = QLabel(title)
        self.title_label.setStyleSheet(
            f"font-size: 12pt; font-weight: 700; color: {COLORS['navy']}; background: transparent;"
        )
        layout.addWidget(self.title_label)

        self.desc_label = QLabel(description)
        self.desc_label.setStyleSheet(
            f"font-size: 9pt; color: {COLORS['text_muted']}; background: transparent;"
        )
        self.desc_label.setWordWrap(True)
        layout.addWidget(self.desc_label)

        layout.addStretch()

        self.action_label = QLabel(self.action_prompt)
        self.action_label.setStyleSheet(
            f"font-size: 8.5pt; font-weight: 600; color: {self.badge_fg}; background: transparent;"
        )
        layout.addWidget(self.action_label)

        self._apply_idle_style()

    def _apply_idle_style(self) -> None:
        self.setStyleSheet(
            f"""
            QFrame#LauncherCard {{
                background: {COLORS['bg_surface']};
                border: 1px solid {COLORS['border']};
                border-top: 2px solid {COLORS['border_strong']};
                border-radius: 8px;
            }}
            """
        )

    def enterEvent(self, event) -> None:
        self.setStyleSheet(
            f"""
            QFrame#LauncherCard {{
                background: {COLORS['bg_surface']};
                border: 1px solid {COLORS['navy_border']};
                border-top: 2px solid {self.accent_color};
                border-radius: 8px;
            }}
            """
        )
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._apply_idle_style()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class FeaturedGapCard(QFrame):
    clicked = Signal()

    def __init__(self):
        super().__init__()
        self.setObjectName("FeaturedGapCard")
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMinimumHeight(112)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(22, 16, 22, 16)
        layout.setSpacing(18)

        left_col = QVBoxLayout()
        left_col.setSpacing(6)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)

        icon_box = QLabel()
        icon_box.setFixedSize(30, 30)
        icon_box.setAlignment(Qt.AlignCenter)
        icon_box.setStyleSheet(
            "background: rgba(201, 162, 39, 0.16); border: 1px solid rgba(201, 162, 39, 0.45); border-radius: 6px;"
        )
        icon_box.setPixmap(get_icon("workspace", "#E8C868", size=16).pixmap(16, 16))
        top_row.addWidget(icon_box)

        tag = QLabel("RESEARCH WORKSPACE")
        tag.setStyleSheet(
            "font-size: 7.5pt; font-weight: 700; color: #E8C868; "
            "background: rgba(201, 162, 39, 0.14); border: 1px solid rgba(201, 162, 39, 0.35); "
            "border-radius: 4px; padding: 2px 7px; letter-spacing: 0.7px;"
        )
        top_row.addWidget(tag)
        top_row.addStretch()
        left_col.addLayout(top_row)

        title = QLabel("Research Project & Gap Studio")
        title.setStyleSheet("font-size: 12.5pt; font-weight: 700; color: #FFFFFF; background: transparent;")
        left_col.addWidget(title)

        desc = QLabel(
            "Bibliography-driven project workspace, evidence matrix, field evolution timeline, and literature review tools."
        )
        desc.setStyleSheet("font-size: 9pt; color: #CBD5E1; background: transparent;")
        desc.setWordWrap(True)
        left_col.addWidget(desc)
        layout.addLayout(left_col, 1)

        cta_btn = QPushButton("Open Workspace →")
        cta_btn.setCursor(QCursor(Qt.PointingHandCursor))
        cta_btn.setStyleSheet(
            f"""
            QPushButton {{
                background: {COLORS['gold']};
                border: 1px solid {COLORS['gold_bright']};
                color: #FFFFFF;
                font-size: 9pt;
                font-weight: 600;
                padding: 8px 18px;
                border-radius: 6px;
            }}
            QPushButton:hover {{
                background: {COLORS['gold_bright']};
            }}
            """
        )
        cta_btn.clicked.connect(self.clicked.emit)
        layout.addWidget(cta_btn, 0, Qt.AlignVCenter)

        self._apply_idle_style()

    def _apply_idle_style(self) -> None:
        self.setStyleSheet(
            f"""
            QFrame#FeaturedGapCard {{
                background: {COLORS['navy']};
                border: 1px solid #1E2F4A;
                border-left: 3px solid {COLORS['gold']};
                border-radius: 8px;
            }}
            """
        )

    def enterEvent(self, event) -> None:
        self.setStyleSheet(
            f"""
            QFrame#FeaturedGapCard {{
                background: {COLORS['navy_hover']};
                border: 1px solid {COLORS['gold']};
                border-left: 3px solid {COLORS['gold_bright']};
                border-radius: 8px;
            }}
            """
        )
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._apply_idle_style()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)


class HomePage(WorkspaceTab):
    open_discover_requested = Signal()
    open_search_requested = Signal()
    open_reader_requested = Signal()
    open_document_requested = Signal(str)  # document_id
    open_ai_requested = Signal()
    open_gap_requested = Signal()

    def __init__(self, tab_id: str, title: str = "Home", icon_name: str = "overview", **kwargs):
        super().__init__(tab_id, title, icon_name)

        scroll = QScrollArea(self)
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet(f"QScrollArea {{ border: none; background: {COLORS['bg_app']}; }}")

        content = QWidget()
        content.setStyleSheet(f"background: {COLORS['bg_app']};")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(36, 32, 36, 32)
        layout.setAlignment(Qt.AlignTop | Qt.AlignHCenter)
        layout.setSpacing(24)

        # ── 1. Compact Academic Header ──
        hero_widget = QWidget()
        hero_layout = QVBoxLayout(hero_widget)
        hero_layout.setContentsMargins(0, 0, 0, 0)
        hero_layout.setSpacing(6)
        hero_layout.setAlignment(Qt.AlignCenter)

        badge = QLabel(APP_SUBTITLE)
        badge.setStyleSheet(
            f"background: {COLORS['gold_soft']}; color: {COLORS['gold_text']}; "
            f"font-size: 7.5pt; font-weight: 700; padding: 3px 12px; "
            f"border-radius: 4px; border: 1px solid {COLORS['gold_border']}; letter-spacing: 1.4px;"
        )
        hero_layout.addWidget(badge, 0, Qt.AlignHCenter)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(12)
        brand_row.setAlignment(Qt.AlignCenter)
        emblem = QLabel()
        emblem.setFixedSize(44, 44)
        emblem.setPixmap(get_logo_pixmap(44))
        brand_row.addWidget(emblem)

        header = QLabel(APP_NAME)
        header.setStyleSheet(
            f"font-size: 26pt; font-weight: 800; color: {COLORS['navy']}; letter-spacing: 4px;"
        )
        brand_row.addWidget(header)
        hero_layout.addLayout(brand_row)

        subtitle = QLabel(f"{APP_TAGLINE}  ·  Discover · Collect · Read · Retrieve · Analyze · Cite")
        subtitle.setStyleSheet(f"font-size: 9.5pt; font-weight: 500; color: {COLORS['text_muted']};")
        hero_layout.addWidget(subtitle, 0, Qt.AlignHCenter)
        layout.addWidget(hero_widget, 0, Qt.AlignHCenter)

        # ── 2. Launcher Grid (responsive width cap) ──
        grid_widget = QWidget()
        grid_widget.setMaximumWidth(920)
        grid_widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        grid_layout = QGridLayout(grid_widget)
        grid_layout.setContentsMargins(0, 0, 0, 0)
        grid_layout.setHorizontalSpacing(14)
        grid_layout.setVerticalSpacing(14)

        self.discover_card = LauncherCard(
            tag="Discovery",
            title="Discover Research",
            description="Search scholarly literature across OpenAlex, Crossref, and Semantic Scholar.",
            icon_name="discover",
            action_prompt="Explore repositories →",
        )
        self.discover_card.clicked.connect(self.open_discover_requested.emit)
        grid_layout.addWidget(self.discover_card, 0, 0)

        self.search_card = LauncherCard(
            tag="Phase 4 · Retrieval",
            title="Search Evidence",
            description="Hybrid semantic + FTS5 keyword retrieval with cross-encoder reranking and provenance.",
            icon_name="search",
            use_gold=True,
            action_prompt="Search indexed corpus →",
        )
        self.search_card.clicked.connect(self.open_search_requested.emit)
        grid_layout.addWidget(self.search_card, 0, 1)

        self.reader_card = LauncherCard(
            tag="Library & Reading",
            title="Library & Reader",
            description="Manage collections, import PDFs, inspect structure, and read with full metadata.",
            icon_name="reader",
            action_prompt="Open library →",
        )
        self.reader_card.clicked.connect(self.open_reader_requested.emit)
        grid_layout.addWidget(self.reader_card, 1, 0)

        self.ai_card = LauncherCard(
            tag="Assistant",
            title="Ask AI",
            description="Question answering interface connected to retrieved research evidence.",
            icon_name="ai",
            action_prompt="Open AI workspace →",
        )
        self.ai_card.clicked.connect(self.open_ai_requested.emit)
        grid_layout.addWidget(self.ai_card, 1, 1)

        self.gap_card = FeaturedGapCard()
        self.gap_card.clicked.connect(self.open_gap_requested.emit)
        grid_layout.addWidget(self.gap_card, 2, 0, 1, 2)

        layout.addWidget(grid_widget)

        # ── 3. Continue Research / Recent Papers ──
        recent_widget = QWidget()
        recent_widget.setMaximumWidth(920)
        recent_widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        recent_layout = QVBoxLayout(recent_widget)
        recent_layout.setContentsMargins(0, 8, 0, 0)
        recent_layout.setSpacing(10)

        recent_header_row = QHBoxLayout()
        recent_title = QLabel("CONTINUE RESEARCH")
        recent_title.setStyleSheet(
            f"font-size: 8pt; font-weight: 700; color: {COLORS['text_muted']}; letter-spacing: 1px;"
        )
        recent_header_row.addWidget(recent_title)
        recent_header_row.addStretch()

        view_library_btn = QPushButton("View Full Library →")
        view_library_btn.setObjectName("LinkButton")
        view_library_btn.setCursor(QCursor(Qt.PointingHandCursor))
        view_library_btn.clicked.connect(self.open_reader_requested.emit)
        recent_header_row.addWidget(view_library_btn)
        recent_layout.addLayout(recent_header_row)

        self.recent_container = QVBoxLayout()
        self.recent_container.setSpacing(8)
        recent_layout.addLayout(self.recent_container)

        layout.addWidget(recent_widget)
        layout.addStretch()

        scroll.setWidget(content)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(scroll)

        self._load_recent_papers()

    def activate(self) -> None:
        self._load_recent_papers()

    def _load_recent_papers(self) -> None:
        """Query and populate recent research documents from the database."""
        while self.recent_container.count():
            item = self.recent_container.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        try:
            with session_scope() as session:
                repo = DocumentRepository(session)
                recents = repo.recent(limit=4)

                if not recents:
                    empty_box = QFrame()
                    empty_box.setObjectName("DropZone")
                    eb_layout = QHBoxLayout(empty_box)
                    eb_layout.setContentsMargins(16, 14, 16, 14)
                    msg = QLabel(
                        "No documents in your library yet. Use 'Discover Research' or 'Import' to add papers."
                    )
                    msg.setStyleSheet(f"font-size: 9pt; color: {COLORS['text_muted']};")
                    eb_layout.addWidget(msg)
                    self.recent_container.addWidget(empty_box)
                    return

                for doc in recents:
                    row = QFrame()
                    row.setObjectName("Panel")
                    row_layout = QHBoxLayout(row)
                    row_layout.setContentsMargins(14, 10, 14, 10)
                    row_layout.setSpacing(12)

                    doc_icon = QLabel()
                    doc_icon.setFixedSize(28, 28)
                    doc_icon.setAlignment(Qt.AlignCenter)
                    doc_icon.setStyleSheet(f"background: {COLORS['bg_subtle']}; border-radius: 5px;")
                    doc_icon.setPixmap(get_icon("reader", COLORS["navy"], size=15).pixmap(15, 15))
                    row_layout.addWidget(doc_icon)

                    title_col = QVBoxLayout()
                    title_col.setSpacing(2)
                    doc_title = QLabel(doc.title or "Untitled Document")
                    doc_title.setWordWrap(True)
                    doc_title.setStyleSheet(f"font-size: 9.5pt; font-weight: 600; color: {COLORS['text_primary']};")
                    title_col.addWidget(doc_title)

                    meta_parts = []
                    if doc.year:
                        meta_parts.append(str(doc.year))
                    if doc.authors:
                        authors_short = doc.authors[:48] + ("…" if len(doc.authors) > 48 else "")
                        meta_parts.append(authors_short)
                    if doc.page_count:
                        meta_parts.append(f"{doc.page_count} pages")
                    if doc.status:
                        meta_parts.append(doc.status)
                    meta_text = "  ·  ".join(meta_parts) if meta_parts else "Library document"

                    doc_meta = QLabel(meta_text)
                    doc_meta.setStyleSheet(f"font-size: 8.2pt; color: {COLORS['text_muted']};")
                    title_col.addWidget(doc_meta)
                    row_layout.addLayout(title_col, 1)

                    doc_id = doc.id
                    open_btn = QPushButton("Open Reader")
                    open_btn.setCursor(QCursor(Qt.PointingHandCursor))
                    open_btn.clicked.connect(lambda checked=False, d_id=doc_id: self.open_document_requested.emit(d_id))
                    row_layout.addWidget(open_btn)

                    self.recent_container.addWidget(row)
        except Exception as exc:
            logger.debug("Failed loading recent papers: %s", exc)
