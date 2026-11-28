"""Normalized media models shared by every source adapter."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class NovelSummary:
    """A novel as returned by a search result."""

    id: str
    source: str
    title: str
    author: str = ""
    description: str = ""
    tags: tuple[str, ...] = ()
    url: str = ""
    chapter_count: int = 0


@dataclass(slots=True)
class ChapterRef:
    """A chapter reference without its full text."""

    index: int
    title: str


@dataclass(slots=True)
class NovelDetail:
    """A novel with its table of contents."""

    id: str
    source: str
    title: str
    author: str = ""
    description: str = ""
    tags: tuple[str, ...] = ()
    url: str = ""
    chapter_count: int = 0
    chapters: list[ChapterRef] = field(default_factory=list)


@dataclass(slots=True)
class ChapterContent:
    """A single chapter's text."""

    novel_id: str
    novel_title: str
    index: int
    title: str
    text: str
    source: str
    url: str = ""
