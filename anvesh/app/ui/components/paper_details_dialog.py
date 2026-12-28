from __future__ import annotations

import logging
import uuid
import webbrowser
from typing import Any

from PySide6.QtCore import Qt, QThread, Signal, QObject
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from anvesh.app.database.session import session_scope
from anvesh.app.models.document import Document
from anvesh.app.models.metadata_provenance import MetadataField, PaperIdentifier
from anvesh.app.models.paper_relationship import PaperRelationship
from anvesh.app.models.research_result import ResearchResult
from anvesh.app.repositories.document_repository import DocumentRepository
from anvesh.app.services.research.citation_formatter import CitationFormatter
from anvesh.app.services.research.research_service import ResearchService
from anvesh.app.services.trail_service import TrailService

logger = logging.getLogger(__name__)


class _RelationshipLoader(QObject):
    loaded = Signal(list)
    error = Signal(str)
    finished = Signal()

    def __init__(self, service: ResearchService, doi: str, title: str, s2_id: str):
        super().__init__()
        self.service = service
        self.doi = doi
        self.title = title
        self.s2_id = s2_id

    def run(self) -> None:
        try:
            items = self.service.get_related_research(doi=self.doi, title=self.title, s2_id=self.s2_id)
            self.loaded.emit(items)
        except Exception as exc:
            self.error.emit(str(exc))
        finally:
            self.finished.emit()


