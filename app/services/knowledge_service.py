"""Knowledge workflows for ingest, compile, page listing, and lint."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.core.config import ConfigStore
from app.llm.providers import LLMProvider, ProviderFactory
from app.models.schemas import IndexPayload, PageDetail, PageItem, SourceItem
from app.storage.file_store import FileStore, SourceDocument
from app.utils.compile_utils import (
    build_concept_map,
    detect_changes,
    find_affected_paths,
    find_late_affected_paths,
    merge_extractions,
    normalize_concepts,
    release_frozen_slugs,
    should_skip_frozen,
)
from app.utils.markdown_utils import find_citations, find_wikilinks, slugify, utc_now
from app.utils.parsers import parse_uploaded_file, parse_url
from app.utils.tasks import TaskReporter


@dataclass
class ExtractedConcept:
    """A concept returned by the LLM."""

    title: str
    summary: str


@dataclass
class ExtractionResult:
    """Compiled concept extraction for one source file."""

    relative_path: str
    file_hash: str
    category: str
    content: str
    concepts: list[ExtractedConcept]


class KnowledgeService:
    """High-level wiki workflows built on the file store and providers."""

    def __init__(
        self,
        file_store: FileStore,
        provider_factory: ProviderFactory,
        config_store: ConfigStore,
    ) -> None:
        self.file_store = file_store
        self.provider_factory = provider_factory
        self.config_store = config_store

    def ingest_file(self, filename: str, content: bytes, category: str) -> SourceItem:
        """Parse an uploaded file and save it as a normalized source."""

        self._refresh_workspace()
        parsed = parse_uploaded_file(filename, content)
        return self.file_store.save_source(
            category=category,
            title=parsed["title"],
            markdown=parsed["markdown"],
            source_type=parsed["source_type"],
            original_name=filename,
        )

    def ingest_url(self, url: str, category: str) -> SourceItem:
        """Fetch a URL and save it as a normalized source."""

        self._refresh_workspace()
        parsed = parse_url(url)
        return self.file_store.save_source(
            category=category,
            title=parsed["title"],
            markdown=parsed["markdown"],
            source_type=parsed["source_type"],
            original_url=url,
        )

    def list_sources(self, category: str | None, query: str | None) -> list[SourceItem]:
        """List stored source files."""

        self._refresh_workspace()
        return self.file_store.list_sources(category=category, query=query)

    def delete_source(self, source_id: str) -> bool:
        """Delete one source file."""

        self._refresh_workspace()
        return self.file_store.delete_source(source_id)

    def get_index(self) -> IndexPayload:
        """Return the generated wiki index."""

        self._refresh_workspace()
        return self.file_store.read_index()

    def list_pages(self, kind: str | None, category: str | None, query: str | None) -> list[PageItem]:
        """List concept and query pages."""

        self._refresh_workspace()
        return self.file_store.list_pages(kind=kind, category=category, query=query)

    def get_page(self, slug: str) -> PageDetail | None:
        """Return one wiki page by slug."""

        self._refresh_workspace()
        return self.file_store.get_page(slug)

    def validate_provider(self) -> str:
        """Validate the active model provider."""

        return self._provider().validate()

    def compile_workspace(self, reporter: TaskReporter) -> None:
        """Incrementally compile sources into the wiki."""

        self._refresh_workspace()
        state = self.file_store.load_state()
        provider = self._provider()
        reporter.step("Scanning source files", 0.05)
        documents = self.file_store.load_source_documents()
        change_set = detect_changes(self.file_store, state, documents)
        if not change_set["compile"] and not change_set["deleted"]:
            reporter.log("No source changes detected.")
            return
        reporter.log(self._compile_summary(change_set))
        extractions = self._extract_changed_sources(provider, documents, state, change_set, reporter)
        self._apply_deleted_sources(state, change_set["deleted"], reporter)
        reporter.step("Generating concept pages", 0.55)
        self._generate_pages(provider, state, extractions, reporter)
        self._persist_state(state, extractions, change_set["deleted"])
        reporter.step("Updating index and links", 0.9)
        self.file_store.resolve_links()
        self.file_store.generate_index()
        reporter.log("Compile finished.")

    def run_lint(self, reporter: TaskReporter) -> None:
        """Run rule-based wiki checks and push results into task logs."""

        self._refresh_workspace()
        reporter.step("Linting wiki pages", 0.2)
        pages = self.file_store.list_pages()
        seen_titles: dict[str, list[str]] = {}
        for page in pages:
            detail = self.file_store.get_page(page.slug)
            if not detail:
                continue
            title_key = detail.title.lower().strip()
            seen_titles.setdefault(title_key, []).append(detail.slug)
            self._lint_page(detail, reporter)
        for title, slugs in seen_titles.items():
            if len(slugs) > 1:
                reporter.log(f"duplicate-title: {title} -> {', '.join(slugs)}")

    def _lint_page(self, detail: PageDetail, reporter: TaskReporter) -> None:
        """Lint one page and append human-readable findings."""

        if not detail.summary:
            reporter.log(f"missing-summary: {detail.slug}")
        if detail.orphaned:
            reporter.log(f"orphaned-page: {detail.slug}")
        if len(detail.content.strip()) < 50:
            reporter.log(f"empty-page: {detail.slug}")
        for link_title in find_wikilinks(detail.content):
            if not self.file_store.get_page(slugify(link_title)):
                reporter.log(f"broken-wikilink: {detail.slug} -> [[{link_title}]]")
        for source_ref in find_citations(detail.content):
            if not self.file_store.source_exists(source_ref):
                reporter.log(f"broken-citation: {detail.slug} -> {source_ref}")

    def _extract_changed_sources(
        self,
        provider: LLMProvider,
        documents: list[SourceDocument],
        state: dict[str, Any],
        change_set: dict[str, Any],
        reporter: TaskReporter,
    ) -> list[ExtractionResult]:
        """Extract concepts from changed sources and related neighbors."""

        docs_by_path = {doc.relative_path: doc for doc in documents}
        compile_paths = set(change_set["compile"])
        deleted_paths = set(change_set["deleted"])
        compile_paths |= find_affected_paths(state, compile_paths, deleted_paths)
        initial_paths = sorted(compile_paths)
        results = self._extract_paths(provider, docs_by_path, initial_paths, reporter, 0, len(initial_paths))
        compile_paths |= find_late_affected_paths(state, results, compile_paths, deleted_paths)
        late_paths = [path for path in sorted(compile_paths) if path not in {item.relative_path for item in results}]
        results.extend(self._extract_paths(provider, docs_by_path, late_paths, reporter, len(results), len(compile_paths)))
        return results

    def _extract_paths(
        self,
        provider: LLMProvider,
        docs_by_path: dict[str, SourceDocument],
        paths: list[str],
        reporter: TaskReporter,
        completed: int,
        total: int,
    ) -> list[ExtractionResult]:
        """Extract one batch of source paths while skipping missing files."""

        results: list[ExtractionResult] = []
        for index, path in enumerate(paths, start=1):
            document = docs_by_path.get(path)
            if not document:
                continue
            progress = extraction_progress(completed + index, total)
            reporter.step(f"Extracting concepts ({completed + index}/{total})", progress)
            results.append(self._extract_one(provider, document, reporter))
        return results

    def _extract_one(
        self,
        provider: LLMProvider,
        document: SourceDocument,
        reporter: TaskReporter,
    ) -> ExtractionResult:
        """Extract concepts for one normalized source document."""

        reporter.log(f"extract: {document.relative_path}")
        source_text = document.path.read_text(encoding="utf-8")
        payload = provider.generate_json(
            system_prompt=self._render_prompt("extract_concepts.md"),
            user_prompt=build_extraction_prompt(document, self.file_store.read_index().content),
        )
        concepts = normalize_concepts(payload, ExtractedConcept)
        return ExtractionResult(
            relative_path=document.relative_path,
            file_hash=self.file_store.hash_text(source_text),
            category=str(document.metadata.get("category", "inbox")),
            content=document.body,
            concepts=concepts,
        )

    def _apply_deleted_sources(
        self,
        state: dict[str, Any],
        deleted_paths: list[str],
        reporter: TaskReporter,
    ) -> None:
        """Mark orphan pages for deleted exclusive concepts and freeze shared ones."""

        concept_map = build_concept_map(state)
        frozen = set(state.get("frozen_slugs", []))
        for path in deleted_paths:
            entry = state.get("sources", {}).get(path, {})
            for slug in entry.get("concepts", []):
                owners = concept_map.get(slug, [])
                if len(owners) > 1:
                    frozen.add(slug)
                    reporter.log(f"freeze-shared-concept: {slug}")
                    continue
                self.file_store.mark_page_orphaned(slug)
                reporter.log(f"orphan-page: {slug}")
        state["frozen_slugs"] = sorted(frozen)

    def _generate_pages(
        self,
        provider: LLMProvider,
        state: dict[str, Any],
        results: list[ExtractionResult],
        reporter: TaskReporter,
    ) -> None:
        """Generate or update wiki pages from merged concept extractions."""

        merged = merge_extractions(results)
        frozen = set(state.get("frozen_slugs", []))
        active_paths = {item.relative_path for item in results}
        current_map = build_concept_map(state)
        for slug, entry in merged.items():
            if should_skip_frozen(slug, frozen, current_map, active_paths):
                reporter.log(f"skip-frozen: {slug}")
                continue
            reporter.log(f"generate: {slug}")
            body = provider.generate_text(
                system_prompt=self._render_prompt("generate_page.md"),
                user_prompt=build_generation_prompt(entry["title"], entry["summary"], entry["content"]),
            )
            self.file_store.save_concept_page(
                slug=slug,
                title=entry["title"],
                summary=entry["summary"],
                sources=sorted(entry["sources"]),
                categories=sorted(entry["categories"]),
                body=body,
            )
        state["frozen_slugs"] = release_frozen_slugs(frozen, current_map, active_paths, merged)

    def _persist_state(
        self,
        state: dict[str, Any],
        results: list[ExtractionResult],
        deleted_paths: list[str],
    ) -> None:
        """Persist the incremental state after one compile pass."""

        for path in deleted_paths:
            state.get("sources", {}).pop(path, None)
        for result in results:
            state.setdefault("sources", {})[result.relative_path] = {
                "hash": result.file_hash,
                "concepts": [slugify(item.title) for item in result.concepts],
                "category": result.category,
                "compiled_at": utc_now(),
            }
        self.file_store.write_state(state)

    def _provider(self) -> LLMProvider:
        """Build the provider using current settings."""

        return self.provider_factory.create(self.config_store.load())

    def _refresh_workspace(self) -> None:
        """Sync the file store with the latest configured workspace."""

        self.file_store.set_workspace(Path(self.config_store.load().workspace_path))

    def _render_prompt(self, task_prompt: str) -> str:
        """Join the global schema prompt and one task prompt."""

        schema = self.file_store.prompt_text("schema.md")
        task = self.file_store.prompt_text(task_prompt)
        return f"{schema}\n\n{task}"

    def _compile_summary(self, change_set: dict[str, list[str]]) -> str:
        """Render a compact summary of the upcoming compile work."""

        changed = len(change_set["compile"])
        deleted = len(change_set["deleted"])
        return f"Files to compile: {changed}; deleted files: {deleted}"


def build_extraction_prompt(document: SourceDocument, index_content: str) -> str:
    """Render the extraction user prompt."""

    return (
        f"SOURCE FILE: {document.relative_path}\n"
        f"TITLE: {document.metadata.get('title', document.relative_path)}\n"
        f"CATEGORY: {document.metadata.get('category', 'inbox')}\n\n"
        f"CURRENT INDEX:\n{index_content}\n\n"
        f"SOURCE BODY:\n{document.body}"
    )


def build_generation_prompt(title: str, summary: str, combined_content: str) -> str:
    """Render the generation user prompt."""

    return (
        f"CONCEPT TITLE: {title}\n"
        f"EXPECTED SUMMARY: {summary}\n\n"
        "IMPORTANT: The source material may contain unrelated sections from the same document. "
        "Write only about the current concept title and ignore nearby but different experiences, "
        "projects, schools, or profile sections.\n\n"
        f"MERGED SOURCE MATERIAL:\n{combined_content}"
    )


def extraction_progress(current: int, total: int) -> float:
    """Map extraction progress into the 5%-55% section of the compile bar."""

    if total <= 0:
        return 0.05
    return 0.05 + (min(current, total) / total) * 0.5
