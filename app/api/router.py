"""HTTP routes for the layered FastAPI application."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile

from app.llm.providers import ProviderError
from app.models.schemas import (
    AskRequest,
    AskResponse,
    ChatMessageItem,
    ChatSessionItem,
    HealthStatus,
    IndexPayload,
    PageDetail,
    PageItem,
    ProviderModelCreate,
    ProviderModelItem,
    SaveMessageRequest,
    SaveMessageResponse,
    SettingsPayload,
    SourceDeleteResult,
    SourceItem,
    SourceUrlRequest,
    TaskCreated,
    TaskStatus,
)


def build_api_router() -> APIRouter:
    """Build the single application router."""

    router = APIRouter(prefix="/api")
    register_source_routes(router)
    register_task_routes(router)
    register_page_routes(router)
    register_chat_routes(router)
    register_settings_routes(router)
    return router


def register_source_routes(router: APIRouter) -> None:
    """Register source management endpoints."""

    @router.post("/sources/file", response_model=SourceItem)
    def upload_source(
        request: Request,
        file: UploadFile = File(...),
        category: str = Form("inbox"),
    ) -> SourceItem:
        content = file.file.read()
        return request.app.state.knowledge.ingest_file(file.filename or "upload", content, category)

    @router.post("/sources/url", response_model=SourceItem)
    def import_url(request: Request, payload: SourceUrlRequest) -> SourceItem:
        return service_call(lambda: request.app.state.knowledge.ingest_url(payload.url, payload.category))

    @router.get("/sources", response_model=list[SourceItem])
    def list_sources(request: Request, category: str | None = None, q: str | None = None) -> list[SourceItem]:
        return request.app.state.knowledge.list_sources(category, q)

    @router.delete("/sources/{source_id}", response_model=SourceDeleteResult)
    def delete_source(request: Request, source_id: str) -> SourceDeleteResult:
        deleted = service_call(lambda: request.app.state.knowledge.delete_source(source_id))
        return SourceDeleteResult(deleted=deleted)


def register_task_routes(router: APIRouter) -> None:
    """Register compile, lint, and task status endpoints."""

    @router.post("/compile", response_model=TaskCreated)
    def compile_workspace(request: Request) -> TaskCreated:
        task_id = request.app.state.task_manager.submit("compile", request.app.state.knowledge.compile_workspace)
        return TaskCreated(task_id=task_id)

    @router.post("/lint", response_model=TaskCreated)
    def lint_workspace(request: Request) -> TaskCreated:
        task_id = request.app.state.task_manager.submit("lint", request.app.state.knowledge.run_lint)
        return TaskCreated(task_id=task_id)

    @router.get("/tasks/{task_id}", response_model=TaskStatus)
    def get_task(request: Request, task_id: str) -> TaskStatus:
        task = request.app.state.task_manager.get(task_id)
        if not task:
            raise HTTPException(status_code=404, detail="Task not found.")
        return task


def register_page_routes(router: APIRouter) -> None:
    """Register wiki page and index endpoints."""

    @router.get("/index", response_model=IndexPayload)
    def get_index(request: Request) -> IndexPayload:
        return request.app.state.knowledge.get_index()

    @router.get("/pages", response_model=list[PageItem])
    def list_pages(
        request: Request,
        kind: str | None = None,
        category: str | None = None,
        q: str | None = None,
    ) -> list[PageItem]:
        return request.app.state.knowledge.list_pages(kind, category, q)

    @router.get("/pages/{slug}", response_model=PageDetail)
    def get_page(request: Request, slug: str) -> PageDetail:
        page = request.app.state.knowledge.get_page(slug)
        if not page:
            raise HTTPException(status_code=404, detail="Page not found.")
        return page


def register_chat_routes(router: APIRouter) -> None:
    """Register chat and memory endpoints."""

    @router.post("/chat/ask", response_model=AskResponse)
    def ask_question(request: Request, payload: AskRequest) -> AskResponse:
        return service_call(lambda: request.app.state.chat.ask(payload.question, payload.session_id, payload.categories))

    @router.get("/chat/sessions", response_model=list[ChatSessionItem])
    def list_sessions(request: Request) -> list[ChatSessionItem]:
        return request.app.state.chat.list_sessions()

    @router.get("/chat/sessions/{session_id}/messages", response_model=list[ChatMessageItem])
    def list_messages(request: Request, session_id: str) -> list[ChatMessageItem]:
        return request.app.state.chat.list_messages(session_id)

    @router.post("/chat/messages/{message_id}/save", response_model=SaveMessageResponse)
    def save_message(request: Request, message_id: str, payload: SaveMessageRequest) -> SaveMessageResponse:
        return service_call(lambda: request.app.state.chat.save_message(message_id, payload.title_override))


def register_settings_routes(router: APIRouter) -> None:
    """Register settings and health-check endpoints."""

    @router.get("/settings", response_model=SettingsPayload)
    def get_settings(request: Request) -> SettingsPayload:
        return request.app.state.config_store.public()

    @router.put("/settings", response_model=SettingsPayload)
    def update_settings(request: Request, payload: SettingsPayload) -> SettingsPayload:
        saved = request.app.state.config_store.save(payload)
        request.app.state.file_store.set_workspace(Path(saved.workspace_path))
        return request.app.state.config_store.public()

    @router.get("/settings/models", response_model=list[ProviderModelItem])
    def list_provider_models(request: Request, provider_type: str) -> list[ProviderModelItem]:
        return request.app.state.config_store.list_models(provider_type)

    @router.post("/settings/models", response_model=ProviderModelItem)
    def create_provider_model(request: Request, payload: ProviderModelCreate) -> ProviderModelItem:
        return request.app.state.config_store.create_model(payload)

    @router.get("/settings/health", response_model=HealthStatus)
    def health_check(request: Request) -> HealthStatus:
        settings = request.app.state.config_store.load()
        request.app.state.file_store.set_workspace(Path(settings.workspace_path))
        provider_ready, provider_message = provider_health(request)
        return HealthStatus(
            workspace_ready=request.app.state.file_store.workspace.exists(),
            database_ready=request.app.state.db.db_path.exists(),
            provider_ready=provider_ready,
            provider_message=provider_message,
            config_path=str(request.app.state.config_store.db_path()),
        )


def provider_health(request: Request) -> tuple[bool, str]:
    """Validate the configured provider and capture the outcome."""

    try:
        return True, request.app.state.knowledge.validate_provider()
    except Exception as exc:
        return False, str(exc)


def service_call(handler: Callable[[], Any]) -> Any:
    """Translate common service errors into useful HTTP responses."""

    try:
        return handler()
    except ProviderError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
