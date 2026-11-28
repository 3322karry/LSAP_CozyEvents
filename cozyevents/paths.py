"""Path helpers compatible with the supported AstrBot versions."""

from __future__ import annotations

from pathlib import Path

try:  # AstrBot 4.29.x
    from astrbot.core.utils.astrbot_path import get_astrbot_data_path, get_astrbot_root
except ImportError:  # pragma: no cover - AstrBot 4.30+ moved the helpers
    from astrbot.api.util import get_astrbot_data_path, get_astrbot_root

from .constants import PLUGIN_ID


def get_plugin_data_dir() -> Path:
    """Return the plugin-scoped data directory."""
    return Path(get_astrbot_data_path()) / "plugin_data" / PLUGIN_ID


def get_default_library_dir() -> Path:
    """Return the default local novel library directory."""
    return get_plugin_data_dir() / "library"


def resolve_user_path(value: str) -> Path:
    """Resolve an absolute path or a path relative to the AstrBot root."""
    path = Path(value).expanduser()
    if path.is_absolute():
        return path.resolve()
    return (Path(get_astrbot_root()) / path).resolve()
