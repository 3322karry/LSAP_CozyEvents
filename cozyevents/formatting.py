"""Chat-friendly formatting for normalized media models."""

from __future__ import annotations

from .models import ChapterContent, NovelDetail, NovelSummary


def format_search_results(results: list[NovelSummary]) -> str:
    if not results:
        return "没有找到匹配的小说。可以把书放进本地书库后发送 /novel scan 重试。"
    lines = ["找到以下小说："]
    for index, item in enumerate(results, start=1):
        author = f" — {item.author}" if item.author else ""
        lines.append(f"{index}. {item.title}{author}\n   ID: {item.id}")
    lines.append("\n用 /novel info <ID> 查看目录，或 /novel read <ID> 开始阅读。")
    return "\n".join(lines)


def format_detail(detail: NovelDetail, max_chapters: int = 30) -> str:
    lines = [
        f"《{detail.title}》",
        f"作者：{detail.author or '未知'}",
        f"章节：{detail.chapter_count}",
        f"来源：{detail.source}",
        f"ID：{detail.id}",
    ]
    if detail.description:
        lines.append(f"简介：{detail.description}")
    if detail.chapters:
        lines.append("\n目录：")
        for chapter in detail.chapters[:max_chapters]:
            lines.append(f"  {chapter.index + 1}. {chapter.title}")
        if len(detail.chapters) > max_chapters:
            lines.append(f"  … 还有 {len(detail.chapters) - max_chapters} 章")
    lines.append("\n阅读：/novel read <ID> <章节序号>")
    return "\n".join(lines)


def build_chapter_messages(
    detail: NovelDetail,
    content: ChapterContent,
    *,
    mode: str,
    excerpt_chars: int,
    chunk_chars: int,
    max_chunks: int,
) -> list[str]:
    """Build one or more chat messages for a chapter."""
    header = (
        f"《{detail.title}》 第 {content.index + 1}/{detail.chapter_count} 章 · "
        f"{content.title}\n\n"
    )
    text = content.text.strip()
    if not text:
        return [header + "（本章为空）"]

    if mode == "full":
        chunks: list[str] = []
        for offset in range(0, len(text), chunk_chars):
            chunks.append(text[offset : offset + chunk_chars])
        chunks = chunks[:max_chunks]
        messages = [header + chunks[0]]
        messages.extend(chunks[1:])
        if len(text) > chunk_chars * max_chunks:
            messages[-1] += "\n\n…（本章较长，已截断；可调大 novel.max_full_chunks）"
        return messages

    if mode == "summary":
        limit = min(excerpt_chars, 600)
        return [
            header
            + text[:limit]
            + "\n\n…（摘要模式仅展示开头；看全文请用 /novel read <ID> <章节> full）"
        ]

    excerpt = text[:excerpt_chars]
    note = ""
    if len(text) > excerpt_chars:
        note = "\n\n…（节选已截断；看全文请用 /novel read <ID> <章节> full）"
    return [header + excerpt + note]
