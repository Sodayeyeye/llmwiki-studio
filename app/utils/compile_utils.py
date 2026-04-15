"""Compile helper functions kept separate from the workflow service."""

from __future__ import annotations

from typing import Any

from app.storage.file_store import FileStore, SourceDocument
from app.utils.markdown_utils import slugify
from app.utils.source_sections import slice_source_for_concept


def detect_changes(
    file_store: FileStore,
    state: dict[str, Any],
    documents: list[SourceDocument],
) -> dict[str, list[str]]:
    """Detect changed, new, and deleted source documents."""

    current_hashes = {
        doc.relative_path: file_store.hash_text(doc.path.read_text(encoding="utf-8"))
        for doc in documents
    }
    previous_paths = set(state.get("sources", {}))
    current_paths = set(current_hashes)
    compile_paths = [
        path
        for path, file_hash in current_hashes.items()
        if state.get("sources", {}).get(path, {}).get("hash") != file_hash
    ]
    return {
        "compile": sorted(set(compile_paths)),
        "deleted": sorted(previous_paths - current_paths),
    }


def build_concept_map(state: dict[str, Any]) -> dict[str, list[str]]:
    """Build a reverse index from concept slug to owner source paths."""

    concept_map: dict[str, list[str]] = {}
    for path, entry in state.get("sources", {}).items():
        for slug in entry.get("concepts", []):
            concept_map.setdefault(slug, []).append(path)
    return concept_map


def find_affected_paths(
    state: dict[str, Any],
    compile_paths: set[str],
    deleted_paths: set[str],
) -> set[str]:
    """Find unchanged sources that share concepts with changed sources."""

    concept_map = build_concept_map(state)
    affected: set[str] = set()
    for path in compile_paths:
        entry = state.get("sources", {}).get(path, {})
        for slug in entry.get("concepts", []):
            for owner in concept_map.get(slug, []):
                if owner not in compile_paths and owner not in deleted_paths:
                    affected.add(owner)
    return affected


def find_late_affected_paths(
    state: dict[str, Any],
    results,
    compile_paths: set[str],
    deleted_paths: set[str],
) -> set[str]:
    """Find sources that overlap with newly discovered concepts."""

    concept_map = build_concept_map(state)
    affected: set[str] = set()
    for result in results:
        old_slugs = set(state.get("sources", {}).get(result.relative_path, {}).get("concepts", []))
        new_slugs = {slugify(item.title) for item in result.concepts} - old_slugs
        for slug in new_slugs:
            for owner in concept_map.get(slug, []):
                if owner not in compile_paths and owner not in deleted_paths:
                    affected.add(owner)
    return affected


def normalize_concepts(payload: dict[str, Any], concept_type):
    """Validate concept payloads returned by the model."""

    concepts = []
    for item in payload.get("concepts", []):
        title = str(item.get("concept", "")).strip()
        summary = str(item.get("summary", "")).strip()
        if title and summary:
            concepts.append(concept_type(title=title, summary=summary))
    return concepts


def merge_extractions(results) -> dict[str, dict[str, Any]]:
    """Merge concept extractions across multiple source files."""

    merged: dict[str, dict[str, Any]] = {}
    for result in results:
        for concept in result.concepts:
            slug = slugify(concept.title)
            snippet = slice_source_for_concept(concept.title, concept.summary, result.content)
            entry = merged.setdefault(
                slug,
                {
                    "title": concept.title,
                    "summary": concept.summary,
                    "sources": set(),
                    "categories": set(),
                    "content": "",
                },
            )
            entry["sources"].add(result.relative_path)
            entry["categories"].add(result.category)
            entry["content"] += f"\n\n--- SOURCE: {result.relative_path} ---\n\n{snippet}"
    return merged


def should_skip_frozen(
    slug: str,
    frozen: set[str],
    concept_map: dict[str, list[str]],
    active_paths: set[str],
) -> bool:
    """Skip a frozen concept page unless all surviving owners are in the batch."""

    owners = set(concept_map.get(slug, []))
    return slug in frozen and bool(owners - active_paths)


def release_frozen_slugs(
    frozen: set[str],
    concept_map: dict[str, list[str]],
    active_paths: set[str],
    merged: dict[str, dict[str, Any]],
) -> list[str]:
    """Unfreeze concept pages when all surviving owners compiled together."""

    remaining: list[str] = []
    for slug in frozen:
        owners = set(concept_map.get(slug, []))
        if owners and owners <= active_paths and slug in merged:
            continue
        remaining.append(slug)
    return sorted(remaining)
