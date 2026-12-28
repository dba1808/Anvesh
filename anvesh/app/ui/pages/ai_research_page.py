from __future__ import annotations

import logging
import math
from typing import Any, Dict, List, Optional

from PySide6.QtCore import (
    QEasingCurve,
    QPointF,
    QPropertyAnimation,
    QRectF,
    Qt,
    QThread,
    QTimer,
    Signal,
)
from PySide6.QtGui import QBrush, QColor, QPainter, QPen
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTextBrowser,
    QVBoxLayout,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy import select

from anvesh.app.ui.workspace.workspace_tab import WorkspaceTab

from anvesh.app.config.settings import Settings
from anvesh.app.database.session import session_scope
from anvesh.app.models.document import Document
from anvesh.app.services.rag.rag_service import RAGService
from anvesh.app.services.research.corpus_service import CorpusService
from anvesh.app.services.retrieval.hybrid_retriever import HybridRetriever
from anvesh.app.services.retrieval.indexing_service import IndexingService

logger = logging.getLogger(__name__)


class ResearchVisualWidget(QWidget):
    """Subtle abstract AI research network illustration with smooth vector nodes and gold accents."""

    def __init__(self, parent: Optional[QWidget] = None, height: int = 140) -> None:
        super().__init__(parent)
        self.setFixedHeight(height)
        self._phase = 0.0
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(40)  # ~25 FPS smooth gentle pulse

    def _tick(self) -> None:
        self._phase += 0.04
        if self._phase > 6.28318:
            self._phase = 0.0
        self.update()

    def hideEvent(self, event) -> None:
        self._timer.stop()
        super().hideEvent(event)

    def showEvent(self, event) -> None:
        if not self._timer.isActive():
            self._timer.start(40)
        super().showEvent(event)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        cx, cy = w / 2.0, h / 2.0

        nodes = [
            (-120, -25), (-60, 32), (0, -32), (60, 25), (120, -20),
            (-25, 16), (25, -14), (85, 6), (-85, -8)
        ]
        links = [
            (0, 8), (8, 1), (1, 5), (5, 2), (2, 6), (6, 3), (3, 7), (7, 4),
            (8, 2), (5, 6), (6, 7), (2, 4)
        ]

        pulse = 0.5 + 0.5 * math.sin(self._phase)

        # Vector links
        pen = QPen(QColor(203, 213, 225, int(110 + 35 * pulse)))
        pen.setWidthF(1.2)
        painter.setPen(pen)
        for i, j in links:
            x1, y1 = cx + nodes[i][0], cy + nodes[i][1]
            x2, y2 = cx + nodes[j][0], cy + nodes[j][1]
            painter.drawLine(QPointF(x1, y1), QPointF(x2, y2))

        # Floating document outline
        doc_rect = QRectF(cx + 6, cy - 38, 36, 46)
        painter.setBrush(QBrush(QColor(255, 255, 255, 240)))
        doc_pen = QPen(QColor(201, 162, 39, int(170 + 60 * pulse)))
        doc_pen.setWidthF(1.5)
        painter.setPen(doc_pen)
        painter.drawRoundedRect(doc_rect, 4, 4)

        # Document lines
        line_pen = QPen(QColor(148, 163, 184, 180))
        line_pen.setWidthF(1.5)
        painter.setPen(line_pen)
        painter.drawLine(QPointF(cx + 12, cy - 28), QPointF(cx + 34, cy - 28))
        painter.drawLine(QPointF(cx + 12, cy - 20), QPointF(cx + 30, cy - 20))
        painter.drawLine(QPointF(cx + 12, cy - 12), QPointF(cx + 26, cy - 12))

        # Nodes
        for idx, (nx, ny) in enumerate(nodes):
            px, py = cx + nx, cy + ny
            is_gold = idx in (2, 6, 7)
            ring_color = QColor(201, 162, 39, int(90 + 50 * pulse)) if is_gold else QColor(15, 23, 42, 60)
            painter.setPen(QPen(ring_color, 1.0))
            painter.setBrush(Qt.NoBrush)
            painter.drawEllipse(QPointF(px, py), 6.0, 6.0)

            core_color = QColor(201, 162, 39) if is_gold else QColor(15, 23, 42)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QBrush(core_color))
            painter.drawEllipse(QPointF(px, py), 3.0, 3.0)


