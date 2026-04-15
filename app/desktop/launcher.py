"""Launcher for the redesigned PyQt desktop frontend."""

from __future__ import annotations

import sys
from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QApplication

from app.desktop.api_client import ApiClient
from app.desktop.main_window import MainWindow
from app.desktop.server_runtime import ServerRuntime
from app.desktop.theme import apply_app_theme
from app.desktop.widgets import show_error
from app.desktop.workers import TaskRunner

APP_NAME = "LLMWiki Studio"


def run() -> None:
    """Start the desktop app and auto-launch the local backend when needed."""

    project_root = Path(__file__).resolve().parents[2]
    runtime = ServerRuntime(project_root)
    QGuiApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    apply_app_theme(app)
    try:
        runtime.ensure_running()
    except Exception as exc:
        show_error(None, "启动失败", str(exc))
        raise SystemExit(1) from exc
    window = MainWindow(ApiClient(), TaskRunner(), project_root)
    app.aboutToQuit.connect(runtime.close)
    window.show()
    raise SystemExit(app.exec())


if __name__ == "__main__":
    run()
