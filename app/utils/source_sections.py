"""Section slicing helpers for long source documents.

The compiler extracts concept titles from whole source documents, but page
generation should not always see the entire document. This module focuses on
generic structure signals such as Markdown headings, blank-line paragraphs, and
date-range headers instead of maintaining large domain-specific keyword lists.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

BLANK_LINE_PATTERN = re.compile(r"\n\s*\n+")
MARKDOWN_HEADING_PATTERN = re.compile(r"^\s{0,3}#{1,6}\s+(.+?)\s*$")
DATE_RANGE_PATTERN = re.compile(r"\d{4}(?:[./-]\d{1,2})?\s*[-~—–至]+\s*\d{4}(?:[./-]\d{1,2})?")
HEADING_ENDING_PATTERN = re.compile(r"(经历|经验|背景|信息|技能|荣誉|架构|层级|流程|特性|思想|方案|机制|总结)$")
CHINESE_TOKEN_PATTERN = re.compile(r"[\u4e00-\u9fff]{2,16}")
LATIN_TOKEN_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{1,31}")


@dataclass
class SourceSection:
    """A coarse-grained slice from one source document."""

    heading: str
    text: str


def slice_source_for_concept(title: str, summary: str, body: str) -> str:
    """Return the best-matching section for one concept or the full body."""

    clean_body = body.strip()
    if not clean_body:
        return ""
    sections = build_sections(clean_body)
    if len(sections) <= 1:
        return clean_body
    keywords = concept_keywords(title, summary)
    best_score, best_section = max(scored_sections(sections, title, keywords), key=lambda item: item[0])
    return best_section.text if best_score > 0 else clean_body


def build_sections(body: str) -> list[SourceSection]:
    """Split a source body into coarse sections using generic structure cues."""

    markdown = markdown_sections(body)
    if markdown:
        return markdown
    blocks = text_blocks(body)
    if len(blocks) <= 1:
        return [SourceSection(heading="Overview", text=body.strip())] if body.strip() else []
    return plain_sections(blocks)


def markdown_sections(body: str) -> list[SourceSection]:
    """Split a markdown document by heading lines when headings exist."""

    sections: list[SourceSection] = []
    heading = "Overview"
    chunk: list[str] = []
    for line in body.splitlines():
        match = MARKDOWN_HEADING_PATTERN.match(line)
        if match:
            append_section(sections, heading, chunk)
            heading = match.group(1).strip()
            chunk = [line.rstrip()]
            continue
        chunk.append(line.rstrip())
    append_section(sections, heading, chunk)
    return sections if len(sections) > 1 else []


def plain_sections(blocks: list[str]) -> list[SourceSection]:
    """Group plain-text blocks under heading-like anchors when possible."""

    blocks = expanded_blocks(blocks)
    sections: list[SourceSection] = []
    heading = first_heading(blocks[0])
    chunk: list[str] = [blocks[0].strip()]
    for block in blocks[1:]:
        if is_heading_block(block):
            append_section(sections, heading, chunk)
            heading = first_heading(block)
            chunk = [block.strip()]
            continue
        chunk.append(block.strip())
    append_section(sections, heading, chunk)
    return sections


def text_blocks(body: str) -> list[str]:
    """Split a plain-text document into blank-line-separated blocks."""

    return [part.strip() for part in BLANK_LINE_PATTERN.split(body) if part.strip()]


def expanded_blocks(blocks: list[str]) -> list[str]:
    """Further split blocks when inline lines look like section anchors."""

    expanded: list[str] = []
    for block in blocks:
        expanded.extend(split_block(block))
    return expanded


def split_block(block: str) -> list[str]:
    """Split one block by inline heading-like lines such as date-range entries."""

    lines = [line.strip() for line in block.splitlines() if line.strip()]
    if len(lines) <= 1:
        return [block.strip()]
    chunks: list[list[str]] = [[lines[0]]]
    for line in lines[1:]:
        if is_inline_boundary(line):
            chunks.append([line])
            continue
        chunks[-1].append(line)
    return ["\n".join(chunk).strip() for chunk in chunks if any(part.strip() for part in chunk)]


def is_heading_block(block: str) -> bool:
    """Return whether one block looks like a section heading or section anchor."""

    lines = [line.strip() for line in block.splitlines() if line.strip()]
    if len(lines) != 1:
        return False
    text = lines[0]
    if len(text) > 80:
        return False
    if DATE_RANGE_PATTERN.search(text):
        return True
    if looks_like_short_heading(text):
        return True
    return False


def is_inline_boundary(text: str) -> bool:
    """Return whether one line inside a block should start a new section."""

    if not DATE_RANGE_PATTERN.search(text):
        return False
    return len(text) <= 120 and not text.startswith(("-", "*"))


def looks_like_short_heading(text: str) -> bool:
    """Return whether one short line behaves like a heading."""

    if len(text) <= 20 and HEADING_ENDING_PATTERN.search(text):
        return True
    if len(text) <= 24 and not re.search(r"[。！？.!?;；:,，]", text):
        return True
    return False


def first_heading(block: str) -> str:
    """Return a heading label for one plain-text block."""

    first_line = next((line.strip() for line in block.splitlines() if line.strip()), "Overview")
    return first_line[:80]


def scored_sections(
    sections: list[SourceSection],
    title: str,
    keywords: list[str],
) -> list[tuple[int, SourceSection]]:
    """Return section-score pairs for one concept query."""

    return [(score_section(section, title, keywords), section) for section in sections]


def score_section(section: SourceSection, title: str, keywords: list[str]) -> int:
    """Score one section against the current concept title and keywords."""

    title_lower = title.lower().strip()
    heading_lower = section.heading.lower()
    text_lower = section.text.lower()
    score = phrase_score(title_lower, heading_lower, text_lower)
    for token in keywords:
        token_lower = token.lower()
        weight = min(len(token), 12)
        if token_lower in heading_lower:
            score += weight * 4
        elif token_lower in text_lower:
            score += weight
    return score


def phrase_score(title: str, heading: str, text: str) -> int:
    """Return phrase-level boosts before token overlap scoring."""

    if title and title in heading:
        return 120
    if title and title in text:
        return 60
    return 0


def concept_keywords(title: str, summary: str) -> list[str]:
    """Build matching keywords from the concept title and summary."""

    values = [title, trimmed_title(title), *extract_tokens(title), *extract_tokens(summary)]
    unique: list[str] = []
    for value in values:
        clean = value.strip()
        if clean and clean not in unique:
            unique.append(clean)
    return unique[:12]


def trimmed_title(title: str) -> str:
    """Drop one generic suffix from the title to keep a shorter anchor."""

    match = HEADING_ENDING_PATTERN.search(title.strip())
    if not match:
        return ""
    anchor = title[: match.start()].strip()
    return anchor if len(anchor) >= 2 else ""


def extract_tokens(text: str) -> list[str]:
    """Extract compact Chinese and Latin tokens from free-form text."""

    values = CHINESE_TOKEN_PATTERN.findall(text) + LATIN_TOKEN_PATTERN.findall(text)
    unique = sorted({value.strip() for value in values if len(value.strip()) >= 2}, key=len, reverse=True)
    return unique[:8]


def append_section(sections: list[SourceSection], heading: str, chunk: list[str]) -> None:
    """Append a non-empty section to the result list."""

    text = "\n".join(line for line in chunk if line.strip()).strip()
    if text:
        sections.append(SourceSection(heading=heading or "Overview", text=text))
