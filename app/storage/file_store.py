"""Filesystem helpers for sources, wiki pages, prompts, and state."""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.models.schemas import IndexPayload, PageDetail, PageItem, SourceItem
from app.utils.markdown_utils import (
    build_markdown,
    link_body,
    normalize_category,
    parse_markdown,
    slugify,
    summarize_text,
    unique_path,
    utc_now,
)


@dataclass
class SourceDocument:
    """A normalized source document loaded from disk."""

    path: Path
    relative_path: str
    metadata: dict[str, Any]
    body: str


@dataclass
class SaveResult:
    """Result of writing a query page."""

    slug: str
    path: str


class FileStore:
    """Centralized filesystem operations for one workspace."""

    def __init__(self, project_root: Path, workspace: Path) -> None:
        self.project_root = project_root
        self.workspace = workspace

    def ensure_workspace(self) -> None:
        """Create the workspace layout if it does not exist."""

        for path in self._required_paths():
            path.mkdir(parents=True, exist_ok=True)

    def set_workspace(self, workspace: Path) -> None:
        """Switch to a new workspace path."""

        self.workspace = workspace
        self.ensure_workspace()

    def prompt_text(self, name: str) -> str:
        """Read one prompt file from the application prompts directory."""

        prompt_root = Path(__file__).resolve().parents[1] / "prompts"
        return (prompt_root / name).read_text(encoding="utf-8")

    def save_source(
        self,
        category: str,
        title: str,
        markdown: str,
        source_type: str,
        original_name: str | None = None,
        original_url: str | None = None,
    ) -> SourceItem:
        """Persist one normalized source markdown file."""

        category_name = normalize_category(category)
        metadata = {
            "id": str(uuid.uuid4()),
            "title": title,
            "category": category_name,
            "source_type": source_type,
            "original_name": original_name,
            "original_url": original_url,
            "ingested_at": utc_now(),
        }
        target_dir = self.workspace / "sources" / category_name
        target_path = unique_path(target_dir, slugify(title))
        target_path.write_text(build_markdown(metadata, markdown), encoding="utf-8")
        return SourceItem(**metadata, path=target_path.relative_to(self.workspace).as_posix())

    def list_sources(self, category: str | None = None, query: str | None = None) -> list[SourceItem]:
        """Return stored source documents."""

        category_name = normalize_category(category) if category else None
        items: list[SourceItem] = []
        for path in self.source_root().rglob("*.md"):
            relative_path = path.relative_to(self.workspace).as_posix()
            metadata, _ = parse_markdown(path.read_text(encoding="utf-8"))
            item = SourceItem(path=relative_path, **source_metadata(metadata))
            if category_name and item.category != category_name:
                continue
            if query and query.lower() not in f"{item.title} {relative_path}".lower():
                continue
            items.append(item)
        return sorted(items, key=lambda value: value.ingested_at, reverse=True)

    def delete_source(self, source_id: str) -> bool:
        """Delete one source file by its persisted id."""

        for path in self.source_root().rglob("*.md"):
            metadata, _ = parse_markdown(path.read_text(encoding="utf-8"))
            if metadata.get("id") == source_id:
                path.unlink()
                return True
        return False

    def load_source_documents(self) -> list[SourceDocument]:
        """Load all normalized source markdown files."""

        documents: list[SourceDocument] = []
        for path in sorted(self.source_root().rglob("*.md")):
            metadata, body = parse_markdown(path.read_text(encoding="utf-8"))
            documents.append(
                SourceDocument(
                    path=path,
                    relative_path=path.relative_to(self.source_root()).as_posix(),
                    metadata=metadata,
                    body=body,
                )
            )
        return documents

    def hash_text(self, text: str) -> str:
        """Compute a stable SHA-256 hash."""

        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def load_state(self) -> dict[str, Any]:
        """Read the incremental compilation state file."""

        if not self.state_path().exists():
            return {"version": 1, "sources": {}, "frozen_slugs": []}
        return json.loads(self.state_path().read_text(encoding="utf-8"))

    def write_state(self, state: dict[str, Any]) -> None:
        """Persist the incremental compilation state file."""

        content = json.dumps(state, ensure_ascii=False, indent=2)
        self.state_path().write_text(content, encoding="utf-8")

    def save_concept_page(
        self,
        slug: str,
        title: str,
        summary: str,
        sources: list[str],
        categories: list[str],
        body: str,
        orphaned: bool = False,
    ) -> None:
        """Write one concept page into the wiki."""

        path = self.concept_root() / f"{slug}.md"
        metadata = {
            "title": title,
            "summary": summary,
            "sources": sources,
            "categories": normalize_categories(categories),
            "created_at": self._existing_created_at(path),
            "updated_at": utc_now(),
        }
        if orphaned:
            metadata["orphaned"] = True
        path.write_text(build_markdown(metadata, body), encoding="utf-8")

    def save_query_page(self, title: str, body: str, categories: list[str]) -> SaveResult:
        """Write one saved chat answer into the query pages directory."""

        path = unique_path(self.query_root(), slugify(title))
        metadata = {
            "title": title,
            "summary": summarize_text(body),
            "type": "query",
            "sources": [],
            "categories": normalize_categories(categories),
            "created_at": utc_now(),
            "updated_at": utc_now(),
        }
        path.write_text(build_markdown(metadata, body), encoding="utf-8")
        return SaveResult(slug=path.stem, path=path.relative_to(self.workspace).as_posix())

    def list_pages(
        self,
        kind: str | None = None,
        category: str | None = None,
        query: str | None = None,
    ) -> list[PageItem]:
        """List concept and query pages with lightweight metadata."""

        category_name = normalize_category(category) if category else None
        pages: list[PageItem] = []
        for page_kind, root in self._page_roots():
            if kind and kind != page_kind:
                continue
            pages.extend(self._list_page_items(root, page_kind, category_name, query))
        return sorted(pages, key=lambda item: item.title.lower())

    def get_page(self, slug: str) -> PageDetail | None:
        """Return one page by slug from concepts or queries."""

        for kind, root in self._page_roots():
            path = root / f"{slug}.md"
            if not path.exists():
                continue
            metadata, body = parse_markdown(path.read_text(encoding="utf-8"))
            return PageDetail(
                slug=slug,
                title=str(metadata.get("title", slug)),
                summary=str(metadata.get("summary", "")),
                kind=kind,
                categories=list(metadata.get("categories", [])),
                sources=list(metadata.get("sources", [])),
                orphaned=bool(metadata.get("orphaned")),
                content=body,
            )
        return None

    def page_summaries(self, categories: list[str] | None = None) -> list[PageItem]:
        """Return pages filtered by categories for query routing."""

        pages = self.list_pages()
        if not categories:
            return pages
        normalized = {normalize_category(category) for category in categories}
        return [page for page in pages if set(page.categories) & normalized]

    def generate_index(self) -> IndexPayload:
        """Rebuild the wiki index markdown file."""

        concepts = self.list_pages(kind="concept")
        queries = self.list_pages(kind="query")
        lines = ["# 知识 Wiki", "", "## 概念页面", ""]
        for page in concepts:
            lines.append(f"- **[[{page.title}]]** - {page.summary}")
        if queries:
            lines.extend(["", "## 问答沉淀", ""])
            for page in queries:
                lines.append(f"- **[[{page.title}]]** - {page.summary}")
        lines.extend(["", f"_{len(concepts) + len(queries)} pages_"])
        content = "\n".join(lines) + "\n"
        (self.workspace / "wiki" / "index.md").write_text(content, encoding="utf-8")
        return IndexPayload(content=content, concept_count=len(concepts), query_count=len(queries))

    def read_index(self) -> IndexPayload:
        """Return a freshly rebuilt index so the file never goes stale."""

        return self.generate_index()

    def resolve_links(self) -> None:
        """Add [[wikilinks]] to page bodies based on page titles."""

        titles = {item.title: item.slug for item in self.list_pages(kind="concept")}
        for path in self._all_page_paths():
            metadata, body = parse_markdown(path.read_text(encoding="utf-8"))
            linked_body = link_body(body, titles, str(metadata.get("title", path.stem)))
            path.write_text(build_markdown(metadata, linked_body), encoding="utf-8")

    def mark_page_orphaned(self, slug: str) -> None:
        """Set orphaned=true on one concept page if it exists."""

        path = self.concept_root() / f"{slug}.md"
        if not path.exists():
            return
        metadata, body = parse_markdown(path.read_text(encoding="utf-8"))
        metadata["orphaned"] = True
        path.write_text(build_markdown(metadata, body), encoding="utf-8")

    def source_exists(self, relative_path: str) -> bool:
        """Return whether a source markdown file exists."""

        return (self.source_root() / relative_path).exists()

    def state_path(self) -> Path:
        """Return the path to the incremental state file."""

        return self.workspace / ".llmwiki" / "state.json"

    def source_root(self) -> Path:
        """Return the sources directory."""

        return self.workspace / "sources"

    def concept_root(self) -> Path:
        """Return the concepts directory."""

        return self.workspace / "wiki" / "concepts"

    def query_root(self) -> Path:
        """Return the query pages directory."""

        return self.workspace / "wiki" / "queries"

    def _required_paths(self) -> list[Path]:
        """Return directories that must exist inside the workspace."""

        return [
            self.workspace / "sources",
            self.workspace / "wiki" / "concepts",
            self.workspace / "wiki" / "queries",
            self.workspace / ".llmwiki",
        ]

    def _page_roots(self) -> list[tuple[str, Path]]:
        """Return page kinds with their filesystem roots."""

        return [("concept", self.concept_root()), ("query", self.query_root())]

    def _list_page_items(
        self,
        root: Path,
        kind: str,
        category: str | None,
        query: str | None,
    ) -> list[PageItem]:
        """Load page metadata from one page directory."""

        pages: list[PageItem] = []
        for path in root.glob("*.md"):
            metadata, _ = parse_markdown(path.read_text(encoding="utf-8"))
            if category and category not in metadata.get("categories", []):
                continue
            search_text = f"{metadata.get('title', '')} {metadata.get('summary', '')}"
            if query and query.lower() not in search_text.lower():
                continue
            pages.append(
                PageItem(
                    slug=path.stem,
                    title=str(metadata.get("title", path.stem)),
                    summary=str(metadata.get("summary", "")),
                    kind=kind,
                    categories=list(metadata.get("categories", [])),
                )
            )
        return pages

    def _all_page_paths(self) -> list[Path]:
        """Return all markdown page paths that may receive wikilinks."""

        return list(self.concept_root().glob("*.md")) + list(self.query_root().glob("*.md"))

    def _existing_created_at(self, path: Path) -> str:
        """Reuse created_at when updating an existing page."""

        if not path.exists():
            return utc_now()
        metadata, _ = parse_markdown(path.read_text(encoding="utf-8"))
        return str(metadata.get("created_at", utc_now()))


def source_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    """Normalize source metadata read from frontmatter."""

    return {
        "id": str(metadata.get("id", "")),
        "title": str(metadata.get("title", "")),
        "category": str(metadata.get("category", "inbox")),
        "source_type": str(metadata.get("source_type", "unknown")),
        "original_name": metadata.get("original_name"),
        "original_url": metadata.get("original_url"),
        "ingested_at": str(metadata.get("ingested_at", utc_now())),
    }


def normalize_categories(categories: list[str]) -> list[str]:
    """Normalize and deduplicate categories before they hit disk."""

    normalized = {normalize_category(category) for category in categories if category}
    return sorted(normalized)
