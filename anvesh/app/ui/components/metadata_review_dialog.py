from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from anvesh.app.database.session import session_scope
from anvesh.app.repositories.document_repository import DocumentRepository


class MetadataReviewDialog(QDialog):
    """Allows researchers to inspect provenance/confidence per field and perform non-destructive corrections."""

    def __init__(self, document_id: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.document_id = document_id
        self.setWindowTitle("Metadata Review & Provenance")
        self.resize(750, 580)
        self.setMinimumSize(600, 450)
        self._inputs: dict[str, QLineEdit | QTextEdit] = {}
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        # Header
        title = QLabel("Metadata Provenance & Review")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        subtitle = QLabel(
            "Review extraction source and confidence level for each field. "
            "Manual corrections are saved as 'User edited' without erasing historical provenance."
        )
        subtitle.setObjectName("Subtitle")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        sep = QFrame()
        sep.setObjectName("Separator")
        layout.addWidget(sep)

        # Load document and provenance records
        with session_scope() as session:
            repo = DocumentRepository(session)
            doc = repo.get(self.document_id)
            if not doc:
                QMessageBox.critical(self, "Error", "Document not found.")
                self.reject()
                return
            doc_data = doc.to_dict()
            provenance_records = repo.get_metadata_provenance(self.document_id)

        # Map current provenance info by field
        prov_map: dict[str, dict] = {}
        for p in provenance_records:
            if p.field_name not in prov_map or p.is_current:
                prov_map[p.field_name] = {
                    "source": p.source,
                    "confidence": p.confidence,
                    "match_score": p.identity_match_score,
                }

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        form_widget = QWidget()
        form_layout = QVBoxLayout(form_widget)
        form_layout.setSpacing(16)

        fields = [
            ("title", "Title", doc_data.get("title", ""), False),
            ("authors", "Authors", doc_data.get("authors", ""), False),
            ("year", "Publication Year", str(doc_data.get("year") or ""), False),
            ("journal", "Journal / Venue", doc_data.get("journal", ""), False),
            ("doi", "DOI", doc_data.get("doi", ""), False),
            ("abstract", "Abstract", doc_data.get("abstract", ""), True),
        ]

        for field_name, label_text, current_val, is_multiline in fields:
            p_info = prov_map.get(field_name, {"source": "PDF extraction", "confidence": "Medium"})
            src_str = p_info["source"]
            conf_str = p_info["confidence"]

            card = QFrame()
            card.setObjectName("Panel")
            c_layout = QVBoxLayout(card)
            c_layout.setContentsMargins(16, 12, 16, 12)
            c_layout.setSpacing(6)

            # Field header row: Label + Source & Confidence Badges
            hdr_row = QHBoxLayout()
            f_label = QLabel(label_text)
            f_label.setObjectName("SectionTitle")
            hdr_row.addWidget(f_label)

            hdr_row.addStretch()

            src_badge = QLabel(f"Source: {src_str}")
            src_badge.setObjectName("SourceBadge")
            hdr_row.addWidget(src_badge)

            conf_badge = QLabel(f"Confidence: {conf_str}")
            conf_badge.setObjectName("SourceBadge")
            conf_colors = {
                "High": "background: #ECFDF5; color: #065F46; border: 1px solid #A7F3D0;",
                "Medium": "background: #FEF3C7; color: #92400E; border: 1px solid #FDE68A;",
                "Low": "background: #FEE2E2; color: #991B1B; border: 1px solid #FECACA;",
            }
            conf_badge.setStyleSheet(conf_colors.get(conf_str, "") + " font-size: 8pt; padding: 2px 8px; border-radius: 3px;")
            hdr_row.addWidget(conf_badge)
            c_layout.addLayout(hdr_row)

            if is_multiline:
                text_input = QTextEdit()
                text_input.setPlainText(current_val)
                text_input.setMaximumHeight(120)
                self._inputs[field_name] = text_input
                c_layout.addWidget(text_input)
            else:
                line_input = QLineEdit()
                line_input.setText(current_val)
                self._inputs[field_name] = line_input
                c_layout.addWidget(line_input)

            form_layout.addWidget(card)

        form_layout.addStretch()
        scroll.setWidget(form_widget)
        layout.addWidget(scroll, 1)

        # Buttons
        btn_row = QHBoxLayout()
        btn_row.addStretch()

        cancel_btn = QPushButton("Cancel")
        cancel_btn.clicked.connect(self.reject)
        btn_row.addWidget(cancel_btn)

        save_btn = QPushButton("Save Corrections")
        save_btn.setObjectName("PrimaryButton")
        save_btn.clicked.connect(self._save_changes)
        btn_row.addWidget(save_btn)

        layout.addLayout(btn_row)

    def _save_changes(self) -> None:
        try:
            with session_scope() as session:
                repo = DocumentRepository(session)
                for field_name, input_widget in self._inputs.items():
                    if isinstance(input_widget, QTextEdit):
                        val = input_widget.toPlainText().strip()
                    else:
                        val = input_widget.text().strip()
                    repo.update_metadata_field(self.document_id, field_name, val)
            QMessageBox.information(self, "Metadata Updated", "Corrections saved with 'User edited' provenance.")
            self.accept()
        except Exception as exc:
            QMessageBox.critical(self, "Save Failed", f"Could not update metadata: {exc}")
