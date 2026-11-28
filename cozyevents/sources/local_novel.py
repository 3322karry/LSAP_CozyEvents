"""Local TXT/Markdown novel source.

The source deliberately keeps the original files untouched. It only indexes
paths and parses text on demand, so the plugin never duplicates a user's
library or ships copyrighted content in the repository.
"""

from __future__ import annotations

import asyncio
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

try:
    from charset_normalizer import from_bytes
except ImportError:  # pragma: no cover - dependency is declared in requirements.txt
    from_bytes = None

from ..errors import NotFound, Unsupported
from ..models import ChapterContent, ChapterRef, NovelDetail, NovelSummary

SUPPORTED_EXTENSIONS = {".txt", ".md", ".markdown"}
MAX_CHAPTERS = 2000

_CHAPTER_PATTERNS = (
    re.compile(
        r"(?m)^\s*(?P<title>第[0-9零一二三四五六七八九十百千万两]+[章节回卷集部篇]"
        r"[^\n]{0,60})\s*$"
    ),
    re.compile(r"(?im)^\s*(?P<title>Chapter\s+[0-9IVXLC]+[^\n]{0,60})\s*$"),
    re.compile(r"(?m)^\s*#{1,3}\s+(?P<title>[^\n#]{1,80})\s*$"),
)
_AUTHOR_RE = re.compile(
    r"(?im)^\s*(?:作者|author)\s*[:：]\s*(?P<author>[^\n]{1,80})\s*$"
)


@dataclass(slots=True)
class _ParsedBook:
    mtime: float
    chapters: list[tuple[str, str]]
    author: str
    description: str


