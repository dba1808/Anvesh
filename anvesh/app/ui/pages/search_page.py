from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QObject, QSettings, Qt, QThread, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy import select

from anvesh.app.config.settings import Settings
from anvesh.app.database.session import session_scope
from anvesh.app.models.document import Document
from anvesh.app.services.ai.openrouter_client import OpenRouterClient
from anvesh.app.services.research.corpus_service import CorpusService
from anvesh.app.services.research.query_expander import QueryExpander
from anvesh.app.services.retrieval.hybrid_retriever import HybridRetriever
from anvesh.app.services.retrieval.indexing_service import IndexingService
from anvesh.app.ui.animations.animation_manager import AnimationManager
from anvesh.app.ui.components.corpus_dialog import CorpusManagerDialog
from anvesh.app.ui.components.shared_widgets import EmptyStateWidget, PageHeader, SectionDivider, StatusPill
from anvesh.app.ui.components.toast import Toast
from anvesh.app.ui.styles.icons import get_icon
from anvesh.app.ui.styles.theme import COLORS
from anvesh.app.ui.workspace.workspace_tab import WorkspaceTab

logger = logging.getLogger(__name__)

_EVIDENCE_TYPE_MAP: Dict[str, Optional[List[str]]] = {
    "All Evidence": None,
    "Abstract": ["abstract"],
    "Introduction": ["introduction"],
    "Methodology": ["methodology"],
    "Results & Tables": ["results_discussion", "table_content"],
    "Tables Only": ["table_content"],
    "Figures": ["figure_caption"],
    "Equations": ["equation"],
    "Conclusion": ["conclusion"],
    "References": ["reference"],
    "Body Paragraphs": ["paragraph"],
}

_METHOD_MAP: Dict[str, str] = {
    "Hybrid (RRF)": "hybrid",
    "Semantic (FAISS)": "semantic",
    "Keyword (FTS5)": "keyword",
}


