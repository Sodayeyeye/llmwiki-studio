"""Runtime settings backed by SQLite with YAML bootstrap support.

The app now treats SQLite as the single runtime source of truth. The legacy
`.llmwiki/config.yaml` file remains readable so existing workspaces can seed the
database and keep user notes/comments intact, but the UI no longer writes to it.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import yaml

from app.models.schemas import ProviderModelCreate, ProviderModelItem, SettingsPayload
from app.storage.db_store import DBStore

CONFIG_DIR_NAME = ".llmwiki"
CONFIG_FILE_NAME = "config.yaml"
DB_FILE_NAME = "app.sqlite3"
DEFAULT_WORKSPACE_NAME = "workspace"
MASKED_API_KEY_PREFIX = "********"
OLLAMA_PROVIDER = "ollama"
REMOTE_PROVIDER = "openai_compatible"
COMMENTED_KEY_PATTERN = re.compile(r"^\s*#\s*(provider_type|base_url|model|api_key)\s*:\s*(?P<value>.+?)\s*$")


class ConfigStore:
    """Load and save runtime settings through SQLite."""

    def __init__(self, project_root: Path, db: DBStore | None = None) -> None:
        self.project_root = project_root
        self.config_path = project_root / CONFIG_DIR_NAME / CONFIG_FILE_NAME
        self.db = db or DBStore(project_root / CONFIG_DIR_NAME / DB_FILE_NAME)
        self.db.initialize()
        self._bootstrap_database()

    def load(self) -> SettingsPayload:
        """Return the persisted runtime settings merged with environment overrides."""

        payload = self.db.get_app_settings()
        if not payload:
            self.db.ensure_app_settings(str(self.project_root / DEFAULT_WORKSPACE_NAME))
            payload = self.db.get_app_settings()
        if not payload:  # pragma: no cover
            raise RuntimeError("Runtime settings are unavailable.")
        return apply_env_overrides(normalize_settings(payload, self.project_root))

    def save(self, payload: SettingsPayload) -> SettingsPayload:
        """Persist application settings into SQLite."""

        normalized = normalize_settings(payload, self.project_root)
        model = self._resolve_model(normalized)
        saved = self.db.save_app_settings(
            normalized.model_copy(
                update={
                    "provider_model_id": model.id if model else None,
                    "base_url": model.base_url if model else None,
                    "model": model.model if model else None,
                    "api_key": model.api_key if model else None,
                }
            )
        )
        return saved

    def public(self) -> SettingsPayload:
        """Return current settings with secrets masked for UI display."""

        return public_settings(self.load())

    def list_models(self, provider_type: str) -> list[ProviderModelItem]:
        """Return saved model presets for one provider type."""

        return [public_model(item) for item in self.db.list_provider_models(provider_type)]

    def create_model(self, payload: ProviderModelCreate) -> ProviderModelItem:
        """Create a new provider/model preset and return the masked copy."""

        created = self.db.create_provider_model(normalize_model_create(payload))
        return public_model(created)

    def db_path(self) -> Path:
        """Expose the SQLite path used by the runtime settings store."""

        return self.db.db_path

    def _bootstrap_database(self) -> None:
        """Seed SQLite from the legacy YAML file the first time the app runs."""

        if self.db.get_app_settings():
            return
        bootstrap = self._bootstrap_settings()
        selected = self._bootstrap_models(bootstrap)
        self.db.ensure_app_settings(bootstrap.workspace_path or str(self.project_root / DEFAULT_WORKSPACE_NAME))
        self.db.save_app_settings(
            bootstrap.model_copy(
                update={
                    "provider_model_id": selected.id if selected else None,
                    "base_url": selected.base_url if selected else None,
                    "model": selected.model if selected else None,
                    "api_key": selected.api_key if selected else None,
                }
            )
        )

    def _bootstrap_settings(self) -> SettingsPayload:
        """Load initial settings from YAML when present, otherwise use a safe local default."""

        if not self.config_path.exists():
            return SettingsPayload(
                workspace_path=str(self.project_root / DEFAULT_WORKSPACE_NAME),
                provider_type=OLLAMA_PROVIDER,
                output_language="zh-CN",
            )
        data = yaml.safe_load(self.config_path.read_text(encoding="utf-8")) or {}
        return normalize_settings(SettingsPayload(**data), self.project_root)

    def _bootstrap_models(self, active: SettingsPayload) -> ProviderModelItem | None:
        """Seed provider models from the active YAML row plus commented presets."""

        selected = self._seed_one_model(active)
        for preset in commented_model_presets(self.config_path):
            self._seed_one_model(
                SettingsPayload(
                    provider_type=preset.provider_type,
                    base_url=preset.base_url,
                    model=preset.model,
                    api_key=preset.api_key,
                )
            )
        return selected

    def _seed_one_model(self, payload: SettingsPayload) -> ProviderModelItem | None:
        """Create one seed preset when the bootstrap payload is complete enough."""

        if not payload.base_url or not payload.model:
            return None
        existing = self.db.find_provider_model(payload.provider_type, payload.model, payload.base_url)
        if existing:
            return existing
        return self.db.create_provider_model(
            ProviderModelCreate(
                provider_type=payload.provider_type,
                model=payload.model,
                base_url=payload.base_url,
                api_key=payload.api_key,
            )
        )

    def _resolve_model(self, payload: SettingsPayload) -> ProviderModelItem | None:
        """Resolve the selected preset, updating or creating rows when needed."""

        if payload.provider_model_id:
            return self._update_selected_model(payload)
        if payload.base_url and payload.model:
            return self._find_or_create_model(payload)
        return None

    def _update_selected_model(self, payload: SettingsPayload) -> ProviderModelItem:
        """Update the currently selected preset with edited connection details."""

        current = self.db.get_provider_model(payload.provider_model_id)
        if not current or current.provider_type != payload.provider_type:
            raise ValueError("The selected model preset is unavailable for this provider.")
        updated = current.model_copy(
            update={
                "model": payload.model or current.model,
                "base_url": payload.base_url or current.base_url,
                "api_key": merged_api_key(payload.api_key, current.api_key),
            }
        )
        return self.db.update_provider_model(updated)

    def _find_or_create_model(self, payload: SettingsPayload) -> ProviderModelItem:
        """Reuse a matching preset or create a new one from the current form values."""

        existing = self.db.find_provider_model(payload.provider_type, payload.model or "", payload.base_url or "")
        if existing:
            merged = existing.model_copy(update={"api_key": merged_api_key(payload.api_key, existing.api_key)})
            return self.db.update_provider_model(merged) if merged != existing else existing
        return self.db.create_provider_model(
            ProviderModelCreate(
                provider_type=payload.provider_type,
                model=payload.model or "",
                base_url=payload.base_url or "",
                api_key=merged_api_key(payload.api_key, None),
            )
        )


def normalize_settings(payload: SettingsPayload, project_root: Path) -> SettingsPayload:
    """Fill missing path and language defaults without inventing provider presets."""

    workspace_path = payload.workspace_path or str(project_root / DEFAULT_WORKSPACE_NAME)
    provider_type = payload.provider_type or OLLAMA_PROVIDER
    return payload.model_copy(
        update={
            "workspace_path": str(Path(workspace_path)),
            "provider_type": provider_type,
            "output_language": payload.output_language or "zh-CN",
        }
    )


def normalize_model_create(payload: ProviderModelCreate) -> ProviderModelCreate:
    """Trim user-entered model preset values before they hit SQLite."""

    normalized = ProviderModelCreate(
        provider_type=payload.provider_type,
        model=payload.model.strip(),
        base_url=payload.base_url.strip().rstrip("/"),
        api_key=payload.api_key.strip() if payload.api_key else None,
    )
    if not normalized.model or not normalized.base_url:
        raise ValueError("Model name and base URL are required.")
    return normalized


def public_settings(payload: SettingsPayload) -> SettingsPayload:
    """Return one client-safe settings payload."""

    return payload.model_copy(update={"api_key": mask_api_key(payload.api_key)})


def public_model(item: ProviderModelItem) -> ProviderModelItem:
    """Return one client-safe model preset."""

    return item.model_copy(update={"api_key": mask_api_key(item.api_key)})


def apply_env_overrides(payload: SettingsPayload) -> SettingsPayload:
    """Allow environment variables to override persisted runtime settings."""

    mapping = {
        "workspace_path": os.getenv("LLMWIKI_WORKSPACE_PATH"),
        "provider_type": os.getenv("LLMWIKI_PROVIDER_TYPE"),
        "base_url": os.getenv("LLMWIKI_BASE_URL"),
        "model": os.getenv("LLMWIKI_MODEL"),
        "api_key": os.getenv("LLMWIKI_API_KEY"),
        "output_language": os.getenv("LLMWIKI_OUTPUT_LANGUAGE"),
    }
    updates = {key: value for key, value in mapping.items() if value}
    return payload.model_copy(update=updates) if updates else payload


def commented_model_presets(config_path: Path) -> list[ProviderModelCreate]:
    """Parse commented provider presets from the legacy YAML file."""

    if not config_path.exists():
        return []
    presets: list[dict[str, str | None]] = []
    current: dict[str, str | None] = {}
    for line in config_path.read_text(encoding="utf-8").splitlines():
        key, value = matched_comment_value(line)
        if not key:
            continue
        if key == "provider_type" and current:
            presets.append(current)
            current = {}
        current[key] = value
    if current:
        presets.append(current)
    return [preset_from_comment(data) for data in presets if is_complete_preset(data)]


def matched_comment_value(line: str) -> tuple[str | None, str | None]:
    """Return one commented config key/value pair when the line is a preset entry."""

    match = COMMENTED_KEY_PATTERN.match(line)
    if not match:
        return None, None
    key = match.group(1)
    value = yaml.safe_load(match.group("value"))
    return key, str(value) if value is not None else None


def is_complete_preset(values: dict[str, str | None]) -> bool:
    """Return whether a commented preset has the minimum required fields."""

    return bool(values.get("provider_type") and values.get("model") and values.get("base_url"))


def preset_from_comment(values: dict[str, str | None]) -> ProviderModelCreate:
    """Convert one parsed comment block into a provider-model preset."""

    return ProviderModelCreate(
        provider_type=str(values["provider_type"]),
        model=str(values["model"]),
        base_url=str(values["base_url"]),
        api_key=values.get("api_key"),
    )


def mask_api_key(secret: str | None) -> str | None:
    """Return a compact masked key without exposing the original secret."""

    if not secret:
        return None
    suffix = secret[-4:] if len(secret) > 4 else secret
    return f"{MASKED_API_KEY_PREFIX}{suffix}"


def is_masked_api_key(value: str | None) -> bool:
    """Return whether a UI value is the masked placeholder form."""

    return bool(value) and value.startswith(MASKED_API_KEY_PREFIX)


def merged_api_key(candidate: str | None, current: str | None) -> str | None:
    """Keep the existing secret when the UI sends back an omitted or masked key."""

    if not candidate or is_masked_api_key(candidate):
        return current
    return candidate