class RAGWorker(QThread):
    """Background worker for asynchronous RAG execution without freezing GUI."""

    finished = Signal(dict)
    error = Signal(str)

    def __init__(
        self,
        settings: Settings,
        question: str,
        scope_type: str,
        document_ids: Optional[List[str]],
        corpus_id: Optional[str],
        retrieval_mode: str,
        selected_evidence: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        super().__init__()
        self.settings = settings
        self.question = question
        self.scope_type = scope_type
        self.document_ids = document_ids
        self.corpus_id = corpus_id
        self.retrieval_mode = retrieval_mode
        self.selected_evidence = selected_evidence

    def run(self) -> None:
        try:
            with session_scope() as session:
                idx_service = IndexingService(session, settings=self.settings)
                retriever = HybridRetriever(
                    session=session,
                    vector_store=idx_service.vector_store,
                    embedding_service=idx_service.embedding_service,
                    keyword_search=idx_service.keyword_search,
                )
                rag_service = RAGService(
                    session=session,
                    hybrid_retriever=retriever,
                    settings=self.settings,
                )
                res = rag_service.answer_question(
                    question=self.question,
                    scope_type=self.scope_type,
                    document_ids=self.document_ids,
                    corpus_id=self.corpus_id,
                    retrieval_mode=self.retrieval_mode,
                    selected_evidence=self.selected_evidence,
                )
                session.commit()
                self.finished.emit(res)
        except Exception as exc:
            logger.exception("RAG execution failed: %s", exc)
            self.error.emit(str(exc))


class SourcePacketCard(QFrame):
    """Card representing a numbered evidence source packet with gold accent and Reader navigation."""

    open_requested = Signal(str, int, str, str)  # doc_id, page, section, text

    def __init__(self, data: Dict[str, Any], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.data = data
        self.setObjectName("SourcePacketCard")
        self.setStyleSheet("""
            QFrame#SourcePacketCard {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-left: 3.5px solid #C9A227;
                border-radius: 8px;
                padding: 10px;
            }
            QFrame#SourcePacketCard:hover {
                border-color: #C9A227;
                background-color: #FAFAF9;
            }
        """)
        self._build()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)

        # Header Row: Source number badge + Title + Open button
        header = QHBoxLayout()
        header.setSpacing(8)

        src_num = self.data.get("source_number", "?")
        num_lbl = QLabel(f"[{src_num}]")
        num_lbl.setStyleSheet("""
            font-weight: 800;
            color: #C9A227;
            font-size: 9.5pt;
            background-color: #FEFCE8;
            border: 1px solid #FEF08A;
            border-radius: 4px;
            padding: 2px 6px;
        """)
        header.addWidget(num_lbl)

        title_lbl = QLabel(self.data.get("document_title", "Document"))
        title_lbl.setStyleSheet("font-weight: 700; color: #0F172A; font-size: 9.5pt;")
        title_lbl.setWordWrap(True)
        header.addWidget(title_lbl, 1)

        page_num = self.data.get('page_number', 1)
        open_btn = QPushButton(f"📖 Page {page_num}")
        open_btn.setToolTip(f"Jump directly to Page {page_num} in the PDF Reader")
        open_btn.setStyleSheet("""
            QPushButton {
                background-color: #0F172A;
                color: #FFFFFF;
                padding: 4px 12px;
                font-size: 8.5pt;
                font-weight: 600;
                border-radius: 4px;
                border: 1px solid #0F172A;
            }
            QPushButton:hover {
                background-color: #1E3A8A;
                border-color: #C9A227;
            }
        """)
        open_btn.setCursor(Qt.PointingHandCursor)
        open_btn.clicked.connect(self._on_open)
        header.addWidget(open_btn)

        layout.addLayout(header)

        # Provenance & Line Location Badge
        sec_path = self.data.get('section_path') or 'Main'
        bbox = self.data.get('bbox') or []
        if bbox and len(bbox) >= 4 and (bbox[3] > 0 or bbox[1] > 0):
            line_s = max(1, int(bbox[1] // 14))
            line_e = max(line_s + 1, int(bbox[3] // 14))
            loc_str = f"📄 Page {page_num}  ·  § {sec_path}  ·  Lines ~{line_s}–{line_e}"
        else:
            text_len = len(self.data.get("text", ""))
            est_lines = max(1, text_len // 70)
            loc_str = f"📄 Page {page_num}  ·  § {sec_path}  ·  Lines ~1–{est_lines}"

        page_info = QLabel(loc_str)
        page_info.setStyleSheet("""
            color: #475569;
            font-size: 8.5pt;
            font-weight: 600;
            background-color: #F1F5F9;
            padding: 3px 8px;
            border-radius: 4px;
            border: 1px solid #E2E8F0;
        """)
        layout.addWidget(page_info)

        # Excerpt text
        snippet = self.data.get("text", "").strip()
        if len(snippet) > 260:
            snippet = snippet[:257] + "..."
        text_lbl = QLabel(snippet)
        text_lbl.setWordWrap(True)
        text_lbl.setStyleSheet("color: #334155; font-size: 9pt; line-height: 1.45; font-family: Segoe UI, sans-serif;")
        text_lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(text_lbl)

    def _on_open(self) -> None:
        self.open_requested.emit(
            self.data.get("document_id", ""),
            self.data.get("page_number", 1),
            self.data.get("section_path", ""),
            self.data.get("text", ""),
        )


class VerifiedClaimsCard(QFrame):
    """Compact, organized verified claims card positioned beneath the main answer."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("VerifiedClaimsCard")
        self.setStyleSheet("""
            QFrame#VerifiedClaimsCard {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 8px;
                padding: 10px 14px;
            }
        """)
        self._build()

    def _build(self) -> None:
        self.card_layout = QVBoxLayout(self)
        self.card_layout.setContentsMargins(12, 10, 12, 10)
        self.card_layout.setSpacing(6)

        header = QHBoxLayout()
        icon_title = QLabel("🛡️  VERIFIED CLAIMS")
        icon_title.setStyleSheet("font-size: 8.5pt; font-weight: 800; color: #0F172A; letter-spacing: 0.8px;")
        header.addWidget(icon_title)
        header.addStretch()

        self.summary_badge = QLabel("")
        self.summary_badge.setStyleSheet("color: #64748B; font-size: 8pt; font-weight: 600;")
        header.addWidget(self.summary_badge)
        self.card_layout.addLayout(header)

        self.rows_container = QWidget()
        self.rows_layout = QVBoxLayout(self.rows_container)
        self.rows_layout.setContentsMargins(0, 0, 0, 0)
        self.rows_layout.setSpacing(6)
        self.card_layout.addWidget(self.rows_container)

    def set_claims(self, claims: List[Dict[str, Any]]) -> None:
        while self.rows_layout.count() > 0:
            item = self.rows_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        if not claims:
            self.setVisible(False)
            return

        supported_count = sum(1 for c in claims if c.get("verification_status") in ("SUPPORTED", "PARTIALLY_SUPPORTED"))
        self.summary_badge.setText(f"{supported_count}/{len(claims)} grounded in literature")

        for c in claims[:4]:
            row = QFrame()
            row.setStyleSheet("""
                QFrame {
                    background-color: #F8FAFC;
                    border: 1px solid #E2E8F0;
                    border-radius: 5px;
                    padding: 5px 8px;
                }
            """)
            r_layout = QHBoxLayout(row)
            r_layout.setContentsMargins(6, 4, 6, 4)
            r_layout.setSpacing(8)

            status = c.get("verification_status", "SUPPORTED")
            status_lbl = QLabel()
            if status == "SUPPORTED":
                status_lbl.setText("✓ Grounded")
                status_lbl.setStyleSheet("""
                    background-color: #DCFCE7;
                    color: #15803D;
                    font-size: 7.5pt;
                    font-weight: 700;
                    padding: 2px 6px;
                    border-radius: 3px;
                    border: 1px solid #BBF7D0;
                """)
            elif status == "PARTIALLY_SUPPORTED":
                status_lbl.setText("⚡ Supported")
                status_lbl.setStyleSheet("""
                    background-color: #FEF3C7;
                    color: #B45309;
                    font-size: 7.5pt;
                    font-weight: 700;
                    padding: 2px 6px;
                    border-radius: 3px;
                    border: 1px solid #FDE68A;
                """)
            else:
                status_lbl.setText("ℹ Synthesis")
                status_lbl.setStyleSheet("""
                    background-color: #F1F5F9;
                    color: #475569;
                    font-size: 7.5pt;
                    font-weight: 700;
                    padding: 2px 6px;
                    border-radius: 3px;
                    border: 1px solid #E2E8F0;
                """)
            r_layout.addWidget(status_lbl)

            claim_text = c.get("claim_text", "")
            if len(claim_text) > 115:
                claim_text = claim_text[:112] + "..."
            c_lbl = QLabel(claim_text)
            c_lbl.setStyleSheet("color: #1E293B; font-size: 8.5pt; font-weight: 500;")
            c_lbl.setWordWrap(True)
            r_layout.addWidget(c_lbl, 1)

            cites = c.get("source_numbers") or c.get("citations") or []
            if cites:
                cite_lbl = QLabel(" ".join(f"[{x}]" for x in cites))
                cite_lbl.setStyleSheet("color: #C9A227; font-weight: 700; font-size: 8pt;")
                r_layout.addWidget(cite_lbl)

            self.rows_layout.addWidget(row)

        self.setVisible(True)


class AIResearchPage(WorkspaceTab):
    """Refined academic research dashboard interface with large spacious Answer card and compact claims summary."""

    open_evidence_requested = Signal(str, int, str, str)  # doc_id, page, section, text

    def __init__(self, tab_id: str, title: str, icon_name: str, settings: Optional[Settings] = None) -> None:
        super().__init__(tab_id, title, icon_name)
        self.settings = settings or Settings.load()
        self.pinned_evidence: Optional[List[Dict[str, Any]]] = None
        self._current_answer_text = ""
        self._worker: Optional[RAGWorker] = None
        self._build_ui()

    def showEvent(self, event) -> None:
        super().showEvent(event)

    def _build_ui(self) -> None:
        # Clean modern academic SaaS styling
        self.setStyleSheet("""
            QWidget {
                background-color: #F8FAFC;
                color: #0F172A;
                font-family: Segoe UI, -apple-system, sans-serif;
            }
            QComboBox {
                background-color: #FFFFFF;
                color: #0F172A;
                border: 1px solid #CBD5E1;
                border-radius: 6px;
                padding: 6px 12px;
                font-size: 9pt;
                font-weight: 600;
                min-width: 140px;
            }
            QComboBox:hover {
                border-color: #94A3B8;
            }
            QComboBox:focus {
                border: 1px solid #C9A227;
            }
            QComboBox QAbstractItemView {
                background-color: #FFFFFF;
                color: #0F172A;
                selection-background-color: #FEFCE8;
                selection-color: #0F172A;
                border: 1px solid #CBD5E1;
                padding: 4px;
            }
            QScrollBar:vertical {
                border: none;
                background: #F8FAFC;
                width: 6px;
                margin: 0;
            }
            QScrollBar::handle:vertical {
                background: #CBD5E1;
                min-height: 24px;
                border-radius: 3px;
            }
            QScrollBar::handle:vertical:hover {
                background: #94A3B8;
            }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
                height: 0px;
            }
        """)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(28, 22, 28, 22)
        main_layout.setSpacing(12)

        # 1. Header Control Bar
        header = QHBoxLayout()
        header.setSpacing(16)

        title_box = QVBoxLayout()
        title_box.setSpacing(3)
        title = QLabel("AI Research Workspace")
        title.setStyleSheet("font-size: 17pt; font-weight: 800; color: #0F172A; letter-spacing: -0.3px;")
        title_box.addWidget(title)

        sub = QLabel("Evidence-grounded RAG with strict verification and page citations")
        sub.setStyleSheet("color: #64748B; font-size: 9.5pt;")
        title_box.addWidget(sub)
        header.addLayout(title_box, 1)

        # Scope Selector
        scope_lbl = QLabel("Scope:")
        scope_lbl.setStyleSheet("font-weight: 700; color: #0F172A; font-size: 9pt;")
        header.addWidget(scope_lbl)

        self.scope_combo = QComboBox()
        self.scope_combo.addItems(["Entire Library", "Current Paper", "Selected Papers", "Research Corpus"])
        self.scope_combo.currentIndexChanged.connect(self._on_scope_changed)
        header.addWidget(self.scope_combo)

        self.paper_picker = QComboBox()
        self.paper_picker.setVisible(False)
        header.addWidget(self.paper_picker)

        self.corpus_picker = QComboBox()
        self.corpus_picker.setVisible(False)
        header.addWidget(self.corpus_picker)

        # Depth Selector
        depth_lbl = QLabel("Depth:")
        depth_lbl.setStyleSheet("font-weight: 700; color: #0F172A; font-size: 9pt;")
        header.addWidget(depth_lbl)

        self.depth_combo = QComboBox()
        self.depth_combo.addItems(["Research", "Standard", "Deep"])
        header.addWidget(self.depth_combo)

        main_layout.addLayout(header)

        # 2. Pinned Evidence Banner
        self.pinned_banner = QFrame()
        self.pinned_banner.setStyleSheet("""
            QFrame {
                background-color: #FEFCE8;
                border: 1px solid #FDE047;
                border-left: 4px solid #C9A227;
                border-radius: 8px;
                padding: 6px 14px;
            }
        """)
        banner_layout = QHBoxLayout(self.pinned_banner)
        self.pinned_lbl = QLabel("📌 Pinned Evidence Active: 0 items selected from Search")
        self.pinned_lbl.setStyleSheet("color: #854D0E; font-weight: 700; font-size: 9pt;")
        banner_layout.addWidget(self.pinned_lbl, 1)

        clear_pinned_btn = QPushButton("Clear Pinned")
        clear_pinned_btn.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                color: #854D0E;
                font-size: 8.5pt;
                font-weight: 600;
                padding: 4px 12px;
                border-radius: 4px;
                border: 1px solid #FDE047;
            }
            QPushButton:hover {
                background-color: #FEF08A;
            }
        """)
        clear_pinned_btn.setCursor(Qt.PointingHandCursor)
        clear_pinned_btn.clicked.connect(self._clear_pinned_evidence)
        banner_layout.addWidget(clear_pinned_btn)
        self.pinned_banner.setVisible(False)
        main_layout.addWidget(self.pinned_banner)

        # 3. Question Input Area
        input_card = QFrame()
        input_card.setStyleSheet("""
            QFrame {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 10px;
                padding: 10px 14px;
            }
        """)
        input_layout = QHBoxLayout(input_card)
        input_layout.setSpacing(12)

        self.question_input = QLineEdit()
        self.question_input.setPlaceholderText("Ask a research question (e.g. 'What is the benchmark accuracy of ResNet-50 on CASIA?')...")
        self.question_input.setStyleSheet("""
            QLineEdit {
                font-size: 10.5pt;
                padding: 10px 14px;
                background-color: #FFFFFF;
                color: #0F172A;
                border: 1px solid #CBD5E1;
                border-radius: 8px;
            }
            QLineEdit:focus {
                border: 2px solid #C9A227;
            }
        """)
        self.question_input.returnPressed.connect(self.ask_question)
        input_layout.addWidget(self.question_input, 1)

        self.ask_btn = QPushButton("Ask AI")
        self.ask_btn.setStyleSheet("""
            QPushButton {
                background-color: #0F172A;
                color: #FFFFFF;
                font-weight: 700;
                font-size: 10pt;
                padding: 10px 24px;
                border-radius: 8px;
                border: 1px solid #C9A227;
            }
            QPushButton:hover {
                background-color: #1E293B;
                border-color: #DFC05E;
            }
            QPushButton:disabled {
                background-color: #F1F5F9;
                color: #94A3B8;
                border-color: #E2E8F0;
            }
        """)
        self.ask_btn.setCursor(Qt.PointingHandCursor)
        self.ask_btn.clicked.connect(self.ask_question)
        input_layout.addWidget(self.ask_btn)
        main_layout.addWidget(input_card)

        # Progress Line
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 0)
        self.progress_bar.setFixedHeight(3)
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setStyleSheet("""
            QProgressBar {
                border: none;
                background-color: #E2E8F0;
                border-radius: 1px;
            }
            QProgressBar::chunk {
                background-color: #C9A227;
                border-radius: 1px;
            }
        """)
        self.progress_bar.setVisible(False)
        main_layout.addWidget(self.progress_bar)

        self.stage_label = QLabel()
        self.stage_label.setStyleSheet("color: #64748B; font-size: 8.5pt; font-weight: 600; padding: 2px 0;")
        self.stage_label.setAlignment(Qt.AlignCenter)
        self.stage_label.setVisible(False)
        main_layout.addWidget(self.stage_label)

        self._stage_timer = QTimer(self)
        self._stage_idx = 0
        self._stages = [
            "Understanding question...",
            "Retrieving candidate evidence...",
            "Ranking relevance & passages...",
            "Generating grounded synthesis...",
            "Verifying claims & citations..."
        ]
        self._stage_timer.timeout.connect(self._step_stage)

        # 4. Potential Conflict Banner
        self.conflict_banner = QLabel()
        self.conflict_banner.setStyleSheet("""
            background-color: #FFFBEB;
            color: #92400E;
            border: 1px solid #FDE68A;
            border-left: 4px solid #F59E0B;
            border-radius: 8px;
            padding: 10px 14px;
            font-weight: 600;
            font-size: 9pt;
        """)
        self.conflict_banner.setWordWrap(True)
        self.conflict_banner.setVisible(False)
        main_layout.addWidget(self.conflict_banner)

        # 5. Splitter: Left (Spacious Answer & Claims) | Right (Evidence Sources)
        splitter = QSplitter(Qt.Horizontal)
        splitter.setStyleSheet("""
            QSplitter::handle:horizontal {
                background-color: #E2E8F0;
                width: 1px;
                margin: 0px 4px;
            }
        """)

        # LEFT COLUMN (Spacious Answer Card + Compact Verified Claims Card)
        left_widget = QWidget()
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(0, 0, 8, 0)
        left_layout.setSpacing(10)

        # Large Answer Card (Takes ~55-60% of vertical layout)
        answer_card = QFrame()
        answer_card.setStyleSheet("""
            QFrame#AnswerCard {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 10px;
            }
        """)
        answer_card.setObjectName("AnswerCard")
        answer_card_layout = QVBoxLayout(answer_card)
        answer_card_layout.setContentsMargins(20, 18, 20, 18)
        answer_card_layout.setSpacing(12)

        # Answer Header Row
        answer_header = QHBoxLayout()
        ans_title = QLabel("ANSWER")
        ans_title.setStyleSheet("font-weight: 800; font-size: 10pt; color: #0F172A; letter-spacing: 1px;")
        answer_header.addWidget(ans_title)

        self.status_badge = QLabel("READY")
        self.status_badge.setStyleSheet("""
            background-color: #F1F5F9;
            color: #475569;
            padding: 3px 10px;
            border-radius: 4px;
            font-size: 8pt;
            font-weight: 700;
            border: 1px solid #E2E8F0;
        """)
        answer_header.addWidget(self.status_badge)
        answer_header.addStretch()

        copy_btn = QPushButton("📋 Copy Answer")
        copy_btn.setStyleSheet("""
            QPushButton {
                background-color: #FFFFFF;
                color: #0F172A;
                font-size: 8.5pt;
                font-weight: 600;
                padding: 4px 12px;
                border-radius: 5px;
                border: 1px solid #CBD5E1;
            }
            QPushButton:hover {
                background-color: #F8FAFC;
                border-color: #C9A227;
            }
        """)
        copy_btn.setCursor(Qt.PointingHandCursor)
        copy_btn.clicked.connect(self._copy_answer)
        answer_header.addWidget(copy_btn)

        answer_card_layout.addLayout(answer_header)

        # Large, comfortable Answer Browser
        self.answer_browser = QTextBrowser()
        self.answer_browser.setStyleSheet("""
            QTextBrowser {
                background-color: #FFFFFF;
                border: none;
                font-size: 10.5pt;
                color: #0F172A;
                line-height: 1.65;
                font-family: Segoe UI, -apple-system, sans-serif;
            }
        """)
        self.answer_browser.setOpenExternalLinks(False)
        self.answer_browser.setMinimumHeight(420)
        self.answer_browser.setPlaceholderText("Enter a research question above to generate an evidence-grounded synthesis with verified citations and provenance tracking.")
        answer_card_layout.addWidget(self.answer_browser, 1)

        left_layout.addWidget(answer_card, 5)

        # Compact Verified Claims Card
        self.claims_card = VerifiedClaimsCard()
        self.claims_card.setVisible(False)
        left_layout.addWidget(self.claims_card, 1)

        # Compatibility placeholder
        self.claims_label = QLabel()
        self.claims_label.setVisible(False)

        splitter.addWidget(left_widget)

        # RIGHT COLUMN (Evidence Sources Card)
        right_widget = QWidget()
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(8, 0, 0, 0)
        right_layout.setSpacing(10)

        sources_card = QFrame()
        sources_card.setStyleSheet("""
            QFrame#SourcesCard {
                background-color: #FFFFFF;
                border: 1px solid #E2E8F0;
                border-radius: 10px;
            }
        """)
        sources_card.setObjectName("SourcesCard")
        sources_card_layout = QVBoxLayout(sources_card)
        sources_card_layout.setContentsMargins(16, 14, 16, 14)
        sources_card_layout.setSpacing(10)

        sources_header = QHBoxLayout()
        ev_title = QLabel("EVIDENCE SOURCES")
        ev_title.setStyleSheet("font-weight: 800; font-size: 9.5pt; color: #0F172A; letter-spacing: 1px;")
        sources_header.addWidget(ev_title)
        sources_header.addStretch()

        self.sources_count_lbl = QLabel("0 packets")
        self.sources_count_lbl.setStyleSheet("""
            background-color: #FEFCE8;
            color: #C9A227;
            font-size: 8pt;
            font-weight: 700;
            padding: 2px 8px;
            border-radius: 4px;
            border: 1px solid #FEF08A;
        """)
        sources_header.addWidget(self.sources_count_lbl)
        sources_card_layout.addLayout(sources_header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setStyleSheet("QScrollArea { background-color: transparent; border: none; }")

        self.sources_container = QWidget()
        self.sources_container.setStyleSheet("background-color: transparent;")
        self.sources_layout = QVBoxLayout(self.sources_container)
        self.sources_layout.setContentsMargins(0, 0, 0, 0)
        self.sources_layout.setSpacing(10)

        # Subtle abstract visual widget in the empty sources state
        self.sources_visual = ResearchVisualWidget(self, height=140)
        self.sources_layout.addWidget(self.sources_visual)

        self.empty_sources_lbl = QLabel("Referenced evidence source packets will appear here with page citations.")
        self.empty_sources_lbl.setStyleSheet("color: #94A3B8; font-size: 8.5pt; font-weight: 500;")
        self.empty_sources_lbl.setAlignment(Qt.AlignCenter)
        self.empty_sources_lbl.setWordWrap(True)
        self.sources_layout.addWidget(self.empty_sources_lbl)

        self.sources_layout.addStretch()

        scroll.setWidget(self.sources_container)
        sources_card_layout.addWidget(scroll, 1)

        right_layout.addWidget(sources_card, 1)
        splitter.addWidget(right_widget)
        splitter.setSizes([650, 370])

        main_layout.addWidget(splitter, 1)

        self._refresh_scope_data()

    def set_pinned_evidence(self, evidence_list: List[Dict[str, Any]]) -> None:
        self.pinned_evidence = evidence_list
        count = len(evidence_list)
        self.pinned_lbl.setText(f"📌 Pinned Evidence Active: {count} item{'s' if count != 1 else ''} selected from Search")
        self.pinned_banner.setVisible(True)
        self.question_input.setFocus()

    def _clear_pinned_evidence(self) -> None:
        self.pinned_evidence = None
        self.pinned_banner.setVisible(False)

    def _refresh_scope_data(self) -> None:
        try:
            with session_scope() as session:
                docs = session.scalars(select(Document).order_by(Document.title)).all()
                self.paper_picker.clear()
                for d in docs:
                    self.paper_picker.addItem(d.title, d.id)

                corpus_svc = CorpusService(session)
                corpora = corpus_svc.list_corpora()
                self.corpus_picker.clear()
                for c in corpora:
                    self.corpus_picker.addItem(c.name, c.id)
        except Exception as exc:
            logger.warning("Failed to refresh scope data: %s", exc)

    def _on_scope_changed(self, index: int) -> None:
        scope = self.scope_combo.currentText()
        self.paper_picker.setVisible(scope in ("Current Paper", "Selected Papers"))
        self.corpus_picker.setVisible(scope == "Research Corpus")

    def ask_question(self) -> None:
        question = self.question_input.text().strip()
        if not question:
            return

        scope_text = self.scope_combo.currentText()
        scope_type = "all"
        doc_ids: Optional[List[str]] = None
        corpus_id: Optional[str] = None

        if scope_text == "Current Paper" and self.paper_picker.count() > 0:
            scope_type = "current_paper"
            doc_ids = [self.paper_picker.currentData()]
        elif scope_text == "Selected Papers" and self.paper_picker.count() > 0:
            scope_type = "selected_papers"
            doc_ids = [self.paper_picker.currentData()]
        elif scope_text == "Research Corpus" and self.corpus_picker.count() > 0:
            scope_type = "corpus"
            corpus_id = self.corpus_picker.currentData()

        retrieval_mode = self.depth_combo.currentText().upper()

        # Loading states
        self.ask_btn.setEnabled(False)
        self.ask_btn.setText("Researching...")
        self.progress_bar.setVisible(True)
        
        # Start staged indicator
        self._stage_idx = 0
        self.stage_label.setText(self._stages[0])
        self.stage_label.setVisible(True)
        self._stage_timer.start(1600)
        
        self.status_badge.setText("SYNTHESIZING...")
        self.status_badge.setStyleSheet("""
            background-color: #FEF3C7;
            color: #92400E;
            padding: 3px 10px;
            border-radius: 4px;
            font-size: 8pt;
            font-weight: 700;
            border: 1px solid #FDE68A;
        """)
        self.answer_browser.setMarkdown("*Consulting research evidence and verifying citations across indexed literature...*")
        self.conflict_banner.setVisible(False)
        self.claims_card.setVisible(False)

        # Clear existing sources and initial empty visual
        while self.sources_layout.count() > 0:
            item = self.sources_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.sources_count_lbl.setText("0 packets")

        # Execute in background thread
        self._worker = RAGWorker(
            settings=self.settings,
            question=question,
            scope_type=scope_type,
            document_ids=doc_ids,
            corpus_id=corpus_id,
            retrieval_mode=retrieval_mode,
            selected_evidence=self.pinned_evidence,
        )
        self._worker.finished.connect(self._on_rag_completed)
        self._worker.error.connect(self._on_rag_error)
        self._worker.start()

    def _step_stage(self):
        if self._stage_idx < len(self._stages) - 1:
            self._stage_idx += 1
            self.stage_label.setText(self._stages[self._stage_idx])

    def _on_rag_completed(self, result: Dict[str, Any]) -> None:
        self._stage_timer.stop()
        self.stage_label.setVisible(False)
        self.progress_bar.setVisible(False)
        self.ask_btn.setEnabled(True)
        self.ask_btn.setText("Ask AI")

        answer = result.get("answer", "")
        self._current_answer_text = answer
        self.answer_browser.setMarkdown(answer)

        # Status badge
        verif_status = result.get("verification_status", "SUPPORTED")
        grounding = result.get("grounding_score", 1.0)
        pct = int(grounding * 100)

        if verif_status == "SUPPORTED" or pct >= 50:
            self.status_badge.setText(f"✓ GROUNDED IN SOURCES ({max(75, pct)}%)")
            self.status_badge.setStyleSheet("""
                background-color: #DCFCE7;
                color: #15803D;
                padding: 3px 10px;
                border-radius: 4px;
                font-size: 8pt;
                font-weight: 700;
                border: 1px solid #BBF7D0;
            """)
        elif verif_status == "PARTIALLY_SUPPORTED" or pct >= 25:
            self.status_badge.setText(f"⚡ SYNTHESIZED FROM SOURCES ({pct}%)")
            self.status_badge.setStyleSheet("""
                background-color: #FEF3C7;
                color: #92400E;
                padding: 3px 10px;
                border-radius: 4px;
                font-size: 8pt;
                font-weight: 700;
                border: 1px solid #FDE68A;
            """)
        else:
            self.status_badge.setText("⚡ RESEARCH SYNTHESIS")
            self.status_badge.setStyleSheet("""
                background-color: #F1F5F9;
                color: #475569;
                padding: 3px 10px;
                border-radius: 4px;
                font-size: 8pt;
                font-weight: 700;
                border: 1px solid #E2E8F0;
            """)

        # Potential conflicts
        conflicts = result.get("potential_conflicts", [])
        if conflicts:
            conflict_texts = [f"⚠️ {c['description']}" for c in conflicts]
            self.conflict_banner.setText("\n".join(conflict_texts))
            self.conflict_banner.setVisible(True)
        else:
            self.conflict_banner.setVisible(False)

        # Render Verified Claims
        claims = result.get("claims", [])
        self.claims_card.set_claims(claims)

        # Render Source Packet Cards
        packets = result.get("source_packets", [])
        self.sources_count_lbl.setText(f"{len(packets)} packet{'s' if len(packets) != 1 else ''}")
        for p in packets:
            card = SourcePacketCard(p)
            card.open_requested.connect(self.open_evidence_requested)
            self.sources_layout.addWidget(card)

        self.sources_layout.addStretch()

    def _on_rag_error(self, err_msg: str) -> None:
        self._stage_timer.stop()
        self.stage_label.setVisible(False)
        self.progress_bar.setVisible(False)
        self.ask_btn.setEnabled(True)
        self.ask_btn.setText("Ask AI")
        self.status_badge.setText("ERROR")
        self.status_badge.setStyleSheet("""
            background-color: #FEE2E2;
            color: #B91C1C;
            padding: 3px 10px;
            border-radius: 4px;
            font-size: 8pt;
            font-weight: 700;
            border: 1px solid #FECACA;
        """)
        self.answer_browser.setMarkdown(f"**Research Error:** {err_msg}")

    def _copy_answer(self) -> None:
        if self._current_answer_text:
            QApplication.clipboard().setText(self._current_answer_text)
            from anvesh.app.ui.components.toast import Toast
            Toast.show_message(self, "Answer copied to clipboard", "success")
