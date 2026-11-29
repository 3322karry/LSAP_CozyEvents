"""SQLite persistence for the novel library and reading progress."""

from __future__ import annotations

import json
import re
import time
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import aiosqlite

from .models import (
    ActivityItem,
    ChapterRef,
    InterestItem,
    MemoryItem,
    NovelDetail,
    NovelSummary,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS novels (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    title TEXT NOT NULL,
    author TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '[]',
    url TEXT NOT NULL DEFAULT '',
    chapter_count INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chapters (
    novel_id TEXT NOT NULL,
    idx INTEGER NOT NULL,
    title TEXT NOT NULL,
    PRIMARY KEY (novel_id, idx)
);

CREATE TABLE IF NOT EXISTS reading_progress (
    user_id TEXT NOT NULL,
    novel_id TEXT NOT NULL,
    chapter_index INTEGER NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, novel_id)
);

CREATE TABLE IF NOT EXISTS interests (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    title TEXT NOT NULL,
    author TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '[]',
    url TEXT NOT NULL DEFAULT '',
    score REAL NOT NULL DEFAULT 1.0,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS source_cache (
    key TEXT PRIMARY KEY,
    payload TEXT NOT NULL,
    expires_at REAL NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS game_saves (
    user_id TEXT NOT NULL,
    game TEXT NOT NULL,
    state TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, game)
);

CREATE TABLE IF NOT EXISTS game_active (
    user_id TEXT PRIMARY KEY,
    game TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS bot_memories (
    id TEXT PRIMARY KEY,
    agent_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    content TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT '',
    importance INTEGER NOT NULL DEFAULT 3,
    created_at TEXT NOT NULL,
    last_used_at TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS ix_bot_memories_agent_created
    ON bot_memories (agent_id, created_at);

CREATE TABLE IF NOT EXISTS bot_activities (
    id TEXT PRIMARY KEY,
    agent_id TEXT NOT NULL,
    activity_type TEXT NOT NULL,
    ref_id TEXT NOT NULL DEFAULT '',
    title TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS ix_bot_activities_agent_created
    ON bot_activities (agent_id, created_at);
"""


class Storage:
    """Async SQLite store opened for the lifetime of the plugin instance."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._db: aiosqlite.Connection | None = None

    @property
    def db(self) -> aiosqlite.Connection:
        if self._db is None:
            raise RuntimeError("Storage is not initialized")
        return self._db

    async def initialize(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._db = await aiosqlite.connect(str(self.db_path))
        self._db.row_factory = aiosqlite.Row
        await self._db.executescript(SCHEMA)
        await self._db.commit()

    async def close(self) -> None:
        if self._db is not None:
            await self._db.close()
            self._db = None

    async def upsert_novel(self, detail: NovelDetail) -> None:
        now = datetime.now(timezone.utc).isoformat()
        await self.db.execute(
            """
            INSERT INTO novels
                (id, source, title, author, description, tags, url, chapter_count, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                source = excluded.source,
                title = excluded.title,
                author = excluded.author,
                description = excluded.description,
                tags = excluded.tags,
                url = excluded.url,
                chapter_count = excluded.chapter_count,
                updated_at = excluded.updated_at
            """,
            (
                detail.id,
                detail.source,
                detail.title,
                detail.author,
                detail.description,
                json.dumps(list(detail.tags), ensure_ascii=False),
                detail.url,
                detail.chapter_count,
                now,
            ),
        )
        await self.db.execute("DELETE FROM chapters WHERE novel_id = ?", (detail.id,))
        await self.db.executemany(
            "INSERT INTO chapters (novel_id, idx, title) VALUES (?, ?, ?)",
            [(detail.id, chapter.index, chapter.title) for chapter in detail.chapters],
        )
        await self.db.commit()

    async def list_novels(self, limit: int = 50) -> list[NovelSummary]:
        cursor = await self.db.execute(
            """
            SELECT id, source, title, author, description, tags, url, chapter_count
            FROM novels ORDER BY updated_at DESC LIMIT ?
            """,
            (limit,),
        )
        rows = await cursor.fetchall()
        return [self._summary_from_row(row) for row in rows]

    async def get_novel(self, novel_id: str) -> NovelDetail | None:
        cursor = await self.db.execute(
            """
            SELECT id, source, title, author, description, tags, url, chapter_count
            FROM novels WHERE id = ?
            """,
            (novel_id,),
        )
        row = await cursor.fetchone()
        if row is None:
            return None
        cursor = await self.db.execute(
            "SELECT idx, title FROM chapters WHERE novel_id = ? ORDER BY idx",
            (novel_id,),
        )
        chapters = [
            ChapterRef(index=chapter["idx"], title=chapter["title"])
            for chapter in await cursor.fetchall()
        ]
        return NovelDetail(
            id=row["id"],
            source=row["source"],
            title=row["title"],
            author=row["author"],
            description=row["description"],
            tags=tuple(json.loads(row["tags"] or "[]")),
            url=row["url"],
            chapter_count=row["chapter_count"],
            chapters=chapters,
        )

    async def save_progress(
        self, user_id: str, novel_id: str, chapter_index: int
    ) -> None:
        now = datetime.now(timezone.utc).isoformat()
        await self.db.execute(
            """
            INSERT INTO reading_progress (user_id, novel_id, chapter_index, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, novel_id) DO UPDATE SET
                chapter_index = excluded.chapter_index,
                updated_at = excluded.updated_at
            """,
            (user_id, novel_id, chapter_index, now),
        )
        await self.db.commit()

    async def get_progress(self, user_id: str, novel_id: str) -> int | None:
        cursor = await self.db.execute(
            "SELECT chapter_index FROM reading_progress WHERE user_id = ? AND novel_id = ?",
            (user_id, novel_id),
        )
        row = await cursor.fetchone()
        return int(row["chapter_index"]) if row else None

    async def get_last_progress(self, user_id: str) -> tuple[str, int] | None:
        cursor = await self.db.execute(
            """
            SELECT novel_id, chapter_index FROM reading_progress
            WHERE user_id = ? ORDER BY updated_at DESC LIMIT 1
            """,
            (user_id,),
        )
        row = await cursor.fetchone()
        return (str(row["novel_id"]), int(row["chapter_index"])) if row else None

    async def count_novels(self) -> int:
        cursor = await self.db.execute("SELECT COUNT(*) AS n FROM novels")
        row = await cursor.fetchone()
        return int(row["n"]) if row else 0

    async def replace_interests(self, source: str, items: list[InterestItem]) -> None:
        """Replace the interest profile for one source."""
        now = datetime.now(timezone.utc).isoformat()
        await self.db.execute("DELETE FROM interests WHERE source = ?", (source,))
        unique: dict[str, InterestItem] = {}
        for item in items:
            current = unique.get(item.novel.id)
            if current is None or item.score > current.score:
                unique[item.novel.id] = item
        await self.db.executemany(
            """
            INSERT INTO interests
                (id, source, title, author, tags, url, score, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    item.novel.id,
                    source,
                    item.novel.title,
                    item.novel.author,
                    json.dumps(list(item.novel.tags), ensure_ascii=False),
                    item.novel.url,
                    float(item.score),
                    now,
                )
                for item in unique.values()
            ],
        )
        await self.db.commit()

    async def list_interests(self, limit: int = 50) -> list[InterestItem]:
        cursor = await self.db.execute(
            """
            SELECT id, source, title, author, tags, url, score
            FROM interests ORDER BY score DESC, updated_at DESC LIMIT ?
            """,
            (limit,),
        )
        rows = await cursor.fetchall()
        return [
            InterestItem(
                novel=NovelSummary(
                    id=row["id"],
                    source=row["source"],
                    title=row["title"],
                    author=row["author"],
                    tags=tuple(json.loads(row["tags"] or "[]")),
                    url=row["url"],
                ),
                score=float(row["score"]),
            )
            for row in rows
        ]

    async def interest_tags(self, limit: int = 20) -> list[tuple[str, int]]:
        cursor = await self.db.execute("SELECT tags FROM interests")
        counter: Counter[str] = Counter()
        for row in await cursor.fetchall():
            for tag in json.loads(row["tags"] or "[]"):
                counter[str(tag)] += 1
        return counter.most_common(limit)

    async def count_interests(self) -> int:
        cursor = await self.db.execute("SELECT COUNT(*) AS n FROM interests")
        row = await cursor.fetchone()
        return int(row["n"]) if row else 0

    async def get_cache(self, key: str) -> Any | None:
        cursor = await self.db.execute(
            "SELECT payload, expires_at FROM source_cache WHERE key = ?", (key,)
        )
        row = await cursor.fetchone()
        if row is None:
            return None
        if float(row["expires_at"]) <= time.time():
            await self.db.execute("DELETE FROM source_cache WHERE key = ?", (key,))
            await self.db.commit()
            return None
        try:
            return json.loads(row["payload"])
        except json.JSONDecodeError:
            return None

    async def set_cache(self, key: str, payload: Any, ttl_seconds: int) -> None:
        now = datetime.now(timezone.utc).isoformat()
        await self.db.execute(
            """
            INSERT INTO source_cache (key, payload, expires_at, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                payload = excluded.payload,
                expires_at = excluded.expires_at,
                updated_at = excluded.updated_at
            """,
            (
                key,
                json.dumps(payload, ensure_ascii=False),
                time.time() + ttl_seconds,
                now,
            ),
        )
        await self.db.commit()

    async def save_game(self, user_id: str, game: str, state: dict[str, Any]) -> None:
        now = datetime.now(timezone.utc).isoformat()
        await self.db.execute(
            """
            INSERT INTO game_saves (user_id, game, state, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(user_id, game) DO UPDATE SET
                state = excluded.state,
                updated_at = excluded.updated_at
            """,
            (user_id, game, json.dumps(state, ensure_ascii=False), now),
        )
        await self.db.commit()

    async def load_game(self, user_id: str, game: str) -> dict[str, Any] | None:
        cursor = await self.db.execute(
            "SELECT state FROM game_saves WHERE user_id = ? AND game = ?",
            (user_id, game),
        )
        row = await cursor.fetchone()
        if row is None:
            return None
        try:
            state = json.loads(row["state"])
        except json.JSONDecodeError:
            return None
        return state if isinstance(state, dict) else None

    async def delete_game(self, user_id: str, game: str) -> None:
        await self.db.execute(
            "DELETE FROM game_saves WHERE user_id = ? AND game = ?", (user_id, game)
        )
        await self.db.commit()

    async def set_active_game(self, user_id: str, game: str) -> None:
        now = datetime.now(timezone.utc).isoformat()
        await self.db.execute(
            """
            INSERT INTO game_active (user_id, game, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                game = excluded.game,
                updated_at = excluded.updated_at
            """,
            (user_id, game, now),
        )
        await self.db.commit()

    async def get_active_game(self, user_id: str) -> str | None:
        cursor = await self.db.execute(
            "SELECT game FROM game_active WHERE user_id = ?", (user_id,)
        )
        row = await cursor.fetchone()
        return str(row["game"]) if row else None

    async def clear_active_game(self, user_id: str) -> None:
        await self.db.execute("DELETE FROM game_active WHERE user_id = ?", (user_id,))
        await self.db.commit()

    async def add_memory(
        self,
        agent_id: str,
        content: str,
        *,
        kind: str = "fact",
        source: str = "",
        importance: int = 3,
    ) -> MemoryItem:
        now = datetime.now(timezone.utc).isoformat()
        memory = MemoryItem(
            id=uuid.uuid4().hex,
            agent_id=agent_id,
            kind=kind,
            content=content.strip(),
            source=source,
            importance=max(1, min(int(importance), 5)),
            created_at=now,
        )
        await self.db.execute(
            """
            INSERT INTO bot_memories
                (id, agent_id, kind, content, source, importance, created_at, last_used_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, '')
            """,
            (
                memory.id,
                memory.agent_id,
                memory.kind,
                memory.content,
                memory.source,
                memory.importance,
                memory.created_at,
            ),
        )
        await self.db.commit()
        return memory

    async def list_memories(self, agent_id: str, limit: int = 20) -> list[MemoryItem]:
        cursor = await self.db.execute(
            """
            SELECT id, agent_id, kind, content, source, importance, created_at, last_used_at
            FROM bot_memories WHERE agent_id = ?
            ORDER BY created_at DESC LIMIT ?
            """,
            (agent_id, limit),
        )
        return [self._memory_from_row(row) for row in await cursor.fetchall()]

    async def search_memories(
        self, agent_id: str, query: str, limit: int = 6
    ) -> list[MemoryItem]:
        parts = [
            part
            for part in re.split(r"[\s,，。.!！?？、;；:：]+", query)
            if len(part) >= 2
        ]
        tokens: list[str] = []
        for part in parts:
            if len(part) <= 8:
                tokens.append(part)
            for size in (2, 3):
                for index in range(max(0, len(part) - size + 1)):
                    token = part[index : index + size]
                    if token not in tokens:
                        tokens.append(token)
        tokens = tokens[:12]
        if not tokens:
            return await self.list_memories(agent_id, limit)
        where = " OR ".join("content LIKE ?" for _ in tokens)
        params: list[Any] = [agent_id, *(f"%{token}%" for token in tokens)]
        cursor = await self.db.execute(
            f"""
            SELECT id, agent_id, kind, content, source, importance, created_at, last_used_at
            FROM bot_memories WHERE agent_id = ? AND ({where})
            ORDER BY importance DESC, created_at DESC LIMIT 50
            """,
            tuple(params),
        )
        scored: list[tuple[int, MemoryItem]] = []
        for row in await cursor.fetchall():
            item = self._memory_from_row(row)
            score = sum(1 for token in tokens if token in item.content)
            scored.append((score, item))
        scored.sort(
            key=lambda pair: (-pair[0], -pair[1].importance, pair[1].created_at)
        )
        return [item for _, item in scored[:limit]]

    async def touch_memories(self, memory_ids: list[str]) -> None:
        if not memory_ids:
            return
        now = datetime.now(timezone.utc).isoformat()
        await self.db.executemany(
            "UPDATE bot_memories SET last_used_at = ? WHERE id = ?",
            [(now, memory_id) for memory_id in memory_ids],
        )
        await self.db.commit()

    async def delete_memory(self, agent_id: str, memory_id: str) -> bool:
        cursor = await self.db.execute(
            "DELETE FROM bot_memories WHERE agent_id = ? AND id = ?",
            (agent_id, memory_id),
        )
        await self.db.commit()
        return cursor.rowcount > 0

    async def count_memories(self, agent_id: str) -> int:
        cursor = await self.db.execute(
            "SELECT COUNT(*) AS n FROM bot_memories WHERE agent_id = ?", (agent_id,)
        )
        row = await cursor.fetchone()
        return int(row["n"]) if row else 0

    async def add_activity(
        self,
        agent_id: str,
        activity_type: str,
        *,
        ref_id: str = "",
        title: str = "",
        summary: str = "",
    ) -> ActivityItem:
        now = datetime.now(timezone.utc).isoformat()
        activity = ActivityItem(
            id=uuid.uuid4().hex,
            agent_id=agent_id,
            activity_type=activity_type,
            ref_id=ref_id,
            title=title,
            summary=summary,
            created_at=now,
        )
        await self.db.execute(
            """
            INSERT INTO bot_activities
                (id, agent_id, activity_type, ref_id, title, summary, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                activity.id,
                activity.agent_id,
                activity.activity_type,
                activity.ref_id,
                activity.title,
                activity.summary,
                activity.created_at,
            ),
        )
        await self.db.commit()
        return activity

    async def recent_activities(
        self, agent_id: str, limit: int = 10
    ) -> list[ActivityItem]:
        cursor = await self.db.execute(
            """
            SELECT id, agent_id, activity_type, ref_id, title, summary, created_at
            FROM bot_activities WHERE agent_id = ?
            ORDER BY created_at DESC LIMIT ?
            """,
            (agent_id, limit),
        )
        return [self._activity_from_row(row) for row in await cursor.fetchall()]

    async def count_activities_today(self, agent_id: str) -> int:
        start = datetime.now(timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        cursor = await self.db.execute(
            """
            SELECT COUNT(*) AS n FROM bot_activities
            WHERE agent_id = ? AND created_at >= ?
            """,
            (agent_id, start.isoformat()),
        )
        row = await cursor.fetchone()
        return int(row["n"]) if row else 0

    @staticmethod
    def _memory_from_row(row: aiosqlite.Row) -> MemoryItem:
        return MemoryItem(
            id=row["id"],
            agent_id=row["agent_id"],
            kind=row["kind"],
            content=row["content"],
            source=row["source"],
            importance=int(row["importance"]),
            created_at=row["created_at"],
            last_used_at=row["last_used_at"],
        )

    @staticmethod
    def _activity_from_row(row: aiosqlite.Row) -> ActivityItem:
        return ActivityItem(
            id=row["id"],
            agent_id=row["agent_id"],
            activity_type=row["activity_type"],
            ref_id=row["ref_id"],
            title=row["title"],
            summary=row["summary"],
            created_at=row["created_at"],
        )

    @staticmethod
    def _summary_from_row(row: aiosqlite.Row) -> NovelSummary:
        return NovelSummary(
            id=row["id"],
            source=row["source"],
            title=row["title"],
            author=row["author"],
            description=row["description"],
            tags=tuple(json.loads(row["tags"] or "[]")),
            url=row["url"],
            chapter_count=row["chapter_count"],
        )
