"""Unit tests for the YouTube video source with fake yt-dlp/transcript clients."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

import _bootstrap  # noqa: F401

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from cozyevents.errors import InvalidInput, Unsupported  # noqa: E402
from cozyevents.sources.youtube_video import YouTubeVideoSource  # noqa: E402

ENTRY = {
    "id": "abc123def45",
    "title": "测试视频",
    "uploader": "测试频道",
    "duration": 125,
    "url": "https://www.youtube.com/watch?v=abc123def45",
    "description": "视频简介",
}

DETAIL = {
    **ENTRY,
    "webpage_url": "https://www.youtube.com/watch?v=abc123def45",
    "upload_date": "20261128",
    "view_count": 100,
}


class FakeYDL:
    def __init__(self, options: dict) -> None:
        self.options = options

    def __enter__(self) -> FakeYDL:
        return self

    def __exit__(self, *args) -> None:
        return None

    def extract_info(self, target: str, download: bool = False) -> dict:
        if target.startswith("ytsearch"):
            return {"entries": [ENTRY]}
        return DETAIL


class FakeFetched:
    language_code = "zh-Hans"
    is_generated = False

    def to_raw_data(self) -> list[dict]:
        return [
            {"text": "第一句", "start": 0.0, "duration": 1.0},
            {"text": "第二句", "start": 1.0, "duration": 1.0},
        ]


class FakeTranscriptApi:
    def fetch(self, video_id: str, languages, preserve_formatting: bool = False):
        return FakeFetched()


class YouTubeVideoSourceTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.source = YouTubeVideoSource(
            allow_ytdlp=True,
            request_interval=0,
            ydl_factory=lambda options: FakeYDL(options),
            transcript_factory=FakeTranscriptApi,
        )

    async def test_search(self) -> None:
        results = await self.source.search("测试")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].id, "youtube:abc123def45")
        self.assertEqual(results[0].channel, "测试频道")
        self.assertEqual(results[0].duration, 125)

    async def test_detail(self) -> None:
        detail = await self.source.get_detail("youtube:abc123def45")
        self.assertEqual(detail.upload_date, "20261128")
        self.assertEqual(detail.view_count, 100)
        self.assertEqual(detail.source, "youtube")

    async def test_transcript(self) -> None:
        transcript = await self.source.get_transcript("youtube:abc123def45")
        self.assertEqual(transcript.language, "zh-Hans")
        self.assertEqual(len(transcript.segments), 2)
        self.assertIn("第一句", transcript.text)

    async def test_ytdlp_must_be_enabled(self) -> None:
        source = YouTubeVideoSource(allow_ytdlp=False, request_interval=0)
        with self.assertRaises(Unsupported):
            await source.search("测试")

    async def test_invalid_id(self) -> None:
        with self.assertRaises(InvalidInput):
            await self.source.get_detail("youtube:bad id")

    def test_parse_json3_subtitles(self) -> None:
        payload = {
            "events": [
                {
                    "tStartMs": 1000,
                    "dDurationMs": 500,
                    "segs": [{"utf8": "你好"}, {"utf8": "，世界"}],
                },
                {"tStartMs": 2000, "dDurationMs": 500, "segs": [{"utf8": ""}]},
            ]
        }
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "video.zh-Hans.json3"
            path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
            segments = YouTubeVideoSource._parse_json3(path)
        self.assertEqual(len(segments), 1)
        self.assertEqual(segments[0].start, 1.0)
        self.assertEqual(segments[0].text, "你好，世界")


if __name__ == "__main__":
    unittest.main()
