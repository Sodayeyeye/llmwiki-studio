"""HTTP client used by the PyQt desktop frontend."""

from __future__ import annotations

from pathlib import Path
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel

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

ModelType = TypeVar("ModelType", bound=BaseModel)
REQUEST_TIMEOUT_SECONDS = 300.0


class DesktopApiError(RuntimeError):
    """Raised when the backend returns an error to the desktop app."""


class ApiClient:
    """Thin typed client for the local FastAPI backend."""

    def __init__(self, base_url: str = "http://127.0.0.1:8000") -> None:
        self.base_url = base_url.rstrip("/")

    def get_settings(self) -> SettingsPayload:
        """Return the active runtime settings."""

        return self._parse_model(self._request("GET", "/api/settings"), SettingsPayload)

    def update_settings(self, payload: SettingsPayload) -> SettingsPayload:
        """Persist new runtime settings."""

        data = self._request("PUT", "/api/settings", json=payload.model_dump())
        return self._parse_model(data, SettingsPayload)

    def get_health(self) -> HealthStatus:
        """Return backend health information."""

        return self._parse_model(self._request("GET", "/api/settings/health"), HealthStatus)

    def list_provider_models(self, provider_type: str) -> list[ProviderModelItem]:
        """Return saved model presets for one provider type."""

        params = compact_params(provider_type=provider_type)
        data = self._request("GET", "/api/settings/models", params=params)
        return self._parse_list(data, ProviderModelItem)

    def create_provider_model(self, payload: ProviderModelCreate) -> ProviderModelItem:
        """Create a new provider/model preset."""

        data = self._request("POST", "/api/settings/models", json=payload.model_dump())
        return self._parse_model(data, ProviderModelItem)

    def upload_source(self, file_path: Path, category: str) -> SourceItem:
        """Upload one local file into the wiki workspace."""

        with file_path.open("rb") as handle:
            files = {"file": (file_path.name, handle, "application/octet-stream")}
            data = self._request("POST", "/api/sources/file", files=files, data={"category": category})
        return self._parse_model(data, SourceItem)

    def import_url(self, url: str, category: str) -> SourceItem:
        """Import one web page into the wiki workspace."""

        payload = SourceUrlRequest(url=url, category=category)
        data = self._request("POST", "/api/sources/url", json=payload.model_dump())
        return self._parse_model(data, SourceItem)

    def list_sources(self, category: str | None = None, query: str | None = None) -> list[SourceItem]:
        """Return stored source files."""

        params = compact_params(category=category, q=query)
        return self._parse_list(self._request("GET", "/api/sources", params=params), SourceItem)

    def delete_source(self, source_id: str) -> SourceDeleteResult:
        """Delete one source file by id."""

        data = self._request("DELETE", f"/api/sources/{source_id}")
        return self._parse_model(data, SourceDeleteResult)

    def compile_workspace(self) -> TaskCreated:
        """Start one compile job."""

        return self._parse_model(self._request("POST", "/api/compile"), TaskCreated)

    def lint_workspace(self) -> TaskCreated:
        """Start one lint job."""

        return self._parse_model(self._request("POST", "/api/lint"), TaskCreated)

    def get_task(self, task_id: str) -> TaskStatus:
        """Return one background task status."""

        return self._parse_model(self._request("GET", f"/api/tasks/{task_id}"), TaskStatus)

    def get_index(self) -> IndexPayload:
        """Return the generated wiki index."""

        return self._parse_model(self._request("GET", "/api/index"), IndexPayload)

    def list_pages(
        self,
        kind: str | None = None,
        category: str | None = None,
        query: str | None = None,
    ) -> list[PageItem]:
        """Return wiki pages filtered by kind, category, or query."""

        params = compact_params(kind=kind, category=category, q=query)
        return self._parse_list(self._request("GET", "/api/pages", params=params), PageItem)

    def get_page(self, slug: str) -> PageDetail:
        """Return one detailed page."""

        return self._parse_model(self._request("GET", f"/api/pages/{slug}"), PageDetail)

    def ask(
        self,
        question: str,
        session_id: str | None = None,
        categories: list[str] | None = None,
    ) -> AskResponse:
        """Ask one question against the compiled wiki."""

        payload = AskRequest(question=question, session_id=session_id, categories=categories or [])
        data = self._request("POST", "/api/chat/ask", json=payload.model_dump())
        return self._parse_model(data, AskResponse)

    def list_sessions(self) -> list[ChatSessionItem]:
        """Return chat sessions."""

        return self._parse_list(self._request("GET", "/api/chat/sessions"), ChatSessionItem)

    def list_messages(self, session_id: str) -> list[ChatMessageItem]:
        """Return messages for one session."""

        data = self._request("GET", f"/api/chat/sessions/{session_id}/messages")
        return self._parse_list(data, ChatMessageItem)

    def save_message(self, message_id: str, title_override: str | None = None) -> SaveMessageResponse:
        """Persist one assistant answer into the wiki."""

        payload = SaveMessageRequest(title_override=title_override or None)
        data = self._request("POST", f"/api/chat/messages/{message_id}/save", json=payload.model_dump())
        return self._parse_model(data, SaveMessageResponse)

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        """Perform one HTTP request and return decoded JSON."""

        with httpx.Client(base_url=self.base_url, timeout=REQUEST_TIMEOUT_SECONDS) as client:
            response = client.request(method, path, **kwargs)
        if response.is_error:
            raise DesktopApiError(build_error_message(response))
        return response.json()

    def _parse_model(self, payload: Any, model_type: type[ModelType]) -> ModelType:
        """Parse one JSON object into a Pydantic model."""

        return model_type.model_validate(payload)

    def _parse_list(self, payload: Any, model_type: type[ModelType]) -> list[ModelType]:
        """Parse a JSON list into a list of Pydantic models."""

        return [model_type.model_validate(item) for item in payload]


def compact_params(**values: str | None) -> dict[str, str]:
    """Remove empty query parameters before sending a request."""

    return {key: value for key, value in values.items() if value}


def build_error_message(response: httpx.Response) -> str:
    """Build a readable error message from an HTTP response."""

    try:
        detail = response.json().get("detail")
    except Exception:
        detail = response.text
    message = detail if isinstance(detail, str) and detail else response.text.strip()
    return message or f"HTTP {response.status_code}"
