"""Settings page for the PyQt desktop frontend."""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import QComboBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QWidget

from app.core.config import OLLAMA_PROVIDER, REMOTE_PROVIDER, is_masked_api_key
from app.desktop.api_client import ApiClient
from app.desktop.theme import SPACING_MD, monospace_font, repolish
from app.desktop.widgets import PageShell, PrimaryButton, SecondaryButton, show_error
from app.desktop.widgets.settings_cards import build_provider_card, build_status_card, build_workspace_card
from app.desktop.workers import TaskRunner
from app.models.schemas import HealthStatus, ProviderModelCreate, ProviderModelItem, SettingsPayload


class SettingsPage(PageShell):
    """Edit workspace, provider, and saved model presets."""

    page_title = "运行设置"
    page_subtitle = "运行时配置统一保存在 SQLite；界面负责切换 Provider、选择模型预设和新增模型。"
    settings_changed = pyqtSignal()

    def __init__(self, client: ApiClient, runner: TaskRunner, status_handler) -> None:
        super().__init__(self.page_title, self.page_subtitle, "Environment")
        self.client = client
        self.runner = runner
        self.show_status = status_handler
        self._applying_form = False
        self._models_by_id: dict[int, ProviderModelItem] = {}
        self.workspace_edit = QLineEdit()
        self.provider_box = QComboBox()
        self.model_box = QComboBox()
        self.base_url_edit = QLineEdit()
        self.model_edit = QLineEdit()
        self.api_key_label = QLabel("API Key")
        self.api_key_edit = QLineEdit()
        self.api_key_note = QLabel()
        self.language_edit = QLineEdit()
        self.health_view = QPlainTextEdit()
        self.local_provider_button = SecondaryButton("本地 Ollama")
        self.remote_provider_button = SecondaryButton("远程 API")
        self.add_model_button = SecondaryButton("新增模型")
        self.refresh_button = SecondaryButton("读取配置")
        self.save_button = PrimaryButton("保存配置")
        self.health_button = SecondaryButton("健康检查")
        self._build_ui()
        self.refresh()

    def refresh(self) -> None:
        self._run_busy(self._load_settings_bundle, self._apply_settings_bundle)

    def save(self) -> None:
        self._save_settings(run_health_check=False)

    def check_health(self) -> None:
        self.health_view.setPlainText("正在检查数据库、工作区和模型 Provider ...")
        self.runner.run(self.client.get_health, self._apply_health, self._show_error)

    def _build_ui(self) -> None:
        self.provider_box.addItems([OLLAMA_PROVIDER, REMOTE_PROVIDER])
        self.provider_box.currentTextChanged.connect(self._provider_changed)
        self.model_box.currentIndexChanged.connect(self._model_changed)
        self.local_provider_button.clicked.connect(lambda: self._activate_provider(OLLAMA_PROVIDER))
        self.remote_provider_button.clicked.connect(lambda: self._activate_provider(REMOTE_PROVIDER))
        self.add_model_button.clicked.connect(self._create_model)
        self.refresh_button.clicked.connect(self.refresh)
        self.save_button.clicked.connect(self.save)
        self.health_button.clicked.connect(self.check_health)
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key_note.setProperty("muted", True)
        self.api_key_note.setWordWrap(True)
        self.health_view.setReadOnly(True)
        self.health_view.setFont(monospace_font())
        self.health_view.setMinimumHeight(180)
        self.add_panel(build_workspace_card(self._workspace_row(), self.language_edit))
        self.add_panel(
            build_provider_card(
                self._provider_mode_row(),
                self.provider_box,
                self._model_row(),
                self.base_url_edit,
                self.model_edit,
                self.api_key_label,
                self.api_key_edit,
                self.api_key_note,
                self.refresh_button,
                self.health_button,
                self.save_button,
            )
        )
        self.add_panel(build_status_card(self.health_view))

    def _workspace_row(self) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACING_MD)
        browse_button = SecondaryButton("选择目录")
        browse_button.clicked.connect(self._pick_workspace)
        layout.addWidget(self.workspace_edit, 1)
        layout.addWidget(browse_button)
        return row

    def _provider_mode_row(self) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACING_MD)
        layout.addWidget(self.local_provider_button)
        layout.addWidget(self.remote_provider_button)
        layout.addStretch(1)
        return row

    def _model_row(self) -> QWidget:
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACING_MD)
        layout.addWidget(self.model_box, 1)
        layout.addWidget(self.add_model_button)
        return row

    def _load_settings_bundle(self) -> tuple[SettingsPayload, list[ProviderModelItem]]:
        settings = self.client.get_settings()
        return settings, self.client.list_provider_models(settings.provider_type)

    def _apply_settings_bundle(self, payload: tuple[SettingsPayload, list[ProviderModelItem]]) -> None:
        settings, models = payload
        self._applying_form = True
        self.workspace_edit.setText(settings.workspace_path or "")
        self.provider_box.setCurrentText(settings.provider_type)
        self.language_edit.setText(settings.output_language)
        self._populate_models(models, settings.provider_model_id)
        self._fill_connection_fields(settings.base_url, settings.model, settings.api_key)
        self._sync_provider_ui(settings.provider_type)
        self._applying_form = False
        self.health_view.setPlainText("配置已载入，可以继续调整模型预设或直接做健康检查。")
        self.show_status("已读取当前配置。")

    def _populate_models(self, models: list[ProviderModelItem], selected_id: int | None) -> None:
        self._models_by_id = {item.id: item for item in models}
        self.model_box.blockSignals(True)
        self.model_box.clear()
        for item in models:
            self.model_box.addItem(model_label(item), item.id)
        self.model_box.blockSignals(False)
        self._select_model(selected_id)

    def _select_model(self, selected_id: int | None) -> None:
        if self.model_box.count() == 0:
            self._fill_connection_fields("", "", None)
            return
        target_index = 0
        if selected_id is not None:
            target_index = max(self.model_box.findData(selected_id), 0)
        self.model_box.setCurrentIndex(target_index)
        self._apply_selected_model()

    def _fill_connection_fields(self, base_url: str | None, model: str | None, api_key: str | None) -> None:
        self.base_url_edit.setText(base_url or "")
        self.model_edit.setText(model or "")
        self.api_key_edit.setText(api_key or "")
        self._refresh_api_key_note(api_key)

    def _apply_health(self, health: HealthStatus) -> None:
        lines = [
            f"Workspace : {'OK' if health.workspace_ready else 'FAIL'}",
            f"Database  : {'OK' if health.database_ready else 'FAIL'}",
            f"Provider  : {'OK' if health.provider_ready else 'FAIL'}",
            f"Message   : {health.provider_message}",
            f"Settings  : {health.config_path}",
        ]
        self.health_view.setPlainText("\n".join(lines))
        self.show_status("健康检查完成。")

    def _save_settings(self, run_health_check: bool) -> None:
        self._run_busy(
            lambda: self.client.update_settings(self._current_payload()),
            lambda payload: self._saved_settings(payload, run_health_check),
        )

    def _saved_settings(self, payload: SettingsPayload, run_health_check: bool) -> None:
        self.settings_changed.emit()
        self.show_status("配置已保存。")
        self.runner.run(
            lambda: self.client.list_provider_models(payload.provider_type),
            lambda models: self._apply_settings_bundle((payload, models)),
            self._show_error,
        )
        if run_health_check:
            self.check_health()

    def _create_model(self) -> None:
        self._run_busy(lambda: self.client.create_provider_model(self._current_model_create()), self._refresh_new_model)

    def _refresh_new_model(self, model: ProviderModelItem) -> None:
        self.runner.run(
            lambda: self.client.list_provider_models(model.provider_type),
            lambda models: self._after_model_created(model.provider_type, model.id, models),
            self._show_error,
        )

    def _after_model_created(
        self,
        provider_type: str,
        selected_id: int,
        models: list[ProviderModelItem],
    ) -> None:
        self._applying_form = True
        self.provider_box.setCurrentText(provider_type)
        self._populate_models(models, selected_id)
        self._sync_provider_ui(provider_type)
        self._applying_form = False
        self.show_status("新模型已写入数据库。")

    def _pick_workspace(self) -> None:
        directory = QFileDialog.getExistingDirectory(self, "选择工作区", self.workspace_edit.text() or str(Path.cwd()))
        if directory:
            self.workspace_edit.setText(directory)

    def _activate_provider(self, provider_type: str) -> None:
        self.provider_box.setCurrentText(provider_type)
        self._load_provider_models(provider_type, auto_save=True)

    def _provider_changed(self, provider_type: str) -> None:
        if not self._applying_form:
            self._load_provider_models(provider_type, auto_save=False)

    def _load_provider_models(self, provider_type: str, auto_save: bool) -> None:
        self._run_busy(
            lambda: self.client.list_provider_models(provider_type),
            lambda models: self._provider_models_loaded(provider_type, models, auto_save),
        )

    def _provider_models_loaded(
        self,
        provider_type: str,
        models: list[ProviderModelItem],
        auto_save: bool,
    ) -> None:
        self._applying_form = True
        self.provider_box.setCurrentText(provider_type)
        self._populate_models(models, None)
        self._sync_provider_ui(provider_type)
        self._applying_form = False
        if auto_save and self._selected_model_id() is not None:
            self._save_settings(run_health_check=True)

    def _model_changed(self) -> None:
        if not self._applying_form:
            self._apply_selected_model()

    def _apply_selected_model(self) -> None:
        model = self._selected_model()
        self._fill_connection_fields(model.base_url, model.model, model.api_key) if model else None

    def _current_payload(self) -> SettingsPayload:
        return SettingsPayload(
            workspace_path=self.workspace_edit.text().strip() or None,
            provider_type=self.provider_box.currentText(),
            provider_model_id=self._selected_model_id(),
            base_url=self.base_url_edit.text().strip() or None,
            model=self.model_edit.text().strip() or None,
            api_key=self._edited_api_key(),
            output_language=self.language_edit.text().strip() or "zh-CN",
        )

    def _current_model_create(self) -> ProviderModelCreate:
        return ProviderModelCreate(
            provider_type=self.provider_box.currentText(),
            base_url=self.base_url_edit.text().strip(),
            model=self.model_edit.text().strip(),
            api_key=self._edited_api_key(),
        )

    def _selected_model(self) -> ProviderModelItem | None:
        model_id = self._selected_model_id()
        return self._models_by_id.get(model_id) if model_id is not None else None

    def _selected_model_id(self) -> int | None:
        value = self.model_box.currentData()
        return int(value) if value is not None else None

    def _edited_api_key(self) -> str | None:
        value = self.api_key_edit.text().strip()
        return None if not value or is_masked_api_key(value) else value

    def _sync_provider_ui(self, provider_type: str) -> None:
        remote_mode = provider_type == REMOTE_PROVIDER
        self._set_button_role(self.local_provider_button, provider_type == OLLAMA_PROVIDER)
        self._set_button_role(self.remote_provider_button, remote_mode)
        self.api_key_label.setVisible(remote_mode)
        self.api_key_edit.setVisible(remote_mode)
        self.api_key_edit.setPlaceholderText("填写远程接口的 API Key" if remote_mode else "")
        self._refresh_api_key_note(self.api_key_edit.text().strip() or None)

    def _set_button_role(self, button: SecondaryButton, active: bool) -> None:
        button.setProperty("buttonRole", "primary" if active else "secondary")
        repolish(button)

    def _refresh_api_key_note(self, api_key: str | None) -> None:
        if self.provider_box.currentText() == OLLAMA_PROVIDER:
            self.api_key_note.setText("当前是本地 Ollama 模式，API Key 会隐藏，远程密钥仍保留在数据库中。")
            return
        if is_masked_api_key(api_key):
            self.api_key_note.setText("当前显示的是已保存密钥的遮罩值；直接保存不会覆盖它。")
            return
        if api_key:
            self.api_key_note.setText("这是你刚输入的新密钥，保存后会以遮罩形式显示。")
            return
        self.api_key_note.setText("当前没有保存远程 API Key；需要调用远程模型时再填写即可。")

    def _run_busy(self, handler, on_success) -> None:
        self._set_busy(True)
        self.runner.run(handler, on_success, self._show_error, self._finish_busy)

    def _show_error(self, message: str) -> None:
        show_error(self, "设置错误", message)
        self.health_view.setPlainText(message)

    def _set_busy(self, busy: bool) -> None:
        for button in [self.refresh_button, self.save_button, self.health_button, self.add_model_button]:
            button.setEnabled(not busy)

    def _finish_busy(self) -> None:
        self._set_busy(False)


def model_label(model: ProviderModelItem) -> str:
    """Build a readable combo-box label for one saved preset."""

    host = model.base_url.replace("https://", "").replace("http://", "")
    return f"{model.model} · {host}"
