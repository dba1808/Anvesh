from __future__ import annotations

import logging
import uuid
import webbrowser
from typing import Any

from PySide6.QtCore import QObject, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from anvesh.app.config.settings import Settings
from anvesh.app.database.session import session_scope
from anvesh.app.models.document import Document
from anvesh.app.models.metadata_provenance import MetadataField, PaperIdentifier
from anvesh.app.models.research_result import ResearchResult
from anvesh.app.repositories.document_repository import DocumentRepository
from anvesh.app.services.research.citation_formatter import CitationFormatter
from anvesh.app.services.research.research_service import ResearchService
from anvesh.app.services.research.search_stats import SearchStats
from anvesh.app.services.trail_service import TrailService
from anvesh.app.ui.components.paper_details_dialog import PaperDetailsDialog
from anvesh.app.ui.workspace.workspace_tab import WorkspaceTab

logger = logging.getLogger(__name__)


class _SearchWorker(QObject):
    results_ready = Signal(list)    # emits list of result dicts
    stats_ready = Signal(object)    # emits SearchStats
    progress = Signal(str)          # emits step description strings
    error = Signal(str)
    finished = Signal()

    def __init__(
        self,
        service: ResearchService,
        query: str,
        source: str,
        year_range: str = "",
        open_access_only: bool = False,
        author: str = "",
        topic: str = "",
        min_citations: int = 0,
        search_mode: str = "deep",
        doc_type_filter: str = "",
        access_filter: str = "",
        scopus_filter: str = "",
    ):
        super().__init__()
        self.service = service
        self.query = query
        self.source = source
        self.year_range = year_range
        self.open_access_only = open_access_only
        self.author = author
        self.topic = topic
        self.min_citations = min_citations
        self.search_mode = search_mode
        self.doc_type_filter = doc_type_filter
        self.access_filter = access_filter
        self.scopus_filter = scopus_filter

    def run(self) -> None:
        try:
            results, stats = self.service.search(
                self.query,
                source=self.source,  # type: ignore[arg-type]
                year_range=self.year_range,
                open_access_only=self.open_access_only,
                author=self.author,
                topic=self.topic,
                min_citations=self.min_citations,
                search_mode=self.search_mode,  # type: ignore[arg-type]
                doc_type_filter=self.doc_type_filter,
                access_filter=self.access_filter,
                scopus_filter=self.scopus_filter,
                progress_callback=self.progress.emit,
            )
            self.stats_ready.emit(stats)
            self.results_ready.emit([r.to_dict() for r in results])
        except Exception as exc:
            logger.exception("Research search failed")
            self.error.emit(str(exc))
        finally:
            self.finished.emit()