class SearchWorker(QThread):
    """Background worker executing Phase 4 retrieval without blocking the UI thread."""

    results_ready = Signal(list, dict)  # results, diagnostics
    search_failed = Signal(str)

    def __init__(
        self,
        query: str,
        scope_type: str,
        doc_ids: Optional[List[str]],
        corpus_id: Optional[str],
        method: str,
        top_k: int,
        use_reranker: bool,
        use_expansion: bool,
        source_types: Optional[List[str]],
        settings: Settings,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self.query = query
        self.scope_type = scope_type
        self.doc_ids = doc_ids
        self.corpus_id = corpus_id
        self.method = method
        self.top_k = top_k
        self.use_reranker = use_reranker
        self.use_expansion = use_expansion
        self.source_types = source_types
        self.settings = settings
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        try:
            if self._cancelled:
                return
            with session_scope() as session:
                idx_service = IndexingService(session, settings=self.settings)
                if self._cancelled:
                    return

                or_client = None
                if self.use_expansion and getattr(self.settings, "openrouter_api_key", ""):
                    fallbacks = [
                        m.strip()
                        for m in (self.settings.openrouter_fallback_models or "").split(",")
                        if m.strip()
                    ]
                    or_client = OpenRouterClient(
                        api_key=self.settings.openrouter_api_key,
                        primary_model=self.settings.openrouter_primary_model,
                        fallback_models=fallbacks,
                    )
                expander = QueryExpander(openrouter_client=or_client, num_expansions=3)

                retriever = HybridRetriever(
                    session=session,
                    vector_store=idx_service.vector_store,
                    embedding_service=idx_service.embedding_service,
                    keyword_search=idx_service.keyword_search,
                    query_expander=expander,
                    rrf_k=getattr(self.settings, "rrf_k", 60),
                    enable_cross_encoder=self.use_reranker,
                    reranker_model=getattr(
                        self.settings, "reranker_model", "cross-encoder/ms-marco-MiniLM-L-6-v2"
                    ),
                )
                results, diagnostics = retriever.retrieve_with_diagnostics(
                    query=self.query,
                    scope_type=self.scope_type,
                    document_ids=self.doc_ids,
                    corpus_id=self.corpus_id,
                    method=self.method,
                    top_k=self.top_k,
                    use_reranker=self.use_reranker,
                    use_query_expansion=self.use_expansion,
                    source_types=self.source_types,
                )
                if self._cancelled:
                    return
                self.results_ready.emit(results, diagnostics)
        except Exception as exc:
            logger.exception("Retrieval failed in background worker")
            if not self._cancelled:
                self.search_failed.emit(str(exc))


class EvidenceCard(QFrame):
    """Academic evidence snippet card with honest ranking signals and source provenance."""

    open_requested = Signal(str, int, str, str)  # doc_id, page, section, text
    inspect_requested = Signal(dict)             # chunk_data
    selection_toggled = Signal(dict, bool)       # chunk_data, is_selected

    def __init__(self, data: Dict[str, Any], rank: int, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.data = data
        self.rank = rank
        self.is_selected = False
        self.setObjectName("EvidenceCard")
        self.setCursor(QCursor(Qt.PointingHandCursor))
        self._apply_style(selected=False)
        self._build()

    def _apply_style(self, selected: bool) -> None:
        if selected:
            self.setStyleSheet(
                f"""
                QFrame#EvidenceCard {{
                    background-color: {COLORS['success_soft']};
                    border: 1px solid {COLORS['success_border']};
                    border-left: 3px solid {COLORS['success']};
                    border-radius: 6px;
                }}
                """
            )
        else:
            self.setStyleSheet(
                f"""
                QFrame#EvidenceCard {{
                    background-color: {COLORS['bg_surface']};
                    border: 1px solid {COLORS['border']};
                    border-left: 3px solid {COLORS['gold']};
                    border-radius: 6px;
                }}
                QFrame#EvidenceCard:hover {{
                    border-color: {COLORS['navy_border']};
                    border-left-color: {COLORS['gold_bright']};
                }}
                """
            )

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 11, 14, 11)
        layout.setSpacing(6)

        # Header Row
        top_row = QHBoxLayout()
        top_row.setSpacing(8)

        self.checkbox = QCheckBox()
        self.checkbox.setToolTip("Select this evidence for AI assistant context")
        self.checkbox.toggled.connect(self._on_checkbox_toggled)
        top_row.addWidget(self.checkbox)

        rank_lbl = QLabel(f"#{self.rank}")
        rank_lbl.setStyleSheet(
            f"font-size: 8pt; font-weight: 700; color: {COLORS['navy']}; "
            f"background: {COLORS['navy_soft']}; border-radius: 4px; padding: 2px 6px;"
        )
        top_row.addWidget(rank_lbl)

        title_lbl = QLabel(self.data.get("document_title", "Unknown Paper"))
        title_lbl.setStyleSheet(f"font-weight: 600; font-size: 9.5pt; color: {COLORS['text_primary']};")
        title_lbl.setWordWrap(True)
        top_row.addWidget(title_lbl, 1)

        method = (self.data.get("retrieval_method") or "hybrid").upper()
        method_pill = StatusPill(method, "gold" if method == "HYBRID" else "navy")
        top_row.addWidget(method_pill)

        open_btn = QPushButton("Open Page")
        open_btn.setObjectName("PrimaryButton")
        open_btn.setStyleSheet("padding: 4px 10px; font-size: 8pt;")
        open_btn.setCursor(Qt.PointingHandCursor)
        open_btn.clicked.connect(self._on_open)
        top_row.addWidget(open_btn)
        layout.addLayout(top_row)

        # Metadata / Provenance Line
        page_num = self.data.get("page_number", "?")
        sec = (self.data.get("section_path") or "Unknown section").strip()
        if len(sec) > 42:
            sec = sec[:39] + "…"
        src_type = (self.data.get("source_type") or "paragraph").replace("_", " ").title()
        doc_ver = self.data.get("document_version") or "v1"

        meta_row = QHBoxLayout()
        meta_row.setSpacing(8)
        meta_lbl = QLabel(f"Page {page_num}  ·  § {sec}  ·  {src_type}  ·  {doc_ver}")
        meta_lbl.setStyleSheet(f"color: {COLORS['text_muted']}; font-size: 8pt;")
        meta_row.addWidget(meta_lbl, 1)

        # Honest score summary (NOT presented as calibrated probability %)
        score_parts = []
        if "rerank_score" in self.data:
            score_parts.append(f"Rerank {self.data['rerank_score']:.2f}")
        if self.data.get("rrf_score", 0) > 0:
            score_parts.append(f"RRF {self.data['rrf_score']:.4f}")
        if self.data.get("semantic_score", 0) != 0:
            score_parts.append(f"Cos {self.data['semantic_score']:.2f}")
        if self.data.get("keyword_score", 0) > 0:
            score_parts.append(f"BM25 {self.data['keyword_score']:.2f}")

        if score_parts:
            score_lbl = QLabel("  |  ".join(score_parts))
            score_lbl.setStyleSheet(
                f"color: {COLORS['gold_text']}; font-size: 7.8pt; font-weight: 600;"
            )
            meta_row.addWidget(score_lbl)
        layout.addLayout(meta_row)

        # Excerpt Text
        text_content = (self.data.get("text") or "").strip()
        preview = text_content if len(text_content) <= 420 else text_content[:420].rstrip() + "…"
        text_lbl = QLabel(preview)
        text_lbl.setWordWrap(True)
        text_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        text_lbl.setStyleSheet(f"color: {COLORS['text_secondary']}; font-size: 9pt;")
        layout.addWidget(text_lbl)

        # Action Row
        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(10)

        copy_btn = QPushButton("Copy Excerpt")
        copy_btn.setObjectName("LinkButton")
        copy_btn.setStyleSheet("font-size: 8pt; font-weight: 500;")
        copy_btn.setCursor(Qt.PointingHandCursor)
        copy_btn.clicked.connect(self._on_copy)
        bottom_row.addWidget(copy_btn)

        inspect_btn = QPushButton("Inspect Evidence")
        inspect_btn.setObjectName("LinkButton")
        inspect_btn.setStyleSheet(f"font-size: 8pt; font-weight: 600; color: {COLORS['gold_text']};")
        inspect_btn.setCursor(Qt.PointingHandCursor)
        inspect_btn.clicked.connect(lambda: self.inspect_requested.emit(self.data))
        bottom_row.addWidget(inspect_btn)

        bottom_row.addStretch()
        layout.addLayout(bottom_row)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self.inspect_requested.emit(self.data)
        super().mousePressEvent(event)

    def _on_checkbox_toggled(self, checked: bool) -> None:
        self.is_selected = checked
        self._apply_style(selected=checked)
        self.selection_toggled.emit(self.data, checked)

    def _on_copy(self) -> None:
        QApplication.clipboard().setText((self.data.get("text") or "").strip())
        Toast.show_message(self, "Evidence excerpt copied", "success")

    def _on_open(self) -> None:
        self.open_requested.emit(
            self.data.get("document_id", ""),
            int(self.data.get("page_number") or 1),
            self.data.get("section_path", ""),
            self.data.get("text", ""),
        )


class SearchPage(WorkspaceTab):
    """Three-pane Phase 4 Deep Retrieval workspace: Filters | Ranked Results | Evidence Inspector."""

    evidence_selected_for_rag = Signal(list)
    open_evidence_requested = Signal(str, int, str, str)

    def __init__(self, tab_id: str, title: str, icon_name: str, settings: Optional[Settings] = None) -> None:
        super().__init__(tab_id, title, icon_name)
        self.settings = settings or Settings.load()
        self.selected_evidence_items: List[Dict[str, Any]] = []
        self._active_worker: Optional[SearchWorker] = None
        self._inspected_data: Optional[Dict[str, Any]] = None
        self._saved_filter_width = 250
        self._saved_preview_width = 300
        self._qsettings = QSettings("DRISHTI", "DRISHTI")
        self._build_ui()

    def _save_splitter_state(self) -> None:
        try:
            self._qsettings.setValue("search/splitter_sizes", self.splitter.sizes())
        except Exception:
            pass

    def _restore_splitter_state(self) -> None:
        try:
            saved = self._qsettings.value("search/splitter_sizes")
            if saved and len(saved) == 3:
                sizes = [int(x) for x in saved]
                if sum(sizes) > 300:
                    self.splitter.setSizes(sizes)
                    return
        except Exception:
            pass
        self.splitter.setSizes([250, 620, 300])

    def _build_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(18, 14, 18, 12)
        main_layout.setSpacing(10)

        # Header
        header = PageHeader(
            title="Evidence Retrieval",
            subtitle="Hybrid FAISS semantic and SQLite FTS5 keyword retrieval with cross-encoder reranking",
        )
        self.toggle_filters_btn = QPushButton("Filters")
        self.toggle_filters_btn.setObjectName("SegmentButton")
        self.toggle_filters_btn.setCheckable(True)
        self.toggle_filters_btn.setChecked(True)
        self.toggle_filters_btn.clicked.connect(self._toggle_filters)
        header.add_action(self.toggle_filters_btn)

        self.toggle_preview_btn = QPushButton("Inspector")
        self.toggle_preview_btn.setObjectName("SegmentButton")
        self.toggle_preview_btn.setCheckable(True)
        self.toggle_preview_btn.setChecked(True)
        self.toggle_preview_btn.clicked.connect(self._toggle_preview)
        header.add_action(self.toggle_preview_btn)

        manage_corpus_btn = QPushButton("Manage Corpora")
        manage_corpus_btn.setIcon(get_icon("folder", COLORS["text_secondary"], 14))
        manage_corpus_btn.clicked.connect(self._open_corpus_manager)
        header.add_action(manage_corpus_btn)
        main_layout.addWidget(header)

        # Search Input Bar
        search_bar = QFrame()
        search_bar.setObjectName("Panel")
        sb_layout = QHBoxLayout(search_bar)
        sb_layout.setContentsMargins(10, 8, 10, 8)
        sb_layout.setSpacing(8)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText(
            'Enter a question, technical term, or "exact phrase" to retrieve evidence...'
        )
        self.search_input.returnPressed.connect(self.execute_search)
        sb_layout.addWidget(self.search_input, 1)

        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.setVisible(False)
        self.cancel_btn.clicked.connect(self._cancel_search)
        sb_layout.addWidget(self.cancel_btn)

        self.search_btn = QPushButton("Search Evidence")
        self.search_btn.setObjectName("PrimaryButton")
        self.search_btn.setIcon(get_icon("search", "#FFFFFF", 14))
        self.search_btn.clicked.connect(self.execute_search)
        sb_layout.addWidget(self.search_btn)

        self.selected_btn = QPushButton("Ask AI (0)")
        self.selected_btn.setObjectName("GoldButton")
        self.selected_btn.setEnabled(False)
        self.selected_btn.setToolTip("Send checked evidence snippets to AI Research tab")
        self.selected_btn.clicked.connect(self._ask_using_selected)
        sb_layout.addWidget(self.selected_btn)
        main_layout.addWidget(search_bar)

        # Progress bar
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setFixedHeight(3)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setVisible(False)
        main_layout.addWidget(self.progress_bar)

        # 3-Pane Splitter
        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setChildrenCollapsible(True)
        self.splitter.splitterMoved.connect(lambda *_: self._save_splitter_state())

        # Left Pane: Retrieval Controls & Filters
        self.filters_panel = QFrame()
        self.filters_panel.setObjectName("PanelFlat")
        self.filters_panel.setMinimumWidth(190)
        f_layout = QVBoxLayout(self.filters_panel)
        f_layout.setContentsMargins(12, 12, 12, 12)
        f_layout.setSpacing(10)

        f_title = QLabel("Retrieval Controls")
        f_title.setObjectName("SectionTitle")
        f_layout.addWidget(f_title)

        f_layout.addWidget(QLabel("Method", objectName="SmallLabel"))
        self.method_combo = QComboBox()
        self.method_combo.addItems(list(_METHOD_MAP.keys()))
        f_layout.addWidget(self.method_combo)

        f_layout.addWidget(QLabel("Scope", objectName="SmallLabel"))
        self.scope_combo = QComboBox()
        self.scope_combo.addItems(["Entire Library", "Research Corpus", "Selected Papers"])
        self.scope_combo.currentIndexChanged.connect(self._on_scope_changed)
        f_layout.addWidget(self.scope_combo)

        self.corpus_label = QLabel("Corpus", objectName="SmallLabel")
        self.corpus_label.setVisible(False)
        f_layout.addWidget(self.corpus_label)
        self.corpus_picker = QComboBox()
        self.corpus_picker.setVisible(False)
        f_layout.addWidget(self.corpus_picker)

        self.papers_label = QLabel("Selected Documents", objectName="SmallLabel")
        self.papers_label.setVisible(False)
        f_layout.addWidget(self.papers_label)
        self.paper_list = QListWidget()
        self.paper_list.setMaximumHeight(160)
        self.paper_list.setVisible(False)
        f_layout.addWidget(self.paper_list)

        f_layout.addWidget(QLabel("Content Type", objectName="SmallLabel"))
        self.type_filter = QComboBox()
        self.type_filter.addItems(list(_EVIDENCE_TYPE_MAP.keys()))
        f_layout.addWidget(self.type_filter)

        count_row = QHBoxLayout()
        count_row.addWidget(QLabel("Max Results", objectName="SmallLabel"))
        count_row.addStretch()
        self.top_k_spin = QSpinBox()
        self.top_k_spin.setRange(3, 50)
        self.top_k_spin.setValue(15)
        self.top_k_spin.setFixedWidth(72)
        count_row.addWidget(self.top_k_spin)
        f_layout.addLayout(count_row)

        f_layout.addWidget(SectionDivider())

        self.rerank_check = QCheckBox("Cross-encoder reranking")
        self.rerank_check.setChecked(True)
        self.rerank_check.setToolTip("Rerank hybrid candidates using local cross-encoder (with heuristic fallback).")
        f_layout.addWidget(self.rerank_check)

        self.expand_check = QCheckBox("Query expansion")
        self.expand_check.setChecked(False)
        self.expand_check.setToolTip("Generate multi-query reformulations (local synonyms or OpenRouter if configured).")
        f_layout.addWidget(self.expand_check)

        f_layout.addStretch()

        refresh_scope_btn = QPushButton("Refresh Scope Lists")
        refresh_scope_btn.setIcon(get_icon("refresh", COLORS["text_secondary"], 13))
        refresh_scope_btn.clicked.connect(self._refresh_scope_data)
        f_layout.addWidget(refresh_scope_btn)

        self.splitter.addWidget(self.filters_panel)

        # Center Pane: Status + Scrollable Ranked Results
        center_panel = QWidget()
        c_layout = QVBoxLayout(center_panel)
        c_layout.setContentsMargins(6, 0, 6, 0)
        c_layout.setSpacing(8)

        self.status_label = QLabel("Ready. Enter a query to search your indexed research library.")
        self.status_label.setObjectName("SmallLabel")
        self.status_label.setWordWrap(True)
        c_layout.addWidget(self.status_label)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")

        self.cards_container = QWidget()
        self.cards_container.setStyleSheet("background: transparent;")
        self.cards_layout = QVBoxLayout(self.cards_container)
        self.cards_layout.setContentsMargins(0, 0, 4, 8)
        self.cards_layout.setSpacing(8)

        self.empty_state = EmptyStateWidget(
            title="Search your indexed research evidence",
            description="Combine FAISS semantic similarity and SQLite FTS5 keyword matching. Filter by corpus, selected papers, or section type.",
            icon_name="search",
        )
        self.cards_layout.addWidget(self.empty_state)
        self.cards_layout.addStretch()

        self.scroll.setWidget(self.cards_container)
        c_layout.addWidget(self.scroll, 1)
        self.splitter.addWidget(center_panel)

        # Right Pane: Evidence Inspector & Provenance
        self.preview_panel = QFrame()
        self.preview_panel.setObjectName("PanelFlat")
        self.preview_panel.setMinimumWidth(200)
        p_layout = QVBoxLayout(self.preview_panel)
        p_layout.setContentsMargins(12, 12, 12, 12)
        p_layout.setSpacing(8)

        p_title = QLabel("Evidence Inspector")
        p_title.setObjectName("SectionTitle")
        p_layout.addWidget(p_title)

        self.inspect_meta = QLabel("Click any result card to inspect its full text, scores, and source provenance.")
        self.inspect_meta.setObjectName("SmallLabel")
        self.inspect_meta.setWordWrap(True)
        p_layout.addWidget(self.inspect_meta)

        self.inspect_text = QTextEdit()
        self.inspect_text.setReadOnly(True)
        self.inspect_text.setPlaceholderText("Full chunk excerpt and score breakdown appear here.")
        p_layout.addWidget(self.inspect_text, 1)

        p_btn_row = QHBoxLayout()
        self.inspect_open_btn = QPushButton("Open Source Page")
        self.inspect_open_btn.setObjectName("PrimaryButton")
        self.inspect_open_btn.setEnabled(False)
        self.inspect_open_btn.clicked.connect(self._open_inspected)
        p_btn_row.addWidget(self.inspect_open_btn)

        self.inspect_copy_btn = QPushButton("Copy")
        self.inspect_copy_btn.setEnabled(False)
        self.inspect_copy_btn.clicked.connect(self._copy_inspected)
        p_btn_row.addWidget(self.inspect_copy_btn)
        p_layout.addLayout(p_btn_row)

        self.splitter.addWidget(self.preview_panel)

        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 3)
        self.splitter.setStretchFactor(2, 1)
        self._restore_splitter_state()

        main_layout.addWidget(self.splitter, 1)
        self._refresh_scope_data()

    def _open_corpus_manager(self) -> None:
        dlg = CorpusManagerDialog(self)
        dlg.corpus_selected.connect(self._set_active_corpus)
        dlg.exec()
        self._refresh_scope_data()

    def _set_active_corpus(self, corpus_id: str) -> None:
        self._refresh_scope_data()
        self.scope_combo.setCurrentText("Research Corpus")
        idx = self.corpus_picker.findData(corpus_id)
        if idx >= 0:
            self.corpus_picker.setCurrentIndex(idx)

    def _refresh_scope_data(self) -> None:
        checked_ids = set(self._get_checked_doc_ids())
        selected_corpus = self.corpus_picker.currentData()
        try:
            with session_scope() as session:
                docs = session.scalars(select(Document).order_by(Document.title)).all()
                self.paper_list.clear()
                for d in docs:
                    item = QListWidgetItem(d.title or "Untitled")
                    item.setData(Qt.UserRole, d.id)
                    item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
                    item.setCheckState(Qt.Checked if d.id in checked_ids else Qt.Unchecked)
                    self.paper_list.addItem(item)

                corpora = CorpusService(session).list_corpora()
                self.corpus_picker.clear()
                for c in corpora:
                    self.corpus_picker.addItem(c.name, c.id)
                if selected_corpus:
                    idx = self.corpus_picker.findData(selected_corpus)
                    if idx >= 0:
                        self.corpus_picker.setCurrentIndex(idx)
        except Exception as exc:
            logger.warning("Failed to refresh retrieval scope data: %s", exc)

    def _get_checked_doc_ids(self) -> List[str]:
        ids = []
        for i in range(self.paper_list.count()):
            item = self.paper_list.item(i)
            if item.checkState() == Qt.Checked:
                ids.append(item.data(Qt.UserRole))
        return ids

    def _on_scope_changed(self, index: int) -> None:
        scope = self.scope_combo.currentText()
        is_corpus = scope == "Research Corpus"
        is_papers = scope == "Selected Papers"
        self.corpus_label.setVisible(is_corpus)
        self.corpus_picker.setVisible(is_corpus)
        self.papers_label.setVisible(is_papers)
        self.paper_list.setVisible(is_papers)

    def _clear_cards(self) -> None:
        while self.cards_layout.count() > 0:
            item = self.cards_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def execute_search(self) -> None:
        query = self.search_input.text().strip()
        if not query:
            self.status_label.setText("Enter a search query first.")
            return

        if self._active_worker and self._active_worker.isRunning():
            self._active_worker.cancel()

        scope_text = self.scope_combo.currentText()
        scope_type = "all"
        doc_ids: Optional[List[str]] = None
        corpus_id: Optional[str] = None

        if scope_text == "Selected Papers":
            scope_type = "selected_papers"
            doc_ids = self._get_checked_doc_ids()
            if not doc_ids:
                self._clear_cards()
                self.cards_layout.addWidget(
                    EmptyStateWidget(
                        "No documents selected",
                        "Check one or more documents in the Filters panel before searching Selected Papers.",
                        icon_name="filter",
                    )
                )
                self.cards_layout.addStretch()
                self.status_label.setText("Selected Papers scope is empty.")
                return
        elif scope_text == "Research Corpus":
            scope_type = "corpus"
            corpus_id = self.corpus_picker.currentData() if self.corpus_picker.count() > 0 else None
            if not corpus_id:
                self._clear_cards()
                self.cards_layout.addWidget(
                    EmptyStateWidget(
                        "No research corpus available",
                        "Create a corpus in 'Manage Corpora' and assign papers to search within it.",
                        icon_name="folder",
                    )
                )
                self.cards_layout.addStretch()
                self.status_label.setText("No corpus selected.")
                return

        method = _METHOD_MAP.get(self.method_combo.currentText(), "hybrid")
        source_types = _EVIDENCE_TYPE_MAP.get(self.type_filter.currentText())
        top_k = self.top_k_spin.value()
        use_reranker = self.rerank_check.isChecked()
        use_expansion = self.expand_check.isChecked()

        self.search_btn.setEnabled(False)
        self.search_btn.setText("Searching…")
        self.cancel_btn.setVisible(True)
        self.progress_bar.setVisible(True)
        self.status_label.setText(f"Running {method} retrieval for '{query}'…")

        self._clear_cards()
        self.selected_evidence_items.clear()
        self._update_selected_btn()

        self._active_worker = SearchWorker(
            query=query,
            scope_type=scope_type,
            doc_ids=doc_ids,
            corpus_id=corpus_id,
            method=method,
            top_k=top_k,
            use_reranker=use_reranker,
            use_expansion=use_expansion,
            source_types=source_types,
            settings=self.settings,
            parent=self,
        )
        self._active_worker.results_ready.connect(self._on_search_completed)
        self._active_worker.search_failed.connect(self._on_search_failed)
        self._active_worker.start()

    def _cancel_search(self) -> None:
        if self._active_worker and self._active_worker.isRunning():
            self._active_worker.cancel()
        self.progress_bar.setVisible(False)
        self.cancel_btn.setVisible(False)
        self.search_btn.setEnabled(True)
        self.search_btn.setText("Search Evidence")
        self.status_label.setText("Search cancelled.")

    def _on_search_completed(self, results: List[Dict[str, Any]], diagnostics: Dict[str, Any]) -> None:
        self.progress_bar.setVisible(False)
        self.cancel_btn.setVisible(False)
        self.search_btn.setEnabled(True)
        self.search_btn.setText("Search Evidence")

        status_msg = diagnostics.get("status_message", "")
        expanded_q = diagnostics.get("queries_executed", [])
        if len(expanded_q) > 1:
            status_msg += f"  ·  {len(expanded_q)} queries executed"
        self.status_label.setText(status_msg or f"Found {len(results)} result(s).")

        self._clear_cards()
        if not results:
            self.cards_layout.addWidget(
                EmptyStateWidget(
                    title="No matching evidence found",
                    description=diagnostics.get("status_message")
                    or "Try broader terms, switch retrieval mode, or confirm documents are indexed.",
                    icon_name="search",
                )
            )
            self.cards_layout.addStretch()
            return

        for rank, r in enumerate(results, start=1):
            card = EvidenceCard(r, rank=rank)
            card.open_requested.connect(self.open_evidence_requested)
            card.inspect_requested.connect(self._inspect_evidence)
            card.selection_toggled.connect(self._on_evidence_selection_toggled)
            self.cards_layout.addWidget(card)
        self.cards_layout.addStretch()

        self._inspect_evidence(results[0])
        AnimationManager.instance().fade_in(self.cards_container, 130)

    def _on_search_failed(self, error_msg: str) -> None:
        self.progress_bar.setVisible(False)
        self.cancel_btn.setVisible(False)
        self.search_btn.setEnabled(True)
        self.search_btn.setText("Search Evidence")
        self.status_label.setText(f"Retrieval error: {error_msg}")
        self._clear_cards()
        self.cards_layout.addWidget(
            EmptyStateWidget("Retrieval failed", error_msg, icon_name="warning", icon_color=COLORS["danger"])
        )
        self.cards_layout.addStretch()

    def _inspect_evidence(self, data: Dict[str, Any]) -> None:
        self._inspected_data = data
        self.inspect_open_btn.setEnabled(True)
        self.inspect_copy_btn.setEnabled(True)

        signals = data.get("entity_signals") or {}
        sig_lines = [f"{k.title()}: {', '.join(v)}" for k, v in signals.items() if v]
        sig_str = "\n".join(sig_lines) if sig_lines else "None detected"

        meta_text = (
            f"Document: {data.get('document_title', 'Unknown')}\n"
            f"Page {data.get('page_number', '?')}  ·  § {data.get('section_path', 'Main')}\n"
            f"Type: {data.get('source_type', 'paragraph')}  ·  Version: {data.get('document_version', 'v1')}\n"
            f"Method: {data.get('retrieval_method', 'hybrid')}  ·  Rank: #{data.get('source_rank', '?')}"
        )
        self.inspect_meta.setText(meta_text)

        scores_block = (
            f"SCORES (uncalibrated ranking signals)\n"
            f"  RRF Fusion Score : {data.get('rrf_score', 0.0):.6f}\n"
            f"  Semantic (Cosine): {data.get('semantic_score', 0.0):.4f} (rank {data.get('semantic_rank')})\n"
            f"  Keyword (BM25)   : {data.get('keyword_score', 0.0):.4f} (rank {data.get('keyword_rank')})\n"
            f"  Rerank Score     : {data.get('rerank_score', 'N/A')}"
            + (f" ({data.get('reranker_used')})" if data.get("reranker_used") else "")
            + f"\n  Embedding Model  : {data.get('embedding_model', 'N/A')}\n"
            + f"\nPROVENANCE\n"
            + f"  Document ID : {data.get('document_id', '')}\n"
            + f"  Chunk ID    : {data.get('chunk_id', '')}\n"
            + f"  Offsets     : {data.get('char_start')} – {data.get('char_end')}\n"
            + f"\nEXTRACTED SIGNALS\n{sig_str}\n"
            + f"\n{'─' * 36}\n\n"
            + (data.get("text") or "").strip()
        )
        self.inspect_text.setPlainText(scores_block)

    def _open_inspected(self) -> None:
        if not self._inspected_data:
            return
        self.open_evidence_requested.emit(
            self._inspected_data.get("document_id", ""),
            int(self._inspected_data.get("page_number") or 1),
            self._inspected_data.get("section_path", ""),
            self._inspected_data.get("text", ""),
        )

    def _copy_inspected(self) -> None:
        if not self._inspected_data:
            return
        QApplication.clipboard().setText((self._inspected_data.get("text") or "").strip())
        Toast.show_message(self, "Evidence excerpt copied", "success")

    def _on_evidence_selection_toggled(self, data: Dict[str, Any], is_checked: bool) -> None:
        cid = data.get("chunk_id")
        if is_checked:
            if not any(e.get("chunk_id") == cid for e in self.selected_evidence_items):
                self.selected_evidence_items.append(data)
        else:
            self.selected_evidence_items = [e for e in self.selected_evidence_items if e.get("chunk_id") != cid]
        self._update_selected_btn()

    def _update_selected_btn(self) -> None:
        count = len(self.selected_evidence_items)
        self.selected_btn.setText(f"Ask AI ({count})")
        self.selected_btn.setEnabled(count > 0)

    def _ask_using_selected(self) -> None:
        if self.selected_evidence_items:
            self.evidence_selected_for_rag.emit(list(self.selected_evidence_items))

    def _toggle_filters(self) -> None:
        sizes = self.splitter.sizes()
        if sizes[0] > 20:
            self._saved_filter_width = sizes[0]
            self.toggle_filters_btn.setChecked(False)
            AnimationManager.instance().animate_splitter_sizes(
                self.splitter, [0, sizes[1] + sizes[0], sizes[2]], on_finished=self._save_splitter_state
            )
        else:
            restore = max(210, self._saved_filter_width)
            center = max(260, sizes[1] - restore)
            self.toggle_filters_btn.setChecked(True)
            AnimationManager.instance().animate_splitter_sizes(
                self.splitter, [restore, center, sizes[2]], on_finished=self._save_splitter_state
            )

    def _toggle_preview(self) -> None:
        sizes = self.splitter.sizes()
        if sizes[2] > 20:
            self._saved_preview_width = sizes[2]
            self.toggle_preview_btn.setChecked(False)
            AnimationManager.instance().animate_splitter_sizes(
                self.splitter, [sizes[0], sizes[1] + sizes[2], 0], on_finished=self._save_splitter_state
            )
        else:
            restore = max(240, self._saved_preview_width)
            center = max(260, sizes[1] - restore)
            self.toggle_preview_btn.setChecked(True)
            AnimationManager.instance().animate_splitter_sizes(
                self.splitter, [sizes[0], center, restore], on_finished=self._save_splitter_state
            )

    def focus_search(self) -> None:
        self.search_input.setFocus()
        self.search_input.selectAll()
        self._refresh_scope_data()

    def dispose(self) -> None:
        if self._active_worker and self._active_worker.isRunning():
            self._active_worker.cancel()
            self._active_worker.wait(1500)
