"""Bilibili video source using the WBI-signed web API.

Bilibili does not provide a general public content API. This adapter signs
web endpoints locally (MIT code, no GPL library) and uses SESSDATA/bili_jct
cookies when the user supplies them. Public search/detail works without login;
subtitles depend on the video and account state.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import re
import shutil
import subprocess
import tempfile
import time
import urllib.parse
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

from ..errors import (
    AuthRequired,
    InvalidInput,
    RateLimited,
    SourceUnavailable,
    Unsupported,
)
from ..models import TranscriptSegment, VideoDetail, VideoSummary, VideoTranscript

logger = logging.getLogger(__name__)

BILIBILI_URL = "https://www.bilibili.com/video/{bvid}"
MIXIN_KEY_ENC_TAB = [
    46,
    47,
    18,
    2,
    53,
    8,
    23,
    32,
    15,
    50,
    10,
    31,
    58,
    3,
    45,
    35,
    27,
    43,
    5,
    49,
    33,
    9,
    42,
    19,
    29,
    28,
    14,
    39,
    12,
    38,
    41,
    13,
    37,
    48,
    7,
    16,
    24,
    55,
    40,
    61,
    26,
    17,
    0,
    1,
    60,
    51,
    30,
    4,
    22,
    25,
    54,
    21,
    56,
    59,
    6,
    63,
    57,
    62,
    11,
    36,
    20,
    34,
    44,
    52,
]
_BVID_RE = re.compile(r"^BV[0-9A-Za-z]{10}$")
_TAG_RE = re.compile(r"<[^>]+>")


def _clean_text(value: Any) -> str:
    return _TAG_RE.sub("", str(value or "")).replace("&amp;", "&").strip()


def _mixin_key(orig: str) -> str:
    return "".join(orig[index] for index in MIXIN_KEY_ENC_TAB)[:32]


def _sign_params(
    params: dict[str, Any],
    img_key: str,
    sub_key: str,
    *,
    wts: int | None = None,
) -> str:
    data = dict(params)
    data["wts"] = int(wts if wts is not None else time.time())
    ordered = dict(sorted(data.items()))
    ordered = {
        key: "".join(ch for ch in str(value) if ch not in "!'()*")
        for key, value in ordered.items()
    }
    query = urllib.parse.urlencode(ordered)
    w_rid = hashlib.md5(
        (query + _mixin_key(img_key + sub_key)).encode("utf-8")
    ).hexdigest()
    return f"{query}&w_rid={w_rid}"


def _duration_seconds(value: Any) -> int:
    if isinstance(value, (int, float)):
        return int(value)
    text = str(value or "").strip()
    if not text:
        return 0
    parts = text.split(":")
    try:
        numbers = [int(part) for part in parts]
    except ValueError:
        return 0
    if len(numbers) == 2:
        return numbers[0] * 60 + numbers[1]
    if len(numbers) == 3:
        return numbers[0] * 3600 + numbers[1] * 60 + numbers[2]
    return 0


class BilibiliVideoSource:
    """WBI-signed Bilibili search/metadata/subtitle adapter."""

    source_id = "bilibili"
    display_name = "Bilibili"

    def __init__(
        self,
        *,
        sessdata: str = "",
        bili_jct: str = "",
        request_interval: float = 1.0,
        client_factory: Callable[[], Any] | None = None,
    ) -> None:
        self.sessdata = (sessdata or "").strip()
        self.bili_jct = (bili_jct or "").strip()
        self.request_interval = max(0.0, float(request_interval))
        self._client_factory = client_factory or self._new_client
        self._wbi_keys: tuple[str, str] | None = None
        self._wbi_expires = 0.0
        self._lock = asyncio.Lock()
        self._last_request = 0.0

    def _new_client(self) -> httpx.AsyncClient:
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"
            ),
            "Referer": "https://www.bilibili.com/",
        }
        cookies = {}
        if self.sessdata:
            cookies["SESSDATA"] = self.sessdata
        if self.bili_jct:
            cookies["bili_jct"] = self.bili_jct
        return httpx.AsyncClient(
            headers=headers,
            cookies=cookies,
            timeout=30,
            follow_redirects=True,
            trust_env=True,
        )

    async def search(self, query: str, limit: int = 10) -> list[VideoSummary]:
        query = query.strip()
        if not query:
            return []
        async with self._client_factory() as client:
            img_key, sub_key = await self._ensure_wbi(client)
            signed = _sign_params(
                {
                    "search_type": "video",
                    "keyword": query,
                    "page": 1,
                    "page_size": max(1, min(limit, 20)),
                },
                img_key,
                sub_key,
            )
            data = await self._get_json(
                client,
                "https://api.bilibili.com/x/web-interface/wbi/search/type?" + signed,
            )
        results = (data.get("data") or {}).get("result") or []
        output: list[VideoSummary] = []
        for item in results[:limit]:
            if not isinstance(item, dict) or not item.get("bvid"):
                continue
            output.append(self._summary(item))
        return output

    async def get_detail(self, video_id: str) -> VideoDetail:
        bvid = self._bvid(video_id)
        async with self._client_factory() as client:
            data = await self._get_json(
                client,
                "https://api.bilibili.com/x/web-interface/view",
                params={"bvid": bvid},
            )
        video = data.get("data") or {}
        if not video:
            raise SourceUnavailable(f"Bilibili 未返回视频信息：{bvid}")
        return VideoDetail(
            id=f"bilibili:{bvid}",
            source=self.source_id,
            title=_clean_text(video.get("title") or "无标题"),
            channel=_clean_text((video.get("owner") or {}).get("name") or ""),
            duration=int(video.get("duration") or 0),
            url=BILIBILI_URL.format(bvid=bvid),
            description=_clean_text(video.get("desc") or "")[:1000],
            thumbnail=str(video.get("pic") or ""),
            upload_date=self._date(video.get("pubdate")),
            view_count=int((video.get("stat") or {}).get("view") or 0),
        )

    async def get_transcript(self, video_id: str) -> VideoTranscript:
        bvid = self._bvid(video_id)
        await self.get_detail(video_id)
        async with self._client_factory() as client:
            img_key, sub_key = await self._ensure_wbi(client)
            view = await self._get_json(
                client,
                "https://api.bilibili.com/x/web-interface/view",
                params={"bvid": bvid},
            )
            pages = (view.get("data") or {}).get("pages") or []
            cid = (pages[0] or {}).get("cid") if pages else None
            if not cid:
                raise Unsupported("Bilibili 视频没有可用分 P。")
            signed = _sign_params(
                {"bvid": bvid, "cid": cid},
                img_key,
                sub_key,
            )
            player = await self._get_json(
                client,
                "https://api.bilibili.com/x/player/wbi/v2?" + signed,
            )
            subtitles = ((player.get("data") or {}).get("subtitle") or {}).get(
                "subtitles"
            ) or []
            if not subtitles:
                raise Unsupported(
                    "Bilibili 没有可用字幕（可能需要登录、字幕未上传或 Cookie 已过期）。"
                )
            subtitle = self._pick_subtitle(subtitles)
            url = str(subtitle.get("subtitle_url") or "")
            if not url:
                raise Unsupported("Bilibili 字幕 URL 为空。")
            if url.startswith("//"):
                url = "https:" + url
            subtitle_data = await self._get_json(client, url, raw_url=True)
        body = subtitle_data.get("body") or []
        segments = [
            TranscriptSegment(
                start=float(item.get("from") or 0),
                duration=max(
                    0.0,
                    float(item.get("to") or 0) - float(item.get("from") or 0),
                ),
                text=str(item.get("content") or "").strip(),
            )
            for item in body
            if isinstance(item, dict) and item.get("content")
        ]
        return VideoTranscript(
            video_id=f"bilibili:{bvid}",
            language=str(subtitle.get("lan") or ""),
            is_generated=str(subtitle.get("lan") or "").startswith("ai-"),
            segments=segments,
        )

    async def get_keyframes(
        self, video_id: str, count: int = 4, max_seconds: int = 180
    ) -> list[str]:
        """Download a short low-res segment and extract evenly spaced frames."""
        bvid = self._bvid(video_id)
        detail = await self.get_detail(video_id)
        duration = detail.duration or max_seconds
        end = max(5, min(int(max_seconds), int(duration)))
        count = max(1, min(int(count), 6))
        from ..paths import get_plugin_data_dir

        frames_dir = get_plugin_data_dir() / "frames" / f"bilibili_{bvid}"
        if frames_dir.exists():
            shutil.rmtree(frames_dir, ignore_errors=True)
        frames_dir.mkdir(parents=True, exist_ok=True)
        paths = await asyncio.to_thread(
            self._download_and_extract, bvid, end, count, frames_dir
        )
        return [str(path) for path in paths]

    def _download_and_extract(
        self, bvid: str, end: int, count: int, frames_dir: Path
    ) -> list[Path]:
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise Unsupported("未找到 ffmpeg，无法抽取关键帧。")
        try:
            import yt_dlp
        except ImportError as exc:  # pragma: no cover
            raise Unsupported("关键帧需要 yt-dlp。") from exc
        with tempfile.TemporaryDirectory(prefix="cozy-bili-frames-") as temp_dir:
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
                with yt_dlp.YoutubeDL(options) as ydl:
                    ydl.extract_info(BILIBILI_URL.format(bvid=bvid), download=True)
            except Exception as exc:  # noqa: BLE001
                raise SourceUnavailable(f"Bilibili 视频片段下载失败：{exc}") from exc
            candidates = [
                path
                for path in Path(temp_dir).glob("*")
                if path.suffix.lower() in {".mp4", ".webm", ".mkv"}
            ]
            if not candidates:
                raise SourceUnavailable("yt-dlp 没有下载到 Bilibili 视频文件。")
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
                        "Bilibili frame extraction failed at %.2fs: %s",
                        timestamp,
                        result.stderr[-300:],
                    )
                    continue
                paths.append(target)
            if not paths:
                raise SourceUnavailable("没有成功抽取任何 Bilibili 关键帧。")
            return paths

    async def _ensure_wbi(self, client: Any) -> tuple[str, str]:
        if self._wbi_keys and self._wbi_expires > time.time():
            return self._wbi_keys
        data = await self._get_json(
            client,
            "https://api.bilibili.com/x/web-interface/nav",
            allow_auth_error=True,
        )
        wbi = (data.get("data") or {}).get("wbi_img") or {}
        img = str(wbi.get("img_url") or "").rsplit("/", 1)[-1].split(".")[0]
        sub = str(wbi.get("sub_url") or "").rsplit("/", 1)[-1].split(".")[0]
        if not img or not sub:
            raise SourceUnavailable("Bilibili 未返回 WBI 签名密钥。")
        async with self._lock:
            self._wbi_keys = (img, sub)
            self._wbi_expires = time.time() + 12 * 3600
        return self._wbi_keys

    async def _get_json(
        self,
        client: Any,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        raw_url: bool = False,
        allow_auth_error: bool = False,
    ) -> dict[str, Any]:
        async with self._lock:
            if self.request_interval > 0:
                loop = asyncio.get_running_loop()
                wait = self.request_interval - (loop.time() - self._last_request)
                if wait > 0:
                    await asyncio.sleep(wait)
            try:
                response = await client.get(url, params=params)
            except Exception as exc:  # noqa: BLE001
                raise SourceUnavailable(f"Bilibili 请求失败：{exc}") from exc
            finally:
                self._last_request = asyncio.get_running_loop().time()
        if response.status_code == 412:
            raise RateLimited("Bilibili 风控限制（412），请稍后再试。")
        if response.status_code >= 400:
            raise SourceUnavailable(f"Bilibili HTTP {response.status_code}")
        try:
            data = response.json()
        except ValueError as exc:
            raise SourceUnavailable("Bilibili 返回了非 JSON 数据。") from exc
        if raw_url:
            return data
        code = int(data.get("code") or 0)
        if code == 0 or (allow_auth_error and code == -101):
            return data
        if code in {-101, -400}:
            raise AuthRequired(f"Bilibili 登录/Cookie 无效（code {code}）。")
        if code in {-352, -412}:
            raise RateLimited(f"Bilibili 风控限制（code {code}）。")
        raise SourceUnavailable(f"Bilibili 接口错误 {code}: {data.get('message')}")

    def _summary(self, item: dict[str, Any]) -> VideoSummary:
        bvid = str(item.get("bvid") or "")
        pic = str(item.get("pic") or "")
        if pic.startswith("//"):
            pic = "https:" + pic
        return VideoSummary(
            id=f"bilibili:{bvid}",
            source=self.source_id,
            title=_clean_text(item.get("title") or "无标题"),
            channel=_clean_text(item.get("author") or ""),
            duration=_duration_seconds(item.get("duration")),
            url=BILIBILI_URL.format(bvid=bvid),
            description=_clean_text(item.get("description") or "")[:500],
            thumbnail=pic,
        )

    @staticmethod
    def _pick_subtitle(subtitles: list[dict[str, Any]]) -> dict[str, Any]:
        for item in subtitles:
            if str(item.get("lan") or "").startswith(("zh", "ai-zh")):
                return item
        return subtitles[0]

    @staticmethod
    def _bvid(video_id: str) -> str:
        raw = (
            video_id.split(":", 1)[1] if video_id.startswith("bilibili:") else video_id
        )
        if not _BVID_RE.fullmatch(raw):
            raise InvalidInput(f"Bilibili BV 号非法：{video_id}")
        return raw

    @staticmethod
    def _date(timestamp: Any) -> str:
        try:
            value = int(timestamp)
        except (TypeError, ValueError):
            return ""
        if value <= 0:
            return ""
        return datetime.fromtimestamp(value, timezone.utc).strftime("%Y%m%d")
