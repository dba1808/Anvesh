from __future__ import annotations

import logging
from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy import select

from anvesh.app.database.session import session_scope
from anvesh.app.models.document import Document
from anvesh.app.services.research.corpus_service import CorpusService
from anvesh.app.ui.styles.theme import COLORS

logger = logging.getLogger(__name__)


class CorpusManagerDialog(QDialog):
    """Dialog to create, edit membership of, view, and delete research corpora."""

    corpus_selected = Signal(str)  # corpus_id

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Research Corpus Manager")
        self.resize(840, 560)
        self._active_corpus_id: Optional[str] = None
        self._build_ui()
        self.refresh()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)

        title = QLabel("Research Corpora")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        desc = QLabel(
            "Group papers into focused corpora for scoped hybrid retrieval, keyword search, and semantic ranking."
        )
        desc.setObjectName("Subtitle")
        desc.setWordWrap(True)
        layout.addWidget(desc)

        splitter = QSplitter(Qt.Horizontal)

        # Left: Corpus Table
        left_panel = QWidget()
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(8)

        self.table = QTableWidget()
        self.table.setColumnCount(4)
        self.table.setHorizontalHeaderLabels(["Name", "Description", "Papers", "Chunks"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeToContents)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.itemSelectionChanged.connect(self._on_corpus_row_selected)
        left_layout.addWidget(self.table, 1)

        form_title = QLabel("Create New Corpus")
        form_title.setObjectName("SectionTitle")
        left_layout.addWidget(form_title)

        self.name_input = QLineEdit()
        self.name_input.setPlaceholderText("Corpus name (e.g. Image Forgery Detection)")
        left_layout.addWidget(self.name_input)

        self.desc_input = QLineEdit()
        self.desc_input.setPlaceholderText("Brief description of the research question or scope...")
        left_layout.addWidget(self.desc_input)

        create_row = QHBoxLayout()
        self.create_btn = QPushButton("Create Corpus")
        self.create_btn.clicked.connect(self._create_corpus)
        create_row.addWidget(self.create_btn)
        create_row.addStretch()
        left_layout.addLayout(create_row)

        splitter.addWidget(left_panel)

        # Right: Paper Membership Check-list
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(6, 0, 0, 0)
        right_layout.setSpacing(8)

        self.member_header = QLabel("Papers in Selected Corpus")
        self.member_header.setObjectName("SectionTitle")
        right_layout.addWidget(self.member_header)

        self.doc_list = QListWidget()
        self.doc_list.setToolTip("Check papers to include in this corpus, then click Save Membership.")
        right_layout.addWidget(self.doc_list, 1)

        save_member_row = QHBoxLayout()
        self.save_members_btn = QPushButton("Save Membership")
        self.save_members_btn.setObjectName("GoldButton")
        self.save_members_btn.setEnabled(False)
        self.save_members_btn.clicked.connect(self._save_membership)
        save_member_row.addWidget(self.save_members_btn)
        save_member_row.addStretch()
        right_layout.addLayout(save_member_row)

        splitter.addWidget(right_panel)
        splitter.setSizes([470, 320])
        layout.addWidget(splitter, 1)

        # Bottom Actions
        btn_row = QHBoxLayout()
        self.select_btn = QPushButton("Use Selected Corpus")
        self.select_btn.setObjectName("PrimaryButton")
        self.select_btn.clicked.connect(self._on_select)
        btn_row.addWidget(self.select_btn)

        self.delete_btn = QPushButton("Delete Corpus")
        self.delete_btn.setObjectName("DangerButton")
        self.delete_btn.clicked.connect(self._delete_corpus)
        btn_row.addWidget(self.delete_btn)

        btn_row.addStretch()
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)
        layout.addLayout(btn_row)

    def refresh(self) -> None:
        keep_id = self._active_corpus_id
        with session_scope() as session:
            service = CorpusService(session)
            corpora = service.list_corpora()
            self.table.setRowCount(len(corpora))
            select_row = 0 if corpora else -1
            for i, c in enumerate(corpora):
                stats = service.get_corpus_stats(c.id)
                name_item = QTableWidgetItem(c.name)
                name_item.setData(Qt.UserRole, c.id)
                self.table.setItem(i, 0, name_item)
                self.table.setItem(i, 1, QTableWidgetItem(c.description))
                self.table.setItem(i, 2, QTableWidgetItem(str(stats["document_count"])))
                self.table.setItem(i, 3, QTableWidgetItem(str(stats["chunk_count"])))
                if keep_id and c.id == keep_id:
                    select_row = i

        if select_row >= 0:
            self.table.selectRow(select_row)
        else:
            self._active_corpus_id = None
            self.doc_list.clear()
            self.save_members_btn.setEnabled(False)
            self.member_header.setText("Papers in Selected Corpus")

    def _on_corpus_row_selected(self) -> None:
        row = self.table.currentRow()
        if row < 0:
            self._active_corpus_id = None
            self.doc_list.clear()
            self.save_members_btn.setEnabled(False)
            return
        item = self.table.item(row, 0)
        if not item:
            return
        self._active_corpus_id = item.data(Qt.UserRole)
        self.member_header.setText(f"Papers in '{item.text()}'")
        self._load_membership_list(self._active_corpus_id)

    def _load_membership_list(self, corpus_id: str) -> None:
        self.doc_list.clear()
        with session_scope() as session:
            service = CorpusService(session)
            member_ids = {d.id for d in service.get_corpus_documents(corpus_id)}
            all_docs = session.scalars(select(Document).order_by(Document.title)).all()
            for d in all_docs:
                label = d.title or "Untitled"
                if d.year:
                    label += f" ({d.year})"
                li = QListWidgetItem(label)
                li.setData(Qt.UserRole, d.id)
                li.setFlags(li.flags() | Qt.ItemIsUserCheckable)
                li.setCheckState(Qt.Checked if d.id in member_ids else Qt.Unchecked)
                self.doc_list.addItem(li)
        self.save_members_btn.setEnabled(True)

    def _save_membership(self) -> None:
        if not self._active_corpus_id:
            return
        checked_ids: list[str] = []
        unchecked_ids: list[str] = []
        for i in range(self.doc_list.count()):
            li = self.doc_list.item(i)
            doc_id = li.data(Qt.UserRole)
            if li.checkState() == Qt.Checked:
                checked_ids.append(doc_id)
            else:
                unchecked_ids.append(doc_id)

        with session_scope() as session:
            service = CorpusService(session)
            if checked_ids:
                service.add_documents_to_corpus(self._active_corpus_id, checked_ids)
            if unchecked_ids:
                service.remove_documents_from_corpus(self._active_corpus_id, unchecked_ids)
            session.commit()
        self.refresh()

    def _create_corpus(self) -> None:
        name = self.name_input.text().strip()
        desc = self.desc_input.text().strip()
        if not name:
            QMessageBox.warning(self, "Required", "Please enter a name for the research corpus.")
            return

        with session_scope() as session:
            service = CorpusService(session)
            try:
                corpus = service.create_corpus(name=name, description=desc)
                self._active_corpus_id = corpus.id
                session.commit()
                self.name_input.clear()
                self.desc_input.clear()
            except Exception as exc:
                QMessageBox.warning(self, "Error", f"Failed to create corpus: {exc}")
                return
        self.refresh()

    def _on_select(self) -> None:
        row = self.table.currentRow()
        if row < 0:
            QMessageBox.information(self, "Select", "Please select a corpus from the list.")
            return
        item = self.table.item(row, 0)
        corpus_id = item.data(Qt.UserRole)
        self.corpus_selected.emit(corpus_id)
        self.accept()

    def _delete_corpus(self) -> None:
        row = self.table.currentRow()
        if row < 0:
            return
        item = self.table.item(row, 0)
        corpus_id = item.data(Qt.UserRole)
        name = item.text()

        confirm = QMessageBox.question(
            self,
            "Confirm Delete",
            f"Delete corpus '{name}'? (Documents in your library will not be deleted.)",
            QMessageBox.Yes | QMessageBox.No,
        )
        if confirm == QMessageBox.Yes:
            with session_scope() as session:
                CorpusService(session).delete_corpus(corpus_id)
                session.commit()
            self._active_corpus_id = None
            self.refresh()
