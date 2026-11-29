"""Normalized media models shared by every source adapter."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(slots=True)
class NovelSummary:
    """A novel as returned by a search result."""

    id: str
    source: str
    title: str
    author: str = ""
    description: str = ""
    tags: tuple[str, ...] = ()
    url: str = ""
    chapter_count: int = 0
    restriction: int = 0


@dataclass(slots=True)
class ChapterRef:
    """A chapter reference without its full text."""

    index: int
    title: str


@dataclass(slots=True)
class NovelDetail:
    """A novel with its table of contents."""

    id: str
    source: str
    title: str
    author: str = ""
    description: str = ""
    tags: tuple[str, ...] = ()
    url: str = ""
    chapter_count: int = 0
    chapters: list[ChapterRef] = field(default_factory=list)


@dataclass(slots=True)
class ChapterContent:
    """A single chapter's text."""

    novel_id: str
    novel_title: str
    index: int
    title: str
    text: str
    source: str
    url: str = ""


@dataclass(slots=True)
class InterestItem:
    """A novel in the bot's interest profile, with a source-specific weight."""

    novel: NovelSummary
    score: float = 1.0


@dataclass(slots=True)
class VideoSummary:
    """A video search result."""

    id: str
    source: str
    title: str
    channel: str = ""
    duration: int = 0
    url: str = ""
    description: str = ""
    thumbnail: str = ""


@dataclass(slots=True)
class VideoDetail:
    """Video metadata used before fetching a transcript."""

    id: str
    source: str
    title: str
    channel: str = ""
    duration: int = 0
    url: str = ""
    description: str = ""
    thumbnail: str = ""
    upload_date: str = ""
    view_count: int = 0


@dataclass(slots=True)
class TranscriptSegment:
    """One timed transcript segment."""

    start: float
    duration: float
    text: str


@dataclass(slots=True)
class VideoTranscript:
    """A normalized transcript for one video."""

    video_id: str
    language: str
    is_generated: bool
    segments: list[TranscriptSegment] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n".join(segment.text for segment in self.segments if segment.text)


@dataclass(slots=True)
class MemoryItem:
    """A bot-owned memory entry."""

    id: str
    agent_id: str
    kind: str
    content: str
    source: str = ""
    importance: int = 3
    created_at: str = ""
    last_used_at: str = ""


@dataclass(slots=True)
class ActivityItem:
    """A structured record of something the bot did."""

    id: str
    agent_id: str
    activity_type: str
    ref_id: str = ""
    title: str = ""
    summary: str = ""
    created_at: str = ""
