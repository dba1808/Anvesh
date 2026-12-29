"""
DRISHTI — Authoritative Product Branding & Minimal Geometric Logo System.

Separates user-facing branding cleanly from internal technical identifiers
(Python package imports `anvesh.*`, SQLite filenames, and env vars remain
preserved for backward compatibility with existing user data).
"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

APP_NAME = "DRISHTI"
APP_SUBTITLE = "RESEARCH INTELLIGENCE WORKSPACE"
APP_TAGLINE = "Discover Beyond the Literature."
APP_VERSION = "0.5.0"
APP_BUILD_LABEL = "Phase 4.5 + Control Centre"
APP_REPO_URL = "https://github.com/dba1808/Anvesh"
APP_AUTHOR = "Debayudh Bhattacharya"

# Minimal geometric DRISHTI emblem: optical diamond-aperture frame with restrained gold iris.
# Academic, timeless, crisp at 16px taskbar size through 256px splash/About display.
_LOGO_SVG_DARK_BG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <rect x="2" y="2" width="60" height="60" rx="14" fill="#0F1E36" stroke="#C9A227" stroke-width="2" stroke-opacity="0.75"/>
  <path d="M12 32 C19 19, 45 19, 52 32 C45 45, 19 45, 12 32 Z" fill="none" stroke="#F8FAFC" stroke-width="2.4" stroke-linejoin="round"/>
  <polygon points="32,19 41,32 32,45 23,32" fill="none" stroke="#C9A227" stroke-width="1.8" stroke-linejoin="round"/>
  <circle cx="32" cy="32" r="4.8" fill="#C9A227"/>
  <circle cx="32" cy="32" r="1.8" fill="#0F1E36"/>
</svg>"""

_LOGO_SVG_LIGHT = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" width="64" height="64">
  <path d="M8 32 C17 17, 47 17, 56 32 C47 47, 17 47, 8 32 Z" fill="none" stroke="{navy}" stroke-width="3" stroke-linejoin="round"/>
  <polygon points="32,17 42,32 32,47 22,32" fill="none" stroke="{gold}" stroke-width="2.2" stroke-linejoin="round"/>
  <circle cx="32" cy="32" r="5.5" fill="{gold}"/>
  <circle cx="32" cy="32" r="2" fill="{navy}"/>
</svg>"""


def get_logo_svg(variant: str = "badge", navy: str = "#0F1E36", gold: str = "#B58E24") -> str:
    """Return raw SVG string for DRISHTI emblem ('badge' or 'mark')."""
    if variant == "mark":
        return _LOGO_SVG_LIGHT.format(navy=navy, gold=gold)
    return _LOGO_SVG_DARK_BG


def get_logo_pixmap(size: int = 32, variant: str = "badge", navy: str = "#0F1E36", gold: str = "#B58E24") -> QPixmap:
    svg_bytes = get_logo_svg(variant=variant, navy=navy, gold=gold).encode("utf-8")
    renderer = QSvgRenderer(svg_bytes)
    pm = QPixmap(QSize(size, size))
    pm.fill(Qt.transparent)
    painter = QPainter(pm)
    renderer.render(painter)
    painter.end()
    return pm


def get_logo_icon(size: int = 32, variant: str = "badge") -> QIcon:
    return QIcon(get_logo_pixmap(size=size, variant=variant))
