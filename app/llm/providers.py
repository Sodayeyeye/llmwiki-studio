"""LLM provider abstractions for Ollama and OpenAI-compatible APIs."""

from __future__ import annotations

import json
import re
from typing import Protocol

import httpx

from app.models.schemas import SettingsPayload

REQUEST_TIMEOUT_SECONDS = 300.0


class ProviderError(RuntimeError):
    """Raised when a model provider returns an actionable runtime error."""


class LLMProvider(Protocol):
    """Minimal provider protocol used by the rest of the application."""

    def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        """Generate plain text."""

    def generate_json(self, system_prompt: str, user_prompt: str) -> dict:
        """Generate structured JSON."""

    def validate(self) -> str:
        """Return a human-readable provider health message."""


class ProviderFactory:
    """Build providers from the current settings row."""

    def create(self, settings: SettingsPayload) -> LLMProvider:
        """Instantiate the configured provider."""

        if settings.provider_type == "ollama":
            return OllamaProvider(settings)
        return OpenAICompatibleProvider(settings)


class OllamaProvider:
    """Provider implementation backed by Ollama's local chat API."""

    def __init__(self, settings: SettingsPayload) -> None:
        self.base_url = (settings.base_url or "http://127.0.0.1:11434").rstrip("/")
        self.model = settings.model or "llama3.1"

    def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        """Generate plain text with Ollama."""

        payload = self._build_payload(system_prompt, user_prompt)
        response = self._client().post(f"{self.base_url}/api/chat", json=payload)
        raise_for_status(response, "Ollama")
        return clean_text_content(response.json()["message"]["content"])

    def generate_json(self, system_prompt: str, user_prompt: str) -> dict:
        """Generate JSON using Ollama's JSON mode."""

        payload = self._build_payload(system_prompt, user_prompt, response_format="json")
        response = self._client().post(f"{self.base_url}/api/chat", json=payload)
        raise_for_status(response, "Ollama")
        return self._parse_json(response.json()["message"]["content"])

    def validate(self) -> str:
        """Validate the Ollama endpoint by checking the tags endpoint."""

        self.generate_text("Reply with OK.", "OK")
        return f"Ollama model {self.model} is reachable at {self.base_url}"

    def _build_payload(
        self,
        system_prompt: str,
        user_prompt: str,
        response_format: str | None = None,
    ) -> dict:
        """Create the request payload sent to Ollama."""

        payload = {
            "model": self.model,
            "stream": False,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if response_format:
            payload["format"] = response_format
        return payload

    def _client(self) -> httpx.Client:
        """Create a short-lived HTTP client."""

        return httpx.Client(timeout=REQUEST_TIMEOUT_SECONDS)

    def _parse_json(self, content: str) -> dict:
        """Parse JSON and surface a helpful error on failure."""

        return parse_json_payload(content, "Ollama")


class OpenAICompatibleProvider:
    """Provider implementation backed by a chat-completions API."""

    def __init__(self, settings: SettingsPayload) -> None:
        self.base_url = (settings.base_url or "https://api.openai.com/v1").rstrip("/")
        self.model = settings.model or "gpt-4o-mini"
        self.api_key = settings.api_key or ""

    def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        """Generate plain text from a compatible API."""

        payload = self._build_payload(system_prompt, user_prompt)
        response = self._client().post(f"{self.base_url}/chat/completions", json=payload)
        raise_for_status(response, "OpenAI-compatible provider")
        content = response.json()["choices"][0]["message"]["content"]
        return clean_text_content(content)

    def generate_json(self, system_prompt: str, user_prompt: str) -> dict:
        """Generate JSON from a compatible API."""

        payload = self._build_payload(system_prompt, user_prompt, json_mode=True)
        response = self._client().post(f"{self.base_url}/chat/completions", json=payload)
        raise_for_status(response, "OpenAI-compatible provider")
        content = response.json()["choices"][0]["message"]["content"]
        return parse_json_payload(content, "OpenAI-compatible provider")

    def validate(self) -> str:
        """Validate configuration by issuing a tiny text request."""

        self.generate_text("Reply with OK.", "OK")
        return f"Provider reachable at {self.base_url}"

    def _build_payload(
        self,
        system_prompt: str,
        user_prompt: str,
        json_mode: bool = False,
    ) -> dict:
        """Create a chat-completions request body."""

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        if self._uses_reasoning_split():
            payload["reasoning_split"] = True
        return payload

    def _client(self) -> httpx.Client:
        """Create a short-lived HTTP client with auth headers."""

        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        return httpx.Client(headers=headers, timeout=REQUEST_TIMEOUT_SECONDS)

    def _uses_reasoning_split(self) -> bool:
        """Return whether the provider should separate reasoning content."""

        return "minimax" in self.base_url.lower()


def raise_for_status(response: httpx.Response, provider_name: str) -> None:
    """Raise a readable provider error when an HTTP call fails."""

    if not response.is_error:
        return
    raise ProviderError(extract_error_message(response, provider_name))


def extract_error_message(response: httpx.Response, provider_name: str) -> str:
    """Extract the most helpful message from a provider response."""

    try:
        payload = response.json()
    except Exception:
        payload = None
    if isinstance(payload, dict):
        detail = payload.get("error") or payload.get("detail")
        if isinstance(detail, str) and detail.strip():
            return f"{provider_name} error: {detail.strip()}"
    body = response.text.strip()
    suffix = f": {body}" if body else ""
    return f"{provider_name} returned HTTP {response.status_code}{suffix}"


def parse_json_payload(content: str, provider_name: str) -> dict:
    """Parse provider JSON with a few safe cleanup passes."""

    last_error: json.JSONDecodeError | None = None
    for candidate in json_candidates(content):
        try:
            payload = json.loads(candidate)
        except json.JSONDecodeError as exc:
            last_error = exc
            continue
        if isinstance(payload, dict):
            return payload
        raise ProviderError(f"{provider_name} returned JSON that is not an object.")
    heuristic = heuristic_payload(content)
    if heuristic is not None:
        return heuristic
    detail = str(last_error) if last_error else "unknown JSON parse error"
    raise ProviderError(f"{provider_name} returned invalid JSON: {detail}")


def json_candidates(content: str) -> list[str]:
    """Build cleaned JSON candidates from raw model output."""

    stripped = content.strip()
    block = extract_json_block(strip_code_fence(stripped))
    values = [stripped, strip_code_fence(stripped), block]
    candidates: list[str] = []
    for value in values:
        if not value:
            continue
        candidates.append(value)
        candidates.append(remove_trailing_commas(value))
    return unique_values(candidates)


def strip_code_fence(content: str) -> str:
    """Remove a surrounding Markdown code fence when present."""

    return re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip(), flags=re.IGNORECASE)


