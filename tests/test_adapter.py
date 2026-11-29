"""Unit tests for source ordering in MediaAdapter."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

import _bootstrap  # noqa: F401

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from cozyevents.adapter import MediaAdapter  # noqa: E402
from cozyevents.models import NovelSummary  # noqa: E402


class FakeNovelSource:
    def __init__(self, source_id: str, items: list[NovelSummary]) -> None:
        self.source_id = source_id
        self.display_name = source_id
        self._items = items

    async def search(self, query: str, limit: int = 10) -> list[NovelSummary]:
        return self._items[:limit]


class AdapterOrderingTest(unittest.IsolatedAsyncioTestCase):
    async def test_local_results_stay_first(self) -> None:
        local = FakeNovelSource(
            "local",
            [NovelSummary(id="local:1", source="local", title="星尘邮差")],
        )
        remote = FakeNovelSource(
            "pixiv",
            [NovelSummary(id="pixiv:1", source="pixiv", title="以太篇")],
        )
        adapter = MediaAdapter(None, [local, remote])  # type: ignore[arg-type]
        results = await adapter.search_novels("星")
        self.assertEqual([item.id for item in results], ["local:1", "pixiv:1"])


if __name__ == "__main__":
    unittest.main()
