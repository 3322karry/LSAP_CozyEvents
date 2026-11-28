"""Unit tests for the Pixiv novel adapter with a fake App API client."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from cozyevents.errors import AuthRequired, InvalidInput  # noqa: E402
from cozyevents.sources.pixiv_novel import PixivNovelSource  # noqa: E402

NOVEL = {
    "id": 100,
    "title": "星海小说",
    "caption": "一个测试用的小说简介。",
    "user": {"name": "Pixiv作者"},
    "tags": [{"name": "星海"}, {"name": "测试"}],
    "text_length": 120,
}


class FakePixivClient:
    user_id = 12345

    def __init__(self) -> None:
        self.auth_token = ""

    def auth(self, refresh_token: str | None = None, **kwargs) -> dict:
        self.auth_token = refresh_token or ""
        return {}

    def search_novel(self, word: str, **kwargs) -> dict:
        return {"novels": [NOVEL]}

    def novel_detail(self, novel_id: int | str) -> dict:
        return {"novel": NOVEL}

    def novel_text(self, novel_id: int | str) -> dict:
        return {"novel_text": "第一行\n第二行", "title": NOVEL["title"]}

    def user_bookmarks_novel(self, user_id: int | str, **kwargs) -> dict:
        return {"novels": [NOVEL]}


class BrokenAuthClient(FakePixivClient):
    def auth(self, refresh_token: str | None = None, **kwargs) -> dict:
        raise RuntimeError("401 invalid refresh_token")


class PixivNovelSourceTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.fake = FakePixivClient()
        self.source = PixivNovelSource(
            "refresh-token",
            client_factory=lambda: self.fake,
            request_interval=0,
        )
        await self.source.refresh()

    async def test_search_and_normalize(self) -> None:
        results = await self.source.search("星海")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].id, "pixiv:100")
        self.assertEqual(results[0].source, "pixiv")
        self.assertEqual(results[0].author, "Pixiv作者")
        self.assertEqual(results[0].tags, ("星海", "测试"))
        self.assertIn("pixiv.net/novel", results[0].url)

    async def test_detail_and_chapter(self) -> None:
        detail = await self.source.get_detail("pixiv:100")
        self.assertEqual(detail.chapter_count, 1)
        self.assertEqual(detail.chapters[0].title, "正文")

        chapter = await self.source.get_chapter("pixiv:100", 0)
        self.assertEqual(chapter.text, "第一行\n第二行")
        self.assertEqual(chapter.source, "pixiv")

    async def test_bookmarks(self) -> None:
        results = await self.source.sync_interests()
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].title, "星海小说")

    async def test_missing_token_requires_auth(self) -> None:
        source = PixivNovelSource("", client_factory=FakePixivClient)
        with self.assertRaises(AuthRequired):
            await source.search("星海")

    async def test_bad_id_rejected(self) -> None:
        with self.assertRaises(InvalidInput):
            await self.source.get_detail("pixiv:not-a-number")

    async def test_auth_failure_maps_to_auth_required(self) -> None:
        source = PixivNovelSource(
            "expired", client_factory=BrokenAuthClient, request_interval=0
        )
        with self.assertRaises(AuthRequired):
            await source.search("星海")
