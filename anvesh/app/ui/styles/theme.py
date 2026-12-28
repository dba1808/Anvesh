"""
ANVESH Academic Research Design System.

Preserves the established visual identity:
- Clean white & off-white surfaces
- Professional charcoal & black text
- Deep navy for primary controls & key hierarchy
- Restrained gold strictly as an accent
- Subtle grey borders and consistent spacing
"""
from __future__ import annotations

# ─── Reusable Design Tokens ───────────────────────────────────────────────────

COLORS = {
    # Surfaces
    "bg_app": "#F6F7F9",
    "bg_surface": "#FFFFFF",
    "bg_subtle": "#F1F3F6",
    "bg_hover": "#ECEFF3",
    "bg_selected": "#EDF0F5",
    # Text
    "text_primary": "#111827",
    "text_secondary": "#374151",
    "text_muted": "#6B7280",
    "text_subtle": "#9CA3AF",
    "text_on_navy": "#FFFFFF",
    # Brand: Deep Navy
    "navy": "#0F1E36",
    "navy_hover": "#1A2E4C",
    "navy_pressed": "#0A1424",
    "navy_soft": "#EEF2F7",
    "navy_border": "#C5D0DF",
    # Accent: Restrained Academic Gold
    "gold": "#B58E24",
    "gold_bright": "#C9A227",
    "gold_soft": "#FCF9EE",
    "gold_border": "#E8D79C",
    "gold_text": "#7D6014",
    # Borders
    "border": "#D8DDE6",
    "border_subtle": "#E5E8EE",
    "border_strong": "#9CA7B8",
    # Semantic
    "success": "#157347",
    "success_soft": "#EEF7F2",
    "success_border": "#B7DFC9",
    "warning": "#9A6700",
    "warning_soft": "#FFF8E6",
    "warning_border": "#F0D38E",
    "danger": "#B42318",
    "danger_soft": "#FEF3F2",
    "danger_border": "#FECDCA",
}

SPACING = {
    "xs": 4,
    "sm": 8,
    "md": 12,
    "lg": 16,
    "xl": 24,
    "xxl": 32,
}

RADIUS = {
    "sm": 4,
    "md": 6,
    "lg": 8,
    "pill": 12,
}

DIMENSIONS = {
    "control_height": 34,
    "toolbar_height": 42,
    "tab_height": 34,
    "icon_sm": 14,
    "icon_md": 16,
    "icon_lg": 20,
    "splitter_handle": 6,
}

FONT_FAMILY = '"Segoe UI", "Inter", "Helvetica Neue", Arial, sans-serif'
MONO_FAMILY = '"Cascadia Code", "Consolas", "Courier New", monospace'


