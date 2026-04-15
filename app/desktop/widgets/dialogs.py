"""Shared dialog wrappers with consistent titles and button labels."""

from __future__ import annotations

from PyQt6.QtWidgets import QMessageBox, QWidget


class InfoDialog(QMessageBox):
    """Simple information dialog with project-wide defaults."""

    def __init__(self, parent: QWidget | None, title: str, message: str) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setText(message)
        self.setIcon(QMessageBox.Icon.Information)
        self.setStandardButtons(QMessageBox.StandardButton.Ok)

    @staticmethod
    def show(parent: QWidget | None, title: str, message: str) -> None:
        """Show one modal information dialog."""

        dialog = InfoDialog(parent, title, message)
        dialog.exec()


class ConfirmDialog(QMessageBox):
    """Confirmation dialog for destructive or irreversible actions."""

    def __init__(self, parent: QWidget | None, title: str, message: str) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setText(message)
        self.setIcon(QMessageBox.Icon.Warning)
        self.setStandardButtons(
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel
        )
        self.setDefaultButton(QMessageBox.StandardButton.Cancel)

    @staticmethod
    def ask(parent: QWidget | None, title: str, message: str) -> bool:
        """Return whether the user confirmed the action."""

        dialog = ConfirmDialog(parent, title, message)
        return dialog.exec() == QMessageBox.StandardButton.Yes


def show_error(parent: QWidget | None, title: str, message: str) -> None:
    """Show one error dialog without repeating QMessageBox boilerplate."""

    QMessageBox.critical(parent, title, message)


__all__ = ["ConfirmDialog", "InfoDialog", "show_error"]
