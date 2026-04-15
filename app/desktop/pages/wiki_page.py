"""Wiki browsing page for the redesigned PyQt desktop frontend."""

from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from app.desktop.api_client import ApiClient
from app.desktop.helpers import render_page
from app.desktop.theme import SPACING_MD, monospace_font
from app.desktop.widgets import CardFrame, EmptyState, PageShell, SearchBar, SecondaryButton, show_error
from app.desktop.workers import TaskRunner
from app.models.schemas import IndexPayload, PageItem


class WikiPage(PageShell):
    """Browse wiki pages and the generated index."""

    page_title = "Wiki 浏览"
    page_subtitle = "查看概念页、问答沉淀和 index.md，确认编译后的知识库结构是否正确。"

    def __init__(self, client: ApiClient, runner: TaskRunner, status_handler) -> None:
        super().__init__(self.page_title, self.page_subtitle, "Knowledge Base")
        self.client = client
        self.runner = runner
        self.show_status = status_handler
        self.kind_box = QComboBox()
        self.category_edit = SearchBar("分类过滤，例如：ai")
        self.search_edit = SearchBar("搜索页面标题或摘要…")
        self.page_list = QListWidget()
        self.empty_list = EmptyState("没有找到页面", "试试切换分类、类型，或者先重新编译一次。", "◌")
        self.list_stack = QStackedWidget()
        self.detail_title = QLabel("请选择一个页面")
        self.detail_view = QPlainTextEdit()
        self.refresh_button = SecondaryButton("刷新页面")
        self.index_button = SecondaryButton("查看索引")
        self._build_ui()
        self.refresh_pages()

    def refresh_pages(self) -> None:
        """Reload the page list from the backend."""

        handler = lambda: self.client.list_pages(self._kind_filter(), self._category_filter(), self._search_filter())
        self.runner.run(handler, self._apply_pages, self._show_error)

    def load_index(self) -> None:
        """Load and display the generated index."""

        self.runner.run(self.client.get_index, self._apply_index, self._show_error)

    def load_selected_page(self) -> None:
        """Load the currently selected page detail."""

        item = self.page_list.currentItem()
        if not item:
            return
        slug = item.data(Qt.ItemDataRole.UserRole)
        self.runner.run(lambda: self.client.get_page(slug), self._apply_page, self._show_error)

    def _build_ui(self) -> None:
        """Build the wiki browsing UI."""

        self.kind_box.addItems(["all", "concept", "query"])
        self.page_list.currentItemChanged.connect(lambda *_: self.load_selected_page())
        self.refresh_button.clicked.connect(self.refresh_pages)
        self.index_button.clicked.connect(self.load_index)
        self.search_edit.returnPressed.connect(self.refresh_pages)
        self.category_edit.returnPressed.connect(self.refresh_pages)
        self.detail_title.setProperty("title", True)
        self.detail_title.setWordWrap(True)
        self.detail_view.setReadOnly(True)
        self.detail_view.setFont(monospace_font())
        self.detail_view.setMinimumHeight(420)
        self.list_stack.addWidget(self.empty_list)
        self.list_stack.addWidget(self.page_list)
        self.add_panel(self._filters_card())
        self.add_panel(self._browser_card())

    def _filters_card(self) -> CardFrame:
        """Create the filter and toolbar card."""

        card = CardFrame()
        row = QHBoxLayout()
        row.setSpacing(SPACING_MD)
        row.addWidget(QLabel("类型"))
        row.addWidget(self.kind_box)
        row.addWidget(self.category_edit, 1)
        row.addWidget(self.search_edit, 2)
        row.addWidget(self.refresh_button)
        row.addWidget(self.index_button)
        card.content_layout.addLayout(row)
        return card

    def _browser_card(self) -> CardFrame:
        """Create the main list-detail browser card."""

        card = CardFrame(tone="muted")
        splitter = QSplitter()
        splitter.setChildrenCollapsible(False)
        left_panel = QWidget()
        left_layout = QVBoxLayout(left_panel)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.addWidget(QLabel("页面列表"))
        left_layout.addWidget(self.list_stack, 1)
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.addWidget(self.detail_title)
        right_layout.addWidget(self.detail_view, 1)
        splitter.addWidget(left_panel)
        splitter.addWidget(right_panel)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        card.content_layout.addWidget(splitter)
        return card

    def _apply_pages(self, pages: list[PageItem]) -> None:
        """Render page items into the list widget."""

        self.page_list.clear()
        for page in pages:
            label = f"{page.title}  [{page.kind}]"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, page.slug)
            self.page_list.addItem(item)
        self.list_stack.setCurrentWidget(self.page_list if pages else self.empty_list)
        self.show_status(f"已加载 {len(pages)} 个页面。")

    def _apply_page(self, page) -> None:
        """Render one page detail into the detail panel."""

        self.detail_title.setText(page.title)
        self.detail_view.setPlainText(render_page(page))

    def _apply_index(self, index: IndexPayload) -> None:
        """Render the generated index into the detail panel."""

        self.detail_title.setText("wiki/index.md")
        self.detail_view.setPlainText(index.content)

    def _kind_filter(self) -> str | None:
        """Return the current kind filter."""

        return None if self.kind_box.currentText() == "all" else self.kind_box.currentText()

    def _category_filter(self) -> str | None:
        """Return the current category filter."""

        return self.category_edit.text().strip() or None

    def _search_filter(self) -> str | None:
        """Return the current search filter."""

        return self.search_edit.text().strip() or None

    def _show_error(self, message: str) -> None:
        """Show one error dialog."""

        show_error(self, "Wiki 错误", message)
