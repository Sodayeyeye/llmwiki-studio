"""Pydantic schemas shared by the API and the feature modules.

The project is intentionally compact, so API contracts and a few shared models
live together in one module instead of being scattered across many files.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

ProviderType = Literal["ollama", "openai_compatible"]


class SettingsPayload(BaseModel):
    """Persistent application settings."""

    workspace_path: str | None = None
    provider_type: ProviderType = "ollama"
    provider_model_id: int | None = None
    base_url: str | None = None
    model: str | None = None
    api_key: str | None = None
    output_language: str = "zh-CN"


class ProviderModelItem(BaseModel):
    """A saved provider/model preset stored in SQLite."""

    id: int
    provider_type: ProviderType
    model: str
    base_url: str
    api_key: str | None = None


class ProviderModelCreate(BaseModel):
    """Payload used to create a new provider/model preset."""

    provider_type: ProviderType
    model: str
    base_url: str
    api_key: str | None = None


class SourceUrlRequest(BaseModel):
    """Request payload for URL ingestion."""

    url: str
    category: str = "inbox"


class SourceItem(BaseModel):
    """Stored source metadata."""

    id: str
    title: str
    category: str
    source_type: str
    original_name: str | None = None
    original_url: str | None = None
    ingested_at: str
    path: str


class PageItem(BaseModel):
    """A wiki page listed in the UI."""

    slug: str
    title: str
    summary: str
    kind: Literal["concept", "query"]
    categories: list[str] = Field(default_factory=list)


class PageDetail(PageItem):
    """Detailed wiki page payload."""

    content: str
    sources: list[str] = Field(default_factory=list)
    orphaned: bool = False


class AskRequest(BaseModel):
    """Request payload for a chat question."""

    question: str
    session_id: str | None = None
    categories: list[str] = Field(default_factory=list)


class AskResponse(BaseModel):
    """Response payload for a chat answer."""

    session_id: str
    message_id: str
    answer: str
    pages_used: list[str] = Field(default_factory=list)


class SaveMessageRequest(BaseModel):
    """Request payload for saving a chat answer into the wiki."""

    title_override: str | None = None


class SaveMessageResponse(BaseModel):
    """Response payload for a saved wiki query page."""

    slug: str
    path: str


class ChatSessionItem(BaseModel):
    """Chat session metadata."""

    id: str
    title: str
    created_at: str
    updated_at: str


class ChatMessageItem(BaseModel):
    """Chat message payload."""

    id: str
    session_id: str
    role: Literal["user", "assistant"]
    content: str
    categories: list[str] = Field(default_factory=list)
    pages_used: list[str] = Field(default_factory=list)
    created_at: str


class TaskCreated(BaseModel):
    """Long-running task creation payload."""

    task_id: str


class TaskStatus(BaseModel):
    """Runtime task state returned to clients."""

    id: str
    kind: str
    status: Literal["queued", "running", "succeeded", "failed"]
    step: str = ""
    progress: float = 0.0
    logs: list[str] = Field(default_factory=list)
    error: str | None = None


class SourceDeleteResult(BaseModel):
    """Result payload for deleting a source."""

    deleted: bool


class HealthStatus(BaseModel):
    """Health information for the current runtime configuration."""

    workspace_ready: bool
    database_ready: bool
    provider_ready: bool
    provider_message: str
    config_path: str


class IndexPayload(BaseModel):
    """The generated index markdown and simple stats."""

    content: str
    concept_count: int
    query_count: int
