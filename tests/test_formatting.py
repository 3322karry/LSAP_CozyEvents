"""Unit tests for chapter message formatting."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from cozyevents.formatting import build_chapter_messages  # noqa: E402
from cozyevents.models import ChapterContent, NovelDetail  # noqa: E402


def make_detail() -> NovelDetail:
    return NovelDetail(
        id="local:test",
        source="local",
        title="测试书",
        chapter_count=3,
    )


def make_chapter(text: str = "x" * 5000) -> ChapterContent:
    return ChapterContent(
        novel_id="local:test",
        novel_title="测试书",
        index=1,
        title="第二章",
        text=text,
        source="local",
    )


class FormattingTest(unittest.TestCase):
    def test_excerpt_is_truncated(self) -> None:
        messages = build_chapter_messages(
            make_detail(),
            make_chapter(),
            mode="excerpt",
            excerpt_chars=100,
            chunk_chars=1000,
            max_chunks=2,
        )
        self.assertEqual(len(messages), 1)
        self.assertIn("节选已截断", messages[0])

    def test_full_is_split(self) -> None:
        messages = build_chapter_messages(
            make_detail(),
            make_chapter(),
            mode="full",
            excerpt_chars=100,
            chunk_chars=1000,
            max_chunks=2,
        )
        self.assertEqual(len(messages), 2)
        self.assertIn("已截断", messages[-1])

    def test_short_chapter_is_not_truncated(self) -> None:
        messages = build_chapter_messages(
            make_detail(),
            make_chapter("短章节"),
            mode="excerpt",
            excerpt_chars=100,
            chunk_chars=1000,
            max_chunks=2,
        )
        self.assertEqual(len(messages), 1)
        self.assertNotIn("已截断", messages[0])


if __name__ == "__main__":
    unittest.main()
