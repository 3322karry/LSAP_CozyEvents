"""Unit tests for SQLite storage."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from cozyevents.models import (  # noqa: E402
    ChapterRef,
    InterestItem,
    NovelDetail,
    NovelSummary,
)
from cozyevents.storage import Storage  # noqa: E402


class StorageTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.storage = Storage(Path(self.temp_dir.name) / "test.db")
        await self.storage.initialize()

    async def asyncTearDown(self) -> None:
        await self.storage.close()
        self.temp_dir.cleanup()

    async def test_upsert_and_read_novel(self) -> None:
        detail = NovelDetail(
            id="local:test",
            source="local",
            title="测试书",
            author="作者",
            description="简介",
            tags=("测试",),
            chapter_count=2,
            chapters=[ChapterRef(0, "第一章"), ChapterRef(1, "第二章")],
        )
        await self.storage.upsert_novel(detail)

        loaded = await self.storage.get_novel("local:test")
        self.assertIsNotNone(loaded)
        assert loaded is not None
        self.assertEqual(loaded.title, "测试书")
        self.assertEqual(loaded.chapters[1].title, "第二章")
        self.assertEqual(await self.storage.count_novels(), 1)

        shelf = await self.storage.list_novels()
        self.assertEqual(shelf[0].author, "作者")

    async def test_reading_progress(self) -> None:
        await self.storage.save_progress("user-1", "local:test", 1)
        self.assertEqual(await self.storage.get_progress("user-1", "local:test"), 1)
        last = await self.storage.get_last_progress("user-1")
        self.assertEqual(last, ("local:test", 1))

        await self.storage.save_progress("user-1", "local:test", 2)
        self.assertEqual(await self.storage.get_progress("user-1", "local:test"), 2)

    async def test_interest_profile(self) -> None:
        items = [
            InterestItem(
                novel=NovelSummary(
                    id="pixiv:1",
                    source="pixiv",
                    title="星海",
                    author="作者",
                    tags=("星海", "科幻"),
                ),
                score=2.0,
            ),
            InterestItem(
                novel=NovelSummary(
                    id="pixiv:2",
                    source="pixiv",
                    title="远行",
                    author="作者",
                    tags=("星海", "旅行"),
                ),
                score=1.5,
            ),
        ]
        await self.storage.replace_interests("pixiv", items)
        loaded = await self.storage.list_interests()
        self.assertEqual(len(loaded), 2)
        self.assertEqual(loaded[0].score, 2.0)
        self.assertEqual(await self.storage.count_interests(), 2)
        tags = await self.storage.interest_tags()
        self.assertEqual(tags[0], ("星海", 2))

    async def test_source_cache_roundtrip_and_expiry(self) -> None:
        await self.storage.set_cache("k", {"value": 1}, ttl_seconds=60)
        self.assertEqual(await self.storage.get_cache("k"), {"value": 1})
        await self.storage.set_cache("expired", {"value": 2}, ttl_seconds=-1)
        self.assertIsNone(await self.storage.get_cache("expired"))

    async def test_bot_memory_and_activity(self) -> None:
        memory = await self.storage.add_memory(
            "lsap_bot",
            "今天读完了《星尘邮差》第三章",
            kind="reading",
            source="local:test",
        )
        self.assertTrue(memory.id)
        self.assertEqual(await self.storage.count_memories("lsap_bot"), 1)
        found = await self.storage.search_memories("lsap_bot", "星尘邮差")
        self.assertEqual(len(found), 1)
        found = await self.storage.search_memories("lsap_bot", "你还记得星尘邮差吗？")
        self.assertEqual(len(found), 1)
        await self.storage.touch_memories([memory.id])
        self.assertTrue(await self.storage.delete_memory("lsap_bot", memory.id))
        self.assertEqual(await self.storage.count_memories("lsap_bot"), 0)

        activity = await self.storage.add_activity(
            "lsap_bot", "novel", ref_id="local:test", title="星尘邮差"
        )
        self.assertTrue(activity.id)
        self.assertEqual(await self.storage.count_activities_today("lsap_bot"), 1)
        recent = await self.storage.recent_activities("lsap_bot")
        self.assertEqual(recent[0].title, "星尘邮差")

    async def test_game_save_and_active(self) -> None:
        await self.storage.save_game("u", "wumpus", {"room": 3, "alive": True})
        self.assertEqual(
            await self.storage.load_game("u", "wumpus"),
            {"room": 3, "alive": True},
        )
        await self.storage.set_active_game("u", "wumpus")
        self.assertEqual(await self.storage.get_active_game("u"), "wumpus")
        await self.storage.clear_active_game("u")
        self.assertIsNone(await self.storage.get_active_game("u"))
