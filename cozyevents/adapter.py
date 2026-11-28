"""MediaAdapter: the only layer the bot handlers talk to."""

from __future__ import annotations

import logging
from collections.abc import Iterable

from .errors import NotFound, SourceUnavailable
from .models import ChapterContent, NovelDetail, NovelSummary
from .sources.base import NovelSource
from .storage import Storage

logger = logging.getLogger(__name__)


class MediaAdapter:
    """Register sources, select the right one, and persist library state."""

    def __init__(self, storage: Storage, sources: Iterable[NovelSource]) -> None:
        self.storage = storage
        self.sources: dict[str, NovelSource] = {
            source.source_id: source for source in sources
        }

    async def refresh(self) -> int:
        total = 0
        for source in self.sources.values():
            try:
                total += await source.refresh()
            except Exception:  # noqa: BLE001 - one broken source must not block others
                logger.exception("Failed to refresh source %s", source.source_id)
        return total

    def source_for(self, novel_id: str) -> NovelSource | None:
        prefix, separator, _ = novel_id.partition(":")
        if separator and prefix in self.sources:
            return self.sources[prefix]
        if novel_id in self.sources:
            return self.sources[novel_id]
        return None

    async def search_novels(self, query: str, limit: int = 10) -> list[NovelSummary]:
        results: list[NovelSummary] = []
        seen: set[str] = set()
        for source in self.sources.values():
            try:
                found = await source.search(query, limit)
            except Exception:  # noqa: BLE001
                logger.exception("Search failed in source %s", source.source_id)
                continue
            for item in found:
                if item.id in seen:
                    continue
                seen.add(item.id)
                results.append(item)
        results.sort(key=lambda item: item.title.casefold())
        return results[:limit]

    async def get_novel(self, novel_id: str) -> NovelDetail:
        source = self.source_for(novel_id)
        if source is None:
            raise NotFound(f"未知媒体源：{novel_id}")
        try:
            detail = await source.get_detail(novel_id)
        except Exception:
            raise
        await self.storage.upsert_novel(detail)
        return detail

    async def get_chapter(self, novel_id: str, chapter_index: int) -> ChapterContent:
        source = self.source_for(novel_id)
        if source is None:
            raise NotFound(f"未知媒体源：{novel_id}")
        return await source.get_chapter(novel_id, chapter_index)

    async def list_shelf(self, limit: int = 50) -> list[NovelSummary]:
        return await self.storage.list_novels(limit)

    async def save_progress(
        self, user_id: str, novel_id: str, chapter_index: int
    ) -> None:
        await self.storage.save_progress(user_id, novel_id, chapter_index)

    async def get_progress(self, user_id: str, novel_id: str) -> int | None:
        return await self.storage.get_progress(user_id, novel_id)

    async def get_last_progress(self, user_id: str) -> tuple[str, int] | None:
        return await self.storage.get_last_progress(user_id)

    async def count_known(self) -> int:
        return await self.storage.count_novels()

    def count_indexed(self) -> int:
        """Return the sum of source-level indexes without touching the DB."""
        total = 0
        for source in self.sources.values():
            counter = getattr(source, "count", None)
            if callable(counter):
                total += int(counter())
        return total

    def ensure_any_source(self) -> None:
        if not self.sources:
            raise SourceUnavailable("没有可用的媒体源")
