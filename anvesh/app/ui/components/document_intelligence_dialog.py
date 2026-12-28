from PySide6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QTabWidget, QWidget, 
    QLabel, QPushButton, QTreeWidget, QTreeWidgetItem, QFrame
)
from PySide6.QtCore import Qt

class DocumentIntelligenceDialog(QDialog):
    def __init__(self, document, intel_result, parent=None):
        super().__init__(parent)
        self.document = document
        self.intel_result = intel_result
        self.setWindowTitle(f"Intelligence Analysis - {document.title}")
        self.resize(800, 600)
        
        layout = QVBoxLayout(self)
        
        header_layout = QHBoxLayout()
        title_label = QLabel(f"Document Intelligence: {document.title}")
        title_label.setObjectName("PageTitle")
        header_layout.addWidget(title_label)
        
        score = getattr(self.intel_result, 'overall_quality_score', 0)
        score_label = QLabel(f"Quality Score: {score:.2f}")
        score_label.setObjectName("PrimaryButton" if score > 0.8 else "GoldButton")
        header_layout.addWidget(score_label, alignment=Qt.AlignmentFlag.AlignRight)
        
        layout.addLayout(header_layout)
        
        tabs = QTabWidget()
        layout.addWidget(tabs)
        
        # Overview Tab
        overview_tab = QWidget()
        overview_layout = QVBoxLayout(overview_tab)
        
        stats_frame = QFrame()
        stats_frame.setObjectName("Panel")
        stats_layout = QVBoxLayout(stats_frame)
        stats_layout.addWidget(QLabel(f"Sections Detected: {len(getattr(self.intel_result, 'sections', []))}"))
        stats_layout.addWidget(QLabel(f"Figures Detected: {len(getattr(self.intel_result, 'figures', []))}"))
        stats_layout.addWidget(QLabel(f"Tables Detected: {len(getattr(self.intel_result, 'tables', []))}"))
        stats_layout.addWidget(QLabel(f"References Detected: {len(getattr(self.intel_result, 'references', []))}"))
        overview_layout.addWidget(stats_frame)
        
        tabs.addTab(overview_tab, "Overview")
        
        # Structure Tab
        structure_tab = QWidget()
        structure_layout = QVBoxLayout(structure_tab)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Title", "Page"])
        
        sections = getattr(self.intel_result, 'sections', [])
        for sec in sections:
            item = QTreeWidgetItem([sec.title, str(sec.page_start)])
            self.tree.addTopLevelItem(item)
            
        structure_layout.addWidget(self.tree)
        tabs.addTab(structure_tab, "Structure")
        
        # AI Tab
        ai_tab = QWidget()
        ai_layout = QVBoxLayout(ai_tab)
        ai_layout.addWidget(QLabel("AI Enriched Synopsis and Figure Analysis will appear here (Enhanced/Deep mode)."))
        tabs.addTab(ai_tab, "AI Enrichment")
        
        # Close button
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()
        close_btn = QPushButton("Close")
        close_btn.clicked.connect(self.accept)
        btn_layout.addWidget(close_btn)
        layout.addLayout(btn_layout)
