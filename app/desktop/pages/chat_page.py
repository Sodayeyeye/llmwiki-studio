"""Chat page for the redesigned PyQt desktop frontend."""

from __future__ import annotations

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit

from app.desktop.api_client import ApiClient
from app.desktop.helpers import render_messages, split_categories
from app.desktop.theme import SPACING_MD, monospace_font
from app.desktop.widgets import CardFrame, InfoDialog, PageShell, PrimaryButton, SecondaryButton, show_error
from app.desktop.workers import TaskRunner
from app.models.schemas import AskResponse, ChatSessionItem, SaveMessageResponse


class ChatPage(PageShell):
    """Ask questions against the compiled wiki and save answers."""

    page_title = "问答工作台"
    page_subtitle = "先用 Wiki 页面回答问题，再按需把高质量回答沉淀进 queries。"
    wiki_changed = pyqtSignal()

    def __init__(self, client: ApiClient, runner: TaskRunner, status_handler) -> None:
        super().__init__(self.page_title, self.page_subtitle, "Chat")
        self.client = client
        self.runner = runner
        self.show_status = status_handler
        self.latest_message_id: str | None = None
        self.pending_session_id: str | None = None
        self.session_box = QComboBox()
        self.category_edit = QLineEdit()
        self.question_edit = QPlainTextEdit()
        self.messages_view = QPlainTextEdit()
        self.save_title_edit = QLineEdit()
        self.ask_button = PrimaryButton("立即提问")
        self.save_button = SecondaryButton("保存最近回答")
        self.refresh_button = SecondaryButton("刷新会话")
        self._build_ui()
        self.refresh_sessions()

    def refresh_sessions(self) -> None:
        """Reload the session dropdown from the backend."""

        self.runner.run(self.client.list_sessions, self._apply_sessions, self._show_error)

    def ask_question(self) -> None:
        """Ask one question against the backend."""

        question = self.question_edit.toPlainText().strip()
        if not question:
            show_error(self, "缺少问题", "请先输入要提问的内容。")
            return
        self._set_busy(True)
        self.runner.run(self._ask_request, self._asked_question, self._show_error, self._finish_busy)

    def load_messages(self) -> None:
        """Load messages for the currently selected session."""

        session_id = self.current_session_id()
        if not session_id:
            self.messages_view.setPlainText("新会话还没有历史消息。")
            return
        self.runner.run(lambda: self.client.list_messages(session_id), self._apply_messages, self._show_error)

    def save_latest_answer(self) -> None:
        """Persist the latest assistant answer into wiki/queries."""

        if not self.latest_message_id:
            show_error(self, "没有可保存的回答", "请先提问，或选中一个已有会话。")
            return
        title = self.save_title_edit.text().strip() or None
        self._set_busy(True)
        self.runner.run(lambda: self.client.save_message(self.latest_message_id, title), self._saved_message, self._show_error, self._finish_busy)

    def _build_ui(self) -> None:
        """Build the chat page UI."""

        self.question_edit.setPlaceholderText("输入你的问题，例如：腾讯实习里负责了哪些事情？")
        self.question_edit.setMinimumHeight(150)
        self.messages_view.setReadOnly(True)
        self.messages_view.setFont(monospace_font())
        self.messages_view.setMinimumHeight(320)
        self.save_title_edit.setPlaceholderText("可选：为这条回答指定一个更清晰的标题")
        self.category_edit.setPlaceholderText("可选：ai, 个人信息")
        self.session_box.currentIndexChanged.connect(self.load_messages)
        self.refresh_button.clicked.connect(self.refresh_sessions)
        self.ask_button.clicked.connect(self.ask_question)
        self.save_button.clicked.connect(self.save_latest_answer)
        self.add_panel(self._session_card())
        self.add_panel(self._question_card())
        self.add_panel(self._messages_card())

    def _session_card(self) -> CardFrame:
        """Create the session selection card."""

        card = CardFrame()
        card.content_layout.addWidget(QLabel("会话与过滤"))
        row = QHBoxLayout()
        row.setSpacing(SPACING_MD)
        row.addWidget(QLabel("会话"))
        row.addWidget(self.session_box, 2)
        row.addWidget(QLabel("分类"))
        row.addWidget(self.category_edit, 1)
        row.addWidget(self.refresh_button)
        card.content_layout.addLayout(row)
        return card

    def _question_card(self) -> CardFrame:
        """Create the ask and save controls card."""

        card = CardFrame(tone="muted")
        card.content_layout.addWidget(QLabel("提问"))
        card.content_layout.addWidget(self.question_edit)
        actions = QHBoxLayout()
        actions.setSpacing(SPACING_MD)
        actions.addWidget(self.ask_button)
        actions.addWidget(self.save_title_edit, 1)
        actions.addWidget(self.save_button)
        card.content_layout.addLayout(actions)
        return card

    def _messages_card(self) -> CardFrame:
        """Create the conversation history card."""

        card = CardFrame(tone="muted")
        card.content_layout.addWidget(QLabel("会话记录"))
        note = QLabel("系统会先选相关页面，再把页面正文和最近会话一起发给模型。")
        note.setProperty("muted", True)
        card.content_layout.addWidget(note)
        card.content_layout.addWidget(self.messages_view)
        return card

    def _ask_request(self) -> AskResponse:
        """Build and send one ask request."""

        return self.client.ask(
            question=self.question_edit.toPlainText().strip(),
            session_id=self.current_session_id(),
            categories=split_categories(self.category_edit.text()),
        )

    def _apply_sessions(self, sessions: list[ChatSessionItem]) -> None:
        """Render available sessions into the combo box."""

        target_id = self.pending_session_id or self.current_session_id()
        self.session_box.blockSignals(True)
        self.session_box.clear()
        self.session_box.addItem("新会话", "")
        for session in sessions:
            label = f"{session.title} · {session.updated_at}"
            self.session_box.addItem(label, session.id)
        self._restore_session(target_id)
        self.session_box.blockSignals(False)
        self.pending_session_id = None
        self.load_messages()

    def _asked_question(self, response: AskResponse) -> None:
        """Refresh the UI after one successful answer."""

        self.latest_message_id = response.message_id
        self.pending_session_id = response.session_id
        self.question_edit.clear()
        self.refresh_sessions()
        pages_used = ", ".join(response.pages_used) or "无"
        self.show_status(f"问答完成，使用页面：{pages_used}")

    def _apply_messages(self, messages) -> None:
        """Render session messages into the viewer."""

        self.messages_view.setPlainText(render_messages(messages) or "这个会话还没有消息。")
        assistants = [message for message in messages if message.role == "assistant"]
        self.latest_message_id = assistants[-1].id if assistants else None

    def _saved_message(self, result: SaveMessageResponse) -> None:
        """React to one successful save action."""

        self.wiki_changed.emit()
        self.show_status(f"回答已保存到 {result.path}")
        InfoDialog.show(self, "保存成功", f"回答已经保存到 {result.path}")

    def current_session_id(self) -> str | None:
        """Return the selected session id or None for a new chat."""

        value = self.session_box.currentData()
        return value or None

    def _restore_session(self, session_id: str | None) -> None:
        """Restore the previous session selection when possible."""

        if not session_id:
            self.session_box.setCurrentIndex(0)
            return
        for index in range(self.session_box.count()):
            if self.session_box.itemData(index) == session_id:
                self.session_box.setCurrentIndex(index)
                return
        self.session_box.setCurrentIndex(0)

    def _show_error(self, message: str) -> None:
        """Show one error dialog."""

        show_error(self, "问答错误", message)

    def _set_busy(self, busy: bool) -> None:
        """Enable or disable the main action buttons."""

        for button in [self.ask_button, self.save_button, self.refresh_button]:
            button.setEnabled(not busy)

    def _finish_busy(self) -> None:
        """Restore button state after a background request."""

        self._set_busy(False)