def extract_json_block(content: str) -> str:
    """Extract the outer-most JSON-looking block from model output."""

    object_block = bounded_slice(content, "{", "}")
    if object_block:
        return object_block
    return bounded_slice(content, "[", "]")


def bounded_slice(content: str, start: str, end: str) -> str:
    """Return the substring between the first start and last end token."""

    start_index = content.find(start)
    end_index = content.rfind(end)
    if start_index < 0 or end_index < start_index:
        return ""
    return content[start_index : end_index + 1]


def remove_trailing_commas(content: str) -> str:
    """Remove JSON trailing commas that some local models emit."""

    return re.sub(r",(\s*[}\]])", r"\1", content)


def unique_values(values: list[str]) -> list[str]:
    """Deduplicate non-empty string candidates while preserving order."""

    seen: dict[str, None] = {}
    for value in values:
        if value:
            seen.setdefault(value, None)
    return list(seen)


def clean_text_content(content: str) -> str:
    """Strip provider reasoning tags and normalize surrounding whitespace."""

    cleaned = re.sub(r"<think>.*?</think>", "", content, flags=re.DOTALL | re.IGNORECASE).strip()
    return cleaned or content.strip()


def heuristic_payload(content: str) -> dict | None:
    """Salvage a useful payload from malformed local-model JSON."""

    pages = extract_string_array(content, "pages")
    if pages:
        return {"pages": pages}
    concepts = extract_concepts_payload(content)
    if concepts:
        return {"concepts": concepts}
    return None


def extract_string_array(content: str, key: str) -> list[str]:
    """Extract a simple string array for one JSON key."""

    match = re.search(rf'"{re.escape(key)}"\s*:\s*\[(.*?)\]', content, flags=re.DOTALL)
    if not match:
        return []
    return re.findall(r'"([^"\n]+)"', match.group(1))


def extract_concepts_payload(content: str) -> list[dict[str, str]]:
    """Extract concept objects even when the surrounding JSON is malformed."""

    concepts: list[dict[str, str]] = []
    for block in re.findall(r"\{[^{}]*\}", content, flags=re.DOTALL):
        concept = extract_string_value(block, "concept")
        summary = extract_string_value(block, "summary") or extract_first_array_value(block, "Index")
        if concept and summary:
            concepts.append({"concept": concept, "summary": summary})
    return concepts


def extract_string_value(content: str, key: str) -> str:
    """Extract one string field value from a malformed JSON-like block."""

    match = re.search(rf'"{re.escape(key)}"\s*:\s*"([^"]+)"', content, flags=re.DOTALL)
    return match.group(1).strip() if match else ""


def extract_first_array_value(content: str, key: str) -> str:
    """Extract the first string value inside one named array field."""

    match = re.search(rf'"{re.escape(key)}"\s*:\s*\[\s*"([^"]+)"', content, flags=re.DOTALL)
    return match.group(1).strip() if match else ""