class _ResultCard(QFrame):
    """Clean, high-contrast academic paper card with crisp borders and structured metadata."""
    clicked = Signal(dict)
    preview_requested = Signal(dict)
    details_requested = Signal(dict)
    save_requested = Signal(dict)

    def __init__(self, result: dict, is_saved: bool = False, is_selected: bool = False):
        super().__init__()
        self.result = result
        self.is_saved = is_saved
        self.is_selected = is_selected
        self.setObjectName("ResultCard")
        self.setCursor(Qt.PointingHandCursor)
        self._update_card_style()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 14, 18, 14)
        layout.setSpacing(8)

        # ── Row 1: Header metadata & match indicators ──
        top_row = QHBoxLayout()
        top_row.setSpacing(8)

        doc_type = result.get("doc_type", "")
        dt_display = {
            "journal-article": "Journal Article",
            "review": "Review Paper",
            "conference-paper": "Conference Paper",
            "book-chapter": "Book Chapter",
            "preprint": "Preprint",
            "other": "Scholarly Article",
        }.get(doc_type, doc_type.replace("-", " ").title() if doc_type else "Article")
        dt_lbl = QLabel(dt_display)
        dt_lbl.setObjectName("DocTypeBadge")
        top_row.addWidget(dt_lbl)

        meta_sub = []
        year = result.get("year")
        if year:
            meta_sub.append(str(year))
        journal = result.get("journal", "")
        if journal:
            clean_j = journal[:60] + ("..." if len(journal) > 60 else "")
            meta_sub.append(clean_j)

        if meta_sub:
            venue_lbl = QLabel(" • ".join(meta_sub))
            venue_lbl.setStyleSheet("color: #475569; font-size: 9pt; font-weight: 500;")
            top_row.addWidget(venue_lbl)

        top_row.addStretch()

        rel = result.get("relevance_score")
        if rel is not None and rel > 0:
            rel_pct = int(rel * 100)
            rel_label = QLabel(f"✓ {rel_pct}% Match")
            rel_label.setObjectName("RelevanceBadge")
            top_row.addWidget(rel_label)

        cited = result.get("cited_by_count")
        if cited is not None and cited > 0:
            cite_label = QLabel(f"★ {cited} cites")
            cite_label.setObjectName("GoldBadge")
            top_row.addWidget(cite_label)

        layout.addLayout(top_row)

        # ── Row 2: Title ──
        title_text = result.get("title", "Untitled")
        title_lbl = QLabel(title_text)
        title_lbl.setStyleSheet("font-size: 11.5pt; font-weight: 700; color: #0F172A; line-height: 1.3;")
        title_lbl.setWordWrap(True)
        layout.addWidget(title_lbl)

        # ── Row 3: Authors ──
        authors_str = result.get("authors_str") or result.get("display_authors", "")
        if authors_str:
            authors_lbl = QLabel(f"Authors: {authors_str}")
            authors_lbl.setStyleSheet("color: #475569; font-size: 9pt; font-weight: 500;")
            authors_lbl.setWordWrap(True)
            layout.addWidget(authors_lbl)

        # ── Row 4: Abstract Snippet inside structured reading container ──
        abstract = (result.get("abstract") or "").strip()
        if abstract:
            snippet = abstract[:280] + ("..." if len(abstract) > 280 else "")
            ab_box = QFrame()
            ab_box.setStyleSheet("background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 6px; padding: 8px 12px;")
            ab_box_layout = QVBoxLayout(ab_box)
            ab_box_layout.setContentsMargins(0, 0, 0, 0)
            abstract_label = QLabel(snippet)
            abstract_label.setStyleSheet("color: #334155; font-size: 9.5pt; line-height: 1.45;")
            abstract_label.setWordWrap(True)
            ab_box_layout.addWidget(abstract_label)
            layout.addWidget(ab_box)

        # ── Row 5: Topics / Keywords ──
        concepts = result.get("concepts", [])
        if concepts:
            if isinstance(concepts, str):
                c_list = [c.strip() for c in concepts.split(",") if c.strip()]
            else:
                c_list = [c.strip() for c in concepts if c.strip()]
            if c_list:
                topics_text = "Topics: " + " · ".join(c_list[:5])
                topics_label = QLabel(topics_text)
                topics_label.setStyleSheet("color: #64748B; font-size: 8.5pt;")
                topics_label.setWordWrap(True)
                layout.addWidget(topics_label)

        # ── Row 6: Bottom Bar (Badges on Left, Actions on Right) ──
        bottom_bar = QHBoxLayout()
        bottom_bar.setSpacing(8)

        sources = result.get("sources") or ([result.get("source")] if result.get("source") else [])
        if sources:
            src_lbl = QLabel(" + ".join(sources))
            src_lbl.setObjectName("SourceBadge")
            bottom_bar.addWidget(src_lbl)

        oa_label_val = result.get("oa_label") or result.get("open_access_status", "")
        if oa_label_val:
            oa_lbl_w = QLabel(f"● {oa_label_val}")
            is_oa = bool(result.get("open_access_url") or result.get("oa_repository_url"))
            if is_oa or "open access" in oa_label_val.lower() or "repository" in oa_label_val.lower() or "green" in oa_label_val.lower() or "free" in oa_label_val.lower():
                oa_lbl_w.setObjectName("OABadge")
            elif "paywalled" in oa_label_val.lower():
                oa_lbl_w.setObjectName("PaywallBadge")
            else:
                oa_lbl_w.setObjectName("SmallLabel")
            bottom_bar.addWidget(oa_lbl_w)

        scopus_status = result.get("scopus_indexed", "")
        if scopus_status == "Verified":
            sc_lbl = QLabel("✓ Scopus Verified")
            sc_lbl.setObjectName("ScopusBadge")
            bottom_bar.addWidget(sc_lbl)

        doi = result.get("canonical_doi") or result.get("doi", "")
        if doi:
            doi_lbl = QLabel(f"DOI: {doi}")
            doi_lbl.setStyleSheet("color: #64748B; font-size: 8.5pt;")
            bottom_bar.addWidget(doi_lbl)

        bottom_bar.addStretch()

        oa_url = result.get("open_access_url") or result.get("oa_repository_url")
        if oa_url:
            read_oa_btn = QPushButton("📖 Read OA")
            read_oa_btn.setObjectName("GoldButton")
            read_oa_btn.setToolTip("Open full-text Open Access copy in browser")
            read_oa_btn.clicked.connect(lambda: webbrowser.open(oa_url))
            bottom_bar.addWidget(read_oa_btn)

        preview_btn = QPushButton("🔍 Preview")
        preview_btn.setObjectName("GoldButton")
        preview_btn.setToolTip("Open paper in side preview inspector")
        preview_btn.clicked.connect(lambda: self.preview_requested.emit(self.result))
        bottom_bar.addWidget(preview_btn)

        details_btn = QPushButton("Full Details")
        details_btn.clicked.connect(lambda: self.details_requested.emit(self.result))
        bottom_bar.addWidget(details_btn)

        self.save_btn = QPushButton("✓ Saved" if self.is_saved else "Save to Library")
        if not self.is_saved:
            self.save_btn.setObjectName("PrimaryButton")
        self.save_btn.setEnabled(not self.is_saved)
        self.save_btn.clicked.connect(lambda: self.save_requested.emit(self.result))
        bottom_bar.addWidget(self.save_btn)

        layout.addLayout(bottom_bar)

    def set_selected(self, selected: bool) -> None:
        self.is_selected = selected
        self._update_card_style()

    def _update_card_style(self) -> None:
        if self.is_selected:
            self.setStyleSheet("""
                QFrame#ResultCard {
                    background: #F0F7FF;
                    border: 2px solid #2563EB;
                    border-radius: 8px;
                }
            """)
        else:
            self.setStyleSheet("""
                QFrame#ResultCard {
                    background: #FFFFFF;
                    border: 1px solid #CBD5E1;
                    border-radius: 8px;
                }
                QFrame#ResultCard:hover {
                    background: #FAFCFF;
                    border: 1.5px solid #2563EB;
                }
            """)

    def mousePressEvent(self, event) -> None:
        self.clicked.emit(self.result)
        super().mousePressEvent(event)


