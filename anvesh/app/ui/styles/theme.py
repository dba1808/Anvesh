"""
DRISHTI Academic Research Design System.

Supports cohesive Light and Dark palettes (plus System detection),
configurable density, base font size, and restrained gold accent intensity.
Exports `COLORS` and `APP_STYLESHEET` for full backward compatibility.
"""
from __future__ import annotations

from typing import Dict

from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QApplication

LIGHT_COLORS: Dict[str, str] = {
    "bg_app": "#F7F8FA",
    "bg_surface": "#FFFFFF",
    "bg_subtle": "#F0F2F6",
    "bg_hover": "#E8ECF2",
    "bg_selected": "#EAEEF5",
    "text_primary": "#182334",
    "text_secondary": "#374354",
    "text_muted": "#697586",
    "text_subtle": "#94A0B0",
    "text_on_navy": "#FFFFFF",
    "navy": "#0F1E36",
    "navy_hover": "#1A2E4C",
    "navy_pressed": "#0A1424",
    "navy_soft": "#EEF2F7",
    "navy_border": "#C5D0DF",
    "gold": "#B58E24",
    "gold_bright": "#C9A227",
    "gold_soft": "#FCF9EE",
    "gold_border": "#E8D79C",
    "gold_text": "#7D6014",
    "border": "#E1E5EB",
    "border_subtle": "#E9EDF2",
    "border_strong": "#9CA7B8",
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

DARK_COLORS: Dict[str, str] = {
    "bg_app": "#0B1320",
    "bg_surface": "#121D2E",
    "bg_subtle": "#18263C",
    "bg_hover": "#20324E",
    "bg_selected": "#1D2F4A",
    "text_primary": "#EBF0F7",
    "text_secondary": "#C5D0E0",
    "text_muted": "#8A9AB2",
    "text_subtle": "#607089",
    "text_on_navy": "#0B1320",
    "navy": "#E8C868",
    "navy_hover": "#F0D785",
    "navy_pressed": "#C9A227",
    "navy_soft": "#1C2C46",
    "navy_border": "#334B6E",
    "gold": "#C9A227",
    "gold_bright": "#DFBE54",
    "gold_soft": "#241F12",
    "gold_border": "#5D4B1D",
    "gold_text": "#E8C868",
    "border": "#24344D",
    "border_subtle": "#1C2A40",
    "border_strong": "#42597C",
    "success": "#48C78E",
    "success_soft": "#112921",
    "success_border": "#225744",
    "warning": "#F0B94E",
    "warning_soft": "#2A2210",
    "warning_border": "#5A471E",
    "danger": "#F87171",
    "danger_soft": "#2E1518",
    "danger_border": "#632930",
}

SPACING = {"xs": 4, "sm": 8, "md": 12, "lg": 16, "xl": 24, "xxl": 32}
RADIUS = {"sm": 4, "md": 6, "lg": 8, "pill": 12}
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

# Active global palette dict (mutated in-place on theme switch so existing imports stay in sync)
COLORS: Dict[str, str] = dict(LIGHT_COLORS)
_ACTIVE_THEME = "light"


def resolve_theme_mode(requested: str) -> str:
    mode = (requested or "light").strip().lower()
    if mode == "system":
        app = QApplication.instance()
        if app is not None:
            pal = app.palette()
            win_col = pal.color(QPalette.Window)
            return "dark" if win_col.lightness() < 128 else "light"
        return "light"
    return "dark" if mode == "dark" else "light"


def get_active_theme() -> str:
    return _ACTIVE_THEME


def get_palette(theme_mode: str = "light", gold_intensity: str = "standard") -> Dict[str, str]:
    resolved = resolve_theme_mode(theme_mode)
    pal = dict(DARK_COLORS if resolved == "dark" else LIGHT_COLORS)
    gi = (gold_intensity or "standard").lower()
    if gi == "subtle":
        pal["gold"] = "#9E8438" if resolved == "light" else "#A99043"
        pal["gold_bright"] = "#B39746" if resolved == "light" else "#BF9F49"
    elif gi == "rich":
        pal["gold"] = "#C0931B" if resolved == "light" else "#D9B43E"
        pal["gold_bright"] = "#D6A827" if resolved == "light" else "#F0CE59"
    return pal


def build_stylesheet(
    theme_mode: str = "light",
    font_family: str = "",
    font_size_pt: float = 9.5,
    density: str = "comfortable",
    gold_intensity: str = "standard",
) -> str:
    """Build complete DRISHTI QSS stylesheet from active theme tokens."""
    c = get_palette(theme_mode, gold_intensity=gold_intensity)
    is_compact = (density or "comfortable").lower() == "compact"
    pad_v = 4 if is_compact else 6
    pad_h = 10 if is_compact else 14
    in_pad_v = 4 if is_compact else 6
    row_pad_v = 3 if is_compact else 5
    ff = f'"{font_family}", {FONT_FAMILY}' if font_family and font_family != "Segoe UI" else FONT_FAMILY
    fs = max(8.0, min(13.0, float(font_size_pt or 9.5)))
    primary_fg = c["text_on_navy"]

    return f"""
/* ─── Base ─── */
QMainWindow, QWidget {{
    background: {c['bg_app']};
    color: {c['text_primary']};
    font-family: {ff};
    font-size: {fs:.1f}pt;
}}

/* ─── Menu Bar ─── */
QMenuBar {{
    background: {c['bg_surface']};
    border: none;
    border-bottom: 1px solid {c['border_subtle']};
    padding: 2px 8px;
    font-size: {max(8.0, fs - 0.5):.1f}pt;
    font-weight: 500;
}}
QMenuBar::item {{
    padding: 5px 10px;
    border-radius: {RADIUS['sm']}px;
    color: {c['text_primary']};
}}
QMenuBar::item:selected {{ background: {c['bg_subtle']}; }}
QMenu {{
    background: {c['bg_surface']};
    border: 1px solid {c['border']};
    border-radius: {RADIUS['md']}px;
    padding: 4px 0;
}}
QMenu::item {{
    padding: 6px 24px 6px 14px;
    color: {c['text_primary']};
}}
QMenu::item:selected {{ background: {c['navy_soft']}; color: {c['navy']}; }}
QMenu::item:disabled {{ color: {c['text_subtle']}; }}
QMenu::separator {{ height: 1px; background: {c['border_subtle']}; margin: 4px 10px; }}

/* ─── Top Bar ─── */
QFrame#TopBar {{
    background: {c['bg_surface']};
    border: none;
    border-bottom: 1px solid {c['border']};
}}

/* ─── Buttons ─── */
QPushButton {{
    background: {c['bg_surface']};
    border: 1px solid {c['border']};
    border-radius: {RADIUS['md']}px;
    padding: {pad_v}px {pad_h}px;
    min-height: 20px;
    color: {c['text_primary']};
    font-weight: 600;
    font-size: {max(8.0, fs - 0.5):.1f}pt;
}}
QPushButton:hover {{ background: {c['bg_subtle']}; border-color: {c['border_strong']}; }}
QPushButton:pressed {{ background: {c['bg_hover']}; border-color: {c['navy']}; }}
QPushButton:disabled {{
    color: {c['text_subtle']};
    background: {c['bg_app']};
    border-color: {c['border_subtle']};
}}
QPushButton:focus {{ outline: none; border: 1.5px solid {c['gold']}; }}
QPushButton:checked {{
    background: {c['navy_soft']};
    border-color: {c['navy']};
    color: {c['navy']};
}}

QPushButton#TopBarActionPrimary, QPushButton#PrimaryButton {{
    background: {c['navy']};
    border: 1px solid {c['navy']};
    border-radius: {RADIUS['md']}px;
    padding: {pad_v}px {pad_h + 2}px;
    color: {primary_fg};
    font-weight: 600;
    font-size: {max(8.0, fs - 0.5):.1f}pt;
}}
QPushButton#TopBarActionPrimary:hover, QPushButton#PrimaryButton:hover {{
    background: {c['navy_hover']};
    border-color: {c['gold']};
}}
QPushButton#TopBarActionPrimary:pressed, QPushButton#PrimaryButton:pressed {{
    background: {c['navy_pressed']};
}}
QPushButton#TopBarActionPrimary:disabled, QPushButton#PrimaryButton:disabled {{
    background: {c['bg_subtle']};
    border-color: {c['border_subtle']};
    color: {c['text_subtle']};
}}

QPushButton#TopBarActionSecondary {{
    background: {c['bg_surface']};
    border: 1px solid {c['border']};
    border-radius: {RADIUS['md']}px;
    padding: {pad_v}px {pad_h}px;
    color: {c['text_primary']};
    font-weight: 600;
}}
QPushButton#TopBarActionSecondary:hover {{ background: {c['bg_subtle']}; border-color: {c['border_strong']}; }}

QPushButton#TopBarActionIcon, QPushButton#IconButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: {RADIUS['md']}px;
    padding: 4px;
    min-height: 18px;
}}
QPushButton#TopBarActionIcon:hover, QPushButton#IconButton:hover {{
    background: {c['bg_subtle']};
    border-color: {c['border']};
}}

QPushButton#GoldButton {{
    background: {c['gold_soft']};
    border: 1px solid {c['gold_border']};
    color: {c['gold_text']};
    font-weight: 600;
    border-radius: {RADIUS['md']}px;
    padding: {pad_v}px {pad_h}px;
}}
QPushButton#GoldButton:hover {{ border-color: {c['gold']}; background: {c['bg_hover']}; }}
QPushButton#GoldButton:disabled {{
    background: {c['bg_app']};
    border-color: {c['border_subtle']};
    color: {c['text_subtle']};
}}

QPushButton#DangerButton {{
    background: {c['bg_surface']};
    border: 1px solid {c['danger_border']};
    color: {c['danger']};
    font-weight: 600;
    border-radius: {RADIUS['md']}px;
    padding: {pad_v}px {pad_h}px;
}}
QPushButton#DangerButton:hover {{ background: {c['danger_soft']}; border-color: {c['danger']}; }}

QPushButton#LinkButton {{
    background: transparent;
    border: none;
    color: {c['navy']};
    padding: 2px 0;
    font-weight: 600;
    text-align: left;
    min-height: 16px;
}}
QPushButton#LinkButton:hover {{ color: {c['gold_text']}; text-decoration: underline; }}

QPushButton#SegmentButton {{
    background: {c['bg_surface']};
    border: 1px solid {c['border']};
    color: {c['text_secondary']};
    font-weight: 500;
    font-size: {max(7.8, fs - 1.0):.1f}pt;
    padding: 4px 10px;
    border-radius: {RADIUS['sm']}px;
    min-height: 18px;
}}
QPushButton#SegmentButton:hover {{ background: {c['bg_subtle']}; color: {c['text_primary']}; }}
QPushButton#SegmentButton[active="true"], QPushButton#SegmentButton:checked {{
    background: {c['navy']};
    border-color: {c['navy']};
    color: {primary_fg};
    font-weight: 600;
}}

/* ─── Settings Navigation Sidebar ─── */
QFrame#SettingsSidebar {{
    background: {c['bg_surface']};
    border: 1px solid {c['border']};
    border-radius: {RADIUS['lg']}px;
}}
QListWidget#SettingsNav {{
    background: transparent;
    border: none;
    padding: 4px;
    outline: none;
}}
QListWidget#SettingsNav::item {{
    padding: {6 if is_compact else 8}px 10px;
    border-radius: {RADIUS['md']}px;
    border-left: 3px solid transparent;
    margin: 1px 0;
    color: {c['text_secondary']};
    font-weight: 500;
}}
QListWidget#SettingsNav::item:hover {{
    background: {c['bg_subtle']};
    color: {c['text_primary']};
}}
QListWidget#SettingsNav::item:selected {{
    background: {c['navy_soft']};
    border-left: 3px solid {c['gold']};
    color: {c['navy']};
    font-weight: 600;
}}

/* ─── Inputs ─── */
QLineEdit, QSpinBox, QDoubleSpinBox {{
    background: {c['bg_surface']};
    border: 1px solid {c['border']};
    border-radius: {RADIUS['md']}px;
    padding: {in_pad_v}px 10px;
    min-height: 20px;
    color: {c['text_primary']};
    selection-background-color: {c['navy_soft']};
    selection-color: {c['text_primary']};
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border: 1.5px solid {c['gold']}; }}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {{
    background: {c['bg_app']};
    color: {c['text_subtle']};
}}

QLineEdit#GlobalSearch {{
    background: {c['bg_subtle']};
    border: 1px solid {c['border']};
    border-radius: {RADIUS['md']}px;
    padding: 6px 14px;
    color: {c['text_primary']};
    min-width: 240px;
    max-width: 520px;
}}
QLineEdit#GlobalSearch:focus {{ background: {c['bg_surface']}; border: 1.5px solid {c['gold']}; }}

QTextEdit, QPlainTextEdit {{
    background: {c['bg_surface']};
    border: 1px solid {c['border']};
    border-radius: {RADIUS['md']}px;
    padding: 10px 12px;
    color: {c['text_primary']};
    selection-background-color: {c['gold_soft']};
    selection-color: {c['text_primary']};
}}
QTextEdit:focus, QPlainTextEdit:focus {{ border: 1.5px solid {c['gold']}; }}

/* ─── Lists, Trees & Tables ─── */
QListWidget, QTreeWidget {{
    background: {c['bg_surface']};
    border: 1px solid {c['border_subtle']};
    border-radius: {RADIUS['md']}px;
    padding: 4px;
    outline: none;
    color: {c['text_secondary']};
}}
QListWidget::item, QTreeWidget::item {{ padding: {row_pad_v}px 8px; border-radius: {RADIUS['sm']}px; }}
QListWidget::item:hover, QTreeWidget::item:hover {{ background: {c['bg_subtle']}; color: {c['text_primary']}; }}
QListWidget::item:selected, QTreeWidget::item:selected {{
    background: {c['navy_soft']};
    color: {c['navy']};
    font-weight: 600;
}}

QTableView, QTableWidget {{
    background: {c['bg_surface']};
    border: 1px solid {c['border']};
    border-radius: {RADIUS['md']}px;
    gridline-color: {c['border_subtle']};
    selection-background-color: {c['navy_soft']};
    selection-color: {c['navy']};
    alternate-background-color: {c['bg_app']};
    outline: none;
}}
QTableView::item, QTableWidget::item {{ padding: {row_pad_v}px 8px; }}
QTableView::item:hover, QTableWidget::item:hover {{ background: {c['bg_subtle']}; }}
QHeaderView::section {{
    background: {c['bg_subtle']};
    color: {c['text_secondary']};
    border: none;
    border-right: 1px solid {c['border_subtle']};
    border-bottom: 1px solid {c['border']};
    padding: 7px 10px;
    font-weight: 600;
    font-size: {max(7.8, fs - 1.0):.1f}pt;
}}

/* ─── Scroll Bars ─── */
QScrollArea {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; border: none; width: 8px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {c['border_strong']}; border-radius: 4px; min-height: 28px; }}
QScrollBar::handle:vertical:hover {{ background: {c['gold']}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; border: none; height: 8px; margin: 0; }}
QScrollBar::handle:horizontal {{ background: {c['border_strong']}; border-radius: 4px; min-width: 28px; }}
QScrollBar::handle:horizontal:hover {{ background: {c['gold']}; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}

/* ─── Splitter ─── */
QSplitter::handle {{ background: transparent; }}
QSplitter::handle:horizontal {{ width: 6px; margin: 4px 1px; }}
QSplitter::handle:horizontal:hover {{
    background: {c['gold_soft']};
    border-left: 1px solid {c['gold']};
    border-right: 1px solid {c['gold']};
}}
QSplitter::handle:vertical {{ height: 6px; margin: 1px 4px; }}
QSplitter::handle:vertical:hover {{
    background: {c['gold_soft']};
    border-top: 1px solid {c['gold']};
    border-bottom: 1px solid {c['gold']};
}}

/* ─── Labels & Typography ─── */
QLabel {{ background: transparent; color: {c['text_primary']}; }}
QLabel#PageTitle {{ font-size: {fs + 7.5:.1f}pt; font-weight: 700; color: {c['navy']}; letter-spacing: -0.3px; }}
QLabel#SectionTitle {{ font-size: {fs + 1.0:.1f}pt; font-weight: 700; color: {c['navy']}; }}
QLabel#Subtitle {{ font-size: {fs:.1f}pt; color: {c['text_muted']}; font-weight: 400; }}
QLabel#MetricNumber {{ font-size: {fs + 9.5:.1f}pt; font-weight: 700; color: {c['navy']}; }}
QLabel#MetricLabel {{ font-size: {max(7.8, fs - 1.0):.1f}pt; color: {c['text_muted']}; font-weight: 600; }}
QLabel#SmallLabel {{ font-size: {max(7.8, fs - 1.0):.1f}pt; color: {c['text_muted']}; font-weight: 500; }}
QLabel#BodyText {{ font-size: {fs:.1f}pt; color: {c['text_secondary']}; }}
QLabel#EmptyState {{ font-size: {fs + 0.5:.1f}pt; color: {c['text_muted']}; padding: 24px; }}

/* ─── Panels & Cards ─── */
QFrame#Card, QFrame#Panel, QFrame#MetricCard {{
    background: {c['bg_surface']};
    border: 1px solid {c['border']};
    border-radius: {RADIUS['lg']}px;
}}
QFrame#CardFlat, QFrame#PanelFlat {{
    background: {c['bg_subtle']};
    border: 1px solid {c['border_subtle']};
    border-radius: {RADIUS['md']}px;
}}
QFrame#DropZone {{
    background: {c['bg_surface']};
    border: 1.5px dashed {c['border_strong']};
    border-radius: {RADIUS['lg']}px;
}}
QFrame#DropZoneActive {{
    background: {c['gold_soft']};
    border: 2px dashed {c['gold']};
    border-radius: {RADIUS['lg']}px;
}}
QFrame#Separator {{
    background: {c['border_subtle']};
    max-height: 1px;
    min-height: 1px;
    border: none;
}}

/* ─── Status Bar & Tooltips ─── */
QStatusBar {{
    background: {c['bg_surface']};
    border-top: 1px solid {c['border']};
    color: {c['text_muted']};
    font-size: {max(7.8, fs - 1.0):.1f}pt;
    padding: 2px 12px;
}}
QToolTip {{
    background: {c['navy']};
    color: {primary_fg};
    border: 1px solid {c['gold_border']};
    border-radius: {RADIUS['sm']}px;
    padding: 5px 10px;
    font-size: 8.5pt;
}}

/* ─── Combo Box ─── */
QComboBox {{
    background: {c['bg_surface']};
    border: 1px solid {c['border']};
    border-radius: {RADIUS['md']}px;
    padding: {in_pad_v - 1}px 10px;
    min-height: 22px;
    color: {c['text_primary']};
    min-width: 90px;
}}
QComboBox:hover {{ border-color: {c['border_strong']}; }}
QComboBox:focus {{ border: 1.5px solid {c['gold']}; }}
QComboBox::drop-down {{ border: none; width: 20px; }}
QComboBox QAbstractItemView {{
    background: {c['bg_surface']};
    border: 1px solid {c['border']};
    selection-background-color: {c['navy_soft']};
    selection-color: {c['navy']};
    padding: 4px;
    outline: none;
}}

/* ─── Progress & CheckBox ─── */
QProgressBar {{
    background: {c['bg_subtle']};
    border: none;
    border-radius: 2px;
    height: 4px;
    text-align: center;
}}
QProgressBar::chunk {{ background: {c['gold']}; border-radius: 2px; }}

QCheckBox {{
    spacing: 8px;
    color: {c['text_primary']};
    background: transparent;
}}
QCheckBox::indicator {{
    width: 15px;
    height: 15px;
    border: 1px solid {c['border_strong']};
    border-radius: 3px;
    background: {c['bg_surface']};
}}
QCheckBox::indicator:hover {{ border-color: {c['gold']}; }}
QCheckBox::indicator:checked {{ background: {c['navy']}; border-color: {c['navy']}; }}

/* ─── Tabs ─── */
QTabWidget::pane {{
    border: 1px solid {c['border']};
    background: {c['bg_surface']};
    border-radius: {RADIUS['md']}px;
    top: -1px;
}}
QTabBar::tab {{
    background: transparent;
    border: none;
    padding: 8px 16px;
    color: {c['text_muted']};
    font-weight: 600;
    border-bottom: 2px solid transparent;
}}
QTabBar::tab:selected {{ color: {c['navy']}; border-bottom: 2px solid {c['gold']}; }}
QTabBar::tab:hover:!selected {{ color: {c['text_primary']}; border-bottom: 2px solid {c['border']}; }}

/* ─── Badges & Code ─── */
QFrame#AbstractContainer {{
    background: {c['bg_surface']};
    border: 1px solid {c['border_subtle']};
    border-radius: {RADIUS['md']}px;
    padding: 14px;
}}
QLabel#TopicPill {{
    background: {c['bg_subtle']};
    color: {c['text_secondary']};
    border: 1px solid {c['border_subtle']};
    border-radius: {RADIUS['pill']}px;
    padding: 2px 10px;
    font-size: 8pt;
}}
QLabel#SourceBadge, QLabel#CitationBadge, QLabel#DocTypeBadge {{
    font-size: 8pt; font-weight: 600; color: {c['text_secondary']};
    padding: 2px 7px; background: {c['bg_subtle']};
    border: 1px solid {c['border_subtle']}; border-radius: {RADIUS['sm']}px;
}}
QLabel#GoldBadge {{
    font-size: 8pt; font-weight: 600; color: {c['gold_text']};
    background: {c['gold_soft']}; border: 1px solid {c['gold_border']};
    border-radius: {RADIUS['sm']}px; padding: 2px 7px;
}}
QLabel#RelevanceBadge, QLabel#ScopusBadge {{
    font-size: 8pt; font-weight: 600; color: {c['navy']};
    background: {c['navy_soft']}; border: 1px solid {c['navy_border']};
    border-radius: {RADIUS['sm']}px; padding: 2px 7px;
}}
QLabel#OABadge {{
    font-size: 8pt; font-weight: 600; color: {c['success']};
    background: {c['success_soft']}; border: 1px solid {c['success_border']};
    border-radius: {RADIUS['sm']}px; padding: 2px 7px;
}}
QLabel#PaywallBadge {{
    font-size: 8pt; font-weight: 500; color: {c['text_muted']};
    background: {c['bg_subtle']}; border: 1px solid {c['border']};
    border-radius: {RADIUS['sm']}px; padding: 2px 7px;
}}
QFrame#StatsPanel {{
    background: {c['bg_subtle']};
    border: 1px solid {c['border_subtle']};
    border-radius: {RADIUS['md']}px;
    padding: 6px 12px;
}}
QLabel#CodeBlock {{
    background: {c['bg_subtle']};
    border: 1px solid {c['border_subtle']};
    border-radius: {RADIUS['md']}px;
    padding: 10px 12px;
    font-family: {MONO_FAMILY};
    font-size: 8.5pt;
    color: {c['text_secondary']};
}}
QGroupBox {{
    border: 1px solid {c['border_subtle']};
    border-radius: {RADIUS['md']}px;
    margin-top: 10px;
    padding-top: 10px;
    font-weight: 600;
    color: {c['navy']};
}}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; }}
"""


def apply_theme(
    target,
    theme_mode: str = "light",
    font_family: str = "Segoe UI",
    font_size_pt: float = 9.5,
    density: str = "comfortable",
    gold_intensity: str = "standard",
) -> str:
    """Apply DRISHTI stylesheet to a QApplication or root QWidget live."""
    global _ACTIVE_THEME
    _ACTIVE_THEME = resolve_theme_mode(theme_mode)
    new_pal = get_palette(theme_mode, gold_intensity=gold_intensity)
    COLORS.clear()
    COLORS.update(new_pal)
    qss = build_stylesheet(
        theme_mode=theme_mode,
        font_family=font_family,
        font_size_pt=font_size_pt,
        density=density,
        gold_intensity=gold_intensity,
    )
    target.setStyleSheet(qss)
    return qss


APP_STYLESHEET = build_stylesheet("light")
