"""MediaAdapter: the only layer the bot handlers talk to."""

from __future__ import annotations

import logging
from collections.abc import Iterable
from typing import Any

from .errors import NotFound, Unsupported
from .models import (
    ChapterContent,
    NovelDetail,
    NovelSummary,
    VideoDetail,
    VideoSummary,
    VideoTranscript,
)
from .storage import Storage

logger = logging.getLogger(__name__)


class MediaAdapter:
    """Register novel/video sources and persist library state."""

    def __init__(
        self,
        storage: Storage,
        novel_sources: Iterable[Any],
        video_sources: Iterable[Any] = (),
    ) -> None:
        self.storage = storage
        self.novel_sources: dict[str, Any] = {
            source.source_id: source for source in novel_sources
        }
        self.video_sources: dict[str, Any] = {
            source.source_id: source for source in video_sources
        }

    @property
    def sources(self) -> dict[str, Any]:
        return {**self.novel_sources, **self.video_sources}

    async def refresh(self) -> int:
        total = 0
        for source in self.novel_sources.values():
            refresher = getattr(source, "refresh", None)
            if not callable(refresher):
                continue
            try:
                total += await refresher()
            except Exception:  # noqa: BLE001 - one broken source must not block others
                logger.exception("Failed to refresh source %s", source.source_id)
        return total

    def novel_source_for(self, novel_id: str) -> Any | None:
        prefix, separator, _ = novel_id.partition(":")
        if separator and prefix in self.novel_sources:
            return self.novel_sources[prefix]
        if novel_id in self.novel_sources:
            return self.novel_sources[novel_id]
        return None

    async def search_novels(self, query: str, limit: int = 10) -> list[NovelSummary]:
        results: list[NovelSummary] = []
        seen: set[str] = set()
        for source in self.novel_sources.values():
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
        # Keep source order: local library first, then remote sources.
        return results[:limit]

    async def get_novel(self, novel_id: str) -> NovelDetail:
        source = self.novel_source_for(novel_id)
        if source is None:
            raise NotFound(f"未知小说源：{novel_id}")
        detail = await source.get_detail(novel_id)
        await self.storage.upsert_novel(detail)
        return detail

    async def get_chapter(self, novel_id: str, chapter_index: int) -> ChapterContent:
        source = self.novel_source_for(novel_id)
        if source is None:
            raise NotFound(f"未知小说源：{novel_id}")
        return await source.get_chapter(novel_id, chapter_index)

    def video_source_for(self, video_id: str) -> Any | None:
        prefix, separator, _ = video_id.partition(":")
        if separator and prefix in self.video_sources:
            return self.video_sources[prefix]
        if video_id in self.video_sources:
            return self.video_sources[video_id]
        return None

    async def search_videos(self, query: str, limit: int = 10) -> list[VideoSummary]:
        results: list[VideoSummary] = []
        seen: set[str] = set()
        for source in self.video_sources.values():
            try:
                found = await source.search(query, limit)
            except Exception:  # noqa: BLE001
                logger.exception("Video search failed in source %s", source.source_id)
                continue
            for item in found:
                if item.id in seen:
                    continue
                seen.add(item.id)
                results.append(item)
        results.sort(key=lambda item: item.title.casefold())
        return results[:limit]

    async def get_video(self, video_id: str) -> VideoDetail:
        source = self.video_source_for(video_id)
        if source is None:
            raise NotFound(f"未知视频源：{video_id}")
        return await source.get_detail(video_id)

    async def get_transcript(self, video_id: str) -> VideoTranscript:
        source = self.video_source_for(video_id)
        if source is None:
            raise NotFound(f"未知视频源：{video_id}")
        return await source.get_transcript(video_id)

    async def get_keyframes(self, video_id: str, count: int = 4) -> list[str]:
        source = self.video_source_for(video_id)
        if source is None:
            raise NotFound(f"未知视频源：{video_id}")
        extractor = getattr(source, "get_keyframes", None)
        if not callable(extractor):
            raise Unsupported(f"{source.display_name} 暂不支持关键帧。")
        return await extractor(video_id, count)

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
        """Return the sum of novel-source indexes without touching the DB."""
        total = 0
        for source in self.novel_sources.values():
            counter = getattr(source, "count", None)
            if callable(counter):
                total += int(counter())
        return total
