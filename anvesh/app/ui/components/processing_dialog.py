from PySide6.QtWidgets import QDialog, QVBoxLayout, QLabel, QProgressBar, QHBoxLayout, QFrame
from PySide6.QtCore import Qt

class ProcessingDialog(QDialog):
    def __init__(self, parent=None, title="Document Intelligence Pipeline"):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.resize(400, 250)
        
        self.layout = QVBoxLayout(self)
        self.layout.setContentsMargins(20, 20, 20, 20)
        self.layout.setSpacing(15)
        
        self.title_label = QLabel(title)
        self.title_label.setObjectName("PageTitle")
        self.layout.addWidget(self.title_label)
        
        self.status_label = QLabel("Initializing pipeline...")
        self.status_label.setObjectName("BodyText")
        self.layout.addWidget(self.status_label)
        
        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.layout.addWidget(self.progress_bar)
        
        # Log frame
        self.log_frame = QFrame()
        self.log_frame.setObjectName("PanelFlat")
        self.log_layout = QVBoxLayout(self.log_frame)
        self.log_label = QLabel("")
        self.log_label.setObjectName("SmallLabel")
        self.log_label.setWordWrap(True)
        self.log_layout.addWidget(self.log_label)
        self.layout.addWidget(self.log_frame)
        
    def update_progress(self, percent: int, step_msg: str, log_msg: str = ""):
        self.progress_bar.setValue(percent)
        self.status_label.setText(step_msg)
        if log_msg:
            current = self.log_label.text()
            lines = current.split("\n")
            if len(lines) > 5:
                lines = lines[-5:]
            lines.append(f"✓ {log_msg}")
            self.log_label.setText("\n".join(lines))
