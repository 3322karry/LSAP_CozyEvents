"""Pixiv novel source backed by pixivpy3's App API client.

Pixiv does not offer a public content API for third-party readers. This
adapter uses the unofficial App API through pixivpy3 and keeps the integration
behind the same NovelSource contract as the local library.
"""

from __future__ import annotations

import asyncio
import html
import logging
import re
from collections.abc import Callable
from dataclasses import asdict
from typing import Any

from ..errors import (
    AuthRequired,
    InvalidInput,
    NotFound,
    RateLimited,
    SourceUnavailable,
)
from ..models import (
    ChapterContent,
    ChapterRef,
    InterestItem,
    NovelDetail,
    NovelSummary,
)

logger = logging.getLogger(__name__)

PIXIV_URL = "https://www.pixiv.net/novel/show.php?id={novel_id}"
CACHE_TTL_SECONDS = 6 * 60 * 60
_BR_RE = re.compile(r"(?i)<br\s*/?>")
_TAG_RE = re.compile(r"<[^>]+>")
_ANNOUNCEMENT_KEYWORDS = (
    "小説企画",
    "投稿企画",
    "期間限定",
    "ブックサンタ",
    "エフェクト",
)


def _clean_text(value: Any, *, multiline: bool = False) -> str:
    text = str(value or "")
    if not text:
        return ""
    text = _BR_RE.sub("\n" if multiline else " ", text)
    text = _TAG_RE.sub("", text)
    text = html.unescape(text)
    if not multiline:
        text = re.sub(r"\s+", " ", text)
    return text.strip()


def _default_client_factory() -> Any:
    from pixivpy3 import AppPixivAPI

    return AppPixivAPI()


