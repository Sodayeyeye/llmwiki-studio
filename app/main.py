"""FastAPI application entry point for the layered Python app."""

from __future__ import annotations

from pathlib import Path

import uvicorn
from fastapi import FastAPI

from app.core.container import build_application


def create_app(project_root: Path | None = None) -> FastAPI:
    """Create and configure the FastAPI application."""

    root = project_root or Path(__file__).resolve().parent.parent
    return build_application(root)


def run() -> None:
    """Run the development server."""

    uvicorn.run("app.main:create_app", factory=True, host="127.0.0.1", port=8000)


app = create_app()
