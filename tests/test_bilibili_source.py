"""Unit tests for Bilibili WBI signing and parsing with a fake HTTP client."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from typing import Any

import _bootstrap  # noqa: F401

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from cozyevents.sources.bilibili_video import (  # noqa: E402
    BilibiliVideoSource,
    _duration_seconds,
    _sign_params,
)


class FakeResponse:
    def __init__(self, payload: dict[str, Any], status_code: int = 200) -> None:
        self._payload = payload
        self.status_code = status_code

    def json(self) -> dict[str, Any]:
        return self._payload


class FakeClient:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *args) -> None:
        return None

    async def get(self, url: str, params: dict | None = None) -> FakeResponse:
        if "nav" in url:
            return FakeResponse(
                {
                    "code": -101,
                    "data": {
                        "wbi_img": {
                            "img_url": "https://i0.hdslb.com/bfs/wbi/7cd084941338484aae1ad9425b84077c.png",
                            "sub_url": "https://i0.hdslb.com/bfs/wbi/4932caff0ff746eab6f01bf08b70ac45.png",
                        }
                    },
                }
            )
        if "search/type" in url:
            return FakeResponse(
                {
                    "code": 0,
                    "data": {
                        "result": [
                            {
                                "bvid": "BV1pMJv6WEmr",
                                "title": '测试<em class="keyword">视频</em>',
                                "author": "测试UP",
                                "duration": "9:51",
                                "pic": "//i0.hdslb.com/test.jpg",
                                "description": "简介",
                            }
                        ]
                    },
                }
            )
        if "view" in url:
            return FakeResponse(
                {
                    "code": 0,
                    "data": {
                        "title": "测试视频",
                        "owner": {"name": "测试UP"},
                        "duration": 591,
                        "desc": "简介",
                        "pic": "https://i0.hdslb.com/test.jpg",
                        "pubdate": 1700000000,
                        "stat": {"view": 123},
                        "pages": [{"cid": 456}],
                    },
                }
            )
        return FakeResponse({"code": 0, "data": {}})


class BilibiliSourceTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.source = BilibiliVideoSource(
            client_factory=FakeClient,
            request_interval=0,
        )

    def test_sign_params_shape(self) -> None:
        signed = _sign_params(
            {"bvid": "BV1pMJv6WEmr", "cid": 456},
            "7cd084941338484aae1ad9425b84077c",
            "4932caff0ff746eab6f01bf08b70ac45",
            wts=1700000000,
        )
        self.assertIn("wts=1700000000", signed)
        self.assertIn("w_rid=", signed)
        self.assertEqual(len(signed.split("w_rid=")[1]), 32)

    def test_duration_and_bvid(self) -> None:
        self.assertEqual(_duration_seconds("9:51"), 591)
        self.assertEqual(_duration_seconds("1:02:03"), 3723)
        self.assertEqual(
            BilibiliVideoSource._bvid("bilibili:BV1pMJv6WEmr"),
            "BV1pMJv6WEmr",
        )

    async def test_search(self) -> None:
        results = await self.source.search("AstrBot")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].id, "bilibili:BV1pMJv6WEmr")
        self.assertEqual(results[0].title, "测试视频")
        self.assertEqual(results[0].duration, 591)

    async def test_detail(self) -> None:
        detail = await self.source.get_detail("bilibili:BV1pMJv6WEmr")
        self.assertEqual(detail.title, "测试视频")
        self.assertEqual(detail.channel, "测试UP")
        self.assertEqual(detail.view_count, 123)


if __name__ == "__main__":
    unittest.main()
