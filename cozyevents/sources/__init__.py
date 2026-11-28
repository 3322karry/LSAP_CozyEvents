"""Media source implementations."""

from .base import NovelSource, VideoSource
from .local_novel import LocalNovelSource
from .pixiv_novel import PixivNovelSource
from .youtube_video import YouTubeVideoSource

__all__ = [
    "LocalNovelSource",
    "NovelSource",
    "PixivNovelSource",
    "VideoSource",
    "YouTubeVideoSource",
]
