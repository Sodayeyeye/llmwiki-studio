"""Chat workflows for querying the compiled wiki and persisting memory."""

from __future__ import annotations

import re
from pathlib import Path

from app.core.config import ConfigStore
from app.llm.providers import LLMProvider, ProviderError, ProviderFactory
from app.models.schemas import (
    AskResponse,
    ChatMessageItem,
    ChatSessionItem,
    PageItem,
    SaveMessageResponse,
)
from app.storage.db_store import DBStore
from app.storage.file_store import FileStore
from app.utils.markdown_utils import summarize_text


class ChatService:
    """Question-answer workflows built on the compiled wiki."""

    def __init__(
        self,
        db: DBStore,
        file_store: FileStore,
        provider_factory: ProviderFactory,
        config_store: ConfigStore,
    ) -> None:
        self.db = db
        self.file_store = file_store
        self.provider_factory = provider_factory
        self.config_store = config_store

    def ask(self, question: str, session_id: str | None, categories: list[str]) -> AskResponse:
        """Answer a question against the current wiki and store the exchange."""

        self._refresh_workspace()
        session = self._session_for_question(question, session_id)
        provider = self._provider()
        pages = self.file_store.page_summaries(categories)
        selected_slugs = self._select_pages(provider, question, pages)
        answer = provider.generate_text(
            system_prompt=self._render_prompt("answer_query.md"),
            user_prompt=build_answer_prompt(
                question=question,
                categories=categories,
                page_context=self._page_context(selected_slugs),
                history=self._chat_history(session.id),
            ),
        )
        self.db.add_message(session.id, "user", question, categories=categories)
        assistant_message = self.db.add_message(
            session.id,
            "assistant",
            answer,
            categories=categories,
            pages_used=selected_slugs,
        )
        return AskResponse(
            session_id=session.id,
            message_id=assistant_message.id,
            answer=answer,
            pages_used=selected_slugs,
        )

    def list_sessions(self) -> list[ChatSessionItem]:
        """Return stored chat sessions."""

        return self.db.list_sessions()

    def list_messages(self, session_id: str) -> list[ChatMessageItem]:
        """Return stored messages for a session."""

        return self.db.list_messages(session_id)

    def save_message(self, message_id: str, title_override: str | None = None) -> SaveMessageResponse:
        """Persist a historical assistant message as a wiki query page."""

        self._refresh_workspace()
        message = self.db.get_message(message_id)
        if not message or message.role != "assistant":
            raise ValueError("Only assistant messages can be saved to the wiki.")
        title = title_override or summarize_text(message.content) or "Saved Query"
        result = self.file_store.save_query_page(title=title, body=message.content, categories=message.categories)
        self.file_store.resolve_links()
        self.file_store.generate_index()
        return SaveMessageResponse(slug=result.slug, path=result.path)

    def _session_for_question(self, question: str, session_id: str | None) -> ChatSessionItem:
        """Reuse an existing session or create a new one."""

        if session_id:
            existing = self.db.get_session(session_id)
            if existing:
                return existing
        title = question[:80].strip() or "New Chat"
        return self.db.create_session(title=title)

    def _select_pages(
        self,
        provider: LLMProvider,
        question: str,
        pages: list[PageItem],
    ) -> list[str]:
        """Ask the model which pages are most relevant for the question."""

        if not pages:
            return []
        try:
            payload = provider.generate_json(
                system_prompt=self._render_prompt("select_pages.md"),
                user_prompt=build_select_pages_prompt(question, pages),
            )
        except ProviderError:
            return fallback_select_pages(question, pages)
        selected = [str(value).strip() for value in payload.get("pages", []) if str(value).strip()]
        matches = [page.slug for page in pages if page.slug in selected][:5]
        return matches or fallback_select_pages(question, pages)

    def _page_context(self, slugs: list[str]) -> str:
        """Load full page bodies for a set of page slugs."""

        chunks: list[str] = []
        for slug in slugs:
            page = self.file_store.get_page(slug)
            if page and not page.orphaned:
                chunks.append(f"--- PAGE: {slug} ---\n{page.content}")
        return "\n\n".join(chunks)

    def _chat_history(self, session_id: str, limit: int = 6) -> str:
        """Load recent chat messages for short-term memory."""

        history = self.db.list_messages(session_id)[-limit:]
        return "\n".join(f"{item.role}: {item.content}" for item in history)

    def _provider(self) -> LLMProvider:
        """Build the provider using current settings."""

        return self.provider_factory.create(self.config_store.load())

    def _refresh_workspace(self) -> None:
        """Sync the file store with the configured workspace."""

        self.file_store.set_workspace(Path(self.config_store.load().workspace_path))

    def _render_prompt(self, task_prompt: str) -> str:
        """Join the global schema prompt and one task prompt."""

        schema = self.file_store.prompt_text("schema.md")
        task = self.file_store.prompt_text(task_prompt)
        return f"{schema}\n\n{task}"


def build_select_pages_prompt(question: str, pages: list[PageItem]) -> str:
    """Render the page-selection user prompt."""

    listing = "\n".join(
        f"- slug: {page.slug} | title: {page.title} | summary: {page.summary}"
        for page in pages
    )
    return f"QUESTION: {question}\n\nCANDIDATE PAGES:\n{listing}"


def build_answer_prompt(
    question: str,
    categories: list[str],
    page_context: str,
    history: str,
) -> str:
    """Render the answer-generation user prompt."""

    joined_categories = ", ".join(categories) if categories else "all"
    safe_history = history or "(empty)"
    safe_pages = page_context or "(no wiki pages selected)"
    return (
        f"QUESTION: {question}\n"
        f"CATEGORY FILTER: {joined_categories}\n\n"
        f"RECENT HISTORY:\n{safe_history}\n\n"
        f"RELEVANT PAGES:\n{safe_pages}"
    )


def fallback_select_pages(question: str, pages: list[PageItem], limit: int = 5) -> list[str]:
    """Pick candidate pages with a simple keyword-overlap heuristic."""

    tokens = question_tokens(question)
    scored = [(page.slug, score_page(page, tokens)) for page in pages]
    ranked = [slug for slug, score in sorted(scored, key=lambda item: item[1], reverse=True) if score > 0]
    return ranked[:limit] or [page.slug for page in pages[:limit]]


def score_page(page: PageItem, tokens: set[str]) -> int:
    """Score one page against question tokens."""

    haystack = f"{page.slug} {page.title} {page.summary}".lower()
    return sum(3 if token in page.title.lower() else 1 for token in tokens if token in haystack)


def question_tokens(question: str) -> set[str]:
    """Extract compact search tokens from the question text."""

    return {token for token in re.findall(r"[a-zA-Z0-9\u4e00-\u9fff_-]+", question.lower()) if len(token) > 1}
