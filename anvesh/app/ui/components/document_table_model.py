from __future__ import annotations

from typing import Any

from PySide6.QtCore import QAbstractTableModel, QMimeData, QModelIndex, Qt


DOCUMENT_DRAG_MIME = "application/x-anvesh-document-id"


class DocumentTableModel(QAbstractTableModel):
    HEADERS = ["Title", "Authors", "Year", "Status", "Index", "Reading", "Priority", "Pages"]

    def __init__(self, documents: list[dict[str, Any]] | None = None):
        super().__init__()
        self._documents = documents or []

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return len(self._documents)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return len(self.HEADERS)

    def flags(self, index: QModelIndex) -> Qt.ItemFlags:
        base = super().flags(index)
        if index.isValid():
            return base | Qt.ItemIsDragEnabled
        return base

    def mimeTypes(self) -> list[str]:
        return [DOCUMENT_DRAG_MIME]

    def mimeData(self, indexes: list[QModelIndex]) -> QMimeData:
        mime = QMimeData()
        doc_ids = []
        seen = set()
        for idx in indexes:
            if idx.isValid() and 0 <= idx.row() < len(self._documents):
                did = self._documents[idx.row()].get("id", "")
                if did and did not in seen:
                    seen.add(did)
                    doc_ids.append(did)
        if doc_ids:
            mime.setData(DOCUMENT_DRAG_MIME, ",".join(doc_ids).encode("utf-8"))
        return mime

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole) -> Any:
        if not index.isValid() or not (0 <= index.row() < len(self._documents)):
            return None

        doc = self._documents[index.row()]
        col = index.column()

        if role == Qt.DisplayRole:
            if col == 0:
                return doc.get("title", "Untitled")
            if col == 1:
                return doc.get("authors") or "Unknown"
            if col == 2:
                return str(doc.get("year") or "—")
            if col == 3:
                return doc.get("status", "")
            if col == 4:
                return doc.get("indexing_status") or "Not indexed"
            if col == 5:
                return doc.get("reading_status", "Unread")
            if col == 6:
                return doc.get("priority", "Medium")
            if col == 7:
                return str(doc.get("page_count", 0))

        elif role == Qt.TextAlignmentRole:
            if col in (2, 3, 4, 5, 6, 7):
                return Qt.AlignCenter
            return Qt.AlignLeft | Qt.AlignVCenter

        elif role == Qt.UserRole:
            return doc.get("id")

        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.DisplayRole) -> Any:
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            if 0 <= section < len(self.HEADERS):
                return self.HEADERS[section]
        return None

    def set_documents(self, documents: list[dict[str, Any]]) -> None:
        self.beginResetModel()
        self._documents = documents
        self.endResetModel()

    def document_at(self, row: int) -> dict[str, Any] | None:
        if 0 <= row < len(self._documents):
            return self._documents[row]
        return None
