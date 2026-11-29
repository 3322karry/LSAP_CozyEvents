"""Unit tests for the Pixiv novel adapter with a fake App API client."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import _bootstrap  # noqa: F401

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from cozyevents.errors import AuthRequired, InvalidInput  # noqa: E402
from cozyevents.sources.pixiv_novel import PixivNovelSource  # noqa: E402

NOVEL = {
    "id": 100,
    "title": "星海小说",
    "caption": "一个测试用的小说简介。<br />第二段。",
    "user": {"name": "Pixiv作者"},
    "tags": [{"name": "星海"}, {"name": "测试"}],
    "text_length": 120,
}

NOVEL2 = {
    "id": 101,
    "title": "跟随小说",
    "caption": "关注列表里的小说。",
    "user": {"name": "跟随作者"},
    "tags": [{"name": "跟随"}],
    "text_length": 80,
}

NOVEL3 = {
    "id": 102,
    "title": "推荐小说",
    "caption": "推荐列表里的小说。",
    "user": {"name": "推荐作者"},
    "tags": [{"name": "推荐"}],
    "text_length": 60,
}

OFFICIAL = {
    "id": 103,
    "title": "小説企画「测试」開催",
    "caption": "官方公告。",
    "user": {"name": "pixiv事務局"},
    "tags": [{"name": "公式企画"}],
    "text_length": 10,
}

R18 = {
    "id": 201,
    "title": "限制级小说",
    "caption": "R18 测试。",
    "user": {"name": "限制作者"},
    "tags": [{"name": "R18"}],
    "x_restrict": 1,
    "text_length": 50,
}

R18G = {
    "id": 202,
    "title": "更限制级小说",
    "caption": "R18G 测试。",
    "user": {"name": "限制作者"},
    "tags": [{"name": "R18G"}],
    "x_restrict": 2,
    "text_length": 50,
}


class FakeCache:
    def __init__(self) -> None:
        self.data: dict[str, object] = {}

    async def get_cache(self, key: str):
        return self.data.get(key)

    async def set_cache(self, key: str, payload, ttl_seconds: int) -> None:
        self.data[key] = payload


class FakePixivClient:
    user_id = 12345

    def __init__(self) -> None:
        self.auth_token = ""
        self.refresh_token = "rotated-token"
        self.search_calls = 0

    def auth(self, refresh_token: str | None = None, **kwargs) -> dict:
        self.auth_token = refresh_token or ""
        return {}

    def search_novel(self, word: str, **kwargs) -> dict:
        self.search_calls += 1
        return {"novels": [NOVEL, OFFICIAL, R18]}

    def novel_detail(self, novel_id: int | str) -> dict:
        return {"novel": NOVEL}

    def novel_text(self, novel_id: int | str) -> dict:
        return {"novel_text": "第一行<br />第二行", "title": NOVEL["title"]}

    def user_bookmarks_novel(self, user_id: int | str, **kwargs) -> dict:
        return {"novels": [NOVEL]}

    def novel_follow(self, **kwargs) -> dict:
        return {"novels": [NOVEL2, OFFICIAL]}

    def novel_recommended(self, **kwargs) -> dict:
        return {"novels": [NOVEL3, OFFICIAL]}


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

    async def test_refresh_token_rotation_is_captured(self) -> None:
        self.assertEqual(self.source.refresh_token, "rotated-token")

    async def test_search_and_normalize(self) -> None:
        results = await self.source.search("星海")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].id, "pixiv:100")
        self.assertEqual(results[0].source, "pixiv")
        self.assertEqual(results[0].author, "Pixiv作者")
        self.assertEqual(results[0].tags, ("星海", "测试"))
        self.assertIn("pixiv.net/novel", results[0].url)
        self.assertNotIn("<br", results[0].description)

    async def test_detail_and_chapter(self) -> None:
        detail = await self.source.get_detail("pixiv:100")
        self.assertEqual(detail.chapter_count, 1)
        self.assertEqual(detail.chapters[0].title, "正文")

        chapter = await self.source.get_chapter("pixiv:100", 0)
        self.assertEqual(chapter.text, "第一行\n第二行")
        self.assertEqual(chapter.source, "pixiv")

    async def test_interest_profile_combines_sources(self) -> None:
        results = await self.source.sync_interests()
        self.assertEqual(len(results), 3)
        self.assertEqual(results[0].novel.title, "星海小说")
        self.assertEqual(results[0].score, 2.0)
        self.assertEqual(results[1].novel.title, "跟随小说")
        self.assertEqual(results[1].score, 1.5)
        self.assertEqual(results[2].novel.title, "推荐小说")
        self.assertEqual(results[2].score, 0.5)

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

    async def test_r18_and_r18g_are_opt_in_via_local_cache(self) -> None:
        cache = FakeCache()
        fake = FakePixivClient()
        default_source = PixivNovelSource(
            "token",
            client_factory=lambda: fake,
            request_interval=0,
            cache=cache,
        )
        results = await default_source.search("星海")
        self.assertEqual([item.id for item in results], ["pixiv:100"])
        self.assertEqual(fake.search_calls, 1)

        r18_source = PixivNovelSource(
            "token",
            client_factory=lambda: fake,
            request_interval=0,
            allow_r18=True,
            cache=cache,
        )
        results = await r18_source.search("星海")
        self.assertEqual([item.id for item in results], ["pixiv:100", "pixiv:201"])
        self.assertEqual(fake.search_calls, 1)

        r18g_source = PixivNovelSource(
            "token",
            client_factory=lambda: fake,
            request_interval=0,
            allow_r18g=True,
            cache=cache,
        )
        r18g_summary = r18g_source._summary(R18G)
        self.assertIsNotNone(r18g_summary)
        assert r18g_summary is not None
        self.assertTrue(r18g_source._visible(r18g_summary))
        r18_summary = r18g_source._summary(R18)
        self.assertIsNotNone(r18_summary)
        assert r18_summary is not None
        self.assertFalse(r18g_source._visible(r18_summary))
