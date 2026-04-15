"""Runtime task tracking for compile and lint operations."""

from __future__ import annotations

import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from app.models.schemas import TaskStatus


@dataclass
class TaskState:
    """Mutable task state shared between the worker and the API."""

    id: str
    kind: str
    status: str = "queued"
    step: str = ""
    progress: float = 0.0
    logs: list[str] = field(default_factory=list)
    error: str | None = None


class TaskReporter:
    """Small helper passed into long-running jobs."""

    def __init__(self, state: TaskState, lock: threading.Lock) -> None:
        self._state = state
        self._lock = lock

    def step(self, value: str, progress: float | None = None) -> None:
        """Update the current task step and optional progress."""

        with self._lock:
            self._state.step = value
            if progress is not None:
                self._state.progress = progress

    def log(self, message: str) -> None:
        """Append a human-readable log line."""

        with self._lock:
            self._state.logs.append(message)


class TaskManager:
    """Execute background jobs with a small in-memory status registry."""

    def __init__(self) -> None:
        self._executor = ThreadPoolExecutor(max_workers=1)
        self._tasks: dict[str, TaskState] = {}
        self._lock = threading.Lock()

    def submit(self, kind: str, handler) -> str:
        """Schedule a job and return its runtime task id."""

        task_id = str(uuid.uuid4())
        state = TaskState(id=task_id, kind=kind)
        with self._lock:
            self._tasks[task_id] = state
        self._executor.submit(self._run, state, handler)
        return task_id

    def get(self, task_id: str) -> TaskStatus | None:
        """Return the current task status if it exists."""

        with self._lock:
            state = self._tasks.get(task_id)
            return TaskStatus(**state.__dict__) if state else None

    def _run(self, state: TaskState, handler) -> None:
        """Execute a handler while keeping the state in sync."""

        reporter = TaskReporter(state, self._lock)
        with self._lock:
            state.status = "running"
        try:
            handler(reporter)
        except Exception as exc:  # pragma: no cover
            with self._lock:
                state.status = "failed"
                state.error = str(exc)
            return

        with self._lock:
            state.status = "succeeded"
            state.progress = 1.0
