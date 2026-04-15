"""Small formatting helpers shared by the desktop frontend."""

from __future__ import annotations

from app.models.schemas import ChatMessageItem, PageDetail, TaskStatus


def split_categories(text: str) -> list[str]:
    """Split a free-form category string into distinct category values."""

    values = [part.strip() for chunk in text.splitlines() for part in chunk.split(",")]
    seen: dict[str, None] = {}
    for value in values:
        if value:
            seen.setdefault(value, None)
    return list(seen)


def render_messages(messages: list[ChatMessageItem]) -> str:
    """Render chat messages into readable plain text."""

    sections: list[str] = []
    for message in messages:
        header = f"[{message.role}] {message.created_at}"
        if message.pages_used:
            header += f" | pages: {', '.join(message.pages_used)}"
        sections.append(f"{header}\n{message.content}")
    return "\n\n".join(sections)


def render_page(page: PageDetail) -> str:
    """Render one wiki page into readable plain text."""

    lines = [
        f"标题       : {page.title}",
        f"类型       : {page.kind}",
        f"分类       : {', '.join(page.categories) or '-'}",
        f"来源       : {', '.join(page.sources) or '-'}",
        f"孤儿页面   : {'是' if page.orphaned else '否'}",
        "",
        page.content,
    ]
    return "\n".join(lines)


def render_task(task: TaskStatus) -> str:
    """Render the current task state into a short summary line."""

    percent = int(task.progress * 100)
    step = task.step or "等待中"
    return f"{task.kind} · {task.status} · {step} · {percent}%"
