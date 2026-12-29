from __future__ import annotations

import logging
import os
import subprocess
import sys
import webbrowser
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QColor, QFont, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy import func, select

from anvesh.app.config.settings import Settings
from anvesh.app.database.session import session_scope
from anvesh.app.models.document_intelligence import (
    DetectedEquation,
    DetectedFigure,
    DetectedReference,
    DetectedSection,
    DetectedTable,
)
from anvesh.app.models.document_page import DocumentPage
from anvesh.app.models.retrieval_models import DocumentChunk
from anvesh.app.repositories.document_repository import DocumentRepository
from anvesh.app.services.research.citation_formatter import CitationFormatter
from anvesh.app.services.trail_service import TrailService
from anvesh.app.ui.animations.animation_manager import AnimationManager
from anvesh.app.ui.components.shared_widgets import EmptyStateWidget, SectionDivider, StatusPill
from anvesh.app.ui.components.toast import Toast
from anvesh.app.ui.styles.icons import get_icon
from anvesh.app.ui.styles.theme import COLORS
from anvesh.app.ui.workspace.workspace_tab import WorkspaceTab

logger = logging.getLogger(__name__)


class ReaderPage(WorkspaceTab):
    """Three-pane academic document reader with outline navigation, formatting controls, and evidence highlighting."""

    _DEFAULT_FONT_PT = 10.5
    _MIN_FONT_PT = 8.0
    _MAX_FONT_PT = 18.0

    def __init__(self, tab_id: str, title: str, icon_name: str, settings: Optional[Settings] = None):
        super().__init__(tab_id, title, icon_name)
        self.settings = settings
        self._documents: list[dict] = []
        self._selected: dict | None = None
        self._font_pt: float = self._DEFAULT_FONT_PT
        self._saved_outline_width: int = 230
        self._saved_context_width: int = 270
        self._qsettings = QSettings("DRISHTI", "DRISHTI")
        self._load_preferences()
        self._build()
        self.refresh()

    def _load_preferences(self) -> None:
        try:
            self._font_pt = float(self._qsettings.value("reader/font_pt", self._DEFAULT_FONT_PT))
            self._font_pt = max(self._MIN_FONT_PT, min(self._MAX_FONT_PT, self._font_pt))
        except Exception:
            self._font_pt = self._DEFAULT_FONT_PT

    def _save_splitter_state(self) -> None:
        try:
            self._qsettings.setValue("reader/splitter_sizes", self.splitter.sizes())
        except Exception:
            pass

    def _restore_splitter_state(self) -> None:
        try:
            saved = self._qsettings.value("reader/splitter_sizes")
            if saved and len(saved) == 3:
                sizes = [int(x) for x in saved]
                if sum(sizes) > 200:
                    self.splitter.setSizes(sizes)
                    return
        except Exception:
            pass
        self.splitter.setSizes([230, 680, 270])

    def _build(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(14, 10, 14, 10)
        main_layout.setSpacing(8)

        # ── Toolbar Row ──
        toolbar = QFrame()
        toolbar.setObjectName("Panel")
        select_row = QHBoxLayout(toolbar)
        select_row.setContentsMargins(10, 7, 10, 7)
        select_row.setSpacing(6)

        select_label = QLabel("Paper:")
        select_label.setObjectName("SmallLabel")
        select_row.addWidget(select_label)

        self.paper_combo = QComboBox()
        self.paper_combo.setMinimumWidth(220)
        self.paper_combo.currentIndexChanged.connect(self._on_paper_selected)
        select_row.addWidget(self.paper_combo, 1)

        # Formatting / Reading Controls
        self.zoom_out_btn = QPushButton()
        self.zoom_out_btn.setObjectName("IconButton")
        self.zoom_out_btn.setIcon(get_icon("zoom_out", COLORS["text_secondary"], 15))
        self.zoom_out_btn.setFixedSize(28, 28)
        self.zoom_out_btn.setToolTip("Decrease text size")
        self.zoom_out_btn.clicked.connect(lambda: self._adjust_zoom(-1.0))
        select_row.addWidget(self.zoom_out_btn)

        self.zoom_label = QLabel(f"{int(round(self._font_pt / self._DEFAULT_FONT_PT * 100))}%")
        self.zoom_label.setObjectName("SmallLabel")
        self.zoom_label.setFixedWidth(40)
        self.zoom_label.setAlignment(Qt.AlignCenter)
        select_row.addWidget(self.zoom_label)

        self.zoom_in_btn = QPushButton()
        self.zoom_in_btn.setObjectName("IconButton")
        self.zoom_in_btn.setIcon(get_icon("zoom_in", COLORS["text_secondary"], 15))
        self.zoom_in_btn.setFixedSize(28, 28)
        self.zoom_in_btn.setToolTip("Increase text size")
        self.zoom_in_btn.clicked.connect(lambda: self._adjust_zoom(1.0))
        select_row.addWidget(self.zoom_in_btn)

        self.zoom_reset_btn = QPushButton("Reset")
        self.zoom_reset_btn.setObjectName("SegmentButton")
        self.zoom_reset_btn.setToolTip("Reset reading text size (100%)")
        self.zoom_reset_btn.clicked.connect(self._reset_zoom)
        select_row.addWidget(self.zoom_reset_btn)

        sep_v = QFrame()
        sep_v.setFrameShape(QFrame.VLine)
        sep_v.setStyleSheet(f"color: {COLORS['border_subtle']};")
        select_row.addWidget(sep_v)

        self.open_pdf_btn = QPushButton("Open PDF")
        self.open_pdf_btn.setIcon(get_icon("external", COLORS["text_secondary"], 13))
        self.open_pdf_btn.setEnabled(False)
        self.open_pdf_btn.clicked.connect(self._open_pdf)
        select_row.addWidget(self.open_pdf_btn)

        self.open_doi_btn = QPushButton("DOI")
        self.open_doi_btn.setToolTip("Open DOI / online landing page")
        self.open_doi_btn.setEnabled(False)
        self.open_doi_btn.clicked.connect(self._open_online)
        select_row.addWidget(self.open_doi_btn)

        self.copy_sel_btn = QPushButton("Copy")
        self.copy_sel_btn.setIcon(get_icon("copy", COLORS["text_secondary"], 13))
        self.copy_sel_btn.setToolTip("Copy selected text")
        self.copy_sel_btn.clicked.connect(self._copy_selection)
        select_row.addWidget(self.copy_sel_btn)

        self.copy_apa_btn = QPushButton("APA")
        self.copy_apa_btn.setToolTip("Copy APA citation")
        self.copy_apa_btn.clicked.connect(self._copy_apa)
        self.copy_apa_btn.setEnabled(False)
        select_row.addWidget(self.copy_apa_btn)

        self.copy_bibtex_btn = QPushButton("BibTeX")
        self.copy_bibtex_btn.setToolTip("Copy BibTeX entry")
        self.copy_bibtex_btn.clicked.connect(self._copy_bibtex)
        self.copy_bibtex_btn.setEnabled(False)
        select_row.addWidget(self.copy_bibtex_btn)

        self.toggle_outline_btn = QPushButton("Outline")
        self.toggle_outline_btn.setObjectName("SegmentButton")
        self.toggle_outline_btn.setCheckable(True)
        self.toggle_outline_btn.setChecked(True)
        self.toggle_outline_btn.setToolTip("Toggle Document Outline Sidebar")
        self.toggle_outline_btn.clicked.connect(self._toggle_outline)
        select_row.addWidget(self.toggle_outline_btn)

        self.toggle_context_btn = QPushButton("Details")
        self.toggle_context_btn.setObjectName("SegmentButton")
        self.toggle_context_btn.setCheckable(True)
        self.toggle_context_btn.setChecked(True)
        self.toggle_context_btn.setToolTip("Toggle Structure & Evidence Details Sidebar")
        self.toggle_context_btn.clicked.connect(self._toggle_context)
        select_row.addWidget(self.toggle_context_btn)

        main_layout.addWidget(toolbar)

        # ── 3-Pane Resizable Splitter ──
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setChildrenCollapsible(True)
        self.splitter.splitterMoved.connect(lambda *_: self._save_splitter_state())

        # Left Panel: Document Outline & Structure
        self.structure_panel = QFrame()
        self.structure_panel.setObjectName("PanelFlat")
        self.structure_panel.setMinimumWidth(140)
        struct_layout = QVBoxLayout(self.structure_panel)
        struct_layout.setContentsMargins(10, 10, 10, 10)
        struct_layout.setSpacing(6)

        struct_title = QLabel("Document Outline")
        struct_title.setObjectName("SectionTitle")
        struct_layout.addWidget(struct_title)

        self.toc_tree = QTreeWidget()
        self.toc_tree.setHeaderHidden(True)
        self.toc_tree.itemClicked.connect(self._on_outline_item_clicked)
        struct_layout.addWidget(self.toc_tree, 1)
        self.splitter.addWidget(self.structure_panel)

        # Center Panel: Reading Area
        self.reader_panel = QWidget()
        reader_layout = QVBoxLayout(self.reader_panel)
        reader_layout.setContentsMargins(0, 0, 0, 0)
        reader_layout.setSpacing(0)

        self.empty_state = EmptyStateWidget(
            title="No papers in your research library",
            description="Discover or import academic PDFs to read them with outline navigation and evidence highlighting.",
            icon_name="reader",
        )
        reader_layout.addWidget(self.empty_state)

        self.content_panel = QFrame()
        self.content_panel.setObjectName("Panel")
        content_layout = QVBoxLayout(self.content_panel)
        content_layout.setContentsMargins(20, 16, 20, 16)
        content_layout.setSpacing(8)

        title_row = QHBoxLayout()
        self.meta_title = QLabel()
        self.meta_title.setStyleSheet(f"font-size: 13pt; font-weight: 700; color: {COLORS['navy']};")
        self.meta_title.setWordWrap(True)
        self.meta_title.setTextInteractionFlags(Qt.TextSelectableByMouse)
        title_row.addWidget(self.meta_title, 1)

        self.status_pill = StatusPill("", "neutral")
        title_row.addWidget(self.status_pill, 0, Qt.AlignTop)
        content_layout.addLayout(title_row)

        self.meta_info = QLabel()
        self.meta_info.setObjectName("SmallLabel")
        self.meta_info.setWordWrap(True)
        self.meta_info.setTextInteractionFlags(Qt.TextSelectableByMouse)
        content_layout.addWidget(self.meta_info)

        self.status_label = QLabel()
        self.status_label.setObjectName("SmallLabel")
        content_layout.addWidget(self.status_label)

        content_layout.addWidget(SectionDivider())

        self.text_view = QTextEdit()
        self.text_view.setReadOnly(True)
        self.text_view.setPlaceholderText("Extracted text will appear here")
        self.text_view.setFrameShape(QFrame.NoFrame)
        self.text_view.setStyleSheet(
            f"QTextEdit {{ background: {COLORS['bg_surface']}; border: none; padding: 6px 4px; color: {COLORS['text_primary']}; }}"
        )
        self._apply_text_zoom()
        content_layout.addWidget(self.text_view, 1)

        reader_layout.addWidget(self.content_panel, 1)
        self.splitter.addWidget(self.reader_panel)

        # Right Panel: Evidence & Document Details
        self.context_panel = QFrame()
        self.context_panel.setObjectName("PanelFlat")
        self.context_panel.setMinimumWidth(160)
        context_layout = QVBoxLayout(self.context_panel)
        context_layout.setContentsMargins(10, 10, 10, 10)
        context_layout.setSpacing(6)

        context_title = QLabel("Evidence & Details")
        context_title.setObjectName("SectionTitle")
        context_layout.addWidget(context_title)

        self.context_area = QTextEdit()
        self.context_area.setReadOnly(True)
        self.context_area.setPlaceholderText("Figures, tables, equations, and indexing details appear here.")
        context_layout.addWidget(self.context_area, 1)

        self.splitter.addWidget(self.context_panel)

        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 3)
        self.splitter.setStretchFactor(2, 1)
        self._restore_splitter_state()

        main_layout.addWidget(self.splitter, 1)

    def _apply_text_zoom(self) -> None:
        font = QFont("Segoe UI")
        font.setPointSizeF(self._font_pt)
        self.text_view.setFont(font)
        self.text_view.document().setDefaultFont(font)
        pct = int(round(self._font_pt / self._DEFAULT_FONT_PT * 100))
        self.zoom_label.setText(f"{pct}%")

    def _adjust_zoom(self, delta: float) -> None:
        self._font_pt = max(self._MIN_FONT_PT, min(self._MAX_FONT_PT, self._font_pt + delta))
        self._apply_text_zoom()
        self._qsettings.setValue("reader/font_pt", self._font_pt)

    def _reset_zoom(self) -> None:
        self._font_pt = self._DEFAULT_FONT_PT
        self._apply_text_zoom()
        self._qsettings.setValue("reader/font_pt", self._font_pt)

    def refresh(self) -> None:
        selected_id = self._selected.get("id") if self._selected else None
        try:
            with session_scope() as session:
                self._documents = [doc.to_dict() for doc in DocumentRepository(session).list_all()]
        except Exception:
            self._documents = []

        self.paper_combo.blockSignals(True)
        self.paper_combo.clear()
        restore_idx = 0
        for i, doc in enumerate(self._documents):
            display = doc["title"]
            if doc.get("year"):
                display += f" ({doc['year']})"
            self.paper_combo.addItem(display, doc["id"])
            if selected_id and doc["id"] == selected_id:
                restore_idx = i
        self.paper_combo.blockSignals(False)

        has_docs = len(self._documents) > 0
        self.empty_state.setVisible(not has_docs)
        self.content_panel.setVisible(has_docs)

        if has_docs:
            self.paper_combo.setCurrentIndex(restore_idx)
            self._on_paper_selected(restore_idx)
        else:
            self.open_pdf_btn.setEnabled(False)
            self.open_doi_btn.setEnabled(False)
            self.copy_apa_btn.setEnabled(False)
            self.copy_bibtex_btn.setEnabled(False)
            self.toc_tree.clear()
            self.context_area.clear()

    def _on_paper_selected(self, index: int) -> None:
        if index < 0 or index >= len(self._documents):
            return
        doc = self._documents[index]
        self._selected = doc

        self.meta_title.setText(doc["title"])

        lines = [f"Authors: {doc.get('authors') or 'Unknown'}"]
        if doc.get("year"):
            lines.append(f"Year: {doc['year']}")
        if doc.get("journal"):
            lines.append(f"Venue: {doc['journal']}")
        if doc.get("doi"):
            lines.append(f"DOI: {doc['doi']}")
        if doc.get("page_count"):
            lines.append(f"Pages: {doc['page_count']}")
        self.meta_info.setText("  ·  ".join(lines))

        status = doc.get("status", "Unknown")
        variant = {"Ready": "success", "Processing": "warning", "Failed": "danger", "Imported": "navy"}.get(status, "neutral")
        self.status_pill.set_status(status, variant)

        has_pdf = bool(doc.get("file_path")) and Path(doc["file_path"]).exists()
        pdf_label = "PDF available locally" if has_pdf else "Metadata-only record (no local PDF)"
        self.status_label.setText(pdf_label)

        # Build structured readable text with page markers
        self._load_document_text_and_structure(doc)

        self.open_pdf_btn.setEnabled(has_pdf)
        self.open_doi_btn.setEnabled(bool(doc.get("doi") or doc.get("source_url")))
        self.copy_apa_btn.setEnabled(True)
        self.copy_bibtex_btn.setEnabled(True)

        TrailService.record("opened", doc["title"], doc.get("id", ""))

    def _load_document_text_and_structure(self, doc: dict) -> None:
        doc_id = doc.get("id", "")
        self.toc_tree.clear()
        self.text_view.setExtraSelections([])

        pages: list = []
        sections: list = []
        figures: list = []
        tables: list = []
        equations: list = []
        ref_count = 0
        chunk_count = 0

        try:
            with session_scope() as session:
                pages = list(
                    session.scalars(
                        select(DocumentPage)
                        .where(DocumentPage.document_id == doc_id)
                        .order_by(DocumentPage.page_number)
                    ).all()
                )
                sections = list(
                    session.scalars(
                        select(DetectedSection)
                        .where(DetectedSection.document_id == doc_id)
                        .order_by(DetectedSection.page_start, DetectedSection.id)
                    ).all()
                )
                figures = list(
                    session.scalars(
                        select(DetectedFigure)
                        .where(DetectedFigure.document_id == doc_id)
                        .order_by(DetectedFigure.page_number, DetectedFigure.id)
                    ).all()
                )
                tables = list(
                    session.scalars(
                        select(DetectedTable)
                        .where(DetectedTable.document_id == doc_id)
                        .order_by(DetectedTable.page_number, DetectedTable.id)
                    ).all()
                )
                equations = list(
                    session.scalars(
                        select(DetectedEquation)
                        .where(DetectedEquation.document_id == doc_id)
                        .order_by(DetectedEquation.page_number, DetectedEquation.id)
                    ).all()
                )
                ref_count = (
                    session.scalar(
                        select(func.count(DetectedReference.id)).where(DetectedReference.document_id == doc_id)
                    )
                    or 0
                )
                chunk_count = (
                    session.scalar(
                        select(func.count(DocumentChunk.id)).where(DocumentChunk.document_id == doc_id)
                    )
                    or 0
                )
        except Exception as exc:
            logger.debug("Could not load document structure for %s: %s", doc_id, exc)

        # Render full text with clear page markers
        parts: list[str] = []
        if doc.get("abstract"):
            parts.append(f"ABSTRACT\n\n{doc['abstract'].strip()}\n\n{'─' * 48}")

        if pages:
            for p in pages:
                heading = f" — {p.section_heading}" if p.section_heading else ""
                parts.append(f"\n[Page {p.page_number}{heading}]\n\n{(p.text or '').strip()}")
        else:
            text_path = doc.get("text_path", "")
            if text_path:
                try:
                    raw = Path(text_path).read_text(encoding="utf-8", errors="ignore")
                    if raw.strip():
                        parts.append(raw.strip())
                except OSError:
                    pass

        full_text = "\n\n".join(parts) if parts else "No extracted text available for this paper."
        self.text_view.setPlainText(full_text)
        self.text_view.moveCursor(QTextCursor.Start)

        # Populate Document Outline tree
        if doc.get("abstract"):
            abs_item = QTreeWidgetItem(["Abstract"])
            abs_item.setData(0, Qt.UserRole, ("text", "ABSTRACT"))
            self.toc_tree.addTopLevelItem(abs_item)

        if sections:
            sec_root = QTreeWidgetItem([f"Sections ({len(sections)})"])
            for s in sections:
                label = f"{s.title}  (p.{s.page_start})" if s.page_start else s.title
                child = QTreeWidgetItem([label])
                child.setData(0, Qt.UserRole, ("text", s.title))
                sec_root.addChild(child)
            sec_root.setExpanded(True)
            self.toc_tree.addTopLevelItem(sec_root)
        elif pages:
            pages_root = QTreeWidgetItem([f"Pages ({len(pages)})"])
            for p in pages:
                label = f"Page {p.page_number}"
                if p.section_heading:
                    label += f" — {p.section_heading[:28]}"
                child = QTreeWidgetItem([label])
                child.setData(0, Qt.UserRole, ("text", f"[Page {p.page_number}"))
                pages_root.addChild(child)
            pages_root.setExpanded(True)
            self.toc_tree.addTopLevelItem(pages_root)

        if figures:
            fig_root = QTreeWidgetItem([f"Figures ({len(figures)})"])
            for f in figures:
                child = QTreeWidgetItem([f"Fig. {f.figure_number} (p.{f.page_number})"])
                child.setData(0, Qt.UserRole, ("text", f"Figure {f.figure_number}"))
                fig_root.addChild(child)
            self.toc_tree.addTopLevelItem(fig_root)

        if tables:
            tbl_root = QTreeWidgetItem([f"Tables ({len(tables)})"])
            for t in tables:
                child = QTreeWidgetItem([f"Table {t.table_number} (p.{t.page_number})"])
                child.setData(0, Qt.UserRole, ("text", f"Table {t.table_number}"))
                tbl_root.addChild(child)
            self.toc_tree.addTopLevelItem(tbl_root)

        if self.toc_tree.topLevelItemCount() == 0:
            empty_item = QTreeWidgetItem(["No outline extracted yet"])
            empty_item.setFlags(Qt.NoItemFlags)
            self.toc_tree.addTopLevelItem(empty_item)

        # Populate Details / Evidence sidebar
        detail_lines = [
            f"RETRIEVAL INDEX",
            f"Indexed chunks: {chunk_count}",
            f"Detected sections: {len(sections)}",
            f"Figures: {len(figures)}  |  Tables: {len(tables)}",
            f"Equations: {len(equations)}  |  References: {ref_count}",
            "",
        ]
        if doc.get("concepts"):
            detail_lines.append("TOPICS / CONCEPTS")
            detail_lines.append(str(doc["concepts"]))
            detail_lines.append("")
        if figures:
            detail_lines.append("FIGURES")
            for f in figures[:8]:
                cap = (f.caption or "").strip()
                detail_lines.append(f"• Figure {f.figure_number} (p.{f.page_number}): {cap[:120]}")
            detail_lines.append("")
        if tables:
            detail_lines.append("TABLES")
            for t in tables[:8]:
                cap = (t.caption or "").strip()
                detail_lines.append(f"• Table {t.table_number} (p.{t.page_number}): {cap[:120]}")
            detail_lines.append("")
        if equations:
            detail_lines.append("EQUATIONS")
            for eq in equations[:6]:
                eq_txt = (eq.extracted_text or "").strip()
                detail_lines.append(f"• Eq. {eq.equation_number} (p.{eq.page_number}): {eq_txt[:100]}")

        self.context_area.setPlainText("\n".join(detail_lines).strip())

    def _on_outline_item_clicked(self, item: QTreeWidgetItem, column: int) -> None:
        data = item.data(0, Qt.UserRole)
        if not data:
            return
        kind, target = data
        if kind == "text" and target:
            self._highlight_and_scroll(target)

    def _highlight_and_scroll(self, snippet: str) -> bool:
        if not snippet or not snippet.strip():
            return False
        term = snippet.strip()
        self.text_view.moveCursor(QTextCursor.Start)
        found = self.text_view.find(term)
        if not found and len(term) > 40:
            found = self.text_view.find(term[:40])
        if not found and len(term) > 20:
            found = self.text_view.find(term[:20])
        if found:
            sel = QTextEdit.ExtraSelection()
            fmt = QTextCharFormat()
            fmt.setBackground(QColor(COLORS["gold_border"]))
            fmt.setForeground(QColor(COLORS["text_primary"]))
            sel.format = fmt
            sel.cursor = self.text_view.textCursor()
            self.text_view.setExtraSelections([sel])
            self.text_view.ensureCursorVisible()
        return found

    def _copy_selection(self) -> None:
        cursor = self.text_view.textCursor()
        selected = cursor.selectedText()
        if selected:
            QApplication.clipboard().setText(selected.replace("\u2029", "\n"))
            Toast.show_message(self, "Selected text copied", "success")
        else:
            Toast.show_message(self, "Select text in the reader first", "info")

    def _open_pdf(self) -> None:
        if not self._selected:
            return
        path = self._selected.get("file_path", "")
        if not path or not Path(path).exists():
            QMessageBox.warning(self, "File Missing", "The local PDF file was not found.")
            return
        try:
            TrailService.record("read", self._selected["title"], detail="local_pdf")
            if sys.platform.startswith("win"):
                os.startfile(path)  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception:
            QMessageBox.warning(self, "Could not open PDF", "The PDF could not be opened with the default application.")

    def _open_online(self) -> None:
        if not self._selected:
            return
        doi = self._selected.get("doi", "")
        url = f"https://doi.org/{doi}" if doi else self._selected.get("source_url", "")
        if url:
            TrailService.record("doi_opened", self._selected["title"], detail=url)
            webbrowser.open(url)

    def _copy_apa(self) -> None:
        if not self._selected:
            return
        authors_raw = self._selected.get("authors", "")
        authors_list = [a.strip() for a in authors_raw.split(",") if a.strip()] if isinstance(authors_raw, str) else authors_raw
        data = {
            "title": self._selected.get("title", ""),
            "authors": authors_list,
            "year": self._selected.get("year"),
            "journal": self._selected.get("journal", ""),
            "doi": self._selected.get("doi", ""),
        }
        QApplication.clipboard().setText(CitationFormatter.format_apa(data))
        Toast.show_message(self, "APA citation copied to clipboard", "success")

    def _copy_bibtex(self) -> None:
        if not self._selected:
            return
        authors_raw = self._selected.get("authors", "")
        authors_list = [a.strip() for a in authors_raw.split(",") if a.strip()] if isinstance(authors_raw, str) else authors_raw
        data = {
            "title": self._selected.get("title", ""),
            "authors": authors_list,
            "year": self._selected.get("year"),
            "journal": self._selected.get("journal", ""),
            "doi": self._selected.get("doi", ""),
            "abstract": self._selected.get("abstract", ""),
        }
        QApplication.clipboard().setText(CitationFormatter.format_bibtex(data))
        Toast.show_message(self, "BibTeX entry copied to clipboard", "success")

    def open_document(self, document_id: str) -> None:
        """Select and display a specific document by ID."""
        if not self._documents:
            self.refresh()
        for i, doc in enumerate(self._documents):
            if doc.get("id") == document_id:
                self.paper_combo.setCurrentIndex(i)
                return
        # Document may have been added after page creation
        self.refresh()
        for i, doc in enumerate(self._documents):
            if doc.get("id") == document_id:
                self.paper_combo.setCurrentIndex(i)
                return

    def navigate_to_evidence(
        self, document_id: str, page_number: int = 1, section_path: str = "", text_snippet: str = ""
    ) -> None:
        """Navigate to the specified document, page marker, and highlight the evidence excerpt."""
        self.open_document(document_id)

        matched = False
        if text_snippet:
            # Try first line / phrase of snippet for reliable matching
            first_line = next((ln.strip() for ln in text_snippet.splitlines() if len(ln.strip()) > 12), text_snippet.strip())
            matched = self._highlight_and_scroll(first_line[:60])

        if not matched and page_number and page_number >= 1:
            self._highlight_and_scroll(f"[Page {page_number}")

        sec_info = f" · § {section_path}" if section_path else ""
        match_note = " (highlighted)" if matched else " (jumped to page)"
        self.status_label.setText(f"Evidence source: Page {page_number}{sec_info}{match_note}")

        # Show concise evidence preview in right sidebar
        if text_snippet:
            existing = self.context_area.toPlainText()
            prefix = f"ACTIVE EVIDENCE (Page {page_number}{sec_info})\n{text_snippet.strip()}\n\n{'─' * 28}\n\n"
            if "ACTIVE EVIDENCE" in existing:
                idx = existing.find("RETRIEVAL INDEX")
                existing = existing[idx:] if idx >= 0 else ""
            self.context_area.setPlainText(prefix + existing)

    def _toggle_outline(self) -> None:
        sizes = self.splitter.sizes()
        if sizes[0] > 20:
            self._saved_outline_width = sizes[0]
            self.toggle_outline_btn.setChecked(False)
            AnimationManager.instance().animate_splitter_sizes(
                self.splitter,
                [0, sizes[1] + sizes[0], sizes[2]],
                on_finished=self._save_splitter_state,
            )
        else:
            restore = max(160, self._saved_outline_width)
            center = max(240, sizes[1] - restore)
            self.toggle_outline_btn.setChecked(True)
            AnimationManager.instance().animate_splitter_sizes(
                self.splitter,
                [restore, center, sizes[2]],
                on_finished=self._save_splitter_state,
            )

    def _toggle_context(self) -> None:
        sizes = self.splitter.sizes()
        if sizes[2] > 20:
            self._saved_context_width = sizes[2]
            self.toggle_context_btn.setChecked(False)
            AnimationManager.instance().animate_splitter_sizes(
                self.splitter,
                [sizes[0], sizes[1] + sizes[2], 0],
                on_finished=self._save_splitter_state,
            )
        else:
            restore = max(180, self._saved_context_width)
            center = max(240, sizes[1] - restore)
            self.toggle_context_btn.setChecked(True)
            AnimationManager.instance().animate_splitter_sizes(
                self.splitter,
                [sizes[0], center, restore],
                on_finished=self._save_splitter_state,
            )
