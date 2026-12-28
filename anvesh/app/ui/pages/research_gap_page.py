"""
Phase 6 — Research Gap Analyzer & Academic Writing Workspace Page.

Persistent, bibliography-driven research workspace integrating:
1. Project Overview & Workflow Stepper
2. Manuscript & Research Inputs
3. References & Resolution Studio
4. Evolutionary Research Timeline
5. Structured Evidence Matrix
6. Academic Literature Review Studio
7. Grounded Research Gap Analysis
8. Sources & Atomic Evidence Viewer
9. Drafts & Multi-Format Academic Exports (LaTeX, Word, PDF, Markdown, CSV, JSON)
"""
from __future__ import annotations

import json
import logging
import os
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from anvesh.app.config.settings import Settings
from anvesh.app.database.session import session_scope
from anvesh.app.models.project_models import (
    LiteratureReviewDraft,
    PaperEvidenceItem,
    ProjectReference,
    ResearchGapRecord,
    ResearchProject,
    ResearchTimelineNode,
)
from anvesh.app.repositories.project_repository import ProjectRepository
from anvesh.app.services.ai.openrouter_client import OpenRouterClient
from anvesh.app.services.research.academic_export_service import AcademicExportService
from anvesh.app.services.research.bibtex_parser import BibTeXParserService
from anvesh.app.services.research.evidence_service import EvidenceService
from anvesh.app.services.research.field_evolution_service import FieldEvolutionService
from anvesh.app.services.research.literature_review_generator import LiteratureReviewGenerator
from anvesh.app.services.research.reference_resolution_service import ReferenceResolutionService
from anvesh.app.services.research.research_gap_engine import ResearchGapEngine
from anvesh.app.ui.styles.icons import get_icon
from anvesh.app.ui.workspace.workspace_tab import WorkspaceTab

logger = logging.getLogger(__name__)


# ── Background Worker Thread ─────────────────────────────────────────────

class TaskWorker(QThread):
    finished_signal = Signal(object)
    error_signal = Signal(str)

    def __init__(self, fn, *args, **kwargs):
        super().__init__()
        self.fn = fn
        self.args = args
        self.kwargs = kwargs

    def run(self):
        try:
            res = self.fn(*self.args, **self.kwargs)
            self.finished_signal.emit(res)
        except Exception as e:
            logger.exception("TaskWorker error")
            self.error_signal.emit(str(e))


# ── Main Workspace Page ──────────────────────────────────────────────────

