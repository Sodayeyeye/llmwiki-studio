"""Background worker helpers for the PyQt desktop frontend."""

from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtCore import QObject, QRunnable, QThreadPool, pyqtSignal


class WorkerSignals(QObject):
    """Signals emitted by a background worker."""

    succeeded = pyqtSignal(object)
    failed = pyqtSignal(str)
    finished = pyqtSignal()


class FunctionWorker(QRunnable):
    """Run a Python callable in Qt's thread pool."""

    def __init__(self, handler: Callable[[], object]) -> None:
        super().__init__()
        self.handler = handler
        self.signals = WorkerSignals()

    def run(self) -> None:
        """Execute the handler and emit success or failure signals."""

        try:
            result = self.handler()
        except Exception as exc:  # pragma: no cover
            self.signals.failed.emit(str(exc))
        else:
            self.signals.succeeded.emit(result)
        finally:
            self.signals.finished.emit()


class TaskRunner:
    """Submit background work without freezing the desktop UI."""

    def __init__(self) -> None:
        self.pool = QThreadPool.globalInstance()

    def run(
        self,
        handler: Callable[[], object],
        on_success: Callable[[object], None],
        on_error: Callable[[str], None],
        on_finished: Callable[[], None] | None = None,
    ) -> None:
        """Execute one callable in the background and dispatch callbacks."""

        worker = FunctionWorker(handler)
        worker.signals.succeeded.connect(on_success)
        worker.signals.failed.connect(on_error)
        if on_finished:
            worker.signals.finished.connect(on_finished)
        self.pool.start(worker)

    def wait_for_done(self, timeout_ms: int = 3000) -> None:
        """Wait for already submitted work to finish before closing the app."""

        self.pool.waitForDone(timeout_ms)