class DiscoverPage(WorkspaceTab):
    paper_saved = Signal()

    def __init__(self, tab_id: str, title: str, icon_name: str, settings: Settings):
        super().__init__(tab_id, title, icon_name)
        self.settings = settings
        self._research_service = ResearchService(settings)
        self._results: list[dict] = []
        self._displayed_count: int = 0
        self._current_stats: SearchStats | None = None
        self._selected: dict | None = None
        self._saved_dois: set[str] = set()
        self._worker: _SearchWorker | None = None
        self._worker_thread: QThread | None = None
        self._cards: list[_ResultCard] = []
        self._is_split_view: bool = False
        self._build()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 16, 28, 16)
        layout.setSpacing(10)

        # ── Header Bar ──
        header_row = QHBoxLayout()
        header_text_box = QVBoxLayout()
        header_text_box.setSpacing(2)

        title = QLabel("Discover Research")
        title.setObjectName("PageTitle")
        header_text_box.addWidget(title)

        subtitle = QLabel(
            "Deep scholarly discovery engine querying OpenAlex, Crossref, Semantic Scholar, and Scopus."
        )
        subtitle.setObjectName("Subtitle")
        header_text_box.addWidget(subtitle)
        header_row.addLayout(header_text_box, 1)

        # View Mode Segmented Pill Toggle
        view_toggle_frame = QFrame()
        view_toggle_frame.setStyleSheet("background: #F1F5F9; border: 1px solid #CBD5E1; border-radius: 6px; padding: 2px;")
        v_layout = QHBoxLayout(view_toggle_frame)
        v_layout.setContentsMargins(2, 2, 2, 2)
        v_layout.setSpacing(2)

        self.full_view_btn = QPushButton("⊞ Full View")
        self.full_view_btn.setCheckable(True)
        self.full_view_btn.setChecked(True)
        self.full_view_btn.setStyleSheet("""
            QPushButton {
                background: #0F172A; color: #FFFFFF; border: none; border-radius: 4px; padding: 6px 14px; font-weight: 600; font-size: 9pt;
            }
        """)
        self.full_view_btn.clicked.connect(self._set_full_view)
        v_layout.addWidget(self.full_view_btn)

        self.split_view_btn = QPushButton("◫ Split Preview")
        self.split_view_btn.setCheckable(True)
        self.split_view_btn.setChecked(False)
        self.split_view_btn.setStyleSheet("""
            QPushButton {
                background: transparent; color: #475569; border: none; border-radius: 4px; padding: 6px 14px; font-weight: 600; font-size: 9pt;
            }
        """)
        self.split_view_btn.clicked.connect(self._set_split_view)
        v_layout.addWidget(self.split_view_btn)

        header_row.addWidget(view_toggle_frame)
        layout.addLayout(header_row)

        # ── Search Input Row ──
        search_frame = QFrame()
        search_frame.setObjectName("PanelFlat")
        search_layout = QHBoxLayout(search_frame)
        search_layout.setContentsMargins(10, 8, 10, 8)
        search_layout.setSpacing(8)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Search papers by keywords, methods, authors, topics, or paste a DOI (10.xxxx/...)...")
        self.search_input.returnPressed.connect(self._do_search)
        search_layout.addWidget(self.search_input, 1)

        self.source_combo = QComboBox()
        self.source_combo.addItems(["All Providers", "OpenAlex", "Crossref", "Semantic Scholar"])
        self.source_combo.setToolTip("Select scholarly API source pool")
        search_layout.addWidget(self.source_combo)

        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["Deep Research", "Standard", "Maximum Discovery"])
        self.mode_combo.setCurrentText("Deep Research")
        self.mode_combo.setToolTip("Deep Research searches 150+ candidates across expanded queries. Maximum Discovery uses AI reranking.")
        search_layout.addWidget(self.mode_combo)

        self.search_button = QPushButton("Search")
        self.search_button.setObjectName("PrimaryButton")
        self.search_button.setFixedWidth(100)
        self.search_button.clicked.connect(self._do_search)
        search_layout.addWidget(self.search_button)

        layout.addWidget(search_frame)

        # ── Structured Single-Row Filter Bar ──
        filter_frame = QFrame()
        filter_frame.setObjectName("PanelFlat")
        f_layout = QHBoxLayout(filter_frame)
        f_layout.setContentsMargins(12, 8, 12, 8)
        f_layout.setSpacing(10)

        f_layout.addWidget(QLabel("Type:"))
        self.doc_type_combo = QComboBox()
        self.doc_type_combo.addItems([
            "All Types",
            "Journal Article",
            "Review",
            "Conference Paper",
            "Preprint",
            "Book Chapter",
            "Other",
        ])
        f_layout.addWidget(self.doc_type_combo)

        f_layout.addWidget(QLabel("Access:"))
        self.access_combo = QComboBox()
        self.access_combo.addItems([
            "All Access",
            "Open Access",
            "Repository Copy",
            "Paywalled",
        ])
        f_layout.addWidget(self.access_combo)

        f_layout.addWidget(QLabel("Scopus:"))
        self.scopus_combo = QComboBox()
        self.scopus_combo.addItems([
            "All Works",
            "Verified Scopus",
            "Unverified",
        ])
        f_layout.addWidget(self.scopus_combo)

        f_layout.addWidget(QLabel("Year:"))
        self.year_from = QLineEdit()
        self.year_from.setPlaceholderText("From")
        self.year_from.setFixedWidth(65)
        self.year_from.returnPressed.connect(self._do_search)
        f_layout.addWidget(self.year_from)

        self.year_to = QLineEdit()
        self.year_to.setPlaceholderText("To")
        self.year_to.setFixedWidth(65)
        self.year_to.returnPressed.connect(self._do_search)
        f_layout.addWidget(self.year_to)

        f_layout.addWidget(QLabel("Min Cites:"))
        self.min_cites_spin = QSpinBox()
        self.min_cites_spin.setRange(0, 100000)
        self.min_cites_spin.setValue(0)
        self.min_cites_spin.setFixedWidth(70)
        f_layout.addWidget(self.min_cites_spin)

        f_layout.addStretch()

        reset_btn = QPushButton("Reset Filters")
        reset_btn.clicked.connect(self._reset_filters)
        f_layout.addWidget(reset_btn)

        layout.addWidget(filter_frame)

        # ── Search Transparency Stats Panel ──
        self.stats_panel = QFrame()
        self.stats_panel.setObjectName("StatsPanel")
        stats_layout = QHBoxLayout(self.stats_panel)
        stats_layout.setContentsMargins(12, 6, 12, 6)
        stats_layout.setSpacing(8)

        self.stats_label = QLabel("")
        self.stats_label.setObjectName("SmallLabel")
        self.stats_label.setWordWrap(True)
        stats_layout.addWidget(self.stats_label, 1)

        self.stats_panel.setVisible(False)
        layout.addWidget(self.stats_panel)

        # ── Results Toolbar (Count & Status) ──
        results_bar = QHBoxLayout()
        self.results_summary_label = QLabel("")
        self.results_summary_label.setStyleSheet("font-size: 9.5pt; font-weight: 600; color: #0F172A;")
        results_bar.addWidget(self.results_summary_label)

        results_bar.addStretch()

        self.status_label = QLabel("")
        self.status_label.setStyleSheet("font-size: 9pt; color: #475569; font-style: italic;")
        results_bar.addWidget(self.status_label)
        layout.addLayout(results_bar)

        # ── Main Content Splitter (Left: Results Cards, Right: Preview Inspector) ──
        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setChildrenCollapsible(False)

        # Left Container: Results list (scrollable)
        self.results_container = QWidget()
        self.results_container.setMinimumWidth(460)
        results_outer = QVBoxLayout(self.results_container)
        results_outer.setContentsMargins(0, 0, 0, 0)
        self.results_scroll = QScrollArea()
        self.results_scroll.setWidgetResizable(True)
        self.results_scroll.setFrameShape(QFrame.NoFrame)

        self.results_widget = QWidget()
        self.results_layout = QVBoxLayout(self.results_widget)
        self.results_layout.setContentsMargins(0, 0, 8, 0)
        self.results_layout.setSpacing(10)

        # Load more button placed at bottom of list
        self.load_more_btn = QPushButton("Load More Results")
        self.load_more_btn.setObjectName("GoldButton")
        self.load_more_btn.setFixedHeight(36)
        self.load_more_btn.clicked.connect(lambda: self._render_next_batch(count=30))
        self.load_more_btn.setVisible(False)
        self.results_layout.addWidget(self.load_more_btn)

        self.results_layout.addStretch()
        self.results_scroll.setWidget(self.results_widget)
        results_outer.addWidget(self.results_scroll)
        self.splitter.addWidget(self.results_container)

        # Right Container: Preview Panel
        self.preview_frame = QFrame()
        self.preview_frame.setObjectName("Panel")
        self.preview_frame.setMinimumWidth(390)
        preview_outer_layout = QVBoxLayout(self.preview_frame)
        preview_outer_layout.setContentsMargins(16, 12, 16, 12)
        preview_outer_layout.setSpacing(8)

        # 1. Preview Panel Header with Close Button
        p_header = QHBoxLayout()
        p_header_lbl = QLabel("Paper Preview")
        p_header_lbl.setStyleSheet("font-size: 10.5pt; font-weight: 700; color: #0F172A;")
        p_header.addWidget(p_header_lbl)

        p_header.addStretch()

        self.p_expand_btn = QPushButton("⤢ Pop Out")
        self.p_expand_btn.setToolTip("Open full details dialog")
        self.p_expand_btn.clicked.connect(self._open_details_dialog)
        p_header.addWidget(self.p_expand_btn)

        self.p_close_btn = QPushButton("✕ Close")
        self.p_close_btn.setToolTip("Close preview panel and return to Full View")
        self.p_close_btn.clicked.connect(self._set_full_view)
        p_header.addWidget(self.p_close_btn)

        preview_outer_layout.addLayout(p_header)

        # 2. Scrollable Middle Body (Title, Meta, Badges, Abstract, Concepts, Citation)
        self.preview_scroll = QScrollArea()
        self.preview_scroll.setWidgetResizable(True)
        self.preview_scroll.setFrameShape(QFrame.NoFrame)

        preview_body = QWidget()
        preview_body_layout = QVBoxLayout(preview_body)
        preview_body_layout.setContentsMargins(0, 0, 8, 0)
        preview_body_layout.setSpacing(10)

        self.preview_title = QLabel("Select a result to preview")
        self.preview_title.setStyleSheet("font-size: 12pt; font-weight: 700; color: #0F172A;")
        self.preview_title.setWordWrap(True)
        self.preview_title.setTextInteractionFlags(Qt.TextSelectableByMouse)
        preview_body_layout.addWidget(self.preview_title)

        self.preview_meta = QLabel("")
        self.preview_meta.setStyleSheet("color: #475569; font-size: 9pt;")
        self.preview_meta.setWordWrap(True)
        self.preview_meta.setTextInteractionFlags(Qt.TextSelectableByMouse)
        preview_body_layout.addWidget(self.preview_meta)

        self.preview_badges = QLabel("")
        self.preview_badges.setStyleSheet("color: #0F172A; font-size: 8.5pt; font-weight: 600;")
        preview_body_layout.addWidget(self.preview_badges)

        sep = QFrame()
        sep.setObjectName("Separator")
        preview_body_layout.addWidget(sep)

        # Abstract section
        ab_head = QLabel("Abstract")
        ab_head.setStyleSheet("font-size: 9.5pt; font-weight: 700; color: #0F172A;")
        preview_body_layout.addWidget(ab_head)

        self.preview_abstract = QLabel("")
        self.preview_abstract.setObjectName("BodyText")
        self.preview_abstract.setStyleSheet("color: #334155; font-size: 9.5pt; line-height: 1.5; background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 6px; padding: 12px;")
        self.preview_abstract.setWordWrap(True)
        self.preview_abstract.setTextInteractionFlags(Qt.TextSelectableByMouse)
        preview_body_layout.addWidget(self.preview_abstract)

        self.preview_concepts = QLabel("")
        self.preview_concepts.setStyleSheet("color: #64748B; font-size: 8.5pt;")
        self.preview_concepts.setWordWrap(True)
        preview_body_layout.addWidget(self.preview_concepts)

        sep2 = QFrame()
        sep2.setObjectName("Separator")
        preview_body_layout.addWidget(sep2)

        # APA Citation preview
        cite_head = QLabel("APA Citation Preview")
        cite_head.setStyleSheet("font-size: 9.5pt; font-weight: 700; color: #0F172A;")
        preview_body_layout.addWidget(cite_head)

        self.preview_citation = QLabel("")
        self.preview_citation.setObjectName("BodyText")
        self.preview_citation.setStyleSheet("color: #1E293B; font-size: 9pt; background: #F8FAFC; border: 1px solid #E2E8F0; border-radius: 6px; padding: 8px;")
        self.preview_citation.setWordWrap(True)
        self.preview_citation.setTextInteractionFlags(Qt.TextSelectableByMouse)
        preview_body_layout.addWidget(self.preview_citation)

        preview_body_layout.addStretch()
        self.preview_scroll.setWidget(preview_body)
        preview_outer_layout.addWidget(self.preview_scroll, 1)

        # 3. Pinned, Non-scrolling Bottom Action Bar (Buttons are NEVER cut off!)
        p_footer = QFrame()
        p_footer.setStyleSheet("border-top: 1px solid #E2E8F0; padding-top: 8px;")
        p_btn_layout = QHBoxLayout(p_footer)
        p_btn_layout.setContentsMargins(0, 4, 0, 0)
        p_btn_layout.setSpacing(6)

        self.details_btn = QPushButton("Full Details")
        self.details_btn.clicked.connect(self._open_details_dialog)
        self.details_btn.setEnabled(False)
        p_btn_layout.addWidget(self.details_btn)

        self.read_btn = QPushButton("Read Paper")
        self.read_btn.clicked.connect(self._read_selected)
        self.read_btn.setEnabled(False)
        p_btn_layout.addWidget(self.read_btn)

        self.repo_btn = QPushButton("Repository")
        self.repo_btn.setObjectName("GoldButton")
        self.repo_btn.clicked.connect(self._open_repo_copy)
        self.repo_btn.setVisible(False)
        p_btn_layout.addWidget(self.repo_btn)

        self.open_source_btn = QPushButton("Open DOI")
        self.open_source_btn.clicked.connect(self._open_source)
        self.open_source_btn.setEnabled(False)
        p_btn_layout.addWidget(self.open_source_btn)

        self.save_btn = QPushButton("Save to Library")
        self.save_btn.setObjectName("PrimaryButton")
        self.save_btn.clicked.connect(self._save_selected_to_library)
        self.save_btn.setEnabled(False)
        p_btn_layout.addWidget(self.save_btn)

        preview_outer_layout.addWidget(p_footer)

        self.splitter.addWidget(self.preview_frame)

        # Configure splitter ratio: Left results 65%, Right preview 35%
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 2)
        self.preview_frame.setVisible(False)

        # ── Empty State ──
        self.empty_state = QLabel(
            "Search academic literature to discover research papers.\n\n"
            "Supports natural language topics, methods, author queries, and direct DOI resolution."
        )
        self.empty_state.setObjectName("EmptyState")
        self.empty_state.setAlignment(Qt.AlignCenter)
        self.empty_state.setWordWrap(True)

        layout.addWidget(self.empty_state)
        layout.addWidget(self.splitter, 1)
        self.splitter.setVisible(False)

    # ── View Mode Controls ──

    def _set_full_view(self) -> None:
        self._is_split_view = False
        self._update_view_toggle_styles()
        self.preview_frame.setVisible(False)

    def _set_split_view(self) -> None:
        self._is_split_view = True
        self._update_view_toggle_styles()
        self.preview_frame.setVisible(True)
        self.splitter.setSizes([600, 420])

    def _update_view_toggle_styles(self) -> None:
        if self._is_split_view:
            self.split_view_btn.setChecked(True)
            self.full_view_btn.setChecked(False)
            self.split_view_btn.setStyleSheet("""
                QPushButton {
                    background: #0F172A; color: #FFFFFF; border: none; border-radius: 4px; padding: 6px 14px; font-weight: 600; font-size: 9pt;
                }
            """)
            self.full_view_btn.setStyleSheet("""
                QPushButton {
                    background: transparent; color: #475569; border: none; border-radius: 4px; padding: 6px 14px; font-weight: 600; font-size: 9pt;
                }
            """)
        else:
            self.full_view_btn.setChecked(True)
            self.split_view_btn.setChecked(False)
            self.full_view_btn.setStyleSheet("""
                QPushButton {
                    background: #0F172A; color: #FFFFFF; border: none; border-radius: 4px; padding: 6px 14px; font-weight: 600; font-size: 9pt;
                }
            """)
            self.split_view_btn.setStyleSheet("""
                QPushButton {
                    background: transparent; color: #475569; border: none; border-radius: 4px; padding: 6px 14px; font-weight: 600; font-size: 9pt;
                }
            """)

    def _reset_filters(self) -> None:
        self.year_from.clear()
        self.year_to.clear()
        self.min_cites_spin.setValue(0)
        self.doc_type_combo.setCurrentIndex(0)
        self.access_combo.setCurrentIndex(0)
        self.scopus_combo.setCurrentIndex(0)

    def _load_saved_dois(self) -> None:
        try:
            with session_scope() as session:
                docs = DocumentRepository(session).list_all()
                self._saved_dois = {d.doi.strip().lower() for d in docs if d.doi and d.doi.strip()}
        except Exception:
            self._saved_dois = set()

    # ── Search Execution ──

    def _do_search(self) -> None:
        query = self.search_input.text().strip()

        if not query:
            return
        if self._worker_thread and self._worker_thread.isRunning():
            return

        source = self.source_combo.currentText()
        mode_text = self.mode_combo.currentText().lower()
        if "maximum" in mode_text:
            search_mode = "maximum"
        elif "standard" in mode_text:
            search_mode = "standard"
        else:
            search_mode = "deep"

        y_from = self.year_from.text().strip()
        y_to = self.year_to.text().strip()
        year_range = f"{y_from}-{y_to}" if (y_from or y_to) else ""
        oa_only = (self.access_combo.currentText() == "Open Access")
        min_cites = self.min_cites_spin.value()

        doc_type_map = {
            "Journal Article": "journal-article",
            "Review": "review",
            "Conference Paper": "conference-paper",
            "Preprint": "preprint",
            "Book Chapter": "book-chapter",
            "Other": "other",
        }
        doc_type_filter = doc_type_map.get(self.doc_type_combo.currentText(), "")

        access_map = {
            "Open Access": "open_access",
            "Repository Copy": "repository",
            "Paywalled": "paywalled",
        }
        access_filter = access_map.get(self.access_combo.currentText(), "")

        scopus_map = {
            "Verified Scopus": "verified",
            "Unverified": "unverified",
        }
        scopus_filter = scopus_map.get(self.scopus_combo.currentText(), "")

        self._load_saved_dois()
        self.search_button.setEnabled(False)
        self.status_label.setText(f"Initializing {self.mode_combo.currentText()} search...")
        self.stats_panel.setVisible(False)
        self.results_summary_label.setText("Searching scholarly literature...")

        TrailService.record("searched", query, detail=f"{source} {search_mode} {year_range}".strip())

        self._worker_thread = QThread(self)
        self._worker = _SearchWorker(
            self._research_service,
            query,
            source,
            year_range=year_range,
            open_access_only=oa_only,
            author="",
            topic="",
            min_citations=min_cites,
            search_mode=search_mode,
            doc_type_filter=doc_type_filter,
            access_filter=access_filter,
            scopus_filter=scopus_filter,
        )
        self._worker.moveToThread(self._worker_thread)
        self._worker_thread.started.connect(self._worker.run)
        self._worker.progress.connect(self._on_search_progress)
        self._worker.stats_ready.connect(self._on_stats_ready)
        self._worker.results_ready.connect(self._on_results)
        self._worker.error.connect(self._on_error)
        self._worker.finished.connect(self._worker_thread.quit)
        self._worker.finished.connect(self._worker.deleteLater)
        self._worker_thread.finished.connect(self._worker_thread.deleteLater)
        self._worker_thread.finished.connect(self._search_finished)
        self._worker_thread.start()

    def _on_search_progress(self, message: str) -> None:
        self.status_label.setText(message)

    def _on_stats_ready(self, stats: Any) -> None:
        self._current_stats = stats
        if stats and isinstance(stats, SearchStats):
            scopus_text = f"Scopus Verified: {stats.scopus_verified_count}" if stats.scopus_verified_count > 0 else "Scopus: Not verified"
            info = (
                f"<b>Search Transparency:</b> {stats.total_candidates} candidates evaluated across {stats.queries_used} queries → "
                f"{stats.after_deduplication} deduplicated → <b>{stats.relevant_count} relevant (≥{int(stats.threshold_used * 100)}% match)</b> | "
                f"Open Access: {stats.open_access_count} | {scopus_text} | Mode: {stats.search_mode.capitalize()}"
            )
            self.stats_label.setText(info)
            self.stats_panel.setVisible(True)

    def _on_results(self, results: list[dict]) -> None:
        self._results = results
        self._displayed_count = 0
        self._clear_results()

        if not results:
            self.status_label.setText("No results met the discovery criteria.")
            self.empty_state.setText(
                "No papers met the discovery threshold (≥70% relevance).\n\n"
                "Try broader keywords, switching to Maximum Discovery mode, or adjusting filters."
            )
            self.empty_state.setVisible(True)
            self.splitter.setVisible(False)
            self.results_summary_label.setText("")
            return

        self.empty_state.setVisible(False)
        self.splitter.setVisible(True)
        self.status_label.setText(f"Discovery complete: {len(results)} relevant papers found")

        self._render_next_batch(count=30)

        # Select first result in preview
        if results:
            self._select_result(results[0], open_preview=False)

    def _render_next_batch(self, count: int = 30) -> None:
        start_idx = self._displayed_count
        end_idx = min(start_idx + count, len(self._results))

        for i in range(start_idx, end_idx):
            result = self._results[i]
            doi = (result.get("canonical_doi") or result.get("doi") or "").strip().lower()
            is_saved = doi in self._saved_dois if doi else False

            card = _ResultCard(result, is_saved=is_saved)
            card.clicked.connect(lambda r=result: self._select_result(r, open_preview=False))
            card.preview_requested.connect(lambda r=result: self._select_result(r, open_preview=True))
            card.details_requested.connect(self._open_details_for_paper)
            card.save_requested.connect(self._save_paper_dict)

            insert_pos = max(0, self.results_layout.count() - 2)
            self.results_layout.insertWidget(insert_pos, card)
            self._cards.append(card)

        self._displayed_count = end_idx
        self._update_results_header()

        if self._displayed_count < len(self._results):
            rem = len(self._results) - self._displayed_count
            self.load_more_btn.setText(f"Load More Results ({rem} remaining)")
            self.load_more_btn.setVisible(True)
        else:
            self.load_more_btn.setVisible(False)

    def _update_results_header(self) -> None:
        total = len(self._results)
        showing = self._displayed_count
        stats = self._current_stats
        if stats and stats.total_candidates:
            self.results_summary_label.setText(
                f"Showing {showing} of {total} relevant papers (from {stats.total_candidates} evaluated candidates)"
            )
        else:
            self.results_summary_label.setText(f"Showing {showing} of {total} relevant papers")

    def _on_error(self, error_msg: str) -> None:
        self.status_label.setText("Search notice: One or more providers temporarily unavailable.")
        if "timeout" in error_msg.lower():
            msg = "A scholarly provider timed out. Results from available providers are displayed."
        elif "429" in error_msg or "rate limit" in error_msg.lower():
            msg = "Scholarly provider rate limit encountered. Falling back to alternative providers."
        else:
            msg = f"Research provider notice: {error_msg[:140]}"
        QMessageBox.information(self, "Search Notice", msg)

    def _search_finished(self) -> None:
        self._worker = None
        self._worker_thread = None
        self.search_button.setEnabled(True)

    def _clear_results(self) -> None:
        self._cards.clear()
        while self.results_layout.count() > 2:
            item = self.results_layout.takeAt(0)
            if item.widget() and item.widget() != self.load_more_btn:
                item.widget().deleteLater()
        self.load_more_btn.setVisible(False)

    def _select_result(self, result: dict, open_preview: bool = False) -> None:
        self._selected = result

        res_doi = (result.get("canonical_doi") or result.get("doi") or "").strip().lower()
        res_title = (result.get("title") or "").strip().lower()
        for card in self._cards:
            c_doi = (card.result.get("canonical_doi") or card.result.get("doi") or "").strip().lower()
            c_title = (card.result.get("title") or "").strip().lower()
            match = (c_doi and c_doi == res_doi) or (c_title and c_title == res_title)
            card.set_selected(match)

        self.preview_title.setText(result.get("title", "Untitled"))

        meta_parts = []
        authors = result.get("authors", [])
        if authors:
            meta_parts.append(", ".join(authors[:5]))
            if len(authors) > 5:
                meta_parts[-1] += f" +{len(authors) - 5} more"
        if result.get("year"):
            meta_parts.append(str(result["year"]))
        if result.get("journal"):
            meta_parts.append(result["journal"])
        if result.get("doi"):
            meta_parts.append(f"DOI: {result['doi']}")
        self.preview_meta.setText("\n".join(meta_parts))

        cites = result.get("cited_by_count") or 0
        oa_status = result.get("oa_label") or result.get("open_access_status") or ("Open Access" if result.get("open_access_url") else "Publisher Access Required")
        scopus_val = result.get("scopus_indexed") or "Not verified"
        doc_type_val = result.get("doc_type") or "Scholarly Work"
        sources = " + ".join(result.get("sources") or [result.get("source", "API")])
        self.preview_badges.setText(
            f"Type: {doc_type_val.title()}   |   Access: {oa_status}   |   Scopus: {scopus_val}   |   Citations: {cites}   |   Sources: {sources}"
        )

        abstract = result.get("abstract", "")
        self.preview_abstract.setText(abstract if abstract else "No abstract provided for this paper.")

        concepts = result.get("concepts", [])
        if concepts:
            if isinstance(concepts, str):
                c_list = concepts.split(",")
            else:
                c_list = concepts
            self.preview_concepts.setText("Topics: " + ", ".join(c.strip() for c in c_list[:6] if c.strip()))
        else:
            self.preview_concepts.setText("")

        apa = CitationFormatter.format_apa(result)
        self.preview_citation.setText(apa)

        doi = (result.get("canonical_doi") or result.get("doi") or "").strip().lower()
        is_saved = doi in self._saved_dois if doi else False

        self.save_btn.setText("✓ In Library" if is_saved else "Save to Library")
        self.save_btn.setEnabled(not is_saved)
        self.details_btn.setEnabled(True)
        self.open_source_btn.setEnabled(bool(result.get("doi") or result.get("doi_url")))

        has_read = bool(result.get("open_access_url") or result.get("doi_url"))
        self.read_btn.setEnabled(has_read)

        repo_url = result.get("oa_repository_url")
        if repo_url:
            self.repo_btn.setVisible(True)
            self.repo_btn.setEnabled(True)
            self.repo_btn.setToolTip(f"Open repository copy: {repo_url}")
        else:
            self.repo_btn.setVisible(False)

        if open_preview and not self._is_split_view:
            self._set_split_view()

    def _open_repo_copy(self) -> None:
        if not self._selected:
            return
        url = self._selected.get("oa_repository_url") or ""
        if url:
            TrailService.record("repository_opened", self._selected.get("title", ""), detail=url)
            webbrowser.open(url)

    def _open_details_dialog(self) -> None:
        if not self._selected:
            return
        self._open_details_for_paper(self._selected)

    def _open_details_for_paper(self, paper_dict: dict) -> None:
        dialog = PaperDetailsDialog(paper_dict, self._research_service, self)
        dialog.paper_saved.connect(self._on_paper_saved_from_dialog)
        dialog.exec()

    def _on_paper_saved_from_dialog(self) -> None:
        self._load_saved_dois()
        if self._selected:
            self._select_result(self._selected)
        self.paper_saved.emit()

    def _read_selected(self) -> None:
        if not self._selected:
            return
        url = self._selected.get("open_access_url") or self._selected.get("doi_url") or ""
        if url:
            TrailService.record("read", self._selected.get("title", ""), detail=url)
            webbrowser.open(url)

    def _open_source(self) -> None:
        if not self._selected:
            return
        url = self._selected.get("doi_url") or self._selected.get("source_url", "")
        if url:
            TrailService.record("doi_opened", self._selected.get("title", ""), detail=url)
            webbrowser.open(url)

    def _save_selected_to_library(self) -> None:
        if not self._selected:
            return
        self._save_paper_dict(self._selected)

    def _save_paper_dict(self, result: dict) -> None:
        doc_id = str(uuid.uuid4())
        doi = result.get("canonical_doi") or result.get("doi", "")
        fingerprint = f"discover_{doi or result.get('external_id') or doc_id}"

        with session_scope() as session:
            repo = DocumentRepository(session)
            if doi and repo.get_by_doi(doi):
                QMessageBox.information(self, "Already in Library", f"This paper (DOI: {doi}) is already in your library.")
                return

        authors_str = ", ".join(result.get("authors", []))
        concepts_str = ", ".join(result.get("concepts", []))

        doc = Document(
            id=doc_id,
            title=result.get("title", "Untitled"),
            authors=authors_str,
            filename="",
            file_path="",
            text_path="",
            page_count=0,
            file_size=0,
            status="Imported",
            source_fingerprint=fingerprint,
            doi=doi,
            year=result.get("year"),
            journal=result.get("journal", ""),
            abstract=result.get("abstract", ""),
            source=result.get("source", "Discovery"),
            source_url=result.get("source_url", ""),
            research_area="",
            concepts=concepts_str,
            cited_by_count=result.get("cited_by_count") or 0,
            reading_status="Unread",
            priority="Medium",
            canonical_work_id=doc_id,
            version_label="Metadata record",
            detected_images_count=0,
            detected_tables_count=0,
            has_references_section=0,
            format_support_status="Metadata record",
        )

        try:
            with session_scope() as session:
                repo = DocumentRepository(session)
                repo.create(doc)
                session.add(
                    MetadataField(
                        document_id=doc_id,
                        field_name="title",
                        value=result.get("title", ""),
                        source=result.get("source", "Discovery"),
                        confidence="High" if doi else "Medium",
                        identity_match_score=1.0,
                        is_current=1,
                    )
                )
                if doi:
                    session.add(PaperIdentifier(document_id=doc_id, identifier_type="doi", value=doi))

            TrailService.record("saved", result.get("title", ""), doc_id)
            self._load_saved_dois()
            if self._selected:
                self._select_result(self._selected)
            self.paper_saved.emit()
            self.status_label.setText(f"Saved: {result.get('title', '')[:40]}")
            QMessageBox.information(self, "Paper Saved", f"'{result.get('title')}' has been saved to your Research Library.")
        except Exception as exc:
            logger.exception("Failed to save paper to library")
            QMessageBox.warning(self, "Save Failed", f"Could not save paper: {exc}")
