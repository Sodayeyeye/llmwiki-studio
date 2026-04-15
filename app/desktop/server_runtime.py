"""Helpers for auto-starting the local FastAPI backend from PyQt."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import httpx


class ServerRuntime:
    """Ensure the local API server is available for the desktop app."""

    def __init__(self, project_root: Path, base_url: str = "http://127.0.0.1:8000") -> None:
        self.project_root = project_root
        self.base_url = base_url.rstrip("/")
        self.process: subprocess.Popen[bytes] | None = None
        self._log_handle = None

    def ensure_running(self) -> None:
        """Start the backend only when it is not already running."""

        if self.is_healthy():
            return
        self._start_process()
        if self._wait_for_health():
            return
        self.close()
        raise RuntimeError("Desktop frontend could not start the local API server.")

    def close(self) -> None:
        """Stop the owned backend process and close any log handle."""

        if self.process and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=10)
            except subprocess.TimeoutExpired:  # pragma: no cover
                self.process.kill()
                self.process.wait(timeout=5)
        if self._log_handle:
            self._log_handle.close()
        self.process = None
        self._log_handle = None

    def is_healthy(self) -> bool:
        """Return whether the local API server currently responds."""

        try:
            with httpx.Client(timeout=1.5) as client:
                response = client.get(f"{self.base_url}/api/settings")
            return response.is_success
        except Exception:
            return False

    def _start_process(self) -> None:
        """Launch the local FastAPI server in a child process."""

        log_path = self.project_root / ".llmwiki" / "desktop-server.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        self._log_handle = log_path.open("ab")
        self.process = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
            cwd=self.project_root,
            stdout=self._log_handle,
            stderr=subprocess.STDOUT,
        )

    def _wait_for_health(self, timeout_seconds: float = 20.0) -> bool:
        """Wait for the backend to become healthy after launch."""

        deadline = time.time() + timeout_seconds
        while time.time() < deadline:
            if self.is_healthy():
                return True
            time.sleep(0.5)
        return False
