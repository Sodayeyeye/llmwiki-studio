"""Stylesheet loader for the desktop UI."""

from __future__ import annotations

from pathlib import Path
from string import Template

from app.desktop import theme


def build_stylesheet() -> str:
    """Load the shared QSS file and substitute theme tokens."""

    template = Template(stylesheet_path().read_text(encoding="utf-8"))
    return template.safe_substitute(token_values())


def stylesheet_path() -> Path:
    """Return the on-disk QSS template used by the desktop UI."""

    return Path(__file__).resolve().with_name("theme.qss")


def token_values() -> dict[str, str]:
    """Return string tokens consumed by the QSS template."""

    return {
        "window_background": theme.WINDOW_BACKGROUND,
        "surface_background": theme.SURFACE_BACKGROUND,
        "surface_background_raised": theme.SURFACE_BACKGROUND_RAISED,
        "card_background": theme.CARD_BACKGROUND,
        "card_background_muted": theme.CARD_BACKGROUND_MUTED,
        "input_background": theme.INPUT_BACKGROUND,
        "input_background_active": theme.INPUT_BACKGROUND_ACTIVE,
        "hover_background": theme.HOVER_BACKGROUND,
        "pressed_background": theme.PRESSED_BACKGROUND,
        "accent": theme.ACCENT,
        "accent_hover": theme.ACCENT_HOVER,
        "accent_pressed": theme.ACCENT_PRESSED,
        "accent_soft": theme.ACCENT_SOFT,
        "accent_surface": theme.ACCENT_SURFACE,
        "danger_hover": theme.DANGER_HOVER,
        "border": theme.BORDER,
        "border_subtle": theme.BORDER_SUBTLE,
        "text_primary": theme.TEXT_PRIMARY,
        "text_secondary": theme.TEXT_SECONDARY,
        "text_disabled": theme.TEXT_DISABLED,
        "radius_lg": str(theme.RADIUS_LG),
        "radius_md": str(theme.RADIUS_MD),
        "radius_sm": str(theme.RADIUS_SM),
    }
