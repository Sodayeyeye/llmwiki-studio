"""Modern desktop shell for the PyQt frontend."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtGui import QCloseEvent
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QMainWindow, QStyle, QVBoxLayout, QWidget

from app.desktop.api_client import ApiClient
from app.desktop.pages.chat_page import ChatPage
from app.desktop.pages.compile_page import CompilePage
from app.desktop.pages.settings_page import SettingsPage
from app.desktop.pages.sources_page import SourcesPage
from app.desktop.pages.wiki_page import WikiPage
from app.desktop.theme import SPACING_LG, SPACING_XL
from app.desktop.widgets import CardFrame, FadeStackedWidget, PillLabel, SidebarNavigation, themed_icon
from app.desktop.workers import TaskRunner
from app.models.schemas import SettingsPayload

APP_TITLE = "LLMWiki Studio"


class MainWindow(QMainWindow):
    """Top-level desktop window with sidebar navigation and a stacked content area."""

    def __init__(self, client: ApiClient, runner: TaskRunner, project_root: Path) -> None:
        super().__init__()
        self.client = client
        self.runner = runner
        self.project_root = project_root
        self.setWindowTitle(APP_TITLE)
        self.resize(1440, 920)
        self.setMinimumSize(1180, 760)
        self.sidebar = SidebarNavigation()
        self.stack = FadeStackedWidget()
        self.header_title = QLabel()
        self.header_subtitle = QLabel()
        self.workspace_pill = PillLabel(f"Workspace | {project_root.name}")
        self.backend_pill = PillLabel("Local API | 127.0.0.1:8000")
        self.settings_page = SettingsPage(client, runner, self.show_status_message)
        self.sources_page = SourcesPage(client, runner, self.show_status_message)
        self.compile_page = CompilePage(client, runner, self.show_status_message)
        self.chat_page = ChatPage(client, runner, self.show_status_message)
        self.wiki_page = WikiPage(client, runner, self.show_status_message)
        self.pages = [
            self.settings_page,
            self.sources_page,
            self.compile_page,
            self.chat_page,
            self.wiki_page,
        ]
        self._build_ui()
        self._connect_events()
        self._refresh_header(0)
        self._refresh_workspace_pill()

    def show_status_message(self, message: str) -> None:
        """Show one short message in the status bar."""

        self.statusBar().showMessage(message, 6000)

    def _build_ui(self) -> None:
        """Build the sidebar shell, header, and stacked page content."""

        root = QWidget()
        root.setObjectName("AppRoot")
        layout = QHBoxLayout(root)
        layout.setContentsMargins(SPACING_XL, SPACING_XL, SPACING_XL, SPACING_XL)
        layout.setSpacing(SPACING_XL)
        layout.addWidget(self.sidebar)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(SPACING_LG)
        content_layout.addWidget(self._build_header_panel())
        for page in self.pages:
            self.stack.addWidget(page)
        content_layout.addWidget(self.stack, 1)
        layout.addWidget(content, 1)
        self.setCentralWidget(root)
        self._populate_sidebar()
        self.statusBar().showMessage(str(self.project_root), 6000)

    def _build_header_panel(self) -> CardFrame:
        """Create the top title and metadata panel."""

        panel = CardFrame(tone="muted")
        panel.setObjectName("HeaderPanel")
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        eyebrow = QLabel("Desktop Workspace")
        eyebrow.setProperty("eyebrow", True)
        self.header_title.setProperty("title", True)
        self.header_subtitle.setProperty("subtitle", True)
        title_col.addWidget(eyebrow)
        title_col.addWidget(self.header_title)
        title_col.addWidget(self.header_subtitle)
        pill_row = QHBoxLayout()
        pill_row.setSpacing(SPACING_LG)
        pill_row.addWidget(self.workspace_pill)
        pill_row.addWidget(self.backend_pill)
        pill_row.addStretch(1)
        wrapper = QHBoxLayout()
        wrapper.setContentsMargins(0, 0, 0, 0)
        wrapper.setSpacing(SPACING_LG)
        wrapper.addLayout(title_col, 1)
        wrapper.addLayout(pill_row)
        panel.content_layout.addLayout(wrapper)
        return panel

    def _populate_sidebar(self) -> None:
        """Create the navigation entries shown in the sidebar."""

        style = self.style()
        items = [
            ("设置", QStyle.StandardPixmap.SP_FileDialogDetailedView),
            ("文档", QStyle.StandardPixmap.SP_DialogOpenButton),
            ("编译", QStyle.StandardPixmap.SP_BrowserReload),
            ("问答", QStyle.StandardPixmap.SP_MessageBoxInformation),
            ("Wiki", QStyle.StandardPixmap.SP_FileDialogContentsView),
        ]
        for label, icon_id in items:
            self.sidebar.add_item(label, themed_icon(style, icon_id))

    def _connect_events(self) -> None:
        """Wire navigation and cross-page refresh actions."""

        self.sidebar.page_selected.connect(self._switch_page)
        self.settings_page.settings_changed.connect(self.sources_page.refresh_sources)
        self.settings_page.settings_changed.connect(self.wiki_page.refresh_pages)
        self.settings_page.settings_changed.connect(self._refresh_workspace_pill)
        self.sources_page.sources_changed.connect(self.wiki_page.refresh_pages)
        self.compile_page.wiki_changed.connect(self.wiki_page.refresh_pages)
        self.chat_page.wiki_changed.connect(self.wiki_page.refresh_pages)

    def _switch_page(self, index: int) -> None:
        """Switch the visible page and refresh the title area."""

        self.stack.setCurrentIndex(index)
        self.sidebar.set_current_index(index)
        self._refresh_header(index)

    def _refresh_header(self, index: int) -> None:
        """Update the title panel using page metadata."""

        page = self.pages[index]
        self.header_title.setText(getattr(page, "page_title", APP_TITLE))
        self.header_subtitle.setText(getattr(page, "page_subtitle", ""))

    def _refresh_workspace_pill(self) -> None:
        """Refresh the workspace pill from the current backend settings."""

        self.runner.run(
            self.client.get_settings,
            self._apply_settings_hint,
            self.show_status_message,
        )

    def _apply_settings_hint(self, payload: SettingsPayload) -> None:
        """Render small header hints from the active runtime config."""

        workspace = Path(payload.workspace_path or self.project_root).name
        self.workspace_pill.setText(f"Workspace | {workspace}")
        self.backend_pill.setText(f"{payload.provider_type} | {payload.model or '-'}")

    def closeEvent(self, event: QCloseEvent) -> None:
        """Let queued background jobs drain before closing the window."""

        self.runner.wait_for_done()
        super().closeEvent(event)
