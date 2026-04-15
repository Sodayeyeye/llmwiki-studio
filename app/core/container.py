"""Application composition helpers."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Response
from fastapi.responses import RedirectResponse

from app.api.router import build_api_router
from app.core.config import ConfigStore
from app.llm.providers import ProviderFactory
from app.services.chat_service import ChatService
from app.services.knowledge_service import KnowledgeService
from app.storage.db_store import DBStore
from app.storage.file_store import FileStore
from app.utils.tasks import TaskManager

API_TITLE = "LLMWiki Studio API"


def build_application(project_root: Path) -> FastAPI:
    """Create the fully wired FastAPI application."""

    db = DBStore(project_root / ".llmwiki" / "app.sqlite3")
    db.initialize()
    config_store = ConfigStore(project_root, db)
    settings = config_store.load()
    file_store = FileStore(project_root, Path(settings.workspace_path))
    file_store.ensure_workspace()

    provider_factory = ProviderFactory()
    knowledge = KnowledgeService(file_store, provider_factory, config_store)
    chat = ChatService(db, file_store, provider_factory, config_store)
    task_manager = TaskManager()

    app = FastAPI(title=API_TITLE, version="0.1.0")
    app.state.config_store = config_store
    app.state.db = db
    app.state.file_store = file_store
    app.state.task_manager = task_manager
    app.state.knowledge = knowledge
    app.state.chat = chat
    app.include_router(build_api_router())
    register_root_routes(app)
    return app


def register_root_routes(app: FastAPI) -> None:
    """Add lightweight top-level routes for browser users."""

    @app.get("/", include_in_schema=False)
    def root() -> RedirectResponse:
        """Send browser visitors to the interactive API docs."""

        return RedirectResponse(url="/docs")

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon() -> Response:
        """Return an empty favicon response to avoid noisy browser 404s."""

        return Response(status_code=204)
