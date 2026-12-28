from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from anvesh.app.database.session import session_scope
from anvesh.app.repositories.document_repository import DocumentRepository
from anvesh.app.services.trail_service import TrailService


class _MetricCard(QFrame):
    def __init__(self, label: str):
        super().__init__()
        self.setObjectName("MetricCard")
        self.setStyleSheet("""
            QFrame#MetricCard {
                background: #FFFFFF;
                border: 1.5px solid #0F172A;
                border-radius: 8px;
            }
            QFrame#MetricCard:hover {
                border: 2px solid #D97706;
                background: #FFFDF7;
            }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(4)
        self.number = QLabel("0")
        self.number.setObjectName("MetricNumber")
        caption = QLabel(label)
        caption.setObjectName("MetricLabel")
        layout.addWidget(self.number)
        layout.addWidget(caption)


class OverviewPage(QWidget):
    def __init__(self, import_callback, navigate_callback=None):
        super().__init__()
        self.import_callback = import_callback
        self.navigate_callback = navigate_callback
        self.metrics: dict[str, _MetricCard] = {}
        self._build()
        self.refresh()

    def _build(self) -> None:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)

        content = QWidget()
        layout = QVBoxLayout(content)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(24)

        # Greeting
        self.greeting_label = QLabel()
        self.greeting_label.setObjectName("PageTitle")
        layout.addWidget(self.greeting_label)

        subtitle = QLabel("Your research workspace overview")
        subtitle.setObjectName("Subtitle")
        layout.addWidget(subtitle)

        # Separator
        sep = QFrame()
        sep.setObjectName("Separator")
        layout.addWidget(sep)

        # Metrics Grid
        metrics_layout = QGridLayout()
        metrics_layout.setSpacing(12)
        metric_defs = [
            ("total", "Papers in Library"),
            ("authors", "Unique Authors"),
            ("concepts", "Research Topics"),
            ("reading", "Active Reading"),
        ]
        for i, (key, label) in enumerate(metric_defs):
            card = _MetricCard(label)
            self.metrics[key] = card
            metrics_layout.addWidget(card, 0, i)
        layout.addLayout(metrics_layout)

        # Continue Research / Recent Papers
        recent_panel = QFrame()
        recent_panel.setObjectName("Panel")
        recent_layout = QVBoxLayout(recent_panel)
        recent_layout.setContentsMargins(20, 16, 20, 16)
        recent_layout.setSpacing(8)
        recent_title = QLabel("Recent Literature")
        recent_title.setObjectName("SectionTitle")
        recent_layout.addWidget(recent_title)
        self.recent_list = QLabel()
        self.recent_list.setObjectName("BodyText")
        self.recent_list.setWordWrap(True)
        recent_layout.addWidget(self.recent_list)
        layout.addWidget(recent_panel)

        # Research Activity Trail
        trail_panel = QFrame()
        trail_panel.setObjectName("Panel")
        trail_layout = QVBoxLayout(trail_panel)
        trail_layout.setContentsMargins(20, 16, 20, 16)
        trail_layout.setSpacing(8)
        trail_title = QLabel("Research Activity Trail")
        trail_title.setObjectName("SectionTitle")
        trail_layout.addWidget(trail_title)
        self.trail_list = QLabel()
        self.trail_list.setObjectName("BodyText")
        self.trail_list.setWordWrap(True)
        trail_layout.addWidget(self.trail_list)
        layout.addWidget(trail_panel)

        # Empty state actions
        self.empty_panel = QFrame()
        self.empty_panel.setObjectName("Panel")
        empty_layout = QVBoxLayout(self.empty_panel)
        empty_layout.setContentsMargins(20, 20, 20, 20)
        empty_layout.setSpacing(12)
        empty_label = QLabel("Your research library is empty.\n\nStart by discovering or importing academic papers.")
        empty_label.setObjectName("EmptyState")
        empty_label.setWordWrap(True)
        empty_layout.addWidget(empty_label)
        btn_row = QHBoxLayout()
        if self.navigate_callback:
            discover_btn = QPushButton("Discover Research")
            discover_btn.setObjectName("PrimaryButton")
            discover_btn.clicked.connect(lambda: self.navigate_callback(2))
            btn_row.addWidget(discover_btn)
        import_btn = QPushButton("Import PDF")
        import_btn.clicked.connect(self.import_callback)
        btn_row.addWidget(import_btn)
        btn_row.addStretch()
        empty_layout.addLayout(btn_row)
        layout.addWidget(self.empty_panel)

        layout.addStretch()

        scroll.setWidget(content)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(scroll)

    def _greeting(self) -> str:
        hour = datetime.now().hour
        if hour < 12:
            return "Good morning"
        elif hour < 17:
            return "Good afternoon"
        else:
            return "Good evening"

    def refresh(self) -> None:
        self.greeting_label.setText(self._greeting())

        reading_count = 0
        try:
            with session_scope() as session:
                repo = DocumentRepository(session)
                counts = repo.counts_by_status()
                author_count = repo.unique_author_count()
                concept_count = len(repo.unique_concepts())
                all_docs = repo.list_all()
                reading_count = sum(1 for d in all_docs if d.reading_status in {"Reading", "Unread"})
                recent = [doc.to_dict() for doc in repo.recent(5)]
        except Exception:
            counts = {"total": 0}
            author_count = 0
            concept_count = 0
            recent = []

        self.metrics["total"].number.setText(str(counts.get("total", 0)))
        self.metrics["authors"].number.setText(str(author_count))
        self.metrics["concepts"].number.setText(str(concept_count))
        self.metrics["reading"].number.setText(str(reading_count))

        total = counts.get("total", 0)
        self.empty_panel.setVisible(total == 0)

        if recent:
            lines = []
            for doc in recent:
                status = doc.get("reading_status") or doc.get("status", "")
                prio = doc.get("priority", "Medium")
                year_str = f" ({doc['year']})" if doc.get("year") else ""
                lines.append(f"• {doc['title']}{year_str}  —  [{status} · Priority: {prio}]")
            self.recent_list.setText("\n".join(lines))
        else:
            self.recent_list.setText("No papers in library yet.")

        # Trail
        trail = TrailService.recent(10)
        if trail:
            trail_lines = []
            for entry in trail:
                ts = entry["created_at"]
                time_str = ts.strftime("%H:%M") if ts else ""
                action = entry["action"].capitalize()
                trail_lines.append(f"{time_str}  {action}: {entry['target_title']}")
            self.trail_list.setText("\n".join(trail_lines))
        else:
            self.trail_list.setText("No research activity recorded yet.")