class PixivNovelSource:
    """Read-only Pixiv novel adapter.

    Novel bookmark/follow writes are deliberately not exposed yet: pixivpy3
    has no documented novel-bookmark write call, and the account is the user's
    responsibility. The capability flag stays in config for a later spike.
    """

    source_id = "pixiv"
    display_name = "Pixiv 小说"

    def __init__(
        self,
        refresh_token: str,
        *,
        user_id: str = "",
        request_interval: float = 1.0,
        allow_r18: bool = False,
        allow_r18g: bool = False,
        client_factory: Callable[[], Any] | None = None,
        cache: Any | None = None,
    ) -> None:
        self.refresh_token = (refresh_token or "").strip()
        self.user_id = str(user_id or "").strip()
        self.request_interval = max(0.0, float(request_interval))
        self.allow_r18 = allow_r18
        self.allow_r18g = allow_r18g
        self.cache = cache
        self._client_factory = client_factory or _default_client_factory
        self._client: Any | None = None
        self._login_lock = asyncio.Lock()
        self._request_lock = asyncio.Lock()
        self._last_request = 0.0

    @property
    def enabled(self) -> bool:
        return bool(self.refresh_token)

    async def refresh(self) -> int:
        if not self.refresh_token:
            return 0
        await self._ensure_client()
        return 0

    async def search(self, query: str, limit: int = 10) -> list[NovelSummary]:
        query = query.strip()
        if not query:
            return []
        cache_key = f"pixiv:search:{query.casefold()}"
        summaries = await self._cache_get_summaries(cache_key)
        if summaries is None:
            data = await self._call(
                "search_novel",
                query,
                search_target="keyword",
                sort="date_desc",
            )
            summaries = []
            for novel in data.get("novels") or []:
                summary = self._summary(novel)
                if summary is not None:
                    summaries.append(summary)
            await self._cache_set_summaries(cache_key, summaries)
        return [item for item in summaries if self._visible(item)][:limit]

    async def get_detail(self, novel_id: str) -> NovelDetail:
        numeric_id = self._numeric_id(novel_id)
        data = await self._call("novel_detail", numeric_id)
        novel = data.get("novel") or data
        summary = self._summary(novel)
        if summary is None or not self._visible(summary):
            raise NotFound(f"Pixiv 小说不存在或已被本地筛选规则隐藏：{novel_id}")
        return NovelDetail(
            id=summary.id,
            source=self.source_id,
            title=summary.title,
            author=summary.author,
            description=summary.description,
            tags=summary.tags,
            url=summary.url,
            chapter_count=1,
            chapters=[ChapterRef(index=0, title="正文")],
        )

    async def get_chapter(self, novel_id: str, chapter_index: int) -> ChapterContent:
        if chapter_index != 0:
            raise NotFound("Pixiv 小说只有一个正文章节。")
        detail = await self.get_detail(novel_id)
        numeric_id = self._numeric_id(novel_id)
        data = await self._call("novel_text", numeric_id)
        novel = data.get("novel") or data
        text = (
            data.get("novel_text")
            or data.get("text")
            or novel.get("text")
            or novel.get("novel_text")
            or ""
        )
        if not isinstance(text, str) or not text.strip():
            raise SourceUnavailable("Pixiv 未返回小说正文；可能需要登录或该作品受限。")
        text = _clean_text(text, multiline=True)
        title = _clean_text(data.get("title") or novel.get("title") or "正文")
        return ChapterContent(
            novel_id=f"pixiv:{numeric_id}",
            novel_title=detail.title or title,
            index=0,
            title="正文",
            text=text,
            source=self.source_id,
            url=PIXIV_URL.format(novel_id=numeric_id),
        )

    async def followed_novels(self, limit: int = 50) -> list[NovelSummary]:
        """Return novels followed by the bot account."""
        data = await self._call("novel_follow")
        results: list[NovelSummary] = []
        for novel in (data.get("novels") or [])[:limit]:
            summary = self._summary(novel)
            if summary is not None and self._visible(summary):
                results.append(summary)
        return results

    async def recommended_novels(self, limit: int = 50) -> list[NovelSummary]:
        """Return Pixiv recommendations, excluding official announcements."""
        data = await self._call("novel_recommended")
        results: list[NovelSummary] = []
        for novel in (data.get("novels") or [])[:limit]:
            summary = self._summary(novel)
            if summary is not None and self._visible(summary):
                results.append(summary)
        return results

    async def sync_interests(self, limit: int = 50) -> list[InterestItem]:
        """Build a read-only interest profile from bookmarks and follows.

        Bookmarks weigh more than follows. Write actions are intentionally not
        performed; the profile is a local recommendation signal only.
        """
        client = await self._ensure_client()
        user_id = self.user_id or str(getattr(client, "user_id", "") or "")
        if not user_id:
            raise AuthRequired("Pixiv 用户 ID 未解析；请检查 refresh_token。")

        scores: dict[str, InterestItem] = {}
        errors: list[Exception] = []

        try:
            data = await self._call("user_bookmarks_novel", user_id)
            for novel in (data.get("novels") or [])[:limit]:
                summary = self._summary(novel)
                if summary is not None and self._visible(summary):
                    scores[summary.id] = InterestItem(novel=summary, score=2.0)
        except Exception as exc:  # noqa: BLE001 - keep follows if bookmarks fail
            errors.append(exc)
            logger.warning("Pixiv bookmark sync failed: %s", exc)

        try:
            for summary in await self.followed_novels(limit):
                current = scores.get(summary.id)
                if current is None or current.score < 1.5:
                    scores[summary.id] = InterestItem(novel=summary, score=1.5)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
            logger.warning("Pixiv follow sync failed: %s", exc)

        try:
            for summary in await self.recommended_novels(limit):
                current = scores.get(summary.id)
                if current is None or current.score < 0.5:
                    scores[summary.id] = InterestItem(novel=summary, score=0.5)
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)
            logger.warning("Pixiv recommendation sync failed: %s", exc)

        if not scores and errors:
            raise errors[-1]
        return sorted(scores.values(), key=lambda item: item.score, reverse=True)

    async def _ensure_client(self) -> Any:
        if self._client is not None:
            return self._client
        if not self.refresh_token:
            raise AuthRequired("Pixiv refresh_token 未配置。")
        async with self._login_lock:
            if self._client is not None:
                return self._client
            client = self._client_factory()
            try:
                await asyncio.to_thread(client.auth, refresh_token=self.refresh_token)
            except Exception as exc:  # noqa: BLE001 - convert vendor errors
                logger.warning("Pixiv login failed: %s", exc)
                raise AuthRequired(
                    "Pixiv 登录失败；refresh_token 可能已失效。"
                ) from exc
            self._client = client
            if not self.user_id:
                self.user_id = str(getattr(client, "user_id", "") or "")
            rotated = str(getattr(client, "refresh_token", "") or "")
            if rotated:
                self.refresh_token = rotated
            logger.info(
                "Pixiv source authenticated as user %s", self.user_id or "unknown"
            )
            return client

    async def _call(self, method: str, *args: Any, **kwargs: Any) -> Any:
        client = await self._ensure_client()
        async with self._request_lock:
            if self.request_interval > 0:
                loop = asyncio.get_running_loop()
                wait = self.request_interval - (loop.time() - self._last_request)
                if wait > 0:
                    await asyncio.sleep(wait)
            try:
                return await asyncio.to_thread(getattr(client, method), *args, **kwargs)
            except Exception as exc:  # noqa: BLE001 - convert vendor errors
                raise self._map_error(exc) from exc
            finally:
                self._last_request = asyncio.get_running_loop().time()

    @staticmethod
    def _map_error(exc: Exception) -> Exception:
        text = str(exc).lower()
        if "auth" in text or "401" in text or "refresh_token" in text:
            return AuthRequired("Pixiv 登录状态失效，请更新 refresh_token。")
        if "429" in text or "rate" in text:
            return RateLimited("Pixiv 请求过于频繁，请稍后再试。")
        return SourceUnavailable(f"Pixiv 请求失败：{exc}")

    @staticmethod
    def _numeric_id(novel_id: str) -> str:
        raw = novel_id.split(":", 1)[1] if novel_id.startswith("pixiv:") else novel_id
        if not raw.isdigit():
            raise InvalidInput(f"Pixiv 小说 ID 必须是数字：{novel_id}")
        return raw

    def _summary(self, novel: dict[str, Any]) -> NovelSummary | None:
        novel_id = novel.get("id")
        if novel_id is None:
            return None
        try:
            restriction = int(novel.get("x_restrict", 0) or 0)
        except (TypeError, ValueError):
            restriction = 0
        if restriction not in {0, 1, 2}:
            restriction = 0
        user = novel.get("user") or {}
        tags = novel.get("tags") or []
        return NovelSummary(
            id=f"pixiv:{novel_id}",
            source="pixiv",
            title=_clean_text(novel.get("title") or "无标题"),
            author=_clean_text(user.get("name") or ""),
            description=_clean_text(novel.get("caption") or "")[:500],
            tags=tuple(
                _clean_text(tag.get("name"))
                for tag in tags
                if isinstance(tag, dict) and tag.get("name")
            ),
            url=PIXIV_URL.format(novel_id=novel_id),
            chapter_count=1,
            restriction=restriction,
        )

    def _visible(self, summary: NovelSummary) -> bool:
        """Apply local cache-side filters without another API request."""
        if summary.restriction == 1 and not self.allow_r18:
            return False
        if summary.restriction == 2 and not self.allow_r18g:
            return False
        author_key = summary.author.casefold()
        if "事務局" in summary.author or author_key in {"pixiv", "pixiv公式"}:
            return False
        return not any(keyword in summary.title for keyword in _ANNOUNCEMENT_KEYWORDS)

    async def _cache_get_summaries(self, key: str) -> list[NovelSummary] | None:
        if self.cache is None:
            return None
        getter = getattr(self.cache, "get_cache", None)
        if not callable(getter):
            return None
        try:
            payload = await getter(key)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Pixiv cache read failed: %s", exc)
            return None
        if not isinstance(payload, list):
            return None
        summaries: list[NovelSummary] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            data = dict(item)
            data["tags"] = tuple(data.get("tags") or [])
            try:
                summaries.append(NovelSummary(**data))
            except TypeError:
                continue
        return summaries

    async def _cache_set_summaries(
        self, key: str, summaries: list[NovelSummary]
    ) -> None:
        if self.cache is None:
            return
        setter = getattr(self.cache, "set_cache", None)
        if not callable(setter):
            return
        try:
            await setter(
                key,
                [asdict(summary) for summary in summaries],
                CACHE_TTL_SECONDS,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Pixiv cache write failed: %s", exc)
