"""Shared markdown and text helpers used across the application."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

FRONTMATTER_PATTERN = re.compile(r"^---\n(.*?)\n---\n?(.*)$", re.DOTALL)


def parse_markdown(content: str) -> tuple[dict[str, Any], str]:
    """Split markdown content into frontmatter and body."""

    match = FRONTMATTER_PATTERN.match(content)
    if not match:
        return {}, content
    metadata = yaml.safe_load(match.group(1)) or {}
    return metadata, match.group(2)


def build_markdown(metadata: dict[str, Any], body: str) -> str:
    """Build a markdown file with YAML frontmatter."""

    frontmatter = yaml.safe_dump(metadata, allow_unicode=True, sort_keys=False).strip()
    return f"---\n{frontmatter}\n---\n\n{body.strip()}\n"


def slugify(value: str) -> str:
    """Convert a title into a stable filesystem slug."""

    text = re.sub(r"[^\w\s-]", "", value.lower())
    return re.sub(r"-+", "-", re.sub(r"\s+", "-", text)).strip("-") or "untitled"


def summarize_text(text: str) -> str:
    """Build a short summary from the first sentence."""

    first_line = text.strip().splitlines()[0] if text.strip() else ""
    sentence = re.split(r"(?<=[。！？.!?])\s*", first_line)[0]
    return sentence[:120]


def normalize_category(category: str | None) -> str:
    """Normalize the user-provided category name."""

    raw = (category or "inbox").strip().lower()
    cleaned = re.sub(r"[^\w-]", "-", raw).strip("-")
    return cleaned or "inbox"


def unique_path(root: Path, slug: str) -> Path:
    """Create a unique markdown file path for a slug."""

    root.mkdir(parents=True, exist_ok=True)
    candidate = root / f"{slug}.md"
    counter = 2
    while candidate.exists():
        candidate = root / f"{slug}-{counter}.md"
        counter += 1
    return candidate


def utc_now() -> str:
    """Return an ISO-8601 UTC timestamp."""

    return datetime.now(UTC).replace(microsecond=0).isoformat()


def link_body(body: str, titles: dict[str, str], self_title: str) -> str:
    """Wrap matching concept titles in [[wikilinks]] within the body."""

    result = body
    for title in sorted(titles, key=len, reverse=True):
        if title.lower() == self_title.lower():
            continue
        pattern = re.compile(rf"(?<!\[\[)\b{re.escape(title)}\b(?!\]\])")
        result = pattern.sub(f"[[{title}]]", result)
    return result


def find_wikilinks(content: str) -> list[str]:
    """Extract wikilink titles from markdown content."""

    return re.findall(r"\[\[([^\]]+)\]\]", content)


def find_citations(content: str) -> list[str]:
    """Extract citation source paths from markdown content."""

    matches = re.findall(r"\^\[([^\]]+)\]", content)
    values: list[str] = []
    for match in matches:
        values.extend(part.strip() for part in match.split(",") if part.strip())
    return values