class PaperDetailsDialog(QDialog):
    """Comprehensive academic research paper inspector and relationship explorer."""
    paper_saved = Signal()

    def __init__(self, paper: ResearchResult | dict, research_service: ResearchService, parent: QWidget | None = None):
        super().__init__(parent)
        if isinstance(paper, ResearchResult):
            self.paper_data = paper.to_dict()
        else:
            self.paper_data = dict(paper)
        self.research_service = research_service
        self._thread: QThread | None = None
        self._rel_loader: _RelationshipLoader | None = None

        self.setWindowTitle(f"Paper Details — {self.paper_data.get('title', 'Untitled')[:60]}")
        self.resize(840, 680)
        self.setMinimumSize(680, 520)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        # ── Header ──
        title_label = QLabel(self.paper_data.get("title", "Untitled"))
        title_label.setObjectName("PageTitle")
        title_label.setWordWrap(True)
        title_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(title_label)

        # Subtitle if available
        if self.paper_data.get("subtitle"):
            sub = QLabel(self.paper_data["subtitle"])
            sub.setObjectName("Subtitle")
            sub.setWordWrap(True)
            layout.addWidget(sub)

        # Authors · Year · Venue · Publisher
        meta_parts = []
        authors_str = self.paper_data.get("authors_str") or ", ".join(self.paper_data.get("authors", []))
        if authors_str:
            meta_parts.append(authors_str)
        if self.paper_data.get("year"):
            meta_parts.append(str(self.paper_data["year"]))
        if self.paper_data.get("journal"):
            meta_parts.append(self.paper_data["journal"])
        if self.paper_data.get("publisher"):
            meta_parts.append(f"Pub: {self.paper_data['publisher']}")

        meta_label = QLabel("  ·  ".join(meta_parts))
        meta_label.setObjectName("Subtitle")
        meta_label.setWordWrap(True)
        layout.addWidget(meta_label)

        # Affiliations row
        affs = self.paper_data.get("author_affiliations", [])
        if affs:
            aff_text = "Affiliations: " + " | ".join(affs[:3])
            aff_lbl = QLabel(aff_text)
            aff_lbl.setObjectName("SmallLabel")
            aff_lbl.setWordWrap(True)
            layout.addWidget(aff_lbl)

        # Badges row (DOI, Citations, References, Source, OA)
        badge_row = QHBoxLayout()
        badge_row.setSpacing(8)

        doi = self.paper_data.get("canonical_doi") or self.paper_data.get("doi", "")
        if doi:
            doi_badge = QLabel(f"DOI: {doi}")
            doi_badge.setObjectName("CitationBadge")
            badge_row.addWidget(doi_badge)

        cites = self.paper_data.get("cited_by_count")
        if cites is not None and cites > 0:
            cite_badge = QLabel(f"★ {cites} Citations")
            cite_badge.setObjectName("GoldBadge")
            badge_row.addWidget(cite_badge)

        refs = self.paper_data.get("reference_count")
        if refs is not None and refs > 0:
            ref_badge = QLabel(f"References: {refs}")
            ref_badge.setObjectName("CitationBadge")
            badge_row.addWidget(ref_badge)

        sources = self.paper_data.get("sources") or ([self.paper_data.get("source")] if self.paper_data.get("source") else [])
        if sources:
            src_badge = QLabel(f"Sources: {' + '.join(sources)}")
            src_badge.setObjectName("SourceBadge")
            badge_row.addWidget(src_badge)

        oa_status = self.paper_data.get("open_access_status") or ("Open Access" if self.paper_data.get("open_access_url") else "Publisher Access Required")
        if "open access" in oa_status.lower() or "free" in oa_status.lower():
            oa_lbl = QLabel(f"● {oa_status}")
            oa_lbl.setObjectName("OABadge")
            badge_row.addWidget(oa_lbl)
        else:
            pay_lbl = QLabel(f"● {oa_status}")
            pay_lbl.setObjectName("PaywallBadge")
            badge_row.addWidget(pay_lbl)

        badge_row.addStretch()
        layout.addLayout(badge_row)

        sep = QFrame()
        sep.setObjectName("Separator")
        layout.addWidget(sep)

        # ── Multi-Tab Navigation ──
        tabs = QTabWidget()

        # Tab 1: Overview
        tabs.addTab(self._build_overview_tab(), "Overview")

        # Tab 2: Complete Bibliographic Metadata
        tabs.addTab(self._build_bibliographic_tab(), "Bibliographic")

        # Tab 3: Citation Generation
        tabs.addTab(self._build_citation_tab(), "Citation")

        # Tab 4: Relationships & Citation Graph
        tabs.addTab(self._build_relationships_tab(), "Relationships")

        # Tab 5: Sources & Provenance
        tabs.addTab(self._build_provenance_tab(), "Sources & Provenance")

        # Tab 6: Reading & Access
        tabs.addTab(self._build_reading_tab(), "Reading & Access")

        layout.addWidget(tabs, 1)

        # ── Bottom Action Bar ──
        bottom_bar = QHBoxLayout()
        bottom_bar.setSpacing(10)

        if doi:
            doi_btn = QPushButton("Open DOI")
            doi_btn.clicked.connect(self._open_doi)
            bottom_bar.addWidget(doi_btn)

        src_url = self.paper_data.get("source_url") or self.paper_data.get("open_access_url")
        if src_url:
            src_btn = QPushButton("Open Web Source")
            src_btn.clicked.connect(lambda: webbrowser.open(src_url))
            bottom_bar.addWidget(src_btn)

        self.save_library_btn = QPushButton("Save to Library")
        self.save_library_btn.setObjectName("PrimaryButton")
        self.save_library_btn.clicked.connect(self._save_to_library)
        self._update_save_button_state()
        bottom_bar.addWidget(self.save_library_btn)

        bottom_bar.addStretch()

        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        bottom_bar.addWidget(close_btn)

        layout.addLayout(bottom_bar)

        # Start asynchronous relationship loading
        self._load_relationships()

    def _build_overview_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        tldr = self.paper_data.get("tldr")
        if tldr:
            tldr_box = QFrame()
            tldr_box.setObjectName("PanelFlat")
            tldr_box.setStyleSheet("QFrame#PanelFlat { background: #FFFBEB; border: 1.5px solid #D97706; border-radius: 6px; }")
            t_layout = QVBoxLayout(tldr_box)
            t_layout.setContentsMargins(14, 10, 14, 10)
            t_head = QLabel("★ Key Takeaway (TLDR)")
            t_head.setStyleSheet("font-weight: 700; color: #78350F; font-size: 10.5pt;")
            t_layout.addWidget(t_head)
            t_txt = QLabel(tldr)
            t_txt.setStyleSheet("color: #451A03; font-size: 9.5pt; line-height: 1.45;")
            t_txt.setWordWrap(True)
            t_txt.setTextInteractionFlags(Qt.TextSelectableByMouse)
            t_layout.addWidget(t_txt)
            layout.addWidget(tldr_box)

        # Abstract Container Card
        abstract_box = QFrame()
        abstract_box.setObjectName("AbstractContainer")
        ab_layout = QVBoxLayout(abstract_box)
        ab_layout.setContentsMargins(18, 14, 18, 14)
        ab_layout.setSpacing(10)

        ab_header = QLabel("Abstract")
        ab_header.setStyleSheet("font-size: 10.5pt; font-weight: 700; color: #0F172A;")
        ab_layout.addWidget(ab_header)

        abstract_text = QTextEdit()
        abstract_text.setReadOnly(True)
        abstract_text.setStyleSheet("""
            QTextEdit {
                border: none;
                background: transparent;
                font-size: 10pt;
                line-height: 1.6;
                color: #1E293B;
                padding: 0px;
            }
        """)
        abstract = self.paper_data.get("abstract", "")
        abstract_text.setPlainText(abstract if abstract else "No abstract provided for this paper record.")
        ab_layout.addWidget(abstract_text, 1)

        layout.addWidget(abstract_box, 1)

        # Topics / Keywords as clean pills
        concepts = self.paper_data.get("concepts", [])
        if concepts:
            if isinstance(concepts, str):
                c_list = [c.strip() for c in concepts.split(",") if c.strip()]
            else:
                c_list = [c.strip() for c in concepts if c.strip()]
            if c_list:
                topics_box = QFrame()
                t_pills_layout = QHBoxLayout(topics_box)
                t_pills_layout.setContentsMargins(0, 4, 0, 4)
                t_pills_layout.setSpacing(6)

                t_lbl = QLabel("Keywords:")
                t_lbl.setStyleSheet("font-size: 8.5pt; font-weight: 700; color: #64748B;")
                t_pills_layout.addWidget(t_lbl)

                for tag in c_list[:7]:
                    tag_lbl = QLabel(tag)
                    tag_lbl.setObjectName("TopicPill")
                    t_pills_layout.addWidget(tag_lbl)
                t_pills_layout.addStretch()
                layout.addWidget(topics_box)

        return widget


    def _build_bibliographic_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(8)

        desc = QLabel("Complete scholarly bibliographic metadata collected and normalized across configured sources.")
        desc.setObjectName("SmallLabel")
        layout.addWidget(desc)

        table = QTableWidget()
        table.setColumnCount(2)
        table.setHorizontalHeaderLabels(["Field", "Value"])
        table.horizontalHeader().setStretchLastSection(True)
        table.verticalHeader().setVisible(False)
        table.setAlternatingRowColors(True)

        fields = [
            ("Title", self.paper_data.get("title")),
            ("Subtitle", self.paper_data.get("subtitle")),
            ("Authors", ", ".join(self.paper_data.get("authors", []))),
            ("Author Affiliations", " | ".join(self.paper_data.get("author_affiliations", []))),
            ("Publication Year", self.paper_data.get("year")),
            ("Publication Date", self.paper_data.get("publication_date")),
            ("Journal / Venue", self.paper_data.get("journal")),
            ("Publisher", self.paper_data.get("publisher")),
            ("Volume", self.paper_data.get("volume")),
            ("Issue / Number", self.paper_data.get("issue")),
            ("Pages", self.paper_data.get("pages")),
            ("Article Number", self.paper_data.get("article_number")),
            ("Canonical DOI", self.paper_data.get("canonical_doi") or self.paper_data.get("doi")),
            ("ISSN", self.paper_data.get("issn")),
            ("ISBN", self.paper_data.get("isbn")),
            ("Citations Count", self.paper_data.get("cited_by_count")),
            ("References Count", self.paper_data.get("reference_count")),
            ("Open Access Status", self.paper_data.get("open_access_status")),
            ("Open Access Source Type", self.paper_data.get("open_access_source_type")),
            ("OpenAlex ID", self.paper_data.get("openalex_id")),
            ("Semantic Scholar ID", self.paper_data.get("semantic_scholar_id")),
            ("ArXiv ID", self.paper_data.get("arxiv_id")),
            ("PubMed ID", self.paper_data.get("pubmed_id")),
        ]

        table.setRowCount(len(fields))
        for row, (label, val) in enumerate(fields):
            display_val = str(val).strip() if val is not None and str(val).strip() else "Not available"
            item_lbl = QTableWidgetItem(label)
            item_lbl.setFlags(item_lbl.flags() & ~Qt.ItemIsEditable)
            item_val = QTableWidgetItem(display_val)
            item_val.setFlags(item_val.flags() & ~Qt.ItemIsEditable)
            if display_val == "Not available":
                item_val.setForeground(Qt.gray)
            table.setItem(row, 0, item_lbl)
            table.setItem(row, 1, item_val)

        table.setColumnWidth(0, 180)
        layout.addWidget(table, 1)
        return widget

    def _build_citation_tab(self) -> QWidget:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        container = QWidget()
        layout = QVBoxLayout(container)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(14)

        # Completeness notification
        validation = CitationFormatter.validate_citation_completeness(self.paper_data)
        val_box = QFrame()
        val_box.setObjectName("PanelFlat")
        v_layout = QHBoxLayout(val_box)
        v_layout.setContentsMargins(12, 8, 12, 8)
        val_lbl = QLabel(validation["notice"])
        val_lbl.setObjectName("SmallLabel")
        if not validation["is_complete"]:
            val_lbl.setStyleSheet("color: #B45309; font-weight: 500;")
        else:
            val_lbl.setStyleSheet("color: #065F46; font-weight: 500;")
        v_layout.addWidget(val_lbl)
        v_layout.addStretch()

        doi = self.paper_data.get("canonical_doi") or self.paper_data.get("doi", "")
        if doi:
            copy_doi_btn = QPushButton("Copy DOI")
            copy_doi_btn.clicked.connect(lambda: self._copy_to_clipboard(doi, "DOI copied to clipboard."))
            v_layout.addWidget(copy_doi_btn)

        layout.addWidget(val_box)

        # 1. APA
        apa_text = CitationFormatter.format_apa(self.paper_data)
        layout.addWidget(self._create_citation_section("APA 7th Edition", apa_text))

        # 2. MLA
        mla_text = CitationFormatter.format_mla(self.paper_data)
        layout.addWidget(self._create_citation_section("MLA 9th Edition", mla_text))

        # 3. Chicago
        chicago_text = CitationFormatter.format_chicago(self.paper_data)
        layout.addWidget(self._create_citation_section("Chicago 17th Edition (Author-Date)", chicago_text))

        # 4. BibTeX
        bibtex_text = CitationFormatter.format_bibtex(self.paper_data)
        layout.addWidget(self._create_citation_section("BibTeX", bibtex_text, is_monospace=True))

        layout.addStretch()
        scroll.setWidget(container)
        return scroll

    def _create_citation_section(self, label: str, text: str, is_monospace: bool = False) -> QFrame:
        frame = QFrame()
        frame.setObjectName("Panel")
        frame.setStyleSheet("QFrame#Panel { background: #FFFFFF; border: 1.5px solid #0F172A; border-radius: 8px; }")
        v_layout = QVBoxLayout(frame)
        v_layout.setContentsMargins(16, 14, 16, 14)
        v_layout.setSpacing(8)

        header_row = QHBoxLayout()
        h_label = QLabel(label)
        h_label.setObjectName("SectionTitle")
        header_row.addWidget(h_label)
        header_row.addStretch()

        copy_btn = QPushButton(f"Copy {label.split()[0]}")
        copy_btn.setObjectName("GoldButton")
        copy_btn.clicked.connect(lambda: self._copy_to_clipboard(text, f"{label} citation copied."))
        header_row.addWidget(copy_btn)
        v_layout.addLayout(header_row)

        if is_monospace:
            txt_edit = QTextEdit()
            txt_edit.setPlainText(text)
            txt_edit.setReadOnly(True)
            txt_edit.setMinimumHeight(130)
            txt_edit.setStyleSheet("font-family: Consolas, monospace; font-size: 9pt; background: #0F172A; color: #F8FAFC; border: 1.5px solid #0F172A; border-radius: 6px;")
            v_layout.addWidget(txt_edit)
        else:
            txt_label = QLabel(text)
            txt_label.setObjectName("BodyText")
            txt_label.setWordWrap(True)
            txt_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            v_layout.addWidget(txt_label)

        return frame

    def _build_relationships_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        header_lbl = QLabel("Scholarly citation network & related works derived from Semantic Scholar and OpenAlex.")
        header_lbl.setObjectName("SmallLabel")
        layout.addWidget(header_lbl)

        self.rel_scroll = QScrollArea()
        self.rel_scroll.setWidgetResizable(True)
        self.rel_scroll.setFrameShape(QFrame.NoFrame)
        self.rel_widget = QWidget()
        self.rel_container = QVBoxLayout(self.rel_widget)
        self.rel_container.setSpacing(10)
        self.rel_loading = QLabel("Loading references, citations, and related papers...")
        self.rel_loading.setObjectName("SmallLabel")
        self.rel_container.addWidget(self.rel_loading)
        self.rel_container.addStretch()
        self.rel_scroll.setWidget(self.rel_widget)
        layout.addWidget(self.rel_scroll, 1)

        return widget

    def _build_provenance_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        head = QLabel("Metadata Field Provenance & Audit Trail")
        head.setObjectName("SectionTitle")
        layout.addWidget(head)

        sub = QLabel("Trace exactly which scholarly provider (OpenAlex, Crossref, Semantic Scholar) supplied each metadata field.")
        sub.setObjectName("SmallLabel")
        layout.addWidget(sub)

        table = QTableWidget()
        table.setColumnCount(4)
        table.setHorizontalHeaderLabels(["Field", "Value Preview", "Source Provider", "Confidence"])
        table.horizontalHeader().setStretchLastSection(True)
        table.verticalHeader().setVisible(False)
        table.setAlternatingRowColors(True)

        prov = self.paper_data.get("field_provenance") or {}
        rows = []
        for field_name, info in prov.items():
            val = self.paper_data.get(field_name, "")
            val_str = str(val)[:60] + ("..." if len(str(val)) > 60 else "") if val else "Not available"
            src = info.get("source", self.paper_data.get("source", "Scholarly Provider"))
            conf = info.get("confidence", "High")
            rows.append((field_name.capitalize(), val_str, src, conf))

        # Add fallback rows if prov dict empty
        if not rows:
            for f in ["Title", "Authors", "Year", "DOI", "Journal", "Citations"]:
                val = self.paper_data.get(f.lower(), "")
                val_str = str(val)[:60] + ("..." if len(str(val)) > 60 else "") if val else "Not available"
                rows.append((f, val_str, self.paper_data.get("source", "API"), "High" if val else "Low"))

        table.setRowCount(len(rows))
        for r_idx, (f, v, s, c) in enumerate(rows):
            f_item = QTableWidgetItem(f)
            v_item = QTableWidgetItem(v)
            s_item = QTableWidgetItem(s)
            c_item = QTableWidgetItem(c)
            for item in (f_item, v_item, s_item, c_item):
                item.setFlags(item.flags() & ~Qt.ItemIsEditable)
            table.setItem(r_idx, 0, f_item)
            table.setItem(r_idx, 1, v_item)
            table.setItem(r_idx, 2, s_item)
            table.setItem(r_idx, 3, c_item)

        table.setColumnWidth(0, 110)
        table.setColumnWidth(1, 260)
        table.setColumnWidth(2, 160)
        layout.addWidget(table, 1)

        return widget

    def _build_reading_tab(self) -> QWidget:
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        head = QLabel("Reading & Full-Text Access")
        head.setObjectName("SectionTitle")
        layout.addWidget(head)

        oa_url = self.paper_data.get("open_access_url")
        oa_source = self.paper_data.get("open_access_source_type") or "Open Access Repository"
        oa_status = self.paper_data.get("open_access_status") or ("Open Access" if oa_url else "Publisher Access Required")

        status_box = QFrame()
        status_box.setObjectName("Panel")
        status_box.setStyleSheet("QFrame#Panel { background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 8px; }")
        s_layout = QVBoxLayout(status_box)
        s_layout.setContentsMargins(18, 16, 18, 16)
        s_layout.setSpacing(10)

        status_title = QLabel(f"Access Status: {oa_status}")
        status_title.setObjectName("SectionTitle")
        s_layout.addWidget(status_title)

        if oa_url:
            status_desc = QLabel(
                f"A legitimate, freely accessible full-text version of this paper has been detected.\n"
                f"Source: {oa_source}\nURL: {oa_url}"
            )
            status_desc.setObjectName("BodyText")
            status_desc.setWordWrap(True)
            status_desc.setTextInteractionFlags(Qt.TextSelectableByMouse)
            s_layout.addWidget(status_desc)

            read_btn = QPushButton("Read Paper (Open Full Text)")
            read_btn.setObjectName("PrimaryButton")
            read_btn.clicked.connect(self._read_paper)
            s_layout.addWidget(read_btn)
        else:
            paywall_desc = QLabel(
                "Full text is not freely available in open access repositories.\n\n"
                "Access may require a publisher subscription, institutional login, or purchase.\n"
                "You can inspect the publisher page or direct DOI below without bypassing access controls."
            )
            paywall_desc.setObjectName("BodyText")
            paywall_desc.setWordWrap(True)
            s_layout.addWidget(paywall_desc)

            open_pub_btn = QPushButton("Open Publisher / DOI")
            open_pub_btn.clicked.connect(self._open_doi)
            s_layout.addWidget(open_pub_btn)

        layout.addWidget(status_box)
        layout.addStretch()
        return widget

    def _load_relationships(self) -> None:
        doi = self.paper_data.get("canonical_doi") or self.paper_data.get("doi", "")
        title = self.paper_data.get("title", "")
        ext_id = self.paper_data.get("external_id") or self.paper_data.get("semantic_scholar_id", "")

        self._thread = QThread(self)
        self._rel_loader = _RelationshipLoader(self.research_service, doi, title, ext_id)
        self._rel_loader.moveToThread(self._thread)
        self._thread.started.connect(self._rel_loader.run)
        self._rel_loader.loaded.connect(self._on_relationships_loaded)
        self._rel_loader.error.connect(self._on_relationships_error)
        self._rel_loader.finished.connect(self._thread.quit)
        self._rel_loader.finished.connect(self._rel_loader.deleteLater)
        self._thread.finished.connect(self._thread.deleteLater)
        self._thread.start()

    def _on_relationships_loaded(self, items: list[dict[str, Any]]) -> None:
        self.rel_loading.setVisible(False)
        if not items:
            no_rel = QLabel("No direct citation/reference graph links returned from scholarly providers for this record.")
            no_rel.setObjectName("SmallLabel")
            self.rel_container.insertWidget(0, no_rel)
            return

        for item in items:
            card = QFrame()
            card.setObjectName("Panel")
            card.setStyleSheet("""
                QFrame#Panel {
                    background: #FFFFFF;
                    border: 1.5px solid #0F172A;
                    border-radius: 8px;
                }
                QFrame#Panel:hover {
                    border: 2px solid #D97706;
                    background: #FFFDF7;
                }
            """)
            c_layout = QVBoxLayout(card)
            c_layout.setContentsMargins(14, 12, 14, 12)
            c_layout.setSpacing(5)

            t_label = QLabel(item.get("title", "Untitled"))
            t_label.setObjectName("SectionTitle")
            t_label.setWordWrap(True)
            c_layout.addWidget(t_label)

            m_parts = []
            authors = item.get("authors") or []
            if authors:
                m_parts.append(", ".join(authors[:3]))
            if item.get("year"):
                m_parts.append(str(item["year"]))
            if item.get("venue"):
                m_parts.append(item["venue"])
            if item.get("relationship"):
                m_parts.append(f"[{item['relationship']}]")
            if item.get("citation_count"):
                m_parts.append(f"Citations: {item['citation_count']}")

            m_label = QLabel("  ·  ".join(m_parts))
            m_label.setObjectName("SmallLabel")
            c_layout.addWidget(m_label)

            # Actions on relation item
            btn_row = QHBoxLayout()
            btn_row.setSpacing(8)

            inspect_btn = QPushButton("Inspect Details")
            inspect_btn.setObjectName("GoldButton")
            inspect_btn.clicked.connect(lambda _, it=item: self._inspect_relation_item(it))
            btn_row.addWidget(inspect_btn)

            rel_doi = item.get("doi")
            if rel_doi:
                open_doi_btn = QPushButton("Open DOI")
                open_doi_btn.clicked.connect(lambda _, d=rel_doi: webbrowser.open(f"https://doi.org/{d}"))
                btn_row.addWidget(open_doi_btn)

            btn_row.addStretch()
            c_layout.addLayout(btn_row)

            self.rel_container.insertWidget(self.rel_container.count() - 1, card)

    def _on_relationships_error(self, err: str) -> None:
        self.rel_loading.setText("Related literature network unavailable for this record.")


    def _inspect_relation_item(self, item: dict[str, Any]) -> None:
        """Open detailed dialog for related paper."""
        doi = item.get("doi", "")
        title = item.get("title", "")
        if doi:
            resolved = self.research_service.resolve_doi(doi)
            if resolved:
                d = PaperDetailsDialog(resolved[0], self.research_service, self.parentWidget())
                d.exec()
                return

        # Fallback to dict
        d = PaperDetailsDialog(item, self.research_service, self.parentWidget())
        d.exec()

    def _open_doi(self) -> None:
        doi = self.paper_data.get("canonical_doi") or self.paper_data.get("doi", "")
        if doi:
            TrailService.record("doi_opened", self.paper_data.get("title", ""), detail=doi)
            webbrowser.open(f"https://doi.org/{doi}")

    def _read_paper(self) -> None:
        url = self.paper_data.get("open_access_url") or self.paper_data.get("doi_url") or ""
        if url:
            TrailService.record("read", self.paper_data.get("title", ""), detail=url)
            webbrowser.open(url)

    def _save_to_library(self) -> None:
        result = self.paper_data
        doc_id = str(uuid.uuid4())
        doi = result.get("canonical_doi") or result.get("doi", "")
        fingerprint = f"discover_{doi or result.get('external_id') or doc_id}"

        with session_scope() as session:
            repo = DocumentRepository(session)
            if doi and repo.get_by_doi(doi):
                QMessageBox.information(self, "Already in Library", f"This paper (DOI: {doi}) is already saved in your library.")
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
            self.paper_saved.emit()
            self._update_save_button_state()
            QMessageBox.information(self, "Paper Saved", f"'{result.get('title')}' has been added to your Research Library.")
        except Exception as exc:
            logger.exception("Failed to save paper to library")
            QMessageBox.warning(self, "Save Failed", f"Could not save paper: {exc}")

    def _update_save_button_state(self) -> None:
        doi = self.paper_data.get("canonical_doi") or self.paper_data.get("doi", "")
        if not doi:
            return
        try:
            with session_scope() as session:
                repo = DocumentRepository(session)
                if repo.get_by_doi(doi):
                    self.save_library_btn.setText("✓ In Library")
                    self.save_library_btn.setEnabled(False)
        except Exception:
            pass

    def _copy_to_clipboard(self, text: str, notice: str) -> None:
        QApplication.clipboard().setText(text)
        QMessageBox.information(self, "Copied", notice)

