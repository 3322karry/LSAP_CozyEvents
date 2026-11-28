"""Unit tests for SQLite storage."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from cozyevents.models import ChapterRef, NovelDetail  # noqa: E402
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