APP_STYLESHEET = f"""
/* ─── Base ─── */
QMainWindow, QWidget {{
    background: {COLORS['bg_app']};
    color: {COLORS['text_primary']};
    font-family: {FONT_FAMILY};
    font-size: 9.5pt;
}}

/* ─── Menu Bar ─── */
QMenuBar {{
    background: {COLORS['bg_surface']};
    border: none;
    border-bottom: 1px solid {COLORS['border_subtle']};
    padding: 2px 8px;
    font-size: 9pt;
    font-weight: 500;
}}
QMenuBar::item {{
    padding: 5px 10px;
    border-radius: {RADIUS['sm']}px;
    color: {COLORS['text_primary']};
}}
QMenuBar::item:selected {{
    background: {COLORS['bg_subtle']};
}}
QMenu {{
    background: {COLORS['bg_surface']};
    border: 1px solid {COLORS['border']};
    border-radius: {RADIUS['md']}px;
    padding: 4px 0;
}}
QMenu::item {{
    padding: 6px 24px 6px 14px;
    color: {COLORS['text_primary']};
    font-size: 9pt;
}}
QMenu::item:selected {{
    background: {COLORS['navy_soft']};
    color: {COLORS['navy']};
}}
QMenu::item:disabled {{
    color: {COLORS['text_subtle']};
}}
QMenu::separator {{
    height: 1px;
    background: {COLORS['border_subtle']};
    margin: 4px 10px;
}}

/* ─── Top Bar ─── */
QFrame#TopBar {{
    background: {COLORS['bg_surface']};
    border: none;
    border-bottom: 1px solid {COLORS['border']};
    margin: 0;
    border-radius: 0;
}}

/* ─── Buttons ─── */
QPushButton {{
    background: {COLORS['bg_surface']};
    border: 1px solid {COLORS['border']};
    border-radius: {RADIUS['md']}px;
    padding: 6px 14px;
    min-height: 20px;
    color: {COLORS['text_primary']};
    font-weight: 600;
    font-size: 9pt;
}}
QPushButton:hover {{
    background: {COLORS['bg_subtle']};
    border-color: {COLORS['border_strong']};
}}
QPushButton:pressed {{
    background: {COLORS['bg_hover']};
    border-color: {COLORS['navy']};
}}
QPushButton:disabled {{
    color: {COLORS['text_subtle']};
    background: {COLORS['bg_app']};
    border-color: {COLORS['border_subtle']};
}}
QPushButton:focus {{
    outline: none;
    border: 1.5px solid {COLORS['navy']};
}}
QPushButton:checked {{
    background: {COLORS['navy_soft']};
    border-color: {COLORS['navy']};
    color: {COLORS['navy']};
}}

QPushButton#TopBarActionPrimary, QPushButton#PrimaryButton {{
    background: {COLORS['navy']};
    border: 1px solid {COLORS['navy']};
    border-radius: {RADIUS['md']}px;
    padding: 6px 16px;
    color: {COLORS['text_on_navy']};
    font-weight: 600;
    font-size: 9pt;
}}
QPushButton#TopBarActionPrimary:hover, QPushButton#PrimaryButton:hover {{
    background: {COLORS['navy_hover']};
    border-color: {COLORS['gold']};
}}
QPushButton#TopBarActionPrimary:pressed, QPushButton#PrimaryButton:pressed {{
    background: {COLORS['navy_pressed']};
}}
QPushButton#TopBarActionPrimary:disabled, QPushButton#PrimaryButton:disabled {{
    background: {COLORS['bg_subtle']};
    border-color: {COLORS['border_subtle']};
    color: {COLORS['text_subtle']};
}}

QPushButton#TopBarActionSecondary {{
    background: {COLORS['bg_surface']};
    border: 1px solid {COLORS['border']};
    border-radius: {RADIUS['md']}px;
    padding: 6px 14px;
    color: {COLORS['text_primary']};
    font-weight: 600;
    font-size: 9pt;
}}
QPushButton#TopBarActionSecondary:hover {{
    background: {COLORS['bg_subtle']};
    border-color: {COLORS['border_strong']};
}}

QPushButton#TopBarActionIcon, QPushButton#IconButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: {RADIUS['md']}px;
    padding: 4px;
    min-height: 18px;
}}
QPushButton#TopBarActionIcon:hover, QPushButton#IconButton:hover {{
    background: {COLORS['bg_subtle']};
    border-color: {COLORS['border']};
}}
QPushButton#TopBarActionIcon:pressed, QPushButton#IconButton:pressed {{
    background: {COLORS['bg_hover']};
}}

QPushButton#GoldButton {{
    background: {COLORS['gold_soft']};
    border: 1px solid {COLORS['gold_border']};
    color: {COLORS['gold_text']};
    font-weight: 600;
    border-radius: {RADIUS['md']}px;
    padding: 6px 14px;
}}
QPushButton#GoldButton:hover {{
    background: #F9F2D8;
    border-color: {COLORS['gold']};
}}
QPushButton#GoldButton:disabled {{
    background: {COLORS['bg_app']};
    border-color: {COLORS['border_subtle']};
    color: {COLORS['text_subtle']};
}}

QPushButton#DangerButton {{
    background: {COLORS['bg_surface']};
    border: 1px solid {COLORS['danger_border']};
    color: {COLORS['danger']};
    font-weight: 600;
    border-radius: {RADIUS['md']}px;
    padding: 6px 14px;
}}
QPushButton#DangerButton:hover {{
    background: {COLORS['danger_soft']};
    border-color: {COLORS['danger']};
}}

QPushButton#LinkButton {{
    background: transparent;
    border: none;
    color: {COLORS['navy']};
    padding: 2px 0;
    font-weight: 600;
    text-align: left;
    min-height: 16px;
}}
QPushButton#LinkButton:hover {{
    color: {COLORS['gold_text']};
    text-decoration: underline;
}}

/* ─── Segmented / Toolbar Toggle Buttons ─── */
QPushButton#SegmentButton {{
    background: {COLORS['bg_surface']};
    border: 1px solid {COLORS['border']};
    color: {COLORS['text_secondary']};
    font-weight: 500;
    font-size: 8.5pt;
    padding: 4px 10px;
    border-radius: {RADIUS['sm']}px;
    min-height: 18px;
}}
QPushButton#SegmentButton:hover {{
    background: {COLORS['bg_subtle']};
    color: {COLORS['text_primary']};
}}
QPushButton#SegmentButton[active="true"], QPushButton#SegmentButton:checked {{
    background: {COLORS['navy']};
    border-color: {COLORS['navy']};
    color: {COLORS['text_on_navy']};
    font-weight: 600;
}}

/* ─── Text Inputs ─── */
QLineEdit, QSpinBox {{
    background: {COLORS['bg_surface']};
    border: 1px solid {COLORS['border']};
    border-radius: {RADIUS['md']}px;
    padding: 6px 11px;
    min-height: 20px;
    color: {COLORS['text_primary']};
    selection-background-color: {COLORS['navy_soft']};
    selection-color: {COLORS['navy']};
    font-size: 9.5pt;
}}
QLineEdit:focus, QSpinBox:focus {{
    border: 1.5px solid {COLORS['navy']};
    background: {COLORS['bg_surface']};
}}
QLineEdit:disabled, QSpinBox:disabled {{
    background: {COLORS['bg_app']};
    color: {COLORS['text_subtle']};
}}

QLineEdit#GlobalSearch {{
    background: {COLORS['bg_subtle']};
    border: 1px solid {COLORS['border']};
    border-radius: {RADIUS['md']}px;
    padding: 6px 14px;
    font-size: 9.5pt;
    color: {COLORS['text_primary']};
    min-width: 260px;
    max-width: 520px;
}}
QLineEdit#GlobalSearch:focus {{
    background: {COLORS['bg_surface']};
    border: 1.5px solid {COLORS['navy']};
}}

QTextEdit, QPlainTextEdit {{
    background: {COLORS['bg_surface']};
    border: 1px solid {COLORS['border']};
    border-radius: {RADIUS['md']}px;
    padding: 10px 12px;
    color: {COLORS['text_primary']};
    selection-background-color: {COLORS['gold_soft']};
    selection-color: {COLORS['text_primary']};
    font-size: 9.5pt;
}}
QTextEdit:focus, QPlainTextEdit:focus {{
    border: 1.5px solid {COLORS['navy']};
}}

/* ─── Lists & Trees ─── */
QListWidget, QTreeWidget {{
    background: {COLORS['bg_surface']};
    border: 1px solid {COLORS['border_subtle']};
    border-radius: {RADIUS['md']}px;
    padding: 4px;
    outline: none;
    font-size: 9pt;
    color: {COLORS['text_secondary']};
}}
QListWidget::item, QTreeWidget::item {{
    padding: 6px 8px;
    border-radius: {RADIUS['sm']}px;
    margin: 1px 0;
}}
QListWidget::item:hover, QTreeWidget::item:hover {{
    background: {COLORS['bg_subtle']};
    color: {COLORS['text_primary']};
}}
QListWidget::item:selected, QTreeWidget::item:selected {{
    background: {COLORS['navy_soft']};
    color: {COLORS['navy']};
    font-weight: 600;
}}

/* ─── Tables ─── */
QTableView, QTableWidget {{
    background: {COLORS['bg_surface']};
    border: 1px solid {COLORS['border']};
    border-radius: {RADIUS['md']}px;
    gridline-color: {COLORS['border_subtle']};
    selection-background-color: {COLORS['navy_soft']};
    selection-color: {COLORS['navy']};
    alternate-background-color: #FAFBFD;
    font-size: 9.2pt;
    outline: none;
}}
QTableView::item, QTableWidget::item {{
    padding: 5px 8px;
}}
QTableView::item:hover, QTableWidget::item:hover {{
    background: {COLORS['bg_subtle']};
}}
QHeaderView::section {{
    background: {COLORS['bg_subtle']};
    color: {COLORS['text_secondary']};
    border: none;
    border-right: 1px solid {COLORS['border_subtle']};
    border-bottom: 1px solid {COLORS['border']};
    padding: 8px 10px;
    font-weight: 600;
    font-size: 8.5pt;
}}

/* ─── Scroll Bars ─── */
QScrollBar:vertical {{
    background: transparent;
    border: none;
    width: 8px;
    margin: 0px;
}}
QScrollBar::handle:vertical {{
    background: {COLORS['border']};
    border-radius: 4px;
    min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{
    background: {COLORS['border_strong']};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{
    background: transparent;
    border: none;
    height: 8px;
    margin: 0px;
}}
QScrollBar::handle:horizontal {{
    background: {COLORS['border']};
    border-radius: 4px;
    min-width: 28px;
}}
QScrollBar::handle:horizontal:hover {{
    background: {COLORS['border_strong']};
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}

/* ─── Splitter ─── */
QSplitter::handle {{
    background: transparent;
}}
QSplitter::handle:horizontal {{
    width: {DIMENSIONS['splitter_handle']}px;
    border-left: 1px solid transparent;
    border-right: 1px solid transparent;
    margin: 4px 1px;
}}
QSplitter::handle:horizontal:hover {{
    background: {COLORS['gold_soft']};
    border-left: 1px solid {COLORS['gold']};
    border-right: 1px solid {COLORS['gold']};
}}
QSplitter::handle:vertical {{
    height: {DIMENSIONS['splitter_handle']}px;
    border-top: 1px solid transparent;
    border-bottom: 1px solid transparent;
    margin: 1px 4px;
}}
QSplitter::handle:vertical:hover {{
    background: {COLORS['gold_soft']};
    border-top: 1px solid {COLORS['gold']};
    border-bottom: 1px solid {COLORS['gold']};
}}

/* ─── Labels & Typography ─── */
QLabel {{
    background: transparent;
}}
QLabel#PageTitle {{
    font-size: 17pt;
    font-weight: 700;
    color: {COLORS['navy']};
    letter-spacing: -0.3px;
}}
QLabel#SectionTitle {{
    font-size: 10.5pt;
    font-weight: 700;
    color: {COLORS['navy']};
}}
QLabel#Subtitle {{
    font-size: 9.5pt;
    color: {COLORS['text_muted']};
    font-weight: 400;
}}
QLabel#MetricNumber {{
    font-size: 20pt;
    font-weight: 700;
    color: {COLORS['navy']};
}}
QLabel#MetricLabel {{
    font-size: 8.5pt;
    color: {COLORS['text_muted']};
    font-weight: 600;
}}
QLabel#SmallLabel {{
    font-size: 8.5pt;
    color: {COLORS['text_muted']};
    font-weight: 500;
}}
QLabel#BodyText {{
    font-size: 9.5pt;
    color: {COLORS['text_secondary']};
}}
QLabel#EmptyState {{
    font-size: 10pt;
    color: {COLORS['text_muted']};
    padding: 24px;
}}

/* ─── Panels & Cards (supports both legacy Panel and Card objectNames) ─── */
QFrame#Card, QFrame#Panel, QFrame#MetricCard {{
    background: {COLORS['bg_surface']};
    border: 1px solid {COLORS['border']};
    border-radius: {RADIUS['lg']}px;
}}
QFrame#CardFlat, QFrame#PanelFlat {{
    background: {COLORS['bg_app']};
    border: 1px solid {COLORS['border_subtle']};
    border-radius: {RADIUS['md']}px;
}}
QFrame#DropZone {{
    background: {COLORS['bg_surface']};
    border: 1.5px dashed {COLORS['border_strong']};
    border-radius: {RADIUS['lg']}px;
}}
QFrame#DropZoneActive {{
    background: {COLORS['gold_soft']};
    border: 2px dashed {COLORS['gold']};
    border-radius: {RADIUS['lg']}px;
}}
QFrame#Separator {{
    background: {COLORS['border_subtle']};
    max-height: 1px;
    min-height: 1px;
    border: none;
}}

/* ─── Status Bar ─── */
QStatusBar {{
    background: {COLORS['bg_surface']};
    border-top: 1px solid {COLORS['border']};
    color: {COLORS['text_muted']};
    font-size: 8.5pt;
    font-weight: 500;
    padding: 2px 12px;
}}

/* ─── Tooltips ─── */
QToolTip {{
    background: {COLORS['navy']};
    color: #FFFFFF;
    border: 1px solid #2A3F5F;
    border-radius: {RADIUS['sm']}px;
    padding: 5px 10px;
    font-size: 8.5pt;
}}

/* ─── Combo Box ─── */
QComboBox {{
    background: {COLORS['bg_surface']};
    border: 1px solid {COLORS['border']};
    border-radius: {RADIUS['md']}px;
    padding: 5px 10px;
    min-height: 22px;
    color: {COLORS['text_primary']};
    font-size: 9pt;
    font-weight: 500;
    min-width: 90px;
}}
QComboBox:hover {{
    border-color: {COLORS['border_strong']};
}}
QComboBox:focus {{
    border: 1.5px solid {COLORS['navy']};
}}
QComboBox::drop-down {{
    border: none;
    width: 20px;
}}
QComboBox QAbstractItemView {{
    background: {COLORS['bg_surface']};
    border: 1px solid {COLORS['border']};
    selection-background-color: {COLORS['navy_soft']};
    selection-color: {COLORS['navy']};
    padding: 4px;
    outline: none;
}}

/* ─── Progress Bar ─── */
QProgressBar {{
    background: {COLORS['bg_subtle']};
    border: none;
    border-radius: 2px;
    height: 4px;
    text-align: center;
}}
QProgressBar::chunk {{
    background: {COLORS['gold']};
    border-radius: 2px;
}}

/* ─── Tabs ─── */
QTabWidget::pane {{
    border: 1px solid {COLORS['border']};
    background: {COLORS['bg_surface']};
    border-radius: {RADIUS['md']}px;
    top: -1px;
}}
QTabBar::tab {{
    background: transparent;
    border: none;
    padding: 8px 16px;
    margin-right: 2px;
    color: {COLORS['text_muted']};
    font-size: 9pt;
    font-weight: 600;
    border-bottom: 2px solid transparent;
}}
QTabBar::tab:selected {{
    color: {COLORS['navy']};
    border-bottom: 2px solid {COLORS['gold']};
}}
QTabBar::tab:hover:!selected {{
    color: {COLORS['text_primary']};
    border-bottom: 2px solid {COLORS['border']};
}}

/* ─── Reading Containers ─── */
QFrame#AbstractContainer {{
    background: {COLORS['bg_surface']};
    border: 1px solid {COLORS['border_subtle']};
    border-radius: {RADIUS['md']}px;
    padding: 14px;
}}
QLabel#TopicPill {{
    background: {COLORS['bg_subtle']};
    color: {COLORS['text_secondary']};
    border: 1px solid {COLORS['border_subtle']};
    border-radius: {RADIUS['pill']}px;
    padding: 2px 10px;
    font-size: 8pt;
    font-weight: 500;
}}

/* ─── CheckBox ─── */
QCheckBox {{
    spacing: 7px;
    color: {COLORS['text_primary']};
    font-size: 9pt;
    font-weight: 500;
    background: transparent;
}}
QCheckBox::indicator {{
    width: 15px;
    height: 15px;
    border: 1px solid {COLORS['border_strong']};
    border-radius: 3px;
    background: {COLORS['bg_surface']};
}}
QCheckBox::indicator:hover {{
    border-color: {COLORS['navy']};
}}
QCheckBox::indicator:checked {{
    background: {COLORS['navy']};
    border-color: {COLORS['navy']};
}}

/* ─── Badges ─── */
QLabel#SourceBadge, QLabel#CitationBadge {{
    font-size: 8pt;
    font-weight: 600;
    color: {COLORS['text_secondary']};
    padding: 2px 7px;
    background: {COLORS['bg_subtle']};
    border: 1px solid {COLORS['border_subtle']};
    border-radius: {RADIUS['sm']}px;
}}
QLabel#GoldBadge {{
    font-size: 8pt;
    font-weight: 600;
    color: {COLORS['gold_text']};
    background: {COLORS['gold_soft']};
    border: 1px solid {COLORS['gold_border']};
    border-radius: {RADIUS['sm']}px;
    padding: 2px 7px;
}}
QLabel#RelevanceBadge, QLabel#ScopusBadge {{
    font-size: 8pt;
    font-weight: 600;
    color: {COLORS['navy']};
    background: {COLORS['navy_soft']};
    border: 1px solid {COLORS['navy_border']};
    border-radius: {RADIUS['sm']}px;
    padding: 2px 7px;
}}
QLabel#OABadge {{
    font-size: 8pt;
    font-weight: 600;
    color: {COLORS['success']};
    background: {COLORS['success_soft']};
    border: 1px solid {COLORS['success_border']};
    border-radius: {RADIUS['sm']}px;
    padding: 2px 7px;
}}
QLabel#PaywallBadge {{
    font-size: 8pt;
    font-weight: 500;
    color: {COLORS['text_muted']};
    background: {COLORS['bg_subtle']};
    border: 1px solid {COLORS['border']};
    border-radius: {RADIUS['sm']}px;
    padding: 2px 7px;
}}
QLabel#DocTypeBadge {{
    font-size: 8pt;
    font-weight: 600;
    color: {COLORS['text_secondary']};
    background: {COLORS['bg_subtle']};
    border: 1px solid {COLORS['border']};
    border-radius: {RADIUS['sm']}px;
    padding: 2px 7px;
}}
QFrame#StatsPanel {{
    background: {COLORS['bg_app']};
    border: 1px solid {COLORS['border_subtle']};
    border-radius: {RADIUS['md']}px;
    padding: 6px 12px;
}}
QLabel#CodeBlock {{
    background: {COLORS['bg_app']};
    border: 1px solid {COLORS['border_subtle']};
    border-radius: {RADIUS['md']}px;
    padding: 10px 12px;
    font-family: {MONO_FAMILY};
    font-size: 8.5pt;
    color: {COLORS['text_secondary']};
}}
QGroupBox {{
    border: 1px solid {COLORS['border_subtle']};
    border-radius: {RADIUS['md']}px;
    margin-top: 10px;
    padding-top: 10px;
    font-weight: 600;
    color: {COLORS['navy']};
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
}}
"""
