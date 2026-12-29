from __future__ import annotations

import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QMimeData, QObject, QSettings, QSortFilterProxyModel, Qt, QThread, Signal
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableView,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from anvesh.app.config.settings import Settings
from anvesh.app.database.session import session_scope
from anvesh.app.ingestion.document_service import DocumentService, DuplicateDocumentError
from anvesh.app.ingestion.pdf_processor import PDFProcessingError
from anvesh.app.repositories.document_repository import DocumentRepository
from anvesh.app.services.documents.intelligence_service import IntelligenceService
from anvesh.app.services.research.corpus_service import CorpusService
from anvesh.app.services.research.research_service import ResearchService
from anvesh.app.services.retrieval.indexing_service import IndexingService
from anvesh.app.services.trail_service import TrailService
from anvesh.app.ui.components.document_intelligence_dialog import DocumentIntelligenceDialog
from anvesh.app.ui.components.document_table_model import DOCUMENT_DRAG_MIME, DocumentTableModel
from anvesh.app.ui.components.metadata_review_dialog import MetadataReviewDialog
from anvesh.app.ui.components.paper_details_dialog import PaperDetailsDialog
from anvesh.app.ui.components.processing_dialog import ProcessingDialog
from anvesh.app.ui.components.shared_widgets import PageHeader, SectionDivider, StatusPill
from anvesh.app.ui.components.toast import Toast
from anvesh.app.ui.styles.icons import get_icon
from anvesh.app.ui.styles.theme import COLORS
from anvesh.app.ui.workspace.workspace_tab import WorkspaceTab

logger = logging.getLogger(__name__)


