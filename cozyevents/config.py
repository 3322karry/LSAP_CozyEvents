"""Typed accessors for the AstrBot plugin configuration."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .paths import get_default_library_dir, get_plugin_data_dir, resolve_user_path


class CozyConfig:
    """Small wrapper around the plugin config dict.

    AstrBot hands the plugin an ``AstrBotConfig`` (a dict subclass). Keeping
    the accessors here avoids scattering string keys through the handlers.
    """

    def __init__(self, raw: Mapping[str, Any] | None) -> None:
        self.raw: Mapping[str, Any] = raw or {}

    def section(self, name: str) -> Mapping[str, Any]:
        value = self.raw.get(name, {})
        return value if isinstance(value, Mapping) else {}

    @property
    def enabled(self) -> bool:
        return bool(self.raw.get("enabled", True))

    @property
    def db_path(self) -> Path:
        return get_plugin_data_dir() / "cozyevents.db"

    @property
    def library_paths(self) -> list[Path]:
        novel = self.section("novel")
        values = novel.get("library_paths") or []
        if not isinstance(values, list):
            values = []
        paths: list[Path] = []
        for value in values:
            if not isinstance(value, str) or not value.strip():
                continue
            paths.append(resolve_user_path(value.strip()))
        if not paths:
            paths.append(get_default_library_dir().resolve())
        return paths

    @property
    def output_mode(self) -> str:
        value = str(self.section("novel").get("output_mode", "excerpt"))
        return value if value in {"excerpt", "full", "summary"} else "excerpt"

    @property
    def max_chapter_chars(self) -> int:
        return self._int("novel", "max_chapter_chars", 3000, minimum=200)

    @property
    def excerpt_chars(self) -> int:
        return self._int("novel", "excerpt_chars", 1200, minimum=100)

    @property
    def max_full_chunks(self) -> int:
        return self._int("novel", "max_full_chunks", 3, minimum=1)

    @property
    def pixiv_enabled(self) -> bool:
        return bool(self.section("pixiv").get("enable", False))

    @property
    def pixiv_refresh_token(self) -> str:
        return str(self.section("pixiv").get("refresh_token", "") or "")

    @property
    def pixiv_user_id(self) -> str:
        return str(self.section("pixiv").get("user_id", "") or "")

    @property
    def pixiv_request_interval(self) -> float:
        value = self.section("pixiv").get("request_interval", 1.0)
        try:
            return max(0.0, float(value))
        except (TypeError, ValueError):
            return 1.0

    @property
    def pixiv_interest_write(self) -> bool:
        return bool(self.section("pixiv").get("interest_write", False))

    @property
    def pixiv_allow_r18(self) -> bool:
        return bool(self.section("pixiv").get("allow_r18", False))

    @property
    def pixiv_allow_r18g(self) -> bool:
        return bool(self.section("pixiv").get("allow_r18g", False))

    @property
    def youtube_enabled(self) -> bool:
        return bool(self.section("youtube").get("enable", False))

    @property
    def youtube_allow_ytdlp(self) -> bool:
        return bool(self.section("youtube").get("allow_ytdlp", True))

    @property
    def youtube_languages(self) -> list[str]:
        values = self.section("youtube").get("languages") or ["zh-Hans", "zh", "en"]
        if not isinstance(values, list):
            return ["zh-Hans", "zh", "en"]
        return [str(value) for value in values if str(value).strip()]

    @property
    def youtube_request_interval(self) -> float:
        value = self.section("youtube").get("request_interval", 1.0)
        try:
            return max(0.0, float(value))
        except (TypeError, ValueError):
            return 1.0

    @property
    def bilibili_enabled(self) -> bool:
        return bool(self.section("bilibili").get("enable", False))

    @property
    def bilibili_sessdata(self) -> str:
        return str(self.section("bilibili").get("sessdata", "") or "")

    @property
    def bilibili_jct(self) -> str:
        return str(self.section("bilibili").get("bili_jct", "") or "")

    @property
    def bilibili_allow_download(self) -> bool:
        return bool(self.section("bilibili").get("allow_download", False))

    @property
    def bilibili_request_interval(self) -> float:
        value = self.section("bilibili").get("request_interval", 1.0)
        try:
            return max(0.0, float(value))
        except (TypeError, ValueError):
            return 1.0

    @property
    def agent_id(self) -> str:
        value = self.section("autonomy").get("agent_id", "lsap_bot")
        return str(value or "lsap_bot").strip() or "lsap_bot"

    @property
    def autonomy_mode(self) -> str:
        value = str(self.section("autonomy").get("mode", "passive"))
        return value if value in {"passive", "recommend", "scheduled"} else "passive"

    @property
    def autonomy_daily_limit(self) -> int:
        return self._int("autonomy", "daily_limit", 3, minimum=0)

    @property
    def autonomy_interval_minutes(self) -> int:
        return self._int("autonomy", "interval_minutes", 120, minimum=1)

    @property
    def autonomy_target_umo(self) -> str:
        return str(self.section("autonomy").get("target_umo", "") or "").strip()

    @property
    def autonomy_video_query(self) -> str:
        return str(self.section("autonomy").get("video_query", "AstrBot") or "AstrBot")

    @property
    def memory_inject_limit(self) -> int:
        return self._int("memory", "inject_limit", 6, minimum=1)

    @property
    def games_enabled(self) -> list[str]:
        values = self.section("games").get("enabled") or []
        if not isinstance(values, list):
            return []
        return [str(value) for value in values if str(value).strip()]

    def update_autonomy_target(self, umo: str) -> bool:
        """Persist the proactive-message target UMO."""
        autonomy = self.raw.get("autonomy")
        if not isinstance(autonomy, dict):
            return False
        autonomy["target_umo"] = umo.strip()
        save = getattr(self.raw, "save_config", None)
        if callable(save):
            save()
            return True
        return False

    def update_pixiv_refresh_token(self, token: str) -> bool:
        """Persist a Pixiv-rotated refresh token into the AstrBot config.

        Returns True when the config changed and was saved.
        """
        if not token:
            return False
        pixiv = self.raw.get("pixiv")
        if not isinstance(pixiv, dict):
            return False
        if pixiv.get("refresh_token") == token:
            return False
        pixiv["refresh_token"] = token
        save = getattr(self.raw, "save_config", None)
        if callable(save):
            save()
            return True
        return False

    def _int(self, section: str, key: str, default: int, *, minimum: int) -> int:
        value = self.section(section).get(key, default)
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            return default
        return max(parsed, minimum)
