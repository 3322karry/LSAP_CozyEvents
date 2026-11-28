"""Chat-friendly formatting for normalized media models."""

from __future__ import annotations

from .models import (
    ChapterContent,
    NovelDetail,
    NovelSummary,
    VideoDetail,
    VideoSummary,
    VideoTranscript,
)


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


def format_video_results(results: list[VideoSummary]) -> str:
    if not results:
        return "没有找到视频。"
    lines = ["找到以下视频："]
    for index, item in enumerate(results, start=1):
        duration = _duration(item.duration)
        channel = f" — {item.channel}" if item.channel else ""
        suffix = f" [{duration}]" if duration else ""
        lines.append(f"{index}. {item.title}{channel}{suffix}\n   ID: {item.id}")
    lines.append("\n用 /video info <ID> 查看详情，或 /video watch <ID> 获取字幕摘要。")
    return "\n".join(lines)


def format_video_detail(detail: VideoDetail) -> str:
    lines = [
        f"《{detail.title}》",
        f"频道：{detail.channel or '未知'}",
        f"时长：{_duration(detail.duration) or '未知'}",
        f"来源：{detail.source}",
        f"ID：{detail.id}",
    ]
    if detail.upload_date:
        lines.append(f"上传：{detail.upload_date}")
    if detail.view_count:
        lines.append(f"播放：{detail.view_count}")
    if detail.description:
        lines.append(f"简介：{detail.description}")
    lines.append("\n字幕：/video watch <ID>")
    return "\n".join(lines)


def build_video_watch_text(
    detail: VideoDetail,
    transcript: VideoTranscript,
    *,
    max_chars: int = 2000,
    question: str = "",
) -> str:
    text = transcript.text.strip()
    lines = [
        f"《{detail.title}》",
        f"频道：{detail.channel or '未知'} | 时长：{_duration(detail.duration) or '未知'}",
        f"字幕：{transcript.language or 'unknown'}"
        f"{'（自动生成）' if transcript.is_generated else ''}",
    ]
    if question:
        lines.append(f"问题：{question}")
    if not text:
        lines.append("\n没有可用字幕。")
        return "\n".join(lines)
    excerpt = text[:max_chars]
    lines.append("\n字幕节选：")
    lines.append(excerpt)
    if len(text) > max_chars:
        lines.append(f"\n…（字幕共 {len(text)} 字符，已截断）")
    return "\n".join(lines)


def _duration(seconds: int) -> str:
    if seconds <= 0:
        return ""
    minutes, sec = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}:{minutes:02d}:{sec:02d}"
    return f"{minutes}:{sec:02d}"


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
