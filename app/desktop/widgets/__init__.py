"""Reusable desktop UI widgets."""

from app.desktop.widgets.dialogs import ConfirmDialog, InfoDialog, show_error
from app.desktop.widgets.navigation import FadeStackedWidget, SidebarNavigation, themed_icon
from app.desktop.widgets.primitives import (
    CardFrame,
    DangerButton,
    EmptyState,
    PageShell,
    PillLabel,
    PrimaryButton,
    SearchBar,
    SecondaryButton,
    SectionTitle,
    set_expand,
)

__all__ = [
    "CardFrame",
    "ConfirmDialog",
    "DangerButton",
    "EmptyState",
    "FadeStackedWidget",
    "InfoDialog",
    "PageShell",
    "PillLabel",
    "PrimaryButton",
    "SearchBar",
    "SecondaryButton",
    "SectionTitle",
    "SidebarNavigation",
    "set_expand",
    "show_error",
    "themed_icon",
]
