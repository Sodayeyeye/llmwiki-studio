"""Reusable QWidget primitives shared by the desktop pages."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QBoxLayout,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from app.desktop.theme import SPACING_LG, SPACING_MD, SPACING_SM, SPACING_XL


class PrimaryButton(QPushButton):
    """Primary action button with the global accent role."""

    def __init__(self, text: str, icon: QIcon | None = None, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setProperty("buttonRole", "primary")
        if icon:
            self.setIcon(icon)


class SecondaryButton(QPushButton):
    """Secondary button styled by the global button baseline."""

    def __init__(self, text: str, icon: QIcon | None = None, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setProperty("buttonRole", "secondary")
        if icon:
            self.setIcon(icon)


class DangerButton(QPushButton):
    """Button used for destructive actions."""

    def __init__(self, text: str, icon: QIcon | None = None, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setProperty("buttonRole", "danger")
        if icon:
            self.setIcon(icon)


class SearchBar(QLineEdit):
    """Search input with consistent placeholder and clear behavior."""

    def __init__(self, placeholder: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setPlaceholderText(placeholder)
        self.setClearButtonEnabled(True)
        self.setProperty("search", True)


class CardFrame(QFrame):
    """Rounded card container with a ready-to-use vertical layout."""

    def __init__(self, tone: str = "default", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("card", True)
        self.setProperty("cardTone", tone)
        self.content_layout = QVBoxLayout(self)
        self.content_layout.setContentsMargins(SPACING_LG, SPACING_LG, SPACING_LG, SPACING_LG)
        self.content_layout.setSpacing(SPACING_MD)


class SectionTitle(QWidget):
    """Small page or card header with title and optional supporting copy."""

    def __init__(
        self,
        title: str,
        subtitle: str = "",
        eyebrow: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)
        if eyebrow:
            eyebrow_label = QLabel(eyebrow)
            eyebrow_label.setProperty("eyebrow", True)
            layout.addWidget(eyebrow_label)
        title_label = QLabel(title)
        title_label.setProperty("title", True)
        title_label.setWordWrap(True)
        layout.addWidget(title_label)
        if subtitle:
            subtitle_label = QLabel(subtitle)
            subtitle_label.setProperty("subtitle", True)
            subtitle_label.setWordWrap(True)
            layout.addWidget(subtitle_label)


class EmptyState(QWidget):
    """Simple empty-state view used when a list or table has no content."""

    def __init__(
        self,
        title: str,
        subtitle: str,
        glyph: str = "·",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(SPACING_XL, SPACING_XL, SPACING_XL, SPACING_XL)
        layout.setSpacing(SPACING_SM)
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        glyph_label = QLabel(glyph)
        glyph_label.setProperty("title", True)
        glyph_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_label = QLabel(title)
        title_label.setProperty("title", True)
        title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        subtitle_label = QLabel(subtitle)
        subtitle_label.setProperty("subtitle", True)
        subtitle_label.setWordWrap(True)
        subtitle_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(glyph_label)
        layout.addWidget(title_label)
        layout.addWidget(subtitle_label)


class PillLabel(QLabel):
    """Small pill badge for metadata in headers and cards."""

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setProperty("pill", True)


class PageShell(QWidget):
    """Scrollable page shell with a built-in heading area."""

    def __init__(self, title: str, subtitle: str, eyebrow: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("stackPage", True)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._stretch_item = None
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(0, 0, 0, 0)
        root_layout.setSpacing(0)
        self.scroll_area = QScrollArea()
        self.scroll_area.setObjectName("PageScrollArea")
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        viewport = QWidget()
        viewport.setProperty("pageViewport", True)
        viewport.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.body_layout = QVBoxLayout(viewport)
        self.body_layout.setContentsMargins(0, 0, SPACING_SM, 0)
        self.body_layout.setSpacing(SPACING_LG)
        self.body_layout.addWidget(SectionTitle(title, subtitle, eyebrow))
        self._stretch_item = self.body_layout.addStretch(1)
        self.scroll_area.setWidget(viewport)
        root_layout.addWidget(self.scroll_area)

    def add_panel(self, widget: QWidget, stretch: int = 0) -> None:
        """Insert a card or section before the trailing stretch."""

        index = max(0, self.body_layout.count() - 1)
        self.body_layout.insertWidget(index, widget, stretch)

    def add_spacing(self, value: int) -> None:
        """Insert consistent spacing before the trailing stretch."""

        index = max(0, self.body_layout.count() - 1)
        self.body_layout.insertSpacing(index, value)


def add_row(layout: QBoxLayout, *widgets: QWidget, stretch_index: int | None = None) -> QHBoxLayout:
    """Create a horizontal row and append it to a parent layout."""

    row = QHBoxLayout()
    row.setSpacing(SPACING_MD)
    for index, widget in enumerate(widgets):
        stretch = 1 if stretch_index == index else 0
        row.addWidget(widget, stretch)
    layout.addLayout(row)
    return row


def set_expand(widget: QWidget) -> QWidget:
    """Mark a widget as horizontally expanding and return it for chaining."""

    widget.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return widget


__all__ = [
    "CardFrame",
    "DangerButton",
    "EmptyState",
    "PageShell",
    "PillLabel",
    "PrimaryButton",
    "SearchBar",
    "SecondaryButton",
    "SectionTitle",
    "add_row",
    "set_expand",
]
