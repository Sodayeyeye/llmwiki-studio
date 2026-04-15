"""Navigation widgets and subtle animations for the desktop shell.

The fade animation only targets the newly selected page. Animating the whole
stack produced repaint ghosting when transparent child widgets overlapped.
"""

from __future__ import annotations

from PyQt6.QtCore import QEasingCurve, QPropertyAnimation, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QGraphicsOpacityEffect,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QStyle,
    QVBoxLayout,
    QWidget,
)

from app.desktop.theme import SPACING_LG, SPACING_SM, repolish

APP_BRAND = "LLMWiki Studio"
APP_BRAND_COMPACT = "LW"
SIDEBAR_EXPANDED_WIDTH = 240
SIDEBAR_COLLAPSED_WIDTH = 84


class FadeStackedWidget(QStackedWidget):
    """Stacked widget with a short fade-in animation on page change."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("ContentStack")
        self._animation = QPropertyAnimation(self)
        self._animation.setDuration(170)
        self._animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self._animation.finished.connect(self._cleanup_effect)
        self._active_effect: QGraphicsOpacityEffect | None = None
        self._active_page: QWidget | None = None

    def addWidget(self, widget: QWidget) -> int:
        """Add one page and mark it as an opaque stacked page."""

        widget.setProperty("stackPage", True)
        widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        return super().addWidget(widget)

    def setCurrentIndex(self, index: int) -> None:
        """Switch the visible page and replay the fade transition."""

        if index == self.currentIndex():
            return
        self._cleanup_effect()
        super().setCurrentIndex(index)
        self._start_fade(self.currentWidget())

    def _start_fade(self, page: QWidget | None) -> None:
        """Animate only the active page to avoid stacked repaint artifacts."""

        if page is None:
            return
        effect = QGraphicsOpacityEffect(page)
        effect.setOpacity(0.0)
        page.setGraphicsEffect(effect)
        self._active_effect = effect
        self._active_page = page
        self._animation.setTargetObject(effect)
        self._animation.setPropertyName(b"opacity")
        self._animation.setStartValue(0.0)
        self._animation.setEndValue(1.0)
        self._animation.start()

    def _cleanup_effect(self) -> None:
        """Remove any leftover opacity effect from the previously animated page."""

        page = self._active_page
        effect = self._active_effect
        self._active_page = None
        self._active_effect = None
        if not page or not effect:
            return
        try:
            if page.graphicsEffect() is effect:
                page.setGraphicsEffect(None)
        except RuntimeError:
            return


class NavigationButton(QPushButton):
    """One sidebar navigation action with icon and text."""

    def __init__(self, text: str, icon: QIcon, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.full_text = text
        self.setProperty("navButton", True)
        self.setIcon(icon)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(46)
        self.setIconSize(QSize(18, 18))
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_compact(self, compact: bool) -> None:
        """Toggle between text+icon mode and compact icon-only mode."""

        self.setProperty("compact", compact)
        self.setText("" if compact else self.full_text)
        self.setToolTip(self.full_text if compact else "")
        repolish(self)

    def set_active(self, active: bool) -> None:
        """Refresh the selected visual state."""

        self.setChecked(active)
        self.setProperty("navActive", active)
        repolish(self)


class SidebarNavigation(QFrame):
    """Collapsible sidebar that owns the app navigation buttons."""

    page_selected = pyqtSignal(int)
    collapsed_changed = pyqtSignal(bool)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("sidebar", True)
        self.setMaximumWidth(SIDEBAR_EXPANDED_WIDTH)
        self.setMinimumWidth(SIDEBAR_EXPANDED_WIDTH)
        self.is_collapsed = False
        self.button_group = QButtonGroup(self)
        self.button_group.setExclusive(True)
        self.buttons: list[NavigationButton] = []
        self.title_label = QLabel(APP_BRAND)
        self.subtitle_label = QLabel("Desktop Console")
        self.hint_label = QLabel("本地知识工坊")
        self.toggle_button = QPushButton("<")
        self.toggle_button.setToolTip("收起或展开导航")
        self.toggle_button.clicked.connect(self.toggle_collapsed)
        self._animation = self._build_animation()
        self._build_ui()

    def add_item(self, text: str, icon: QIcon) -> None:
        """Append one navigation entry to the sidebar."""

        button = NavigationButton(text, icon)
        index = len(self.buttons)
        button.clicked.connect(lambda checked=False, value=index: self.page_selected.emit(value))
        self.button_group.addButton(button, index)
        self.buttons.append(button)
        self.nav_layout.insertWidget(self.nav_layout.count() - 1, button)
        self._sync_compact_mode(button)
        if index == 0:
            self.set_current_index(0)

    def set_current_index(self, index: int) -> None:
        """Mark one navigation button as selected."""

        for button_index, button in enumerate(self.buttons):
            button.set_active(button_index == index)

    def toggle_collapsed(self) -> None:
        """Animate the sidebar width and compact labels."""

        self.is_collapsed = not self.is_collapsed
        end = SIDEBAR_COLLAPSED_WIDTH if self.is_collapsed else SIDEBAR_EXPANDED_WIDTH
        self._animation.stop()
        self._animation.setStartValue(self.width())
        self._animation.setEndValue(end)
        self._animation.start()
        self._apply_collapsed_state()
        self.collapsed_changed.emit(self.is_collapsed)

    def _build_ui(self) -> None:
        """Create the brand block, nav area, and footer controls."""

        root = QVBoxLayout(self)
        root.setContentsMargins(SPACING_LG, SPACING_LG, SPACING_LG, SPACING_LG)
        root.setSpacing(SPACING_LG)
        brand_row = QHBoxLayout()
        brand_row.setSpacing(SPACING_SM)
        self.title_label.setProperty("title", True)
        self.subtitle_label.setProperty("subtitle", True)
        brand_copy = QVBoxLayout()
        brand_copy.setSpacing(0)
        brand_copy.addWidget(self.title_label)
        brand_copy.addWidget(self.subtitle_label)
        brand_row.addLayout(brand_copy, 1)
        brand_row.addWidget(self.toggle_button)
        root.addLayout(brand_row)
        divider = QFrame()
        divider.setProperty("line", True)
        root.addWidget(divider)
        self.nav_layout = QVBoxLayout()
        self.nav_layout.setSpacing(SPACING_SM)
        self.nav_layout.addStretch(1)
        root.addLayout(self.nav_layout, 1)
        self.hint_label.setProperty("muted", True)
        root.addWidget(self.hint_label)

    def _build_animation(self) -> QPropertyAnimation:
        """Create the width animation reused by the collapse toggle."""

        animation = QPropertyAnimation(self, b"maximumWidth", self)
        animation.setDuration(180)
        animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        animation.valueChanged.connect(self._sync_minimum_width)
        return animation

    def _sync_minimum_width(self, value) -> None:
        """Keep the minimum width aligned with the animated maximum width."""

        self.setMinimumWidth(int(value))

    def _apply_collapsed_state(self) -> None:
        """Update label visibility and compact button states."""

        self.subtitle_label.setVisible(not self.is_collapsed)
        self.hint_label.setVisible(not self.is_collapsed)
        self.title_label.setText(APP_BRAND_COMPACT if self.is_collapsed else APP_BRAND)
        self.toggle_button.setText(">" if self.is_collapsed else "<")
        for button in self.buttons:
            self._sync_compact_mode(button)

    def _sync_compact_mode(self, button: NavigationButton) -> None:
        """Apply the current compact mode to one navigation button."""

        button.set_compact(self.is_collapsed)


def themed_icon(style: QStyle, standard_icon: QStyle.StandardPixmap) -> QIcon:
    """Build one navigation icon from the active Qt style."""

    icon = style.standardIcon(standard_icon)
    return icon if not icon.isNull() else QIcon()


__all__ = ["FadeStackedWidget", "SidebarNavigation", "themed_icon"]
