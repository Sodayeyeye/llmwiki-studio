"""Card builders shared by the desktop settings page."""

from __future__ import annotations

from PyQt6.QtWidgets import QFormLayout, QHBoxLayout, QLabel, QWidget

from app.desktop.theme import SPACING_MD
from app.desktop.widgets.primitives import CardFrame


def build_workspace_card(workspace_row: QWidget, language_edit: QWidget) -> CardFrame:
    """Create the workspace and language settings card."""

    card = CardFrame()
    card.content_layout.addWidget(QLabel("工作区与输出"))
    note = QLabel("当前工作区、输出语言和激活 Provider 都保存在 SQLite 配置表里。")
    note.setProperty("muted", True)
    card.content_layout.addWidget(note)
    card.content_layout.addLayout(form_layout(("工作区目录", workspace_row), ("输出语言", language_edit)))
    return card


def build_provider_card(
    mode_row: QWidget,
    provider_box: QWidget,
    model_row: QWidget,
    base_url_edit: QWidget,
    model_edit: QWidget,
    api_key_label: QLabel,
    api_key_edit: QWidget,
    api_key_note: QLabel,
    refresh_button: QWidget,
    health_button: QWidget,
    save_button: QWidget,
) -> CardFrame:
    """Create the provider settings card."""

    card = CardFrame()
    card.content_layout.addWidget(QLabel("模型提供方"))
    note = QLabel("先切换 Provider，再从数据库里选择模型预设；新增模型也会直接写入 SQLite。")
    note.setProperty("muted", True)
    card.content_layout.addWidget(note)
    form = form_layout(
        ("快速切换", mode_row),
        ("Provider", provider_box),
        ("模型预设", model_row),
        ("Base URL", base_url_edit),
        ("模型名", model_edit),
    )
    form.addRow(api_key_label, api_key_edit)
    card.content_layout.addLayout(form)
    card.content_layout.addWidget(api_key_note)
    card.content_layout.addLayout(action_row(refresh_button, health_button, save_button))
    return card


def build_status_card(health_view: QWidget) -> CardFrame:
    """Create the status and health-check card."""

    card = CardFrame(tone="muted")
    card.content_layout.addWidget(QLabel("状态与健康检查"))
    note = QLabel("这里会显示当前 SQLite 配置、工作区、数据库和 Provider 的最新状态。")
    note.setProperty("muted", True)
    card.content_layout.addWidget(note)
    card.content_layout.addWidget(health_view)
    return card


def form_layout(*rows: tuple[str, QWidget]) -> QFormLayout:
    """Create a consistent form layout from simple label-widget pairs."""

    form = QFormLayout()
    form.setHorizontalSpacing(SPACING_MD)
    form.setVerticalSpacing(SPACING_MD)
    for label, widget in rows:
        form.addRow(label, widget)
    return form


def action_row(*buttons: QWidget) -> QHBoxLayout:
    """Create one standard action row with a trailing stretch."""

    row = QHBoxLayout()
    row.setSpacing(SPACING_MD)
    for button in buttons:
        row.addWidget(button)
    row.addStretch(1)
    return row