class DropTargetListWidget(QListWidget):
    """Collections/Corpora list accepting real Qt drag-and-drop of library papers."""

    documents_dropped = Signal(str, object, list)  # target_kind ("collection"|"corpus"), target_id, doc_ids

    def __init__(self, target_kind: str, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.target_kind = target_kind
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setDragDropMode(QAbstractItemView.DropOnly)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasFormat(DOCUMENT_DRAG_MIME):
            event.acceptProposedAction()
            return
        event.ignore()

    def dragMoveEvent(self, event) -> None:
        if event.mimeData().hasFormat(DOCUMENT_DRAG_MIME):
            item = self.itemAt(event.position().toPoint())
            if item and item.data(Qt.UserRole) is not None:
                self.setCurrentItem(item)
                event.acceptProposedAction()
                return
        event.ignore()

    def dropEvent(self, event) -> None:
        if not event.mimeData().hasFormat(DOCUMENT_DRAG_MIME):
            event.ignore()
            return
        item = self.itemAt(event.position().toPoint())
        if not item:
            event.ignore()
            return
        target_id = item.data(Qt.UserRole)
        if target_id is None:
            event.ignore()
            return
        raw = bytes(event.mimeData().data(DOCUMENT_DRAG_MIME)).decode("utf-8")
        doc_ids = [d for d in raw.split(",") if d]
        if doc_ids:
            self.documents_dropped.emit(self.target_kind, target_id, doc_ids)
            event.acceptProposedAction()
            return
        event.ignore()


class ImportWorker(QObject):
    progress = Signal(str)
    imported = Signal(dict)
    failed = Signal(str, str)
    finished = Signal()

    def __init__(self, settings: Settings, paths: list[str]):
        super().__init__()
        self.settings = settings
        self.paths = paths

    def run(self) -> None:
        service = DocumentService(self.settings)
        for path in self.paths:
            p = Path(path)
            self.progress.emit(f"Ingesting & indexing {p.name}...")
            try:
                document = service.import_document(path, allow_enrichment=True)
                self.imported.emit(document.to_dict())
            except (DuplicateDocumentError, PDFProcessingError) as exc:
                self.failed.emit(p.name, str(exc))
            except Exception as exc:
                logger.exception("Import failed for %s", path)
                self.failed.emit(p.name, f"Processing failed: {exc}")
        self.finished.emit()


class ReindexDocWorker(QThread):
    completed = Signal(str, int)   # doc_id, chunk_count
    failed = Signal(str, str)      # doc_id, error

    def __init__(self, settings: Settings, document_id: str, force: bool = True, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.document_id = document_id
        self.force = force

    def run(self) -> None:
        try:
            with session_scope() as session:
                idx = IndexingService(session, settings=self.settings)
                count = idx.index_document(self.document_id, force=self.force)
                session.commit()
            self.completed.emit(self.document_id, count)
        except Exception as exc:
            logger.exception("Reindexing failed for %s", self.document_id)
            self.failed.emit(self.document_id, str(exc))


class LibraryPage(WorkspaceTab):
    changed = Signal()
    status_message = Signal(str)
    open_document_requested = Signal(str)  # document_id

    def __init__(self, tab_id: str, title: str, icon_name: str, settings: Settings):
        super().__init__(tab_id, title, icon_name)
        self.settings = settings
        self.setAcceptDrops(True)
        self.model = DocumentTableModel()
        self.proxy = QSortFilterProxyModel(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.setFilterCaseSensitivity(Qt.CaseInsensitive)
        self.proxy.setFilterKeyColumn(-1)
        self.current_document: dict | None = None
        self._worker: ImportWorker | None = None
        self._worker_thread: QThread | None = None
        self._reindex_worker: ReindexDocWorker | None = None
        self._selected_collection_id: int | None = None
        self._selected_corpus_id: str | None = None
        self._selected_doc_id: str | None = None
        self._qsettings = QSettings("DRISHTI", "DRISHTI")
        self._saved_split_sizes = [200, 620, 380]
        self._build()
        self.refresh()

    def _save_splitter_state(self) -> None:
        try:
            self._qsettings.setValue("library/splitter_sizes", self.splitter.sizes())
        except Exception:
            pass

    def _restore_splitter_state(self) -> None:
        try:
            saved = self._qsettings.value("library/splitter_sizes")
            if saved and len(saved) == 3:
                sizes = [int(x) for x in saved]
                if sum(sizes) > 300:
                    self.splitter.setSizes(sizes)
                    self._saved_split_sizes = sizes
                    return
        except Exception:
            pass
        self.splitter.setSizes([200, 620, 380])

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 14)
        layout.setSpacing(10)

        # Header Row
        header = PageHeader(title="Research Library", subtitle="0 papers")
        self.count_label = header.subtitle_label

        new_coll_btn = QPushButton("New Collection")
        new_coll_btn.setIcon(get_icon("plus", COLORS["text_secondary"], 13))
        new_coll_btn.clicked.connect(self._create_collection_dialog)
        header.add_action(new_coll_btn)

        import_button = QPushButton("Import Documents")
        import_button.setObjectName("PrimaryButton")
        import_button.setIcon(get_icon("import", "#FFFFFF", 14))
        import_button.setToolTip("Import PDF, TXT, MD, or supported research documents")
        import_button.clicked.connect(self.import_papers)
        header.add_action(import_button)
        layout.addWidget(header)

        # Filter & View Mode Toolbar
        bar_layout = QHBoxLayout()
        bar_layout.setSpacing(8)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Filter papers by title, authors, DOI, status...")
        self.search_input.textChanged.connect(self.proxy.setFilterFixedString)
        bar_layout.addWidget(self.search_input, 1)

        coll_label = QLabel("Collection:")
        coll_label.setObjectName("SmallLabel")
        bar_layout.addWidget(coll_label)

        self.collection_combo = QComboBox()
        self.collection_combo.setMinimumWidth(145)
        self.collection_combo.addItem("All Collections", None)
        self.collection_combo.currentIndexChanged.connect(self._on_collection_filter_changed)
        bar_layout.addWidget(self.collection_combo)

        self.btn_full_table = QPushButton("Table")
        self.btn_full_table.setObjectName("SegmentButton")
        self.btn_full_table.setToolTip("Expand library table")
        self.btn_full_table.clicked.connect(self._show_full_table)
        bar_layout.addWidget(self.btn_full_table)

        self.btn_split_view = QPushButton("Split")
        self.btn_split_view.setObjectName("SegmentButton")
        self.btn_split_view.setToolTip("View sidebar, table, and details")
        self.btn_split_view.clicked.connect(self._show_split_view)
        bar_layout.addWidget(self.btn_split_view)

        self.btn_full_details = QPushButton("Details")
        self.btn_full_details.setObjectName("SegmentButton")
        self.btn_full_details.setToolTip("Expand paper details")
        self.btn_full_details.clicked.connect(self._show_full_details)
        bar_layout.addWidget(self.btn_full_details)
        layout.addLayout(bar_layout)

        # Drop zone (shown when library is empty)
        self.drop_zone = QFrame()
        self.drop_zone.setObjectName("DropZone")
        self.drop_zone.setMinimumHeight(110)
        drop_layout = QVBoxLayout(self.drop_zone)
        drop_layout.setAlignment(Qt.AlignCenter)
        drop_label = QLabel("Drop research papers (PDF, TXT, MD) here or click Import Documents")
        drop_label.setObjectName("EmptyState")
        drop_label.setAlignment(Qt.AlignCenter)
        drop_layout.addWidget(drop_label)
        layout.addWidget(self.drop_zone)

        # 3-Pane Splitter: Collections/Corpora | Table | Details
        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.setChildrenCollapsible(True)

        # Left Pane: Drag-and-Drop Collections & Corpora Sidebar
        self.sidebar_panel = QFrame()
        self.sidebar_panel.setObjectName("PanelFlat")
        self.sidebar_panel.setMinimumWidth(150)
        sb_layout = QVBoxLayout(self.sidebar_panel)
        sb_layout.setContentsMargins(10, 10, 10, 10)
        sb_layout.setSpacing(6)

        coll_title = QLabel("Collections")
        coll_title.setObjectName("SectionTitle")
        sb_layout.addWidget(coll_title)

        self.collections_list = DropTargetListWidget("collection")
        self.collections_list.setToolTip("Click to filter. Drag papers from the table here to organize.")
        self.collections_list.itemClicked.connect(self._on_collection_list_clicked)
        self.collections_list.documents_dropped.connect(self._on_documents_dropped_to_group)
        sb_layout.addWidget(self.collections_list, 1)

        corp_title = QLabel("Research Corpora")
        corp_title.setObjectName("SectionTitle")
        sb_layout.addWidget(corp_title)

        self.corpora_list = DropTargetListWidget("corpus")
        self.corpora_list.setToolTip("Click to filter. Drag papers from the table here to add to a corpus.")
        self.corpora_list.itemClicked.connect(self._on_corpus_list_clicked)
        self.corpora_list.documents_dropped.connect(self._on_documents_dropped_to_group)
        sb_layout.addWidget(self.corpora_list, 1)

        self.splitter.addWidget(self.sidebar_panel)

        # Center Pane: Table
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableView.SelectRows)
        self.table.setSelectionMode(QTableView.SingleSelection)
        self.table.setDragEnabled(True)
        self.table.setDragDropMode(QAbstractItemView.DragOnly)
        self.table.verticalHeader().setVisible(False)

        header_view = self.table.horizontalHeader()
        header_view.setSectionResizeMode(0, QHeaderView.Stretch)
        header_view.setSectionResizeMode(1, QHeaderView.Interactive)
        for col in range(2, len(DocumentTableModel.HEADERS)):
            header_view.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        self.table.setColumnWidth(1, 150)

        self.table.clicked.connect(self._select_index)
        self.table.doubleClicked.connect(self._on_table_double_clicked)
        self.splitter.addWidget(self.table)

        # Right Pane: Paper Details Panel
        self.details_card = QFrame()
        self.details_card.setObjectName("Panel")
        self.details_card.setMinimumWidth(240)
        details_layout = QVBoxLayout(self.details_card)
        details_layout.setContentsMargins(16, 14, 16, 14)
        details_layout.setSpacing(8)

        details_header_row = QHBoxLayout()
        self.details_title = QLabel("Select a paper")
        self.details_title.setObjectName("SectionTitle")
        self.details_title.setWordWrap(True)
        details_header_row.addWidget(self.details_title, 1)

        self.details_status_pill = StatusPill("", "neutral")
        self.details_status_pill.hide()
        details_header_row.addWidget(self.details_status_pill, 0, Qt.AlignTop)

        self.collapse_btn = QPushButton()
        self.collapse_btn.setObjectName("IconButton")
        self.collapse_btn.setIcon(get_icon("close", COLORS["text_muted"], 13))
        self.collapse_btn.setToolTip("Collapse details panel")
        self.collapse_btn.setFixedSize(24, 24)
        self.collapse_btn.clicked.connect(self._show_full_table)
        details_header_row.addWidget(self.collapse_btn)
        details_layout.addLayout(details_header_row)

        workflow_row = QHBoxLayout()
        workflow_row.setSpacing(6)
        workflow_row.addWidget(QLabel("Reading:", objectName="SmallLabel"))
        self.status_combo = QComboBox()
        self.status_combo.addItems(["Unread", "Reading", "Read", "Archived"])
        self.status_combo.currentIndexChanged.connect(self._on_status_changed)
        self.status_combo.setEnabled(False)
        workflow_row.addWidget(self.status_combo)

        workflow_row.addWidget(QLabel("Priority:", objectName="SmallLabel"))
        self.prio_combo = QComboBox()
        self.prio_combo.addItems(["Low", "Medium", "High"])
        self.prio_combo.currentIndexChanged.connect(self._on_priority_changed)
        self.prio_combo.setEnabled(False)
        workflow_row.addWidget(self.prio_combo)
        workflow_row.addStretch()
        details_layout.addLayout(workflow_row)

        details_layout.addWidget(SectionDivider())

        self.details_meta = QLabel("Metadata will appear here.")
        self.details_meta.setObjectName("BodyText")
        self.details_meta.setWordWrap(True)
        self.details_meta.setTextInteractionFlags(Qt.TextSelectableByMouse)
        details_layout.addWidget(self.details_meta)

        analysis_card = QFrame()
        analysis_card.setObjectName("PanelFlat")
        a_layout = QVBoxLayout(analysis_card)
        a_layout.setContentsMargins(10, 8, 10, 8)
        a_layout.setSpacing(3)
        a_layout.addWidget(QLabel("Document & Index Status", objectName="SmallLabel"))
        self.analysis_label = QLabel("No document selected.")
        self.analysis_label.setObjectName("SmallLabel")
        self.analysis_label.setWordWrap(True)
        a_layout.addWidget(self.analysis_label)
        details_layout.addWidget(analysis_card)

        details_layout.addWidget(QLabel("Abstract / Preview", objectName="SmallLabel"))
        self.details_text = QTextEdit()
        self.details_text.setReadOnly(True)
        self.details_text.setPlaceholderText("Extracted text preview")
        details_layout.addWidget(self.details_text, 1)

        # Two tidy button rows so buttons never clip when the panel is narrow
        btn_row_1 = QHBoxLayout()
        btn_row_1.setSpacing(6)
        self.open_reader_btn = QPushButton("Open in Reader")
        self.open_reader_btn.setObjectName("PrimaryButton")
        self.open_reader_btn.setEnabled(False)
        self.open_reader_btn.clicked.connect(self._open_in_reader)
        btn_row_1.addWidget(self.open_reader_btn)

        self.reindex_btn = QPushButton("Reindex")
        self.reindex_btn.setObjectName("GoldButton")
        self.reindex_btn.setEnabled(False)
        self.reindex_btn.setToolTip("Re-chunk and rebuild FAISS + FTS5 index entries for this paper")
        self.reindex_btn.clicked.connect(self._reindex_selected)
        btn_row_1.addWidget(self.reindex_btn)

        self.open_button = QPushButton("PDF")
        self.open_button.setEnabled(False)
        self.open_button.clicked.connect(self.open_selected_pdf)
        btn_row_1.addWidget(self.open_button)
        details_layout.addLayout(btn_row_1)

        btn_row_2 = QHBoxLayout()
        btn_row_2.setSpacing(6)
        self.details_btn = QPushButton("Details")
        self.details_btn.setEnabled(False)
        self.details_btn.clicked.connect(self._open_paper_details)
        btn_row_2.addWidget(self.details_btn)

        self.review_meta_btn = QPushButton("Metadata")
        self.review_meta_btn.setEnabled(False)
        self.review_meta_btn.clicked.connect(self._open_metadata_review)
        btn_row_2.addWidget(self.review_meta_btn)

        self.analyze_btn = QPushButton("Analyze")
        self.analyze_btn.setEnabled(False)
        self.analyze_btn.clicked.connect(self._on_analyze_clicked)
        btn_row_2.addWidget(self.analyze_btn)

        self.assign_coll_btn = QPushButton("Collection")
        self.assign_coll_btn.setEnabled(False)
        self.assign_coll_btn.clicked.connect(self._assign_collection_dialog)
        btn_row_2.addWidget(self.assign_coll_btn)

        self.delete_button = QPushButton("Delete")
        self.delete_button.setObjectName("DangerButton")
        self.delete_button.setEnabled(False)
        self.delete_button.clicked.connect(self.delete_selected)
        btn_row_2.addWidget(self.delete_button)
        details_layout.addLayout(btn_row_2)

        self.splitter.addWidget(self.details_card)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 3)
        self.splitter.setStretchFactor(2, 2)
        self.splitter.splitterMoved.connect(self._on_splitter_moved)
        self._restore_splitter_state()
        self._update_view_buttons("split")
        layout.addWidget(self.splitter, 1)

    def import_papers(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Import Research Documents",
            str(Path.home()),
            "Research Documents (*.pdf *.txt *.md *.docx *.png *.jpg)",
        )
        if paths:
            self.import_paths(paths)

    def import_paths(self, paths: list[str]) -> None:
        if self._worker_thread and self._worker_thread.isRunning():
            QMessageBox.information(self, "Import in Progress", "Please wait for current ingestion to finish.")
            return

        self._worker_thread = QThread(self)
        self._worker = ImportWorker(self.settings, paths)
        self._worker.moveToThread(self._worker_thread)
        self._worker_thread.started.connect(self._worker.run)
        self._worker.progress.connect(self.status_message.emit)
        self._worker.imported.connect(lambda _: self.refresh())
        self._worker.imported.connect(lambda doc: Toast.show_message(self, f"Imported '{doc.get('title', '')[:40]}'", "success"))
        self._worker.imported.connect(lambda doc: TrailService.record("imported", doc.get("title", ""), doc.get("id", "")))
        self._worker.failed.connect(self._show_import_error)
        self._worker.finished.connect(self._worker_thread.quit)
        self._worker.finished.connect(self._worker.deleteLater)
        self._worker_thread.finished.connect(self._worker_thread.deleteLater)
        self._worker_thread.finished.connect(self._import_finished)
        self._worker_thread.start()

    def refresh(self) -> None:
        with session_scope() as session:
            repo = DocumentRepository(session)
            corpus_svc = CorpusService(session)
            if self._selected_corpus_id is not None:
                docs = [doc.to_dict() for doc in corpus_svc.get_corpus_documents(self._selected_corpus_id)]
            elif self._selected_collection_id is not None:
                docs = [doc.to_dict() for doc in repo.get_papers_in_collection(self._selected_collection_id)]
            else:
                docs = [doc.to_dict() for doc in repo.list_all()]
            collections = repo.list_collections()
            corpora = corpus_svc.list_corpora()

        # Sync combo dropdown
        self.collection_combo.blockSignals(True)
        self.collection_combo.clear()
        self.collection_combo.addItem("All Collections", None)
        for c in collections:
            self.collection_combo.addItem(c.name, c.id)
        if self._selected_collection_id is not None:
            idx = self.collection_combo.findData(self._selected_collection_id)
            if idx != -1:
                self.collection_combo.setCurrentIndex(idx)
        self.collection_combo.blockSignals(False)

        # Sync drag-and-drop sidebar lists
        self.collections_list.clear()
        all_item = QListWidgetItem("All Papers")
        all_item.setData(Qt.UserRole, None)
        self.collections_list.addItem(all_item)
        for c in collections:
            li = QListWidgetItem(c.name)
            li.setData(Qt.UserRole, c.id)
            self.collections_list.addItem(li)
            if self._selected_collection_id == c.id:
                self.collections_list.setCurrentItem(li)

        self.corpora_list.clear()
        for corp in corpora:
            li = QListWidgetItem(corp.name)
            li.setData(Qt.UserRole, corp.id)
            self.corpora_list.addItem(li)
            if self._selected_corpus_id == corp.id:
                self.corpora_list.setCurrentItem(li)

        self.model.set_documents(docs)
        count = len(docs)
        scope_note = ""
        if self._selected_corpus_id is not None:
            scope_note = " in selected corpus"
        elif self._selected_collection_id is not None:
            scope_note = " in selected collection"
        self.count_label.setText(f"{count} paper{'s' if count != 1 else ''}{scope_note}")
        has_any_filter = self._selected_collection_id is not None or self._selected_corpus_id is not None
        self.drop_zone.setVisible(count == 0 and not has_any_filter)
        self.splitter.setVisible(count > 0 or has_any_filter)
        self.changed.emit()

    def _on_collection_list_clicked(self, item: QListWidgetItem) -> None:
        self._selected_corpus_id = None
        self._selected_collection_id = item.data(Qt.UserRole)
        self.refresh()

    def _on_corpus_list_clicked(self, item: QListWidgetItem) -> None:
        self._selected_collection_id = None
        self._selected_corpus_id = item.data(Qt.UserRole)
        self.refresh()

    def _on_documents_dropped_to_group(self, kind: str, target_id, doc_ids: list) -> None:
        if not doc_ids:
            return
        try:
            with session_scope() as session:
                if kind == "collection":
                    repo = DocumentRepository(session)
                    for doc_id in doc_ids:
                        repo.assign_paper_to_collection(doc_id, int(target_id))
                    Toast.show_message(self, f"Added {len(doc_ids)} paper(s) to collection", "success")
                elif kind == "corpus":
                    CorpusService(session).add_documents_to_corpus(str(target_id), doc_ids)
                    Toast.show_message(self, f"Added {len(doc_ids)} paper(s) to corpus", "success")
                session.commit()
            self.refresh()
        except Exception as exc:
            QMessageBox.warning(self, "Error", f"Could not add paper: {exc}")

    def _select_index(self, proxy_index) -> None:
        sizes = self.splitter.sizes()
        if sizes and sizes[2] <= 20:
            self._show_split_view()
        source_index = self.proxy.mapToSource(proxy_index)
        self.current_document = self.model.document_at(source_index.row())
        self._selected_doc_id = self.current_document.get("id") if self.current_document else None
        self._render_details()
        if self.current_document:
            TrailService.record("opened", self.current_document.get("title", ""), self.current_document.get("id", ""))

    def _on_table_double_clicked(self, proxy_index) -> None:
        self._select_index(proxy_index)
        self._open_in_reader()

    def _on_splitter_moved(self, pos: int, index: int) -> None:
        sizes = self.splitter.sizes()
        if sizes and sizes[1] > 50 and sizes[2] > 50:
            self._saved_split_sizes = sizes
            self._update_view_buttons("split")
        elif sizes and sizes[2] <= 50:
            self._update_view_buttons("table")
        elif sizes and sizes[1] <= 50:
            self._update_view_buttons("details")
        self._save_splitter_state()

    def _show_full_table(self) -> None:
        sizes = self.splitter.sizes()
        if sizes and sizes[2] > 50:
            self._saved_split_sizes = sizes
        self.splitter.setSizes([sizes[0], max(400, sizes[1] + sizes[2]), 0])
        self._update_view_buttons("table")
        self._save_splitter_state()

    def _show_split_view(self) -> None:
        sizes = getattr(self, "_saved_split_sizes", [200, 620, 380])
        if not sizes or len(sizes) != 3 or sizes[2] <= 20:
            sizes = [200, 620, 380]
        self.splitter.setSizes(sizes)
        self._update_view_buttons("split")
        self._save_splitter_state()

    def _show_full_details(self) -> None:
        sizes = self.splitter.sizes()
        if sizes and sizes[1] > 50:
            self._saved_split_sizes = sizes
        self.splitter.setSizes([0, 0, max(400, sum(sizes))])
        self._update_view_buttons("details")
        self._save_splitter_state()

    def _update_view_buttons(self, active_mode: str) -> None:
        for btn, mode in (
            (self.btn_full_table, "table"),
            (self.btn_split_view, "split"),
            (self.btn_full_details, "details"),
        ):
            btn.setProperty("active", "true" if active_mode == mode else "false")
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def _render_details(self) -> None:
        doc = self.current_document
        if not doc:
            return
        self.details_title.setText(doc.get("title", "Untitled"))

        status = doc.get("status", "Unknown")
        variant = {"Ready": "success", "Processing": "warning", "Failed": "danger", "Imported": "navy"}.get(status, "neutral")
        self.details_status_pill.set_status(status, variant)
        self.details_status_pill.show()

        self.status_combo.blockSignals(True)
        self.prio_combo.blockSignals(True)
        self.status_combo.setCurrentText(doc.get("reading_status", "Unread"))
        self.prio_combo.setCurrentText(doc.get("priority", "Medium"))
        self.status_combo.blockSignals(False)
        self.prio_combo.blockSignals(False)
        self.status_combo.setEnabled(True)
        self.prio_combo.setEnabled(True)

        lines = [f"Authors: {doc.get('authors') or 'Unknown'}"]
        if doc.get("year"):
            lines.append(f"Year: {doc['year']}")
        if doc.get("journal"):
            lines.append(f"Venue: {doc['journal']}")
        if doc.get("doi"):
            lines.append(f"DOI: {doc['doi']}")
        self.details_meta.setText("\n".join(lines))

        idx_status = doc.get("indexing_status") or "Not indexed"
        analysis_lines = [
            f"Index: {idx_status}",
            f"Pages: {doc.get('page_count', 0)}",
            f"Images: {doc.get('detected_images_count', 0)}",
            f"Tables: {doc.get('detected_tables_count', 0)}",
            f"References: {'Yes' if doc.get('has_references_section') else 'No'}",
        ]
        self.analysis_label.setText("  ·  ".join(analysis_lines))

        preview = doc.get("abstract") or ""
        if not preview and doc.get("text_path"):
            try:
                preview = Path(doc["text_path"]).read_text(encoding="utf-8", errors="ignore")[:4000]
            except OSError:
                preview = doc.get("error_message") or "No preview available."
        self.details_text.setPlainText(preview)

        has_file = bool(doc.get("file_path")) and Path(doc["file_path"]).exists()
        self.open_button.setEnabled(has_file)
        self.open_reader_btn.setEnabled(True)
        self.reindex_btn.setEnabled(True)
        self.details_btn.setEnabled(True)
        self.review_meta_btn.setEnabled(True)
        self.analyze_btn.setEnabled(True)
        self.assign_coll_btn.setEnabled(True)
        self.delete_button.setEnabled(True)

    def _open_in_reader(self) -> None:
        if self.current_document:
            self.open_document_requested.emit(self.current_document["id"])

    def _reindex_selected(self) -> None:
        if not self.current_document:
            return
        if self._reindex_worker and self._reindex_worker.isRunning():
            Toast.show_message(self, "Indexing is already running", "info")
            return
        doc_id = self.current_document["id"]
        self.reindex_btn.setEnabled(False)
        self.reindex_btn.setText("Indexing…")
        self.status_message.emit(f"Reindexing '{self.current_document.get('title', '')}'…")
        self._reindex_worker = ReindexDocWorker(self.settings, doc_id, force=True, parent=self)
        self._reindex_worker.completed.connect(self._on_reindex_done)
        self._reindex_worker.failed.connect(self._on_reindex_failed)
        self._reindex_worker.start()

    def _on_reindex_done(self, doc_id: str, count: int) -> None:
        self.reindex_btn.setEnabled(True)
        self.reindex_btn.setText("Reindex")
        self.refresh()
        with session_scope() as session:
            doc = DocumentRepository(session).get(doc_id)
            if doc:
                self.current_document = doc.to_dict()
                self._render_details()
        Toast.show_message(self, f"Indexed {count} chunks (FAISS + FTS5)", "success")
        self.status_message.emit("Ready")

    def _on_reindex_failed(self, doc_id: str, error: str) -> None:
        self.reindex_btn.setEnabled(True)
        self.reindex_btn.setText("Reindex")
        Toast.show_message(self, f"Reindex failed: {error[:60]}", "error")
        self.status_message.emit(f"Reindex failed: {error}")

    def _open_paper_details(self) -> None:
        if not self.current_document:
            return
        service = ResearchService(self.settings)
        dialog = PaperDetailsDialog(self.current_document, service, self)
        dialog.paper_saved.connect(self.refresh)
        dialog.exec()

    def _open_metadata_review(self) -> None:
        if not self.current_document:
            return
        dialog = MetadataReviewDialog(self.current_document["id"], self)
        if dialog.exec():
            self.refresh()
            with session_scope() as session:
                doc = DocumentRepository(session).get(self.current_document["id"])
                if doc:
                    self.current_document = doc.to_dict()
                    self._render_details()

    def _on_analyze_clicked(self) -> None:
        if not self._selected_doc_id:
            return
        try:
            with session_scope() as session:
                repo = DocumentRepository(session)
                doc = repo.get(self._selected_doc_id)
                if not doc:
                    return
                intel = repo.get_document_intelligence(self._selected_doc_id)
                if intel:
                    dialog = DocumentIntelligenceDialog(doc, intel, self)
                    dialog.exec()
                    return
                if not doc.file_path or not Path(doc.file_path).exists():
                    QMessageBox.warning(self, "Error", "Original document file not found.")
                    return
                file_path = str(doc.file_path)

            self.progress_dialog = ProcessingDialog(self, title="Analyzing Document")
            self.progress_dialog.show()
            self.progress_dialog.update_progress(20, "Running document structure analysis...", "Working")
            result = IntelligenceService().process_document(self._selected_doc_id, file_path)
            self.progress_dialog.update_progress(100, "Analysis complete", "Finished")
            self.progress_dialog.accept()

            with session_scope() as session:
                doc = DocumentRepository(session).get(self._selected_doc_id)
                dialog = DocumentIntelligenceDialog(doc, result, self)
                dialog.exec()
        except Exception as e:
            QMessageBox.warning(self, "Analysis Failed", str(e))
            if hasattr(self, "progress_dialog"):
                self.progress_dialog.accept()

    def _on_status_changed(self, text: str) -> None:
        if not self.current_document:
            return
        with session_scope() as session:
            DocumentRepository(session).update_reading_status(self.current_document["id"], self.status_combo.currentText())
        self.current_document["reading_status"] = self.status_combo.currentText()
        self.refresh()

    def _on_priority_changed(self, text: str) -> None:
        if not self.current_document:
            return
        with session_scope() as session:
            DocumentRepository(session).update_priority(self.current_document["id"], self.prio_combo.currentText())
        self.current_document["priority"] = self.prio_combo.currentText()
        self.refresh()

    def _create_collection_dialog(self) -> None:
        name, ok = QInputDialog.getText(self, "New Collection", "Collection Name (e.g. Retrieval, Multimodal AI):")
        if ok and name.strip():
            with session_scope() as session:
                DocumentRepository(session).get_or_create_collection(name.strip())
            self.refresh()

    def _assign_collection_dialog(self) -> None:
        if not self.current_document:
            return
        with session_scope() as session:
            collections = DocumentRepository(session).list_collections()
        if not collections:
            QMessageBox.information(self, "No Collections", "Create a collection first using 'New Collection'.")
            return
        names = [c.name for c in collections]
        name, ok = QInputDialog.getItem(self, "Assign to Collection", "Choose collection:", names, 0, False)
        if ok and name:
            target_coll = next((c for c in collections if c.name == name), None)
            if target_coll:
                with session_scope() as session:
                    DocumentRepository(session).assign_paper_to_collection(self.current_document["id"], target_coll.id)
                Toast.show_message(self, f"Added to '{name}'", "success")

    def _on_collection_filter_changed(self, index: int) -> None:
        self._selected_corpus_id = None
        self._selected_collection_id = self.collection_combo.currentData()
        self.refresh()

    def open_selected_pdf(self) -> None:
        if not self.current_document:
            return
        path = self.current_document.get("file_path", "")
        if not path or not Path(path).exists():
            QMessageBox.warning(self, "File Missing", "The document file was not found on disk.")
            return
        try:
            if sys.platform.startswith("win"):
                os.startfile(path)  # type: ignore[attr-defined]
            elif sys.platform == "darwin":
                subprocess.Popen(["open", path])
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception:
            QMessageBox.warning(self, "Error", "Could not open document with default system application.")

    def delete_selected(self) -> None:
        if not self.current_document:
            return
        response = QMessageBox.question(
            self,
            "Delete Paper",
            f"Delete '{self.current_document['title']}' and remove it from FAISS and FTS5 indices?",
            QMessageBox.Yes | QMessageBox.No,
        )
        if response != QMessageBox.Yes:
            return
        DocumentService(self.settings).delete_document(self.current_document["id"])
        self.current_document = None
        self._selected_doc_id = None
        self.details_title.setText("Select a paper")
        self.details_status_pill.hide()
        self.details_meta.setText("Metadata will appear here.")
        self.analysis_label.setText("No document selected.")
        self.details_text.clear()
        for btn in (
            self.open_button, self.open_reader_btn, self.reindex_btn,
            self.details_btn, self.review_meta_btn, self.analyze_btn,
            self.assign_coll_btn, self.delete_button,
        ):
            btn.setEnabled(False)
        self.refresh()
        Toast.show_message(self, "Paper deleted and indices cleaned", "info")

    def _show_import_error(self, filename: str, message: str) -> None:
        QMessageBox.warning(self, "Import Notice", f"{filename}\n\n{message}")
        self.status_message.emit(f"Import notice: {filename}")

    def _import_finished(self) -> None:
        self._worker = None
        self._worker_thread = None
        self.status_message.emit("Ready")
        self.changed.emit()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        mime: QMimeData = event.mimeData()
        if mime.hasUrls():
            for url in mime.urls():
                if Path(url.toLocalFile()).suffix.lower() in {".pdf", ".txt", ".md", ".docx", ".png", ".jpg"}:
                    event.acceptProposedAction()
                    self.drop_zone.setObjectName("DropZoneActive")
                    self.drop_zone.style().unpolish(self.drop_zone)
                    self.drop_zone.style().polish(self.drop_zone)
                    return
        event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self.drop_zone.setObjectName("DropZone")
        self.drop_zone.style().unpolish(self.drop_zone)
        self.drop_zone.style().polish(self.drop_zone)

    def dropEvent(self, event: QDropEvent) -> None:
        self.drop_zone.setObjectName("DropZone")
        self.drop_zone.style().unpolish(self.drop_zone)
        self.drop_zone.style().polish(self.drop_zone)
        mime: QMimeData = event.mimeData()
        paths = [
            url.toLocalFile()
            for url in mime.urls()
            if Path(url.toLocalFile()).suffix.lower() in {".pdf", ".txt", ".md", ".docx", ".png", ".jpg"}
        ] if mime.hasUrls() else []
        if paths:
            event.acceptProposedAction()
            self.import_paths(paths)
        else:
            event.ignore()

    def dispose(self) -> None:
        if self._reindex_worker and self._reindex_worker.isRunning():
            self._reindex_worker.wait(1500)
        if self._worker_thread and self._worker_thread.isRunning():
            self._worker_thread.quit()
            self._worker_thread.wait(1500)
