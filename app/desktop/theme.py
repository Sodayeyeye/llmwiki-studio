"""Design tokens and palette helpers for the desktop UI.

The visual direction is "platinum blue": deep navy foundations, restrained
silver-blue accents, and slightly brighter surfaces for professional contrast.
"""

from __future__ import annotations

from PyQt6.QtGui import QColor, QFont, QPalette
from PyQt6.QtWidgets import QApplication, QWidget

WINDOW_BACKGROUND = "#0a1220"
SURFACE_BACKGROUND = "#111a2a"
SURFACE_BACKGROUND_RAISED = "#162338"
CARD_BACKGROUND = "#172438"
CARD_BACKGROUND_MUTED = "#132033"
INPUT_BACKGROUND = "#0f1828"
INPUT_BACKGROUND_ACTIVE = "#13213a"
HOVER_BACKGROUND = "#223656"
PRESSED_BACKGROUND = "#2d4770"
ACCENT = "#78a5ff"
ACCENT_HOVER = "#94b8ff"
ACCENT_PRESSED = "#628edb"
ACCENT_SOFT = "#223657"
ACCENT_SURFACE = "#2a3f63"
DANGER_HOVER = "#e06b6b"
BORDER = "#2b4062"
BORDER_SUBTLE = "#1d2b44"
TEXT_PRIMARY = "#f2f6ff"
TEXT_SECONDARY = "#c2cde0"
TEXT_DISABLED = "#7f90ad"
RADIUS_LG = 22
RADIUS_MD = 15
RADIUS_SM = 10
SPACING_XL = 24
SPACING_LG = 16
SPACING_MD = 12
SPACING_SM = 8


def apply_app_theme(app: QApplication) -> None:
    """Apply the global platinum-blue theme."""

    from app.desktop.styles import build_stylesheet

    app.setStyle("Fusion")
    app.setFont(app_font())
    app.setPalette(build_palette())
    app.setStyleSheet(build_stylesheet())


def app_font() -> QFont:
    """Return the default UI font for the desktop app."""

    font = QFont("Segoe UI Variable Text")
    font.setPointSize(10)
    font.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
    return font


def monospace_font() -> QFont:
    """Return the font used for logs and long-form text panes."""

    font = QFont("Cascadia Mono")
    font.setPointSize(10)
    font.setStyleHint(QFont.StyleHint.Monospace)
    return font


def build_palette() -> QPalette:
    """Create a palette aligned with the shared stylesheet."""

    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(WINDOW_BACKGROUND))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(TEXT_PRIMARY))
    palette.setColor(QPalette.ColorRole.Base, QColor(INPUT_BACKGROUND))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(CARD_BACKGROUND_MUTED))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor(CARD_BACKGROUND))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor(TEXT_PRIMARY))
    palette.setColor(QPalette.ColorRole.Text, QColor(TEXT_PRIMARY))
    palette.setColor(QPalette.ColorRole.Button, QColor(CARD_BACKGROUND))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(TEXT_PRIMARY))
    palette.setColor(QPalette.ColorRole.BrightText, QColor(TEXT_PRIMARY))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(ACCENT))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor(TEXT_PRIMARY))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(TEXT_DISABLED))
    return palette


def repolish(widget: QWidget) -> None:
    """Refresh a widget after changing dynamic properties used by QSS."""

    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


__all__ = [
    "ACCENT",
    "ACCENT_HOVER",
    "ACCENT_PRESSED",
    "ACCENT_SOFT",
    "ACCENT_SURFACE",
    "BORDER",
    "BORDER_SUBTLE",
    "CARD_BACKGROUND",
    "CARD_BACKGROUND_MUTED",
    "INPUT_BACKGROUND_ACTIVE",
    "SPACING_LG",
    "SPACING_MD",
    "SPACING_SM",
    "SPACING_XL",
    "SURFACE_BACKGROUND",
    "SURFACE_BACKGROUND_RAISED",
    "TEXT_DISABLED",
    "TEXT_PRIMARY",
    "TEXT_SECONDARY",
    "WINDOW_BACKGROUND",
    "apply_app_theme",
    "monospace_font",
    "repolish",
]
