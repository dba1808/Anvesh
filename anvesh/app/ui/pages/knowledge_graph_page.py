from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from anvesh.app.ui.workspace.workspace_tab import WorkspaceTab

from anvesh.app.database.session import session_scope
from anvesh.app.repositories.document_repository import DocumentRepository


class KnowledgeGraphPage(WorkspaceTab):
    def __init__(self, tab_id: str, title: str, icon_name: str):
        super().__init__(tab_id, title, icon_name)
        self._build()
        self.refresh()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)

        title = QLabel("Knowledge Graph")
        title.setObjectName("PageTitle")
        layout.addWidget(title)

        subtitle = QLabel("Explore relationships between papers, authors, and topics")
        subtitle.setObjectName("Subtitle")
        layout.addWidget(subtitle)

        sep = QFrame()
        sep.setObjectName("Separator")
        layout.addWidget(sep)

        # Entity counts panel
        self.counts_panel = QFrame()
        self.counts_panel.setObjectName("Panel")
        counts_layout = QVBoxLayout(self.counts_panel)
        counts_layout.setContentsMargins(20, 16, 20, 16)
        counts_layout.setSpacing(8)

        counts_title = QLabel("Indexed Entities")
        counts_title.setObjectName("SectionTitle")
        counts_layout.addWidget(counts_title)

        self.counts_label = QLabel()
        self.counts_label.setObjectName("BodyText")
        self.counts_label.setWordWrap(True)
        counts_layout.addWidget(self.counts_label)

        layout.addWidget(self.counts_panel)

        # Future state
        future_panel = QFrame()
        future_panel.setObjectName("PanelFlat")
        future_layout = QVBoxLayout(future_panel)
        future_layout.setContentsMargins(20, 16, 20, 16)
        future_layout.setSpacing(8)

        future_label = QLabel(
            "Your knowledge graph will become available as papers are processed "
            "and relationships are extracted.\n\n"
            "Coming next:\n"
            "· Citation graph visualization\n"
            "· Author collaboration networks\n"
            "· Concept maps\n"
            "· Research community detection"
        )
        future_label.setObjectName("EmptyState")
        future_label.setWordWrap(True)
        future_layout.addWidget(future_label)
        layout.addWidget(future_panel)

        layout.addStretch()

    def refresh(self) -> None:
        try:
            with session_scope() as session:
                repo = DocumentRepository(session)
                counts = repo.counts_by_status()
                author_count = repo.unique_author_count()
                concept_count = len(repo.unique_concepts())

            lines = [
                f"Papers: {counts.get('total', 0)}",
                f"Authors: {author_count}",
                f"Topics: {concept_count}",
            ]
            self.counts_label.setText("\n".join(lines))
        except Exception:
            self.counts_label.setText("Papers: 0\nAuthors: 0\nTopics: 0")
