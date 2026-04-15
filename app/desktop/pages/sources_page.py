"""Source management page for the redesigned PyQt desktop frontend."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.desktop.api_client import ApiClient
from app.desktop.theme import SPACING_MD
from app.desktop.widgets import (
    CardFrame,
    ConfirmDialog,
    DangerButton,
    EmptyState,
    PageShell,
    PrimaryButton,
    SearchBar,
    SecondaryButton,
    show_error,
)
from app.desktop.workers import TaskRunner
from app.models.schemas import SourceItem


class SourcesPage(PageShell):
    """Upload, import, list, and delete source files."""

    page_title = "原始文档"
    page_subtitle = "把本地文件和网页整理进 sources，后续由编译流程生成长期可维护的 Wiki 页面。"
    sources_changed = pyqtSignal()

    def __init__(self, client: ApiClient, runner: TaskRunner, status_handler) -> None:
        super().__init__(self.page_title, self.page_subtitle, "Sources")
        self.client = client
        self.runner = runner
        self.show_status = status_handler
        self.category_edit = QLineEdit("inbox")
        self.search_edit = SearchBar("按标题或路径搜索来源…")
        self.url_edit = QLineEdit()
        self.table = QTableWidget(0, 5)
        self.empty_state = EmptyState("还没有导入来源", "先上传一份本地文档，或者导入一个 URL。", "◎")
        self.content_stack = QStackedWidget()
        self.upload_button = PrimaryButton("上传文件")
        self.import_button = SecondaryButton("导入 URL")
        self.refresh_button = SecondaryButton("刷新列表")
        self.delete_button = DangerButton("删除所选")
        self._build_ui()
        self.refresh_sources()

    def refresh_sources(self) -> None:
        """Load the source list from the backend."""

        self._set_busy(True)
        handler = lambda: self.client.list_sources(self._category_filter(), self.search_edit.text().strip() or None)
        self.runner.run(handler, self._apply_sources, self._show_error, self._finish_busy)

    def upload_file(self) -> None:
        """Open a file picker and upload one source file."""

        file_path, _ = QFileDialog.getOpenFileName(self, "选择文档", str(Path.cwd()))
        if not file_path:
            return
        self._set_busy(True)
        handler = lambda: self.client.upload_source(Path(file_path), self._current_category())
        self.runner.run(handler, self._source_saved, self._show_error, self._finish_busy)

    def import_url(self) -> None:
        """Import one URL into the current category."""

        url = self.url_edit.text().strip()
        if not url:
            show_error(self, "缺少 URL", "请先输入要导入的网页地址。")
            return
        self._set_busy(True)
        handler = lambda: self.client.import_url(url, self._current_category())
        self.runner.run(handler, self._source_saved, self._show_error, self._finish_busy)

    def delete_selected(self) -> None:
        """Delete the currently selected source row."""

        row = self.table.currentRow()
        if row < 0:
            show_error(self, "未选择来源", "请先在表格中选中一条来源。")
            return
        if not ConfirmDialog.ask(self, "确认删除", "删除后需要重新编译，确定要继续吗？"):
            return
        source_id = self.table.item(row, 0).data(Qt.ItemDataRole.UserRole)
        self._set_busy(True)
        self.runner.run(lambda: self.client.delete_source(source_id), lambda _: self._source_deleted(), self._show_error, self._finish_busy)

    def _build_ui(self) -> None:
        """Build the source management UI."""

        self.add_panel(self._ingest_card())
        self.add_panel(self._table_card())
        self.search_edit.returnPressed.connect(self.refresh_sources)
        self.table.setHorizontalHeaderLabels(["标题", "分类", "类型", "路径", "导入时间"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSortingEnabled(False)
        self.table.setWordWrap(False)
        self.content_stack.addWidget(self.empty_state)
        self.content_stack.addWidget(self.table)

    def _ingest_card(self) -> CardFrame:
        """Create the upload and import controls card."""

        card = CardFrame()
        card.content_layout.addWidget(QLabel("导入来源"))
        note = QLabel("分类会决定 sources/ 下的目录名，例如 ai、work、个人信息。")
        note.setProperty("muted", True)
        card.content_layout.addWidget(note)
        category_row = QHBoxLayout()
        category_row.setSpacing(SPACING_MD)
        category_row.addWidget(QLabel("分类"))
        category_row.addWidget(self.category_edit, 1)
        category_row.addWidget(self.upload_button)
        card.content_layout.addLayout(category_row)
        url_row = QHBoxLayout()
        url_row.setSpacing(SPACING_MD)
        self.url_edit.setPlaceholderText("https://example.com/article")
        url_row.addWidget(QLabel("URL"))
        url_row.addWidget(self.url_edit, 1)
        url_row.addWidget(self.import_button)
        card.content_layout.addLayout(url_row)
        self.upload_button.clicked.connect(self.upload_file)
        self.import_button.clicked.connect(self.import_url)
        return card

    def _table_card(self) -> CardFrame:
        """Create the source list card."""

        card = CardFrame(tone="muted")
        top_row = QHBoxLayout()
        top_row.setSpacing(SPACING_MD)
        top_row.addWidget(QLabel("来源列表"))
        top_row.addStretch(1)
        top_row.addWidget(self.search_edit, 1)
        top_row.addWidget(self.refresh_button)
        top_row.addWidget(self.delete_button)
        card.content_layout.addLayout(top_row)
        card.content_layout.addWidget(self.content_stack)
        self.refresh_button.clicked.connect(self.refresh_sources)
        self.delete_button.clicked.connect(self.delete_selected)
        return card

    def _apply_sources(self, items: list[SourceItem]) -> None:
        """Render one source list into the table."""

        self.table.setRowCount(len(items))
        for row, item in enumerate(items):
            self.table.setRowHeight(row, 48)
            for column, value in enumerate([item.title, item.category, item.source_type, item.path, item.ingested_at]):
                cell = QTableWidgetItem(value)
                if column == 0:
                    cell.setData(Qt.ItemDataRole.UserRole, item.id)
                self.table.setItem(row, column, cell)
        self.content_stack.setCurrentWidget(self.table if items else self.empty_state)
        self.show_status(f"已加载 {len(items)} 条来源。")

    def _source_saved(self, _: SourceItem) -> None:
        """Refresh the page after an upload or URL import."""

        self.url_edit.clear()
        self.refresh_sources()
        self.sources_changed.emit()
        self.show_status("来源已保存。")

    def _source_deleted(self) -> None:
        """Refresh the page after deleting a source."""

        self.refresh_sources()
        self.sources_changed.emit()
        self.show_status("来源已删除。")

    def _current_category(self) -> str:
        """Return the current category field or inbox."""

        return self.category_edit.text().strip() or "inbox"

    def _category_filter(self) -> str | None:
        """Return the current category as a list filter."""

        return self.category_edit.text().strip() or None

    def _show_error(self, message: str) -> None:
        """Show one error dialog."""

        show_error(self, "来源错误", message)

    def _set_busy(self, busy: bool) -> None:
        """Enable or disable action buttons."""

        for button in [self.upload_button, self.import_button, self.refresh_button, self.delete_button]:
            button.setEnabled(not busy)

    def _finish_busy(self) -> None:
        """Restore action button state."""

        self._set_busy(False)
