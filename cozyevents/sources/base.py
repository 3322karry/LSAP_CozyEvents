"""Protocols implemented by media sources."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from ..models import ChapterContent, NovelDetail, NovelSummary


@runtime_checkable
class NovelSource(Protocol):
    """Minimal async contract for a novel source."""

    source_id: str
    display_name: str

    async def refresh(self) -> int:
        """Refresh any local index and return the number of known items."""
        ...

    async def search(self, query: str, limit: int = 10) -> list[NovelSummary]:
        """Search for novels."""
        ...

    async def get_detail(self, novel_id: str) -> NovelDetail:
        """Return metadata and a table of contents."""
        ...

    async def get_chapter(self, novel_id: str, chapter_index: int) -> ChapterContent:
        """Return one chapter's text."""
        ...