class LocalNovelSource:
    """Novel source backed by a user-configured directory."""

    source_id = "local"
    display_name = "本地书库"

    def __init__(self, roots: list[Path], max_chars: int = 6000) -> None:
        self.roots = [root.expanduser().resolve() for root in roots]
        self.max_chars = max(600, int(max_chars))
        self._index: dict[str, Path] = {}
        self._parsed: dict[str, _ParsedBook] = {}
        self._lock = asyncio.Lock()

    async def refresh(self) -> int:
        """Rebuild the in-memory path index."""
        async with self._lock:
            self._index = await asyncio.to_thread(self._scan)
            return len(self._index)

    @staticmethod
    def _make_id(path: Path) -> str:
        digest = hashlib.sha1(str(path).casefold().encode("utf-8")).hexdigest()[:12]
        return f"local:{digest}"

    def count(self) -> int:
        """Return how many files are currently indexed."""
        return len(self._index)

    def _scan(self) -> dict[str, Path]:
        index: dict[str, Path] = {}
        for root in self.roots:
            if not root.exists() or not root.is_dir():
                continue
            for path in root.rglob("*"):
                if (
                    not path.is_file()
                    or path.suffix.lower() not in SUPPORTED_EXTENSIONS
                ):
                    continue
                try:
                    resolved = path.resolve()
                except OSError:
                    continue
                if not any(resolved.is_relative_to(root) for root in self.roots):
                    continue
                index[self._make_id(resolved)] = resolved
        return index

    async def search(self, query: str, limit: int = 10) -> list[NovelSummary]:
        if not self._index:
            await self.refresh()
        needle = query.strip().casefold()
        results: list[NovelSummary] = []
        for novel_id, path in self._index.items():
            title = path.stem
            if needle and needle not in title.casefold():
                continue
            results.append(
                NovelSummary(
                    id=novel_id,
                    source=self.source_id,
                    title=title,
                    author="",
                    url=str(path),
                )
            )
            if len(results) >= limit:
                break
        results.sort(key=lambda item: item.title.casefold())
        return results

    async def get_detail(self, novel_id: str) -> NovelDetail:
        path = await self._path_for(novel_id)
        parsed = await self._parse(path)
        chapters = [
            ChapterRef(index=index, title=title)
            for index, (title, _) in enumerate(parsed.chapters)
        ]
        return NovelDetail(
            id=novel_id,
            source=self.source_id,
            title=path.stem,
            author=parsed.author,
            description=parsed.description,
            url=str(path),
            chapter_count=len(chapters),
            chapters=chapters,
        )

    async def get_chapter(self, novel_id: str, chapter_index: int) -> ChapterContent:
        path = await self._path_for(novel_id)
        parsed = await self._parse(path)
        if chapter_index < 0 or chapter_index >= len(parsed.chapters):
            raise NotFound(f"章节不存在：{chapter_index}")
        title, text = parsed.chapters[chapter_index]
        return ChapterContent(
            novel_id=novel_id,
            novel_title=path.stem,
            index=chapter_index,
            title=title,
            text=text,
            source=self.source_id,
            url=str(path),
        )

    async def _path_for(self, novel_id: str) -> Path:
        path = self._index.get(novel_id)
        if path is None:
            await self.refresh()
            path = self._index.get(novel_id)
        if path is None:
            raise NotFound(f"本地书库中找不到：{novel_id}")
        return path

    async def _parse(self, path: Path) -> _ParsedBook:
        try:
            mtime = path.stat().st_mtime
        except OSError as exc:
            raise NotFound(f"文件不可读：{path.name}") from exc
        cached = self._parsed.get(str(path))
        if cached is not None and cached.mtime == mtime:
            return cached
        parsed = await asyncio.to_thread(self._parse_sync, path, mtime)
        self._parsed[str(path)] = parsed
        return parsed

    def _parse_sync(self, path: Path, mtime: float) -> _ParsedBook:
        try:
            raw = path.read_bytes()
        except OSError as exc:
            raise NotFound(f"文件不可读：{path.name}") from exc
        text = self._decode(raw)
        text = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff").strip()
        if not text:
            raise Unsupported(f"文件为空：{path.name}")
        chapters = self._split_chapters(text)
        author_match = _AUTHOR_RE.search(text[:4000])
        author = author_match.group("author").strip() if author_match else ""
        return _ParsedBook(
            mtime=mtime,
            chapters=chapters,
            author=author,
            description=self._description(text, chapters),
        )

    @staticmethod
    def _decode(raw: bytes) -> str:
        if from_bytes is not None:
            best = from_bytes(raw).best()
            if best is not None:
                try:
                    return str(best)
                except (LookupError, UnicodeDecodeError):
                    pass
        for encoding in ("utf-8-sig", "utf-8", "gb18030", "big5"):
            try:
                return raw.decode(encoding)
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", errors="replace")

    def _split_chapters(self, text: str) -> list[tuple[str, str]]:
        for pattern_index, pattern in enumerate(_CHAPTER_PATTERNS):
            matches = list(pattern.finditer(text))
            if not matches:
                continue
            if pattern_index == 2 and len(matches) < 2:
                continue
            chapters = self._split_at_matches(text, matches)
            if chapters:
                return chapters[:MAX_CHAPTERS]
        return self._chunk_text(text)[:MAX_CHAPTERS]

    @staticmethod
    def _split_at_matches(
        text: str, matches: list[re.Match[str]]
    ) -> list[tuple[str, str]]:
        chapters: list[tuple[str, str]] = []
        prefix = text[: matches[0].start()].strip()
        if len(prefix) >= 30:
            chapters.append(("序章", prefix))
        for index, match in enumerate(matches):
            title = re.sub(r"\s+", " ", match.group("title")).strip(" #")
            start = match.end()
            end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
            body = text[start:end].strip()
            if body:
                chapters.append((title or f"第 {len(chapters) + 1} 章", body))
        return chapters

    def _chunk_text(self, text: str) -> list[tuple[str, str]]:
        if len(text) <= self.max_chars:
            return [("全文", text)]
        paragraphs = [
            part.strip() for part in re.split(r"\n\s*\n", text) if part.strip()
        ]
        chunks: list[str] = []
        buffer: list[str] = []
        size = 0
        for paragraph in paragraphs:
            while len(paragraph) > self.max_chars:
                if buffer:
                    chunks.append("\n\n".join(buffer))
                    buffer, size = [], 0
                chunks.append(paragraph[: self.max_chars])
                paragraph = paragraph[self.max_chars :]
            if size + len(paragraph) + 2 > self.max_chars and buffer:
                chunks.append("\n\n".join(buffer))
                buffer, size = [], 0
            buffer.append(paragraph)
            size += len(paragraph) + 2
        if buffer:
            chunks.append("\n\n".join(buffer))
        return [(f"第 {index + 1} 节", chunk) for index, chunk in enumerate(chunks)]

    @staticmethod
    def _description(text: str, chapters: list[tuple[str, str]]) -> str:
        for line in text.splitlines():
            candidate = line.strip()
            if not candidate or candidate.startswith("#"):
                continue
            if _AUTHOR_RE.match(candidate):
                continue
            if any(pattern.match(candidate) for pattern in _CHAPTER_PATTERNS):
                continue
            return candidate[:200]
        if chapters:
            return chapters[0][1].strip().splitlines()[0][:200]
        return ""
