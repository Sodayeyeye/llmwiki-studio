"""SQLite persistence for chat memory and runtime settings."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path

from app.models.schemas import ChatMessageItem, ChatSessionItem, ProviderModelCreate, ProviderModelItem, SettingsPayload


def utc_now() -> str:
    """Return an ISO-8601 UTC timestamp."""

    return datetime.now(UTC).replace(microsecond=0).isoformat()


class DBStore:
    """Small SQLite wrapper used by the application."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path

    def initialize(self) -> None:
        """Create the required tables when the app starts."""

        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(schema_sql())

    def ensure_app_settings(self, workspace_path: str, output_language: str = "zh-CN") -> None:
        """Insert the singleton settings row when it does not exist yet."""

        if self.get_app_settings():
            return
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO app_settings (id, workspace_path, provider_type, provider_model_id, output_language, updated_at)
                VALUES (1, ?, 'ollama', NULL, ?, ?)
                """,
                (workspace_path, output_language, utc_now()),
            )

    def get_app_settings(self) -> SettingsPayload | None:
        """Return the current runtime settings joined with the selected preset."""

        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT
                  s.workspace_path,
                  s.provider_type,
                  s.provider_model_id,
                  s.output_language,
                  m.base_url,
                  m.model,
                  m.api_key
                FROM app_settings AS s
                LEFT JOIN provider_models AS m ON m.id = s.provider_model_id
                WHERE s.id = 1
                """
            ).fetchone()
        return SettingsPayload(**dict(row)) if row else None

    def save_app_settings(self, payload: SettingsPayload) -> SettingsPayload:
        """Persist the singleton settings row and return the joined result."""

        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO app_settings (id, workspace_path, provider_type, provider_model_id, output_language, updated_at)
                VALUES (1, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                  workspace_path = excluded.workspace_path,
                  provider_type = excluded.provider_type,
                  provider_model_id = excluded.provider_model_id,
                  output_language = excluded.output_language,
                  updated_at = excluded.updated_at
                """,
                (
                    payload.workspace_path,
                    payload.provider_type,
                    payload.provider_model_id,
                    payload.output_language,
                    utc_now(),
                ),
            )
        saved = self.get_app_settings()
        if not saved:  # pragma: no cover
            raise RuntimeError("Failed to load saved app settings.")
        return saved

    def list_provider_models(self, provider_type: str) -> list[ProviderModelItem]:
        """Return saved model presets for one provider type."""

        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, provider_type, model, base_url, api_key
                FROM provider_models
                WHERE provider_type = ?
                ORDER BY lower(model), lower(base_url)
                """,
                (provider_type,),
            ).fetchall()
        return [ProviderModelItem(**dict(row)) for row in rows]

    def get_provider_model(self, model_id: int) -> ProviderModelItem | None:
        """Return one provider/model preset by id."""

        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, provider_type, model, base_url, api_key
                FROM provider_models
                WHERE id = ?
                """,
                (model_id,),
            ).fetchone()
        return ProviderModelItem(**dict(row)) if row else None

    def find_provider_model(self, provider_type: str, model: str, base_url: str) -> ProviderModelItem | None:
        """Return a matching preset when the same provider/model/url already exists."""

        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, provider_type, model, base_url, api_key
                FROM provider_models
                WHERE provider_type = ? AND model = ? AND base_url = ?
                """,
                (provider_type, model, base_url),
            ).fetchone()
        return ProviderModelItem(**dict(row)) if row else None

    def create_provider_model(self, payload: ProviderModelCreate) -> ProviderModelItem:
        """Create one new provider/model preset."""

        existing = self.find_provider_model(payload.provider_type, payload.model, payload.base_url)
        if existing:
            raise ValueError("The same model and base URL already exist for this provider.")
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO provider_models (provider_type, model, base_url, api_key, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    payload.provider_type,
                    payload.model,
                    payload.base_url,
                    payload.api_key,
                    utc_now(),
                    utc_now(),
                ),
            )
        created = self.get_provider_model(int(cursor.lastrowid))
        if not created:  # pragma: no cover
            raise RuntimeError("Failed to load created provider model.")
        return created

    def update_provider_model(self, payload: ProviderModelItem) -> ProviderModelItem:
        """Update one existing provider/model preset."""

        self._ensure_unique_model(payload)
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE provider_models
                SET provider_type = ?, model = ?, base_url = ?, api_key = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    payload.provider_type,
                    payload.model,
                    payload.base_url,
                    payload.api_key,
                    utc_now(),
                    payload.id,
                ),
            )
        updated = self.get_provider_model(payload.id)
        if not updated:  # pragma: no cover
            raise RuntimeError("Failed to load updated provider model.")
        return updated

    def create_session(self, title: str) -> ChatSessionItem:
        """Create a new chat session."""

        session = ChatSessionItem(
            id=str(uuid.uuid4()),
            title=title,
            created_at=utc_now(),
            updated_at=utc_now(),
        )
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO chat_sessions (id, title, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (session.id, session.title, session.created_at, session.updated_at),
            )
        return session

    def touch_session(self, session_id: str) -> None:
        """Update a session timestamp after a new message."""

        with self._connect() as conn:
            conn.execute("UPDATE chat_sessions SET updated_at = ? WHERE id = ?", (utc_now(), session_id))

    def list_sessions(self) -> list[ChatSessionItem]:
        """Return all chat sessions sorted by most recent activity."""

        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, title, created_at, updated_at
                FROM chat_sessions
                ORDER BY updated_at DESC
                """
            ).fetchall()
        return [ChatSessionItem(**dict(row)) for row in rows]

    def get_session(self, session_id: str) -> ChatSessionItem | None:
        """Return one session by id."""

        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, title, created_at, updated_at
                FROM chat_sessions
                WHERE id = ?
                """,
                (session_id,),
            ).fetchone()
        return ChatSessionItem(**dict(row)) if row else None

    def add_message(
        self,
        session_id: str,
        role: str,
        content: str,
        categories: list[str] | None = None,
        pages_used: list[str] | None = None,
    ) -> ChatMessageItem:
        """Append a chat message to a session."""

        message = ChatMessageItem(
            id=str(uuid.uuid4()),
            session_id=session_id,
            role=role,
            content=content,
            categories=categories or [],
            pages_used=pages_used or [],
            created_at=utc_now(),
        )
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO chat_messages (id, session_id, role, content, categories, pages_used, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    message.id,
                    session_id,
                    role,
                    content,
                    json.dumps(message.categories, ensure_ascii=False),
                    json.dumps(message.pages_used, ensure_ascii=False),
                    message.created_at,
                ),
            )
        self.touch_session(session_id)
        return message

    def list_messages(self, session_id: str) -> list[ChatMessageItem]:
        """Return all messages for one session."""

        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, session_id, role, content, categories, pages_used, created_at
                FROM chat_messages
                WHERE session_id = ?
                ORDER BY created_at ASC
                """,
                (session_id,),
            ).fetchall()
        return [self._message_from_row(row) for row in rows]

    def get_message(self, message_id: str) -> ChatMessageItem | None:
        """Return one message by id."""

        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, session_id, role, content, categories, pages_used, created_at
                FROM chat_messages
                WHERE id = ?
                """,
                (message_id,),
            ).fetchone()
        return self._message_from_row(row) if row else None

    def _message_from_row(self, row: sqlite3.Row) -> ChatMessageItem:
        """Convert a raw SQLite row into a message model."""

        return ChatMessageItem(
            id=row["id"],
            session_id=row["session_id"],
            role=row["role"],
            content=row["content"],
            categories=json.loads(row["categories"]),
            pages_used=json.loads(row["pages_used"]),
            created_at=row["created_at"],
        )

    def _connect(self) -> sqlite3.Connection:
        """Create a connection with row access by column name."""

        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _ensure_unique_model(self, payload: ProviderModelItem) -> None:
        """Reject updates that would collide with another saved preset."""

        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id
                FROM provider_models
                WHERE provider_type = ? AND model = ? AND base_url = ? AND id != ?
                """,
                (payload.provider_type, payload.model, payload.base_url, payload.id),
            ).fetchone()
        if row:
            raise ValueError("Another preset already uses the same model and base URL.")


def schema_sql() -> str:
    """Return the SQL schema used by the SQLite store."""

    return """
    CREATE TABLE IF NOT EXISTS provider_models (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      provider_type TEXT NOT NULL,
      model TEXT NOT NULL,
      base_url TEXT NOT NULL,
      api_key TEXT,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      UNIQUE(provider_type, model, base_url)
    );
    CREATE TABLE IF NOT EXISTS app_settings (
      id INTEGER PRIMARY KEY CHECK (id = 1),
      workspace_path TEXT NOT NULL,
      provider_type TEXT NOT NULL,
      provider_model_id INTEGER,
      output_language TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      FOREIGN KEY(provider_model_id) REFERENCES provider_models(id)
    );
    CREATE TABLE IF NOT EXISTS chat_sessions (
      id TEXT PRIMARY KEY,
      title TEXT NOT NULL,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS chat_messages (
      id TEXT PRIMARY KEY,
      session_id TEXT NOT NULL,
      role TEXT NOT NULL,
      content TEXT NOT NULL,
      categories TEXT NOT NULL,
      pages_used TEXT NOT NULL,
      created_at TEXT NOT NULL,
      FOREIGN KEY(session_id) REFERENCES chat_sessions(id)
    );
    """
