"""Parsers that normalize uploaded sources into markdown.

The PDF branch uses multiple extractors because local Chinese PDFs vary a lot in
font encoding quality. We compare candidate texts and keep the most readable
one instead of trusting a single library blindly.
"""

from __future__ import annotations

import re
import unicodedata
from io import BytesIO
from pathlib import Path

import docx
import httpx
import trafilatura
from pypdf import PdfReader

try:  # pragma: no cover - exercised through runtime when dependency is present
    import fitz
except ImportError:  # pragma: no cover
    fitz = None

CONTROL_WHITESPACE = {"\n", "\r", "\t"}
READABLE_PUNCTUATION = set(" .,;:!?-_/()[]{}<>@#%&*+=|~'\"，。；：！？（）【】《》、")


class ParsedDocument(dict):
    """Small dict subclass used for parser return values."""


def parse_uploaded_file(filename: str, content: bytes) -> ParsedDocument:
    """Convert one uploaded file into normalized markdown."""

    suffix = Path(filename).suffix.lower()
    if suffix == ".md":
        return ParsedDocument(title=title_from_name(filename), markdown=content.decode("utf-8"), source_type="md")
    if suffix == ".txt":
        return ParsedDocument(title=title_from_name(filename), markdown=content.decode("utf-8"), source_type="txt")
    if suffix == ".pdf":
        return ParsedDocument(title=title_from_name(filename), markdown=parse_pdf(content), source_type="pdf")
    if suffix == ".docx":
        return ParsedDocument(title=title_from_name(filename), markdown=parse_docx(content), source_type="docx")
    raise ValueError(f"不支持的文件类型: {suffix or 'unknown'}")


def parse_url(url: str) -> ParsedDocument:
    """Fetch a URL and convert readable content into markdown."""

    downloaded = trafilatura.fetch_url(url)
    if not downloaded:
        raise ValueError("无法下载该网页内容。")
    markdown = trafilatura.extract(downloaded, output_format="markdown")
    if not markdown:
        raise ValueError("无法从该网页提取可读内容。")
    return ParsedDocument(title=infer_web_title(url, markdown), markdown=markdown, source_type="url")


def parse_pdf(content: bytes) -> str:
    """Extract text from a PDF file and keep the most readable result."""

    candidates = [clean_pdf_text(text) for text in pdf_text_candidates(content)]
    best = select_best_pdf_text(candidates)
    if not best:
        raise ValueError("PDF 中没有可提取的文本。")
    return best


def parse_docx(content: bytes) -> str:
    """Extract text from a DOCX file."""

    document = docx.Document(BytesIO(content))
    text = "\n".join(paragraph.text for paragraph in document.paragraphs).strip()
    if not text:
        raise ValueError("DOCX 中没有可提取的文本。")
    return text


def pdf_text_candidates(content: bytes) -> list[str]:
    """Collect candidate texts from all available PDF extractors."""

    extractors = [extract_pdf_with_pypdf]
    if fitz is not None:
        extractors.insert(0, extract_pdf_with_pymupdf)
    values = [safe_pdf_extract(extractor, content) for extractor in extractors]
    return [value for value in deduplicate_texts(values) if value]


def extract_pdf_with_pymupdf(content: bytes) -> str:
    """Extract text with PyMuPDF for better layout handling."""

    document = fitz.open(stream=content, filetype="pdf")
    try:
        return "\n".join(page.get_text("text", sort=True).strip() for page in document).strip()
    finally:
        document.close()


def extract_pdf_with_pypdf(content: bytes) -> str:
    """Extract text with pypdf as a compatible fallback."""

    reader = PdfReader(BytesIO(content))
    return "\n".join((page.extract_text() or "").strip() for page in reader.pages).strip()


def safe_pdf_extract(extractor, content: bytes) -> str:
    """Run one PDF extractor and suppress parser-specific failures."""

    try:
        return extractor(content)
    except Exception:
        return ""


def clean_pdf_text(text: str) -> str:
    """Normalize PDF text and remove the noisiest artifacts."""

    normalized = unicodedata.normalize("NFKC", text.replace("\x00", ""))
    lines = [collapse_line_spaces(line) for line in normalized.splitlines()]
    return collapse_blank_lines(lines).strip()


def collapse_line_spaces(line: str) -> str:
    """Collapse internal whitespace while preserving paragraph boundaries."""

    return re.sub(r"\s+", " ", line).strip()


def collapse_blank_lines(lines: list[str]) -> str:
    """Collapse repeated blank lines into single paragraph separators."""

    result: list[str] = []
    previous_blank = False
    for line in lines:
        is_blank = not line
        if is_blank and previous_blank:
            continue
        result.append(line)
        previous_blank = is_blank
    return "\n".join(result)


def select_best_pdf_text(candidates: list[str]) -> str:
    """Choose the highest-quality candidate text from available extractors."""

    ranked = [(pdf_text_score(candidate), candidate) for candidate in candidates if candidate]
    if not ranked:
        return ""
    return max(ranked, key=lambda item: item[0])[1]


def pdf_text_score(text: str) -> float:
    """Score extracted PDF text by readability and likely encoding quality."""

    total = max(len(text), 1)
    readable = sum(is_readable_text_char(char) for char in text)
    cjk = sum(is_cjk_char(char) for char in text)
    radicals = sum(is_cjk_radical(char) for char in text)
    controls = sum(is_bad_control_char(char) for char in text)
    replacement = text.count("\ufffd")
    lines = len([line for line in text.splitlines() if line.strip()])
    return readable / total + cjk * 0.002 + lines * 0.001 - radicals * 0.03 - controls * 0.1 - replacement * 0.5


def is_readable_text_char(char: str) -> bool:
    """Return whether a character looks like readable extracted text."""

    return char.isalnum() or is_cjk_char(char) or char in READABLE_PUNCTUATION or char.isspace()


def is_cjk_char(char: str) -> bool:
    """Return whether a character is a standard CJK ideograph."""

    codepoint = ord(char)
    return 0x3400 <= codepoint <= 0x9FFF or 0xF900 <= codepoint <= 0xFAFF


def is_cjk_radical(char: str) -> bool:
    """Return whether a character belongs to a radical/symbol block often seen in bad extraction."""

    codepoint = ord(char)
    return 0x2E80 <= codepoint <= 0x2FDF


def is_bad_control_char(char: str) -> bool:
    """Return whether a character is a control symbol that should not survive extraction."""

    return unicodedata.category(char).startswith("C") and char not in CONTROL_WHITESPACE


def deduplicate_texts(values: list[str]) -> list[str]:
    """Deduplicate non-empty extracted texts while preserving order."""

    seen: dict[str, None] = {}
    for value in values:
        if value:
            seen.setdefault(value, None)
    return list(seen)


def title_from_name(filename: str) -> str:
    """Create a readable title from a file name."""

    return Path(filename).stem.replace("_", " ").replace("-", " ").strip() or "Untitled"


def infer_web_title(url: str, markdown: str) -> str:
    """Guess a page title from the markdown or URL."""

    first_line = next((line.strip("# ").strip() for line in markdown.splitlines() if line.startswith("#")), "")
    if first_line:
        return first_line
    parsed = httpx.URL(url)
    return parsed.path.split("/")[-1] or "Web Page"
