"""Compile and lint page for the redesigned PyQt desktop frontend."""

from __future__ import annotations

from PyQt6.QtCore import QTimer, pyqtSignal
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QPlainTextEdit, QProgressBar

from app.desktop.api_client import ApiClient
from app.desktop.helpers import render_task
from app.desktop.theme import SPACING_MD, monospace_font
from app.desktop.widgets import CardFrame, PageShell, PrimaryButton, SecondaryButton, show_error
from app.desktop.workers import TaskRunner
from app.models.schemas import TaskCreated, TaskStatus


class CompilePage(PageShell):
    """Run compile and lint jobs and display their progress."""

    page_title = "编译与检查"
    page_subtitle = "编译会把变更过的 sources 转成 Wiki 页面，Lint 则检查当前知识库的结构质量。"
    wiki_changed = pyqtSignal()

    def __init__(self, client: ApiClient, runner: TaskRunner, status_handler) -> None:
        super().__init__(self.page_title, self.page_subtitle, "Compiler")
        self.client = client
        self.runner = runner
        self.show_status = status_handler
        self.current_task_id: str | None = None
        self.task_pending = False
        self.summary_label = QLabel("暂时没有运行中的任务。")
        self.summary_label.setProperty("subtitle", True)
        self.progress_bar = QProgressBar()
        self.log_view = QPlainTextEdit()
        self.compile_button = PrimaryButton("编译 Wiki")
        self.lint_button = SecondaryButton("运行 Lint")
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self._poll_task)
        self._build_ui()

    def start_compile(self) -> None:
        """Start one compile job."""

        self._start_job(self.client.compile_workspace)

    def start_lint(self) -> None:
        """Start one lint job."""

        self._start_job(self.client.lint_workspace)

    def _build_ui(self) -> None:
        """Build the compile and lint page layout."""

        self.log_view.setReadOnly(True)
        self.log_view.setFont(monospace_font())
        self.log_view.setMinimumHeight(280)
        self.progress_bar.setRange(0, 100)
        self.compile_button.clicked.connect(self.start_compile)
        self.lint_button.clicked.connect(self.start_lint)
        self.add_panel(self._actions_card())
        self.add_panel(self._progress_card())
        self.add_panel(self._logs_card())

    def _actions_card(self) -> CardFrame:
        """Create the action card with compile and lint entry points."""

        card = CardFrame()
        card.content_layout.addWidget(QLabel("任务入口"))
        note = QLabel("编译会做增量处理；Lint 只检查页面质量，不会生成新内容。")
        note.setProperty("muted", True)
        card.content_layout.addWidget(note)
        buttons = QHBoxLayout()
        buttons.setSpacing(SPACING_MD)
        buttons.addWidget(self.compile_button)
        buttons.addWidget(self.lint_button)
        buttons.addStretch(1)
        card.content_layout.addLayout(buttons)
        return card

    def _progress_card(self) -> CardFrame:
        """Create the task progress card."""

        card = CardFrame(tone="muted")
        card.content_layout.addWidget(QLabel("当前进度"))
        card.content_layout.addWidget(self.summary_label)
        card.content_layout.addWidget(self.progress_bar)
        return card

    def _logs_card(self) -> CardFrame:
        """Create the task log card."""

        card = CardFrame(tone="muted")
        card.content_layout.addWidget(QLabel("任务日志"))
        card.content_layout.addWidget(self.log_view)
        return card

    def _start_job(self, handler) -> None:
        """Create one background task and begin polling it."""

        self._set_busy(True)
        self.current_task_id = None
        self.log_view.setPlainText("")
        self.summary_label.setText("任务创建中…")
        self.progress_bar.setValue(0)
        self.runner.run(handler, self._task_created, self._show_error, self._finish_busy)

    def _task_created(self, payload: TaskCreated) -> None:
        """Begin polling one newly created task."""

        self.current_task_id = payload.task_id
        self.summary_label.setText(f"任务已创建：{payload.task_id}")
        self.timer.start()
        self._poll_task()

    def _poll_task(self) -> None:
        """Poll the current task state without overlapping requests."""

        if not self.current_task_id or self.task_pending:
            return
        self.task_pending = True
        self.runner.run(lambda: self.client.get_task(self.current_task_id), self._apply_task, self._show_error, self._finish_poll)

    def _apply_task(self, task: TaskStatus) -> None:
        """Render the current task state."""

        self.summary_label.setText(render_task(task))
        self.progress_bar.setValue(int(task.progress * 100))
        self.log_view.setPlainText(self._task_details(task))
        self.show_status(task.error or task.step or task.status)
        if task.status in {"succeeded", "failed"}:
            self.timer.stop()
            self._set_busy(False)
            if task.status == "succeeded":
                self.wiki_changed.emit()

    def _show_error(self, message: str) -> None:
        """Show one error dialog and stop polling."""

        self.timer.stop()
        self.summary_label.setText(message)
        show_error(self, "任务错误", message)

    def _set_busy(self, busy: bool) -> None:
        """Enable or disable the start buttons."""

        self.compile_button.setEnabled(not busy)
        self.lint_button.setEnabled(not busy)

    def _finish_busy(self) -> None:
        """Restore the start buttons after task creation."""

        if not self.current_task_id:
            self._set_busy(False)

    def _finish_poll(self) -> None:
        """Allow the next polling request to run."""

        self.task_pending = False

    def _task_details(self, task: TaskStatus) -> str:
        """Render logs together with the final task error when present."""

        lines = list(task.logs)
        if task.error:
            lines.extend(["", f"ERROR: {task.error}"])
        return "\n".join(lines)