class ResearchGapPage(WorkspaceTab):
    """
    Project-based, bibliography-driven research analysis and academic writing workspace.
    """

    def __init__(
        self,
        tab_id: str = "research_gap_tab",
        title: str = "Research Workspace",
        icon_name: str = "overview",
        parent: Optional[QWidget] = None,
        settings: Optional[Settings] = None,
    ):
        super().__init__(tab_id, title, icon_name)
        if settings is not None:
            self.settings = settings
        else:
            try:
                self.settings = Settings.load()
            except Exception:
                self.settings = None
        self.repo = ProjectRepository(session_scope)


        # AI Client if configured
        self.ai_client: Optional[OpenRouterClient] = None
        if self.settings and getattr(self.settings, "openrouter_api_key", None):
            self.ai_client = OpenRouterClient(
                api_key=self.settings.openrouter_api_key,
                primary_model=getattr(self.settings, "openrouter_primary_model", "anthropic/claude-3.5-sonnet"),
            )


        # Services
        self.bib_parser = BibTeXParserService()
        self.res_service = ReferenceResolutionService(self.repo, self.settings)
        self.evidence_service = EvidenceService(self.repo, self.ai_client)
        self.evolution_service = FieldEvolutionService(self.repo, self.ai_client)
        self.gap_engine = ResearchGapEngine(self.repo, self.ai_client)
        self.review_generator = LiteratureReviewGenerator(self.repo, self.ai_client)
        self.export_service = AcademicExportService(self.repo)

        self.current_project_id: Optional[str] = None
        self._worker: Optional[TaskWorker] = None

        self._build_ui()
        self._load_projects()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 12, 16, 16)
        layout.setSpacing(12)

        # Top Bar: Project Switcher & Actions
        header_frame = QFrame()
        header_frame.setObjectName("ProjectHeaderFrame")
        header_frame.setStyleSheet("""
            QFrame#ProjectHeaderFrame {
                background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #FFFFFF, stop:0.85 #F8FAFC, stop:1 #F1F5F9);
                border: 1px solid #CBD5E1;
                border-radius: 10px;
                padding: 10px;
            }
        """)
        h_layout = QHBoxLayout(header_frame)
        h_layout.setContentsMargins(14, 10, 14, 10)
        h_layout.setSpacing(14)

        lbl_proj = QLabel("RESEARCH PROJECT:")
        lbl_proj.setStyleSheet("font-size: 8.5pt; font-weight: 700; color: #475569; letter-spacing: 0.5px;")
        h_layout.addWidget(lbl_proj)

        self.project_combo = QComboBox()
        self.project_combo.setMinimumWidth(340)
        self.project_combo.currentIndexChanged.connect(self._on_project_selected)
        h_layout.addWidget(self.project_combo)

        btn_new_proj = QPushButton("+ New Project")
        btn_new_proj.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #FFFFFF, stop:1 #F1F5F9);
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                font-weight: 600;
                padding: 6px 14px;
            }
            QPushButton:hover {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #F8FAFC, stop:1 #E2E8F0);
                border-color: #94A3B8;
            }
        """)
        btn_new_proj.clicked.connect(self._create_new_project_dialog)
        h_layout.addWidget(btn_new_proj)

        h_layout.addStretch()

        # KPI Summary Chips
        self.kpi_coverage = QLabel("Coverage: 0 Refs | 0% Resolved | 0 Analyzed")
        self.kpi_coverage.setStyleSheet("""
            font-size: 9pt;
            font-weight: 600;
            color: #1E293B;
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #F8FAFC, stop:1 #EEF2F6);
            border: 1px solid #CBD5E1;
            padding: 5px 12px;
            border-radius: 6px;
        """)
        h_layout.addWidget(self.kpi_coverage)

        layout.addWidget(header_frame)

        # Main Workspace: Left Sub-navigation Rail + Stacked Area
        main_splitter = QSplitter(Qt.Horizontal)

        # Sub-Navigation Rail
        nav_frame = QFrame()
        nav_frame.setFixedWidth(220)
        nav_frame.setStyleSheet("""
            QFrame {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #F8FAFC, stop:1 #F1F5F9);
                border: 1px solid #E2E8F0;
                border-radius: 10px;
            }
        """)
        nav_layout = QVBoxLayout(nav_frame)
        nav_layout.setContentsMargins(8, 14, 8, 14)
        nav_layout.setSpacing(5)

        nav_title = QLabel("WORKSPACE VIEWS")
        nav_title.setStyleSheet("font-size: 8pt; font-weight: 700; color: #94A3B8; padding-left: 10px; letter-spacing: 1px;")
        nav_layout.addWidget(nav_title)

        self.nav_buttons = []
        views = [
            ("1. Project Overview", 0),
            ("2. Manuscript Inputs", 1),
            ("3. References & Resolve", 2),
            ("4. Research Timeline", 3),
            ("5. Evidence Matrix", 4),
            ("6. Literature Review", 5),
            ("7. Research Gap Analysis", 6),
            ("8. Sources & Evidence", 7),
            ("9. Drafts & Exports", 8),
        ]

        for label, idx in views:
            btn = QPushButton(label)
            btn.setCheckable(True)
            btn.setStyleSheet("""
                QPushButton {
                    text-align: left;
                    padding: 9px 12px;
                    border: 1px solid transparent;
                    border-radius: 6px;
                    font-size: 9pt;
                    font-weight: 500;
                    color: #334155;
                    background: transparent;
                }
                QPushButton:hover {
                    background: #EDF2F7;
                    border: 1px solid #CBD5E1;
                }
                QPushButton:checked {
                    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0F172A, stop:1 #1E293B);
                    color: #FFFFFF;
                    font-weight: 600;
                    border-left: 3.5px solid #C9A227;
                    border-radius: 6px;
                }
            """)

            btn.clicked.connect(lambda checked, i=idx: self._switch_view(i))
            nav_layout.addWidget(btn)
            self.nav_buttons.append(btn)

        nav_layout.addStretch()

        # Progress / Status
        self.progress_bar = QProgressBar()
        self.progress_bar.setFixedHeight(8)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setVisible(False)
        nav_layout.addWidget(self.progress_bar)

        self.lbl_status = QLabel("Ready")
        self.lbl_status.setStyleSheet("font-size: 8pt; color: #64748B; padding-left: 4px;")
        nav_layout.addWidget(self.lbl_status)

        main_splitter.addWidget(nav_frame)

        # Stacked Views
        self.stacked = QStackedWidget()
        self.stacked.addWidget(self._build_overview_view())      # 0
        self.stacked.addWidget(self._build_inputs_view())        # 1
        self.stacked.addWidget(self._build_references_view())    # 2
        self.stacked.addWidget(self._build_timeline_view())      # 3
        self.stacked.addWidget(self._build_matrix_view())        # 4
        self.stacked.addWidget(self._build_review_view())        # 5
        self.stacked.addWidget(self._build_gap_view())           # 6
        self.stacked.addWidget(self._build_evidence_view())      # 7
        self.stacked.addWidget(self._build_exports_view())       # 8

        main_splitter.addWidget(self.stacked)
        main_splitter.setStretchFactor(1, 1)

        layout.addWidget(main_splitter, 1)

        # Default select View 0
        self._switch_view(0)

    def _switch_view(self, index: int):
        self.stacked.setCurrentIndex(index)
        for i, btn in enumerate(self.nav_buttons):
            btn.setChecked(i == index)
        # Refresh current view data
        self._refresh_current_view(index)

    # ── View 0: Project Overview ─────────────────────────────────────────

    def _build_overview_view(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 8, 16, 8)
        lay.setSpacing(16)

        header = QLabel("Project Overview & Workspace Workflow")
        header.setStyleSheet("font-size: 15pt; font-weight: 700; color: #0F172A;")
        lay.addWidget(header)

        self.ov_topic_label = QLabel("Topic: Select or create a project")
        self.ov_topic_label.setStyleSheet("font-size: 10.5pt; color: #334155;")
        lay.addWidget(self.ov_topic_label)

        # Workflow Stepper Box
        stepper_box = QFrame()
        stepper_box.setStyleSheet("""
            background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #FFFFFF, stop:1 #F8FAFC);
            border: 1px solid #E2E8F0;
            border-top: 3.5px solid #0F172A;
            border-radius: 8px;
            padding: 16px;
        """)
        step_lay = QVBoxLayout(stepper_box)


        lbl_s = QLabel("ACADEMIC WRITING PIPELINE STATUS")
        lbl_s.setStyleSheet("font-size: 8.5pt; font-weight: 700; color: #64748B; letter-spacing: 0.5px;")
        step_lay.addWidget(lbl_s)

        self.step_labels = [
            QLabel("✓ 1. Project Created & Scoped"),
            QLabel("○ 2. Manuscript Inputs (Objectives & Method)"),
            QLabel("○ 3. Bibliography Ingestion & Reference Resolution"),
            QLabel("○ 4. Evidence Extraction & Full-Text Analysis"),
            QLabel("○ 5. Field Evolution Timeline Construction"),
            QLabel("○ 6. Research Evidence Matrix"),
            QLabel("○ 7. Grounded Literature Review Drafting"),
            QLabel("○ 8. Research Gap & Counterevidence Verification"),
            QLabel("○ 9. LaTeX / Word Manuscript Export"),
        ]
        for sl in self.step_labels:
            sl.setStyleSheet("font-size: 9.5pt; color: #475569; padding: 3px 0;")
            step_lay.addWidget(sl)

        lay.addWidget(stepper_box)
        lay.addStretch()
        return w

    # ── View 1: Manuscript & Research Inputs ─────────────────────────────

    def _build_inputs_view(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 8, 16, 8)
        lay.setSpacing(12)

        header = QLabel("Manuscript & Proposed Study Inputs")
        header.setStyleSheet("font-size: 15pt; font-weight: 700; color: #0F172A;")
        lay.addWidget(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        container = QWidget()
        c_lay = QVBoxLayout(container)
        c_lay.setSpacing(12)

        c_lay.addWidget(QLabel("Study Title:"))
        self.inp_title = QLineEdit()
        c_lay.addWidget(self.inp_title)

        c_lay.addWidget(QLabel("Research Objectives:"))
        self.inp_objectives = QTextEdit()
        self.inp_objectives.setFixedHeight(75)
        c_lay.addWidget(self.inp_objectives)

        c_lay.addWidget(QLabel("Proposed Methodology:"))
        self.inp_method = QTextEdit()
        self.inp_method.setFixedHeight(85)
        c_lay.addWidget(self.inp_method)

        c_lay.addWidget(QLabel("Expected Contributions:"))
        self.inp_contributions = QTextEdit()
        self.inp_contributions.setFixedHeight(75)
        c_lay.addWidget(self.inp_contributions)

        c_lay.addWidget(QLabel("Abstract Draft (Optional):"))
        self.inp_abstract = QTextEdit()
        self.inp_abstract.setFixedHeight(90)
        c_lay.addWidget(self.inp_abstract)

        btn_save = QPushButton("Save Manuscript Inputs")
        btn_save.setStyleSheet("background: #0F172A; color: white; font-weight: 600; padding: 8px 16px; border-radius: 6px;")
        btn_save.clicked.connect(self._save_inputs)
        c_lay.addWidget(btn_save)

        scroll.setWidget(container)
        lay.addWidget(scroll)
        return w

    # ── View 2: References & Resolution ──────────────────────────────────

    def _build_references_view(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 8, 16, 8)
        lay.setSpacing(10)

        # Toolbar
        t_bar = QHBoxLayout()
        t_bar.setSpacing(10)

        btn_import = QPushButton("Import Bibliography (.bib / .ris / DOIs)")
        btn_import.setStyleSheet("background: #0F172A; color: white; font-weight: 600; padding: 6px 14px; border-radius: 6px;")
        btn_import.clicked.connect(self._import_bibliography_dialog)
        t_bar.addWidget(btn_import)

        btn_resolve = QPushButton("Resolve All References")
        btn_resolve.setStyleSheet("background: #2563EB; color: white; font-weight: 600; padding: 6px 14px; border-radius: 6px;")
        btn_resolve.clicked.connect(self._run_reference_resolution)
        t_bar.addWidget(btn_resolve)

        btn_extract = QPushButton("Extract Evidence from Resolved Papers")
        btn_extract.setStyleSheet("background: #059669; color: white; font-weight: 600; padding: 6px 14px; border-radius: 6px;")
        btn_extract.clicked.connect(self._run_evidence_extraction)
        t_bar.addWidget(btn_extract)

        t_bar.addStretch()
        lay.addLayout(t_bar)

        # References Table
        self.refs_table = QTableWidget(0, 7)
        self.refs_table.setHorizontalHeaderLabels([
            "Citation Key", "Title", "Authors", "Year", "Resolution Status", "Full Text", "Analysis"
        ])
        self.refs_table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.refs_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        lay.addWidget(self.refs_table)

        return w

    # ── View 3: Research Timeline ────────────────────────────────────────

    def _build_timeline_view(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 8, 16, 8)
        lay.setSpacing(10)

        t_bar = QHBoxLayout()
        header = QLabel("Evolutionary Field Timeline (Verified Milestones)")
        header.setStyleSheet("font-size: 13pt; font-weight: 700; color: #0F172A;")
        t_bar.addWidget(header)
        t_bar.addStretch()

        btn_gen = QPushButton("Reconstruct Field Evolution")
        btn_gen.setStyleSheet("background: #0F172A; color: white; font-weight: 600; padding: 6px 14px; border-radius: 6px;")
        btn_gen.clicked.connect(self._run_timeline_generation)
        t_bar.addWidget(btn_gen)
        lay.addLayout(t_bar)

        self.timeline_scroll = QScrollArea()
        self.timeline_scroll.setWidgetResizable(True)
        self.timeline_container = QWidget()
        self.timeline_layout = QVBoxLayout(self.timeline_container)
        self.timeline_layout.setSpacing(12)
        self.timeline_scroll.setWidget(self.timeline_container)
        lay.addWidget(self.timeline_scroll)

        return w

    # ── View 4: Evidence Matrix ──────────────────────────────────────────

    def _build_matrix_view(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 8, 16, 8)
        lay.setSpacing(10)

        t_bar = QHBoxLayout()
        header = QLabel("Research Evidence Matrix")
        header.setStyleSheet("font-size: 13pt; font-weight: 700; color: #0F172A;")
        t_bar.addWidget(header)
        t_bar.addStretch()

        btn_build = QPushButton("Build / Refresh Matrix")
        btn_build.clicked.connect(self._refresh_matrix)
        t_bar.addWidget(btn_build)

        btn_csv = QPushButton("Export CSV Matrix")
        btn_csv.clicked.connect(self._export_matrix_csv)
        t_bar.addWidget(btn_csv)

        lay.addLayout(t_bar)

        self.matrix_table = QTableWidget(0, 8)
        self.matrix_table.setHorizontalHeaderLabels([
            "Key", "Title", "Year", "Coverage", "Methodology", "Datasets & Benchmarks", "Reported Findings", "Stated Limitations"
        ])
        self.matrix_table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.matrix_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        lay.addWidget(self.matrix_table)

        return w

    # ── View 5: Literature Review ────────────────────────────────────────

    def _build_review_view(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 8, 16, 8)
        lay.setSpacing(10)

        # Control Row
        t_bar = QHBoxLayout()
        t_bar.setSpacing(10)

        t_bar.addWidget(QLabel("Organization:"))
        self.combo_paradigm = QComboBox()
        self.combo_paradigm.addItems(["Thematic", "Chronological", "Methodological", "Dataset/Evaluation", "Comparative"])
        t_bar.addWidget(self.combo_paradigm)

        btn_generate = QPushButton("Generate Literature Review")
        btn_generate.setStyleSheet("background: #0F172A; color: white; font-weight: 600; padding: 6px 14px; border-radius: 6px;")
        btn_generate.clicked.connect(self._run_review_generation)
        t_bar.addWidget(btn_generate)

        btn_save_draft = QPushButton("Save Edited Draft")
        btn_save_draft.clicked.connect(self._save_review_draft)
        t_bar.addWidget(btn_save_draft)

        t_bar.addStretch()

        t_bar.addWidget(QLabel("Draft Version:"))
        self.combo_drafts = QComboBox()
        self.combo_drafts.currentIndexChanged.connect(self._on_draft_version_selected)
        t_bar.addWidget(self.combo_drafts)

        lay.addLayout(t_bar)

        # Editor Area
        splitter = QSplitter(Qt.Horizontal)

        # Raw Markdown Editor
        edit_box = QWidget()
        e_lay = QVBoxLayout(edit_box)
        e_lay.setContentsMargins(0, 0, 0, 0)
        e_lay.addWidget(QLabel("Draft Editor (Markdown):"))
        self.review_editor = QTextEdit()
        self.review_editor.textChanged.connect(self._on_review_text_changed)
        e_lay.addWidget(self.review_editor)
        splitter.addWidget(edit_box)

        # Formatted Preview
        prev_box = QWidget()
        p_lay = QVBoxLayout(prev_box)
        p_lay.setContentsMargins(0, 0, 0, 0)
        p_lay.addWidget(QLabel("Formatted Preview:"))
        self.review_preview = QTextBrowser()
        p_lay.addWidget(self.review_preview)
        splitter.addWidget(prev_box)

        lay.addWidget(splitter, 1)

        return w

    # ── View 6: Research Gap Analysis ────────────────────────────────────

    def _build_gap_view(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 8, 16, 8)
        lay.setSpacing(10)

        t_bar = QHBoxLayout()
        header = QLabel("Grounded Research Gap Analysis & Counterevidence")
        header.setStyleSheet("font-size: 13pt; font-weight: 700; color: #0F172A;")
        t_bar.addWidget(header)
        t_bar.addStretch()

        btn_run_gap = QPushButton("Analyze Gaps & Verify Counterevidence")
        btn_run_gap.setStyleSheet("background: #0F172A; color: white; font-weight: 600; padding: 6px 14px; border-radius: 6px;")
        btn_run_gap.clicked.connect(self._run_gap_analysis)
        t_bar.addWidget(btn_run_gap)
        lay.addLayout(t_bar)

        self.gap_scroll = QScrollArea()
        self.gap_scroll.setWidgetResizable(True)
        self.gap_container = QWidget()
        self.gap_layout = QVBoxLayout(self.gap_container)
        self.gap_layout.setSpacing(12)
        self.gap_scroll.setWidget(self.gap_container)
        lay.addWidget(self.gap_scroll)

        return w

    # ── View 7: Sources & Evidence ───────────────────────────────────────

    def _build_evidence_view(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 8, 16, 8)
        lay.setSpacing(10)

        header = QLabel("Extracted Claims & Evidence-Level Provenance")
        header.setStyleSheet("font-size: 13pt; font-weight: 700; color: #0F172A;")
        lay.addWidget(header)

        self.ev_table = QTableWidget(0, 6)
        self.ev_table.setHorizontalHeaderLabels([
            "Ref Key", "Type", "Provenance", "Section / Page", "Excerpt (Source Text)", "Factual Statement"
        ])
        self.ev_table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
        self.ev_table.horizontalHeader().setSectionResizeMode(5, QHeaderView.Stretch)
        lay.addWidget(self.ev_table)

        return w

    # ── View 8: Drafts & Exports ─────────────────────────────────────────

    def _build_exports_view(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(16, 8, 16, 8)
        lay.setSpacing(16)

        header = QLabel("Academic Manuscript & Data Exports")
        header.setStyleSheet("font-size: 14pt; font-weight: 700; color: #0F172A;")
        lay.addWidget(header)

        # Options
        opt_box = QFrame()
        opt_box.setStyleSheet("background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 8px; padding: 12px;")
        opt_lay = QHBoxLayout(opt_box)
        opt_lay.addWidget(QLabel("Citation Style:"))
        self.combo_export_style = QComboBox()
        self.combo_export_style.addItems(["IEEE", "APA 7", "Harvard", "Vancouver"])
        opt_lay.addWidget(self.combo_export_style)

        opt_lay.addSpacing(20)
        opt_lay.addWidget(QLabel("LaTeX Citation Command:"))
        self.combo_tex_cmd = QComboBox()
        self.combo_tex_cmd.addItems(["cite", "citep", "citet"])
        opt_lay.addWidget(self.combo_tex_cmd)
        opt_lay.addStretch()

        lay.addWidget(opt_box)

        # Export Action Grid
        grid = QGridLayout()
        grid.setSpacing(14)

        btn_tex = QPushButton("Export LaTeX Package (.tex + .bib)")
        btn_tex.setStyleSheet("background: #1E293B; color: white; padding: 14px; font-weight: 600; border-radius: 6px;")
        btn_tex.clicked.connect(self._export_latex)
        grid.addWidget(btn_tex, 0, 0)

        btn_docx = QPushButton("Export Word Manuscript (.docx)")
        btn_docx.setStyleSheet("background: #2563EB; color: white; padding: 14px; font-weight: 600; border-radius: 6px;")
        btn_docx.clicked.connect(self._export_docx)
        grid.addWidget(btn_docx, 0, 1)

        btn_pdf = QPushButton("Export Printable PDF (.pdf)")
        btn_pdf.setStyleSheet("background: #DC2626; color: white; padding: 14px; font-weight: 600; border-radius: 6px;")
        btn_pdf.clicked.connect(self._export_pdf)
        grid.addWidget(btn_pdf, 1, 0)

        btn_md = QPushButton("Export Standalone Markdown (.md)")
        btn_md.setStyleSheet("background: #475569; color: white; padding: 14px; font-weight: 600; border-radius: 6px;")
        btn_md.clicked.connect(self._export_markdown)
        grid.addWidget(btn_md, 1, 1)

        lay.addLayout(grid)
        lay.addStretch()
        return w

    # ── Project Lifecycle & Data Loading ─────────────────────────────────

    def _load_projects(self):
        projects = self.repo.list_projects()
        self.project_combo.blockSignals(True)
        self.project_combo.clear()
        for p in projects:
            self.project_combo.addItem(p.name, p.id)
        self.project_combo.blockSignals(False)

        if projects:
            self.current_project_id = projects[0].id
            self._reload_project_data()
        else:
            # Create a default project if empty
            default_proj = self.repo.create_project(
                name="Image Forgery Detection in Questioned Document Analysis",
                topic="Image Forgery Detection in Questioned Document Analysis",
                research_questions="How have neural forgery detection architectures evolved, and what dataset generalization gaps remain?",
            )
            self._load_projects()

    def _create_new_project_dialog(self):
        name, ok = QFileDialog.getSaveFileName(self, "Create Project", "New Research Project")
        # In a real app we can use QInputDialog, or a simple input
        from PySide6.QtWidgets import QInputDialog
        p_name, ok = QInputDialog.getText(self, "New Research Project", "Enter Project Name:")
        if ok and p_name.strip():
            proj = self.repo.create_project(name=p_name.strip(), topic=p_name.strip())
            self._load_projects()
            # Select new project
            idx = self.project_combo.findData(proj.id)
            if idx >= 0:
                self.project_combo.setCurrentIndex(idx)

    def _on_project_selected(self, index: int):
        self.current_project_id = self.project_combo.currentData()
        self._reload_project_data()

    def _reload_project_data(self):
        if not self.current_project_id:
            return
        proj = self.repo.get_project(self.current_project_id)
        if not proj:
            return

        self.ov_topic_label.setText(f"Topic: {proj.topic or proj.name}")

        # Update inputs
        inp = self.repo.get_or_create_input(self.current_project_id)
        self.inp_title.setText(inp.title)
        self.inp_objectives.setText(inp.research_objectives)
        self.inp_method.setText(inp.proposed_method)
        self.inp_contributions.setText(inp.expected_contributions)
        self.inp_abstract.setText(inp.abstract)

        # Refresh metrics
        self._refresh_kpis()
        self._refresh_current_view(self.stacked.currentIndex())

    def _refresh_kpis(self):
        if not self.current_project_id:
            return
        metrics = self.res_service.compute_coverage_metrics(self.current_project_id)
        self.kpi_coverage.setText(
            f"Coverage: {metrics['total_references']} Refs | {metrics['resolution_percentage']}% Resolved | "
            f"{metrics['analyzed_count']} Analyzed | {metrics['requires_user_review_count']} Review Needed"
        )

    def _refresh_current_view(self, index: int):
        if not self.current_project_id:
            return
        if index == 2:
            self._refresh_references_table()
        elif index == 3:
            self._refresh_timeline_ui()
        elif index == 4:
            self._refresh_matrix()
        elif index == 5:
            self._refresh_review_ui()
        elif index == 6:
            self._refresh_gap_ui()
        elif index == 7:
            self._refresh_evidence_table()

    # ── References View Logic ────────────────────────────────────────────

    def _import_bibliography_dialog(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Import Bibliography", "", "BibTeX / RIS Files (*.bib *.ris *.txt);;All Files (*)"
        )
        if not file_path:
            return

        try:
            with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read()

            if file_path.endswith(".ris"):
                entries, diag = self.bib_parser.parse_ris(content)
            else:
                entries, diag = self.bib_parser.parse_bibtex(content)

            for e in entries:
                self.repo.add_reference(
                    project_id=self.current_project_id,
                    citation_key=e.citation_key,
                    entry_type=e.entry_type,
                    title=e.title,
                    authors=e.authors,
                    year=e.year,
                    journal=e.journal,
                    booktitle=e.booktitle,
                    volume=e.volume,
                    issue=e.issue,
                    pages=e.pages,
                    publisher=e.publisher,
                    doi=e.doi,
                    url=e.url,
                    raw_bibtex=e.raw_text,
                    extra_fields=e.extra_fields,
                )

            # Mark stale
            self.repo.mark_project_analyses_stale(self.current_project_id)

            QMessageBox.information(
                self,
                "Bibliography Imported",
                f"Successfully parsed {diag.successfully_parsed} entries out of {diag.total_found} found.\n"
                f"Duplicate keys: {len(diag.duplicate_keys)}\nWarnings: {len(diag.warnings)}",
            )
            self._refresh_references_table()
            self._refresh_kpis()
        except Exception as e:
            QMessageBox.critical(self, "Import Error", f"Failed to import file: {e}")

    def _refresh_references_table(self):
        refs = self.repo.get_references(self.current_project_id)
        self.refs_table.setRowCount(len(refs))
        for row, r in enumerate(refs):
            self.refs_table.setItem(row, 0, QTableWidgetItem(r.citation_key))
            self.refs_table.setItem(row, 1, QTableWidgetItem(r.title or "Untitled"))
            self.refs_table.setItem(row, 2, QTableWidgetItem(r.authors or "Unknown"))
            self.refs_table.setItem(row, 3, QTableWidgetItem(str(r.year or "")))
            self.refs_table.setItem(row, 4, QTableWidgetItem(r.resolution_status))
            self.refs_table.setItem(row, 5, QTableWidgetItem(r.fulltext_status))
            self.refs_table.setItem(row, 6, QTableWidgetItem(r.analysis_status))

    def _run_reference_resolution(self):
        self._start_worker(
            lambda: self.res_service.resolve_project_references(self.current_project_id),
            on_done=self._on_resolution_done,
            label="Resolving references against scholarly registries...",
        )

    def _on_resolution_done(self, res):
        self._refresh_references_table()
        self._refresh_kpis()
        QMessageBox.information(
            self,
            "Resolution Complete",
            f"Resolved: {res.get('resolved', 0)}\n"
            f"Likely Matches: {res.get('likely_matches', 0)}\n"
            f"Ambiguous: {res.get('ambiguous', 0)}\n"
            f"Unresolved: {res.get('unresolved', 0)}",
        )

    def _run_evidence_extraction(self):
        refs = self.repo.get_references(self.current_project_id)
        if not refs:
            return

        def _extract():
            count = 0
            for r in refs:
                # Use title or abstract if available
                text = f"{r.title}. {r.extra_fields_json}"
                tier = "FULL_TEXT" if r.fulltext_status == "FULL_TEXT_AVAILABLE" else "ABSTRACT_ONLY"
                items = self.evidence_service.extract_paper_evidence(
                    project_id=self.current_project_id,
                    reference_id=r.id,
                    text_content=text,
                    coverage_tier=tier,
                )
                count += len(items)
            return count

        self._start_worker(_extract, on_done=self._on_evidence_done, label="Extracting verifiable evidence claims...")

    def _on_evidence_done(self, count):
        self._refresh_references_table()
        self._refresh_kpis()
        QMessageBox.information(self, "Evidence Extracted", f"Successfully extracted {count} evidence items.")

    # ── View 3: Timeline Logic ───────────────────────────────────────────

    def _run_timeline_generation(self):
        self._start_worker(
            lambda: self.evolution_service.generate_timeline(self.current_project_id),
            on_done=lambda nodes: self._refresh_timeline_ui(),
            label="Reconstructing field evolution milestones...",
        )

    def _refresh_timeline_ui(self):
        # Clear container
        while self.timeline_layout.count():
            item = self.timeline_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        nodes = self.repo.get_timeline_nodes(self.current_project_id)
        if not nodes:
            lbl = QLabel("No timeline milestones generated yet. Click 'Reconstruct Field Evolution' above.")
            lbl.setStyleSheet("color: #64748B; font-style: italic;")
            self.timeline_layout.addWidget(lbl)
            return

        for n in nodes:
            card = QFrame()
            card.setStyleSheet("""
                QFrame {
                    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #FFFFFF, stop:1 #F8FAFC);
                    border: 1px solid #E2E8F0;
                    border-left: 4px solid #2563EB;
                    border-radius: 8px;
                    padding: 14px;
                }
                QFrame:hover {
                    border-color: #93C5FD;
                    background: #FFFFFF;
                }
            """)
            c_lay = QVBoxLayout(card)


            top_row = QHBoxLayout()
            badge = QLabel(f"{n.year} • {n.era_category}")
            badge.setStyleSheet("background: #0F172A; color: white; font-weight: 700; font-size: 8pt; padding: 3px 8px; border-radius: 4px;")
            top_row.addWidget(badge)
            top_row.addStretch()
            c_lay.addLayout(top_row)

            title = QLabel(n.title)
            title.setStyleSheet("font-size: 11pt; font-weight: 700; color: #0F172A;")
            c_lay.addWidget(title)

            c_lay.addWidget(QLabel(f"<b>Problem Addressed:</b> {n.problem_addressed}"))
            c_lay.addWidget(QLabel(f"<b>Method Introduced:</b> {n.method_introduced}"))
            c_lay.addWidget(QLabel(f"<b>Reported Contribution:</b> {n.reported_contribution}"))
            c_lay.addWidget(QLabel(f"<b>Limitations Documented:</b> {n.limitations}"))

            self.timeline_layout.addWidget(card)

    # ── View 4: Matrix Logic ─────────────────────────────────────────────

    def _refresh_matrix(self):
        matrix = self.evidence_service.build_evidence_matrix(self.current_project_id)
        rows = json.loads(matrix.matrix_data_json) if matrix else []
        self.matrix_table.setRowCount(len(rows))
        for r_idx, row in enumerate(rows):
            self.matrix_table.setItem(r_idx, 0, QTableWidgetItem(row.get("citation_key", "")))
            self.matrix_table.setItem(r_idx, 1, QTableWidgetItem(row.get("title", "")))
            self.matrix_table.setItem(r_idx, 2, QTableWidgetItem(str(row.get("year", ""))))
            self.matrix_table.setItem(r_idx, 3, QTableWidgetItem(row.get("coverage_tier", "")))
            self.matrix_table.setItem(r_idx, 4, QTableWidgetItem(row.get("methodology", "")))
            self.matrix_table.setItem(r_idx, 5, QTableWidgetItem(row.get("datasets_and_benchmarks", "")))
            self.matrix_table.setItem(r_idx, 6, QTableWidgetItem(row.get("reported_findings", "")))
            self.matrix_table.setItem(r_idx, 7, QTableWidgetItem(row.get("stated_limitations", "")))

    def _export_matrix_csv(self):
        csv_str = self.evidence_service.export_matrix_csv(self.current_project_id)
        if not csv_str:
            QMessageBox.warning(self, "Export", "Matrix is empty.")
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export CSV Matrix", "evidence_matrix.csv", "CSV Files (*.csv)")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(csv_str)
            QMessageBox.information(self, "Saved", f"Exported evidence matrix to {path}")

    # ── View 5: Literature Review Logic ──────────────────────────────────

    def _run_review_generation(self):
        paradigm = self.combo_paradigm.currentText().lower().replace("/", "_")
        self._start_worker(
            lambda: self.review_generator.generate_review(self.current_project_id, paradigm=paradigm),
            on_done=self._on_review_generated,
            label="Composing connected academic literature review...",
        )

    def _on_review_generated(self, draft):
        self._refresh_review_ui()
        QMessageBox.information(self, "Review Generated", f"Generated Draft Version {draft.version}.")

    def _refresh_review_ui(self):
        drafts = self.repo.get_review_drafts(self.current_project_id)
        self.combo_drafts.blockSignals(True)
        self.combo_drafts.clear()
        for d in drafts:
            self.combo_drafts.addItem(f"v{d.version} ({d.organization_paradigm})", d.id)
        self.combo_drafts.blockSignals(False)

        latest = self.repo.get_latest_review_draft(self.current_project_id)
        if latest:
            self.review_editor.setPlainText(latest.content_markdown)
            self.review_preview.setMarkdown(latest.content_markdown)

    def _on_draft_version_selected(self, index: int):
        draft_id = self.combo_drafts.currentData()
        if not draft_id:
            return
        with self.repo._get_session() as session:
            draft = session.get(LiteratureReviewDraft, draft_id)
            if draft:
                self.review_editor.setPlainText(draft.content_markdown)
                self.review_preview.setMarkdown(draft.content_markdown)

    def _on_review_text_changed(self):
        md = self.review_editor.toPlainText()
        self.review_preview.setMarkdown(md)

    def _save_review_draft(self):
        draft_id = self.combo_drafts.currentData()
        if not draft_id:
            return
        md = self.review_editor.toPlainText()
        self.repo.update_review_draft(draft_id, content_markdown=md)
        QMessageBox.information(self, "Draft Saved", "Draft content successfully updated.")

    # ── View 6: Gap Analysis Logic ───────────────────────────────────────

    def _run_gap_analysis(self):
        self._start_worker(
            lambda: self.gap_engine.analyze_gaps(self.current_project_id),
            on_done=lambda gaps: self._refresh_gap_ui(),
            label="Analyzing research gaps and verifying counterevidence...",
        )

    def _refresh_gap_ui(self):
        while self.gap_layout.count():
            item = self.gap_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        gaps = self.repo.get_gap_records(self.current_project_id)
        if not gaps:
            lbl = QLabel("No gap analyses generated yet. Click 'Analyze Gaps' above.")
            lbl.setStyleSheet("color: #64748B; font-style: italic;")
            self.gap_layout.addWidget(lbl)
            return

        for g in gaps:
            card = QFrame()
            accent_col = "#059669" if g.verification_status == "EVIDENCE_SUPPORTED" else ("#DC2626" if g.verification_status == "CONTRADICTED_BY_LITERATURE" else "#F59E0B")
            card.setStyleSheet(f"""
                QFrame {{
                    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #FFFFFF, stop:1 #F8FAFC);
                    border: 1px solid #E2E8F0;
                    border-left: 4px solid {accent_col};
                    border-radius: 8px;
                    padding: 14px;
                }}
                QFrame:hover {{
                    border-color: #CBD5E1;
                    background: #FFFFFF;
                }}
            """)
            c_lay = QVBoxLayout(card)


            top = QHBoxLayout()
            cat_badge = QLabel(f"{g.taxonomy_category} • {g.nature}")
            cat_badge.setStyleSheet("background: #F1F5F9; color: #0F172A; font-weight: 700; font-size: 8pt; padding: 3px 8px; border-radius: 4px;")
            top.addWidget(cat_badge)

            st_badge = QLabel(g.verification_status)
            color = "#059669" if g.verification_status == "EVIDENCE_SUPPORTED" else "#DC2626"
            st_badge.setStyleSheet(f"background: {color}; color: white; font-weight: 700; font-size: 8pt; padding: 3px 8px; border-radius: 4px;")
            top.addWidget(st_badge)
            top.addStretch()
            c_lay.addLayout(top)

            title = QLabel(g.title)
            title.setStyleSheet("font-size: 11.5pt; font-weight: 700; color: #0F172A;")
            c_lay.addWidget(title)

            c_lay.addWidget(QLabel(f"<b>Evidence Synthesis:</b> {g.description}"))

            # Counterevidence
            counters = json.loads(g.counterevidence_findings_json)
            if counters:
                c_text = "; ".join(f"[{c.get('citation_key')}]: {c.get('statement')}" for c in counters)
                c_lay.addWidget(QLabel(f"<span style='color: #DC2626;'><b>Counterevidence / Prior Art:</b> {c_text}</span>"))

            c_lay.addWidget(QLabel(f"<b>Proposed Work Alignment:</b> {g.proposed_work_relationship}"))
            c_lay.addWidget(QLabel(f"<b>Suggested Experiments:</b> {g.suggested_experiments}"))

            self.gap_layout.addWidget(card)

    # ── View 7: Evidence Table Logic ─────────────────────────────────────

    def _refresh_evidence_table(self):
        items = self.repo.get_evidence_items(self.current_project_id)
        refs = {r.id: r.citation_key for r in self.repo.get_references(self.current_project_id)}
        self.ev_table.setRowCount(len(items))
        for row, it in enumerate(items):
            key = refs.get(it.reference_id or "", "N/A")
            self.ev_table.setItem(row, 0, QTableWidgetItem(key))
            self.ev_table.setItem(row, 1, QTableWidgetItem(it.evidence_type))
            self.ev_table.setItem(row, 2, QTableWidgetItem(it.provenance_type))
            self.ev_table.setItem(row, 3, QTableWidgetItem(f"{it.section_title} (p.{it.page_number or 'N/A'})"))
            self.ev_table.setItem(row, 4, QTableWidgetItem(it.excerpt))
            self.ev_table.setItem(row, 5, QTableWidgetItem(it.statement))

    # ── View 8: Export Actions Logic ─────────────────────────────────────

    def _export_latex(self):
        dir_path = QFileDialog.getExistingDirectory(self, "Select Export Directory")
        if not dir_path:
            return
        cmd = self.combo_tex_cmd.currentText()
        res = self.export_service.export_latex(self.current_project_id, dir_path, cite_command=cmd)
        QMessageBox.information(
            self,
            "LaTeX Package Exported",
            f"Generated:\n{res['tex_path']}\n{res['bib_path']}\n\nUnresolved citations flagged: {len(res['unresolved_citations'])}",
        )

    def _export_docx(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export Word Document", "literature_review.docx", "Word (*.docx)")
        if not path:
            return
        style = self.combo_export_style.currentText()
        res = self.export_service.export_docx(self.current_project_id, path, style=style)
        QMessageBox.information(self, "Word Exported", f"Exported document to:\n{res['file_path']}")

    def _export_pdf(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export PDF", "literature_review.pdf", "PDF (*.pdf)")
        if not path:
            return
        style = self.combo_export_style.currentText()
        res = self.export_service.export_pdf(self.current_project_id, path, style=style)
        QMessageBox.information(self, "PDF Exported", f"Exported PDF to:\n{res['file_path']}")

    def _export_markdown(self):
        path, _ = QFileDialog.getSaveFileName(self, "Export Markdown", "literature_review.md", "Markdown (*.md)")
        if not path:
            return
        res = self.export_service.export_markdown(self.current_project_id, path)
        QMessageBox.information(self, "Markdown Exported", f"Exported markdown to:\n{res['file_path']}")

    def _save_inputs(self):
        if not self.current_project_id:
            return
        self.repo.update_input(
            self.current_project_id,
            title=self.inp_title.text().strip(),
            research_objectives=self.inp_objectives.toPlainText().strip(),
            proposed_method=self.inp_method.toPlainText().strip(),
            expected_contributions=self.inp_contributions.toPlainText().strip(),
            abstract=self.inp_abstract.toPlainText().strip(),
        )
        self.repo.mark_project_analyses_stale(self.current_project_id)
        QMessageBox.information(self, "Saved", "Manuscript inputs updated. Dependent analyses flagged as stale.")

    # ── Background Worker Helper ─────────────────────────────────────────

    def _start_worker(self, fn, on_done, label: str):
        self.lbl_status.setText(label)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)  # indeterminate

        self._worker = TaskWorker(fn)
        self._worker.finished_signal.connect(lambda res: self._on_worker_finished(res, on_done))
        self._worker.error_signal.connect(self._on_worker_error)
        self._worker.start()

    def _on_worker_finished(self, res, on_done):
        self.progress_bar.setVisible(False)
        self.lbl_status.setText("Ready")
        if on_done:
            on_done(res)

    def _on_worker_error(self, err_msg: str):
        self.progress_bar.setVisible(False)
        self.lbl_status.setText("Error occurred")
        QMessageBox.critical(self, "Operation Error", f"An error occurred: {err_msg}")


if __name__ == "__main__":
    import sys
    from pathlib import Path

    # Ensure project root is in sys.path
    PROJECT_ROOT = Path(__file__).resolve().parents[4]
    if str(PROJECT_ROOT) not in sys.path:
        sys.path.insert(0, str(PROJECT_ROOT))

    from PySide6.QtWidgets import QApplication
    from anvesh.app.config.settings import Settings
    from anvesh.app.database.session import init_database
    from anvesh.app.ui.styles.theme import APP_STYLESHEET


    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyleSheet(APP_STYLESHEET)

    settings = Settings.load()
    init_database(settings.database_url)

    window = ResearchGapPage(settings=settings)
    window.resize(1280, 800)
    window.show()

    sys.exit(app.exec())

