"""YouTube video source using yt-dlp and youtube-transcript-api.

The official YouTube Data API needs a project/quota approval; this adapter
therefore defaults to yt-dlp for search/metadata and uses the MIT-licensed
youtube-transcript-api for captions. Both are optional in the sense that the
plugin must be explicitly enabled by config.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..errors import InvalidInput, SourceUnavailable, Unsupported
from ..models import (
    TranscriptSegment,
    VideoDetail,
    VideoSummary,
    VideoTranscript,
)

logger = logging.getLogger(__name__)

YOUTUBE_URL = "https://www.youtube.com/watch?v={video_id}"
_VIDEO_ID_RE = re.compile(r"^[A-Za-z0-9_-]{6,}$")


def _default_ydl_factory(options: dict[str, Any]) -> Any:
    import yt_dlp

    return yt_dlp.YoutubeDL(options)


def _default_transcript_factory() -> Any:
    from youtube_transcript_api import YouTubeTranscriptApi

    return YouTubeTranscriptApi()


class YouTubeVideoSource:
    """yt-dlp-backed YouTube search/metadata plus transcript fetching."""

    source_id = "youtube"
    display_name = "YouTube"

    def __init__(
        self,
        *,
        languages: list[str] | None = None,
        allow_ytdlp: bool = True,
        request_interval: float = 1.0,
        ydl_factory: Callable[[dict[str, Any]], Any] | None = None,
        transcript_factory: Callable[[], Any] | None = None,
    ) -> None:
        self.languages = languages or ["zh-Hans", "zh", "en"]
        self.allow_ytdlp = allow_ytdlp
        self.request_interval = max(0.0, float(request_interval))
        self._ydl_factory = ydl_factory or _default_ydl_factory
        self._transcript_factory = transcript_factory or _default_transcript_factory
        self._request_lock = asyncio.Lock()
        self._last_request = 0.0

    async def search(self, query: str, limit: int = 10) -> list[VideoSummary]:
        if not self.allow_ytdlp:
            raise Unsupported("YouTube 官方 API 需要配额；请启用 youtube.allow_ytdlp。")
        query = query.strip()
        if not query:
            return []
        options = {
            "quiet": True,
            "no_warnings": True,
            "extract_flat": True,
            "skip_download": True,
            "playlistend": max(1, min(limit, 25)),
        }
        data = await self._extract(options, f"ytsearch{max(1, min(limit, 25))}:{query}")
        results: list[VideoSummary] = []
        for entry in data.get("entries") or []:
            if not isinstance(entry, dict):
                continue
            summary = self._summary(entry)
            if summary is not None:
                results.append(summary)
        return results[:limit]

    async def get_detail(self, video_id: str) -> VideoDetail:
        if not self.allow_ytdlp:
            raise Unsupported("YouTube 官方 API 需要配额；请启用 youtube.allow_ytdlp。")
        vid = self._video_id(video_id)
        options = {"quiet": True, "no_warnings": True, "skip_download": True}
        data = await self._extract(options, YOUTUBE_URL.format(video_id=vid))
        if not isinstance(data, dict):
            raise SourceUnavailable(f"YouTube 未返回视频信息：{vid}")
        return VideoDetail(
            id=f"youtube:{vid}",
            source=self.source_id,
            title=str(data.get("title") or "无标题"),
            channel=str(data.get("uploader") or data.get("channel") or ""),
            duration=int(data.get("duration") or 0),
            url=str(data.get("webpage_url") or YOUTUBE_URL.format(video_id=vid)),
            description=str(data.get("description") or "")[:1000],
            thumbnail=self._thumbnail(data),
            upload_date=str(data.get("upload_date") or ""),
            view_count=int(data.get("view_count") or 0),
        )

    async def get_transcript(self, video_id: str) -> VideoTranscript:
        vid = self._video_id(video_id)
        primary_error: Exception | None = None
        try:
            api = self._transcript_factory()
            fetched = await asyncio.to_thread(
                api.fetch,
                vid,
                languages=tuple(self.languages),
                preserve_formatting=False,
            )
            rows = fetched.to_raw_data() if hasattr(fetched, "to_raw_data") else []
            segments = [
                TranscriptSegment(
                    start=float(row.get("start") or 0),
                    duration=float(row.get("duration") or 0),
                    text=str(row.get("text") or "").strip(),
                )
                for row in rows
                if isinstance(row, dict)
            ]
            return VideoTranscript(
                video_id=f"youtube:{vid}",
                language=str(getattr(fetched, "language_code", "") or ""),
                is_generated=bool(getattr(fetched, "is_generated", False)),
                segments=segments,
            )
        except Exception as exc:  # noqa: BLE001 - fall back to yt-dlp subtitles
            primary_error = exc
            logger.info("youtube-transcript-api failed; trying yt-dlp: %s", exc)

        if not self.allow_ytdlp:
            message = (
                str(primary_error).splitlines()[0]
                if primary_error and str(primary_error)
                else "unknown"
            )
            raise Unsupported(f"YouTube 字幕不可用：{message}") from primary_error
        try:
            return await asyncio.to_thread(self._transcript_via_ytdlp, vid)
        except Exception as exc:  # noqa: BLE001
            message = str(exc).splitlines()[0] if str(exc) else type(exc).__name__
            raise Unsupported(f"YouTube 字幕不可用：{message}") from exc

    def _transcript_via_ytdlp(self, vid: str) -> VideoTranscript:
        with tempfile.TemporaryDirectory(prefix="cozy-youtube-") as temp_dir:
            options = {
                "quiet": True,
                "no_warnings": True,
                "skip_download": True,
                "writesubtitles": True,
                "writeautomaticsub": True,
                "subtitleslangs": list(self.languages),
                "subtitlesformat": "json3",
                "outtmpl": str(Path(temp_dir) / "%(id)s.%(ext)s"),
            }
            try:
                with self._ydl_factory(options) as ydl:
                    ydl.extract_info(YOUTUBE_URL.format(video_id=vid), download=True)
            except Exception as exc:  # noqa: BLE001
                raise SourceUnavailable(f"yt-dlp 字幕下载失败：{exc}") from exc

            subtitle_files = sorted(Path(temp_dir).glob("*.json3"))
            if not subtitle_files:
                raise Unsupported("yt-dlp 没有下载到可用字幕。")
            path = subtitle_files[0]
            language = path.name.split(".")[-2] if "." in path.name else ""
            segments = self._parse_json3(path)
            if not segments:
                raise Unsupported("字幕文件为空。")
            return VideoTranscript(
                video_id=f"youtube:{vid}",
                language=language,
                is_generated=False,
                segments=segments,
            )

    @staticmethod
    def _parse_json3(path: Path) -> list[TranscriptSegment]:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SourceUnavailable(f"字幕文件解析失败：{exc}") from exc
        segments: list[TranscriptSegment] = []
        for event in data.get("events") or []:
            if not isinstance(event, dict):
                continue
            segs = event.get("segs") or []
            text = "".join(
                str(segment.get("utf8") or "")
                for segment in segs
                if isinstance(segment, dict)
            ).strip()
            if not text:
                continue
            segments.append(
                TranscriptSegment(
                    start=float(event.get("tStartMs") or 0) / 1000.0,
                    duration=float(event.get("dDurationMs") or 0) / 1000.0,
                    text=text,
                )
            )
        return segments

    async def get_keyframes(
        self, video_id: str, count: int = 4, max_seconds: int = 180
    ) -> list[str]:
        """Download a short low-res segment and extract evenly spaced frames."""
        if not self.allow_ytdlp:
            raise Unsupported("关键帧需要 yt-dlp；请启用 youtube.allow_ytdlp。")
        vid = self._video_id(video_id)
        detail = await self.get_detail(video_id)
        duration = detail.duration or max_seconds
        end = max(5, min(int(max_seconds), int(duration)))
        count = max(1, min(int(count), 6))
        from ..paths import get_plugin_data_dir

        frames_dir = get_plugin_data_dir() / "frames" / f"youtube_{vid}"
        if frames_dir.exists():
            shutil.rmtree(frames_dir, ignore_errors=True)
        frames_dir.mkdir(parents=True, exist_ok=True)
        paths = await asyncio.to_thread(
            self._download_and_extract,
            vid,
            end,
            count,
            frames_dir,
        )
        return [str(path) for path in paths]

    def _download_and_extract(
        self, vid: str, end: int, count: int, frames_dir: Path
    ) -> list[Path]:
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise Unsupported("未找到 ffmpeg，无法抽取关键帧。")
        with tempfile.TemporaryDirectory(prefix="cozy-frames-") as temp_dir:
            options = {
                "quiet": True,
                "no_warnings": True,
                "format": "bv*[height<=480]+ba/b[height<=480]/b",
                "merge_output_format": "mp4",
                "outtmpl": str(Path(temp_dir) / "%(id)s.%(ext)s"),
                "download_ranges": lambda info, ydl: [
                    {"start_time": 0, "end_time": end}
                ],
            }
            try:
                with self._ydl_factory(options) as ydl:
                    ydl.extract_info(YOUTUBE_URL.format(video_id=vid), download=True)
            except Exception as exc:  # noqa: BLE001
                raise SourceUnavailable(f"视频片段下载失败：{exc}") from exc

            candidates = [
                path
                for path in Path(temp_dir).glob("*")
                if path.suffix.lower() in {".mp4", ".webm", ".mkv"}
            ]
            if not candidates:
                raise SourceUnavailable("yt-dlp 没有下载到视频文件。")
            video = max(candidates, key=lambda path: path.stat().st_size)
            times = [end * (index + 1) / (count + 1) for index in range(count)]
            paths: list[Path] = []
            for index, timestamp in enumerate(times):
                target = frames_dir / f"frame_{index + 1:02d}.jpg"
                command = [
                    ffmpeg,
                    "-hide_banner",
                    "-loglevel",
                    "error",
                    "-y",
                    "-ss",
                    f"{timestamp:.2f}",
                    "-i",
                    str(video),
                    "-frames:v",
                    "1",
                    "-q:v",
                    "2",
                    str(target),
                ]
                result = subprocess.run(
                    command,
                    capture_output=True,
                    text=True,
                    timeout=60,
                    check=False,
                )
                if result.returncode != 0 or not target.exists():
                    logger.warning(
                        "ffmpeg frame extraction failed at %.2fs: %s",
                        timestamp,
                        result.stderr[-300:],
                    )
                    continue
                paths.append(target)
            if not paths:
                raise SourceUnavailable("没有成功抽取任何关键帧。")
            return paths

    async def _extract(self, options: dict[str, Any], target: str) -> dict[str, Any]:
        async with self._request_lock:
            if self.request_interval > 0:
                loop = asyncio.get_running_loop()
                wait = self.request_interval - (loop.time() - self._last_request)
                if wait > 0:
                    await asyncio.sleep(wait)
            try:
                result = await asyncio.to_thread(self._extract_sync, options, target)
            finally:
                self._last_request = asyncio.get_running_loop().time()
        if not isinstance(result, dict):
            raise SourceUnavailable("yt-dlp 返回了非预期结果。")
        return result

    def _extract_sync(self, options: dict[str, Any], target: str) -> Any:
        try:
            with self._ydl_factory(options) as ydl:
                return ydl.extract_info(target, download=False)
        except Exception as exc:  # noqa: BLE001
            logger.warning("yt-dlp request failed: %s", exc)
            raise SourceUnavailable(f"YouTube 请求失败：{exc}") from exc

    def _summary(self, entry: dict[str, Any]) -> VideoSummary | None:
        vid = entry.get("id")
        if not vid:
            return None
        return VideoSummary(
            id=f"youtube:{vid}",
            source=self.source_id,
            title=str(entry.get("title") or "无标题"),
            channel=str(entry.get("uploader") or entry.get("channel") or ""),
            duration=int(entry.get("duration") or 0),
            url=str(entry.get("url") or YOUTUBE_URL.format(video_id=vid)),
            description=str(entry.get("description") or "")[:500],
            thumbnail=self._thumbnail(entry),
        )

    @staticmethod
    def _thumbnail(data: dict[str, Any]) -> str:
        if data.get("thumbnail"):
            return str(data["thumbnail"])
        thumbnails = data.get("thumbnails") or []
        if thumbnails and isinstance(thumbnails[-1], dict):
            return str(thumbnails[-1].get("url") or "")
        return ""

    @staticmethod
    def _video_id(video_id: str) -> str:
        raw = video_id.split(":", 1)[1] if video_id.startswith("youtube:") else video_id
        if not _VIDEO_ID_RE.fullmatch(raw):
            raise InvalidInput(f"YouTube 视频 ID 非法：{video_id}")
        return raw
