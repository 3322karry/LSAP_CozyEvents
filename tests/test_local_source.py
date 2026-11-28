"""Unit tests for the local TXT/Markdown novel source."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from cozyevents.errors import NotFound  # noqa: E402
from cozyevents.sources.local_novel import LocalNovelSource  # noqa: E402

SAMPLE = """作者：LampyStar

第一章 起点

星尘邮差在夜里出发，背上只有一盏小灯。

第二章 远行

他穿过没有名字的荒原，听见风在讲故事。

第三章 归途

天亮之前，他终于把最后一封信送到了。
"""


class LocalNovelSourceTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.book = self.root / "星尘邮差.txt"
        self.book.write_text(SAMPLE, encoding="utf-8")
        self.source = LocalNovelSource([self.root])
        await self.source.refresh()

    async def asyncTearDown(self) -> None:
        self.temp_dir.cleanup()

    async def test_search_finds_book(self) -> None:
        results = await self.source.search("星尘")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].title, "星尘邮差")
        self.assertEqual(results[0].source, "local")

    async def test_detail_and_chapters(self) -> None:
        results = await self.source.search("星尘")
        detail = await self.source.get_detail(results[0].id)
        self.assertEqual(detail.author, "LampyStar")
        self.assertEqual(detail.chapter_count, 3)
        self.assertEqual(detail.chapters[0].title, "第一章 起点")

        chapter = await self.source.get_chapter(detail.id, 1)
        self.assertEqual(chapter.title, "第二章 远行")
        self.assertIn("荒原", chapter.text)

    async def test_out_of_range_chapter(self) -> None:
        results = await self.source.search("星尘")
        with self.assertRaises(NotFound):
            await self.source.get_chapter(results[0].id, 99)

    async def test_gb18030_file(self) -> None:
        legacy = self.root / "旧编码.txt"
        legacy.write_bytes("第一章 旧时光\n\n这是旧编码的内容。".encode("gb18030"))
        source = LocalNovelSource([self.root])
        await source.refresh()
        results = await source.search("旧编码")
        self.assertEqual(len(results), 1)
        detail = await source.get_detail(results[0].id)
        self.assertGreaterEqual(detail.chapter_count, 1)
        chapter = await source.get_chapter(results[0].id, 0)
        self.assertIn("旧编码", chapter.text)

    async def test_markdown_headings(self) -> None:
        markdown = self.root / "md小说.md"
        markdown.write_text(
            "# 第一章 风\n\n风从北边来。\n\n# 第二章 海\n\n海没有说话。",
            encoding="utf-8",
        )
        source = LocalNovelSource([self.root])
        await source.refresh()
        results = await source.search("md小说")
        self.assertEqual(len(results), 1)
        detail = await source.get_detail(results[0].id)
        self.assertEqual(detail.chapter_count, 2)
        self.assertIn("风", detail.chapters[0].title)
