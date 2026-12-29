"""Reusable compact widgets for DRISHTI Settings Control Centre sections."""
from __future__ import annotations

from typing import Callable, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from anvesh.app.ui.settings.settings_repository import SettingsRepository
from anvesh.app.ui.settings.settings_schema import SettingSpec
from anvesh.app.ui.styles.theme import COLORS


class MetricTile(QFrame):
    """Compact dashboard KPI tile with zero excessive padding."""

    def __init__(self, label: str, value: str = "—", sub: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("MetricCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(2)

        lbl = QLabel(label.upper())
        lbl.setObjectName("MetricLabel")
        layout.addWidget(lbl)

        self.value_label = QLabel(value)
        self.value_label.setStyleSheet(f"font-size: 15pt; font-weight: 700; color: {COLORS['navy']};")
        layout.addWidget(self.value_label)

        self.sub_label = QLabel(sub)
        self.sub_label.setObjectName("SmallLabel")
        self.sub_label.setWordWrap(True)
        self.sub_label.setVisible(bool(sub))
        layout.addWidget(self.sub_label)

    def set_value(self, value: str, sub: str = "") -> None:
        self.value_label.setText(value)
        self.value_label.setStyleSheet(f"font-size: 15pt; font-weight: 700; color: {COLORS['navy']};")
        self.sub_label.setText(sub)
        self.sub_label.setVisible(bool(sub))


class SettingsGroupCard(QFrame):
    """Compact, well-proportioned settings group panel with header."""

    def __init__(self, title: str, subtitle: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("Panel")
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(16, 12, 16, 12)
        self.body.setSpacing(8)

        hdr = QLabel(title)
        hdr.setObjectName("SectionTitle")
        self.body.addWidget(hdr)

        if subtitle:
            sub = QLabel(subtitle)
            sub.setObjectName("SmallLabel")
            sub.setWordWrap(True)
            self.body.addWidget(sub)

    def add_row(self, widget_or_layout) -> None:
        if isinstance(widget_or_layout, QWidget):
            self.body.addWidget(widget_or_layout)
        else:
            self.body.addLayout(widget_or_layout)

    def add_spec(
        self,
        spec: SettingSpec,
        repo: SettingsRepository,
        on_changed: Optional[Callable[[str, object], None]] = None,
    ) -> QWidget:
        row = SettingRow(spec, repo, on_changed=on_changed)
        self.body.addWidget(row)
        return row


class SettingRow(QWidget):
    """Single horizontal settings control row bound directly to SettingsRepository."""

    def __init__(
        self,
        spec: SettingSpec,
        repo: SettingsRepository,
        on_changed: Optional[Callable[[str, object], None]] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.spec = spec
        self.repo = repo
        self._on_changed = on_changed
        self.setProperty("setting_key", spec.key)
        self.setToolTip(spec.description)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 3, 0, 3)
        layout.setSpacing(12)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(1)
        lbl = QLabel(spec.label)
        lbl.setStyleSheet("font-weight: 600;")
        text_col.addWidget(lbl)
        desc = QLabel(spec.description)
        desc.setObjectName("SmallLabel")
        desc.setWordWrap(True)
        text_col.addWidget(desc)
        layout.addLayout(text_col, 1)

        current = repo.get(spec.key)
        self.control: QWidget

        if spec.value_type == "bool":
            cb = QCheckBox()
            cb.setChecked(bool(current))
            cb.toggled.connect(self._save_value)
            self.control = cb
            layout.addWidget(cb)
        elif spec.value_type == "int":
            sp = QSpinBox()
            sp.setRange(int(spec.min_val if spec.min_val is not None else 0), int(spec.max_val if spec.max_val is not None else 99999))
            sp.setValue(int(current))
            sp.setFixedWidth(96)
            sp.valueChanged.connect(self._save_value)
            self.control = sp
            layout.addWidget(sp)
        elif spec.value_type == "float":
            dsp = QDoubleSpinBox()
            dsp.setDecimals(1)
            dsp.setSingleStep(0.1)
            dsp.setRange(float(spec.min_val if spec.min_val is not None else 0.0), float(spec.max_val if spec.max_val is not None else 100.0))
            dsp.setValue(float(current))
            dsp.setFixedWidth(96)
            dsp.valueChanged.connect(self._save_value)
            self.control = dsp
            layout.addWidget(dsp)
        elif spec.value_type == "choice":
            cmb = QComboBox()
            cmb.addItems(list(spec.choices))
            cmb.setCurrentText(str(current))
            cmb.setMinimumWidth(160)
            cmb.currentTextChanged.connect(self._save_value)
            self.control = cmb
            layout.addWidget(cmb)
        elif spec.value_type == "path":
            wrap = QWidget()
            wl = QHBoxLayout(wrap)
            wl.setContentsMargins(0, 0, 0, 0)
            wl.setSpacing(6)
            le = QLineEdit(str(current or ""))
            le.setPlaceholderText("(default workspace path)")
            le.setMinimumWidth(200)
            le.editingFinished.connect(lambda: self._save_value(le.text().strip()))
            browse = QPushButton("Browse…")
            browse.clicked.connect(lambda: self._browse_dir(le))
            wl.addWidget(le, 1)
            wl.addWidget(browse)
            self.control = le
            layout.addWidget(wrap)
        else:
            le = QLineEdit(str(current or ""))
            le.setMinimumWidth(220)
            le.editingFinished.connect(lambda: self._save_value(le.text().strip()))
            self.control = le
            layout.addWidget(le)

    def _browse_dir(self, le: QLineEdit) -> None:
        chosen = QFileDialog.getExistingDirectory(self, f"Select {self.spec.label}", le.text() or "")
        if chosen:
            le.setText(chosen)
            self._save_value(chosen)

    def _save_value(self, value) -> None:
        ok, err = self.repo.set(self.spec.key, value)
        if ok and self._on_changed:
            self._on_changed(self.spec.key, value)
        elif not ok:
            self.setToolTip(err)

    def reload_from_repo(self) -> None:
        val = self.repo.get(self.spec.key)
        c = self.control
        c.blockSignals(True)
        if isinstance(c, QCheckBox):
            c.setChecked(bool(val))
        elif isinstance(c, QSpinBox):
            c.setValue(int(val))
        elif isinstance(c, QDoubleSpinBox):
            c.setValue(float(val))
        elif isinstance(c, QComboBox):
            c.setCurrentText(str(val))
        elif isinstance(c, QLineEdit):
            c.setText(str(val or ""))
        c.blockSignals(False)


class CollapsibleSection(QFrame):
    """Smooth compact expandable advanced section."""

    def __init__(self, title: str, expanded: bool = False, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("PanelFlat")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 8, 12, 8)
        outer.setSpacing(6)

        self.toggle_btn = QPushButton(f"{'▾' if expanded else '▸'}  {title}")
        self.toggle_btn.setObjectName("LinkButton")
        self.toggle_btn.clicked.connect(self._toggle)
        self._title = title
        outer.addWidget(self.toggle_btn)

        self.content = QWidget()
        self.content_layout = QVBoxLayout(self.content)
        self.content_layout.setContentsMargins(4, 2, 4, 4)
        self.content_layout.setSpacing(6)
        self.content.setVisible(expanded)
        outer.addWidget(self.content)

    def _toggle(self) -> None:
        vis = not self.content.isVisible()
        self.content.setVisible(vis)
        self.toggle_btn.setText(f"{'▾' if vis else '▸'}  {self._title}")
