"""LSAP_CozyEvents — AstrBot 插件入口。

当前实现本地小说源的搜索、目录、章节阅读与进度；Pixiv、番茄、视频和游戏
按 `docs/IMPLEMENTATION.md` 分阶段接入。
"""

from __future__ import annotations

import asyncio
import contextlib
import random
from typing import Any

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, MessageChain, filter
from astrbot.api.provider import ProviderRequest
from astrbot.api.star import Context, Star
from astrbot.core.agent.message import TextPart

from .cozyevents.adapter import MediaAdapter
from .cozyevents.config import CozyConfig
from .cozyevents.constants import PLUGIN_ID, PLUGIN_VERSION
from .cozyevents.errors import CozyError, InvalidInput
from .cozyevents.formatting import (
    build_chapter_messages,
    build_video_watch_text,
    format_detail,
    format_search_results,
    format_video_detail,
    format_video_results,
)
from .cozyevents.games import GAMES
from .cozyevents.sources.bilibili_video import BilibiliVideoSource
from .cozyevents.sources.local_novel import LocalNovelSource
from .cozyevents.sources.pixiv_novel import PixivNovelSource
from .cozyevents.sources.youtube_video import YouTubeVideoSource
from .cozyevents.storage import Storage

OUTPUT_MODES = {"excerpt", "full", "summary"}

HELP_TEXT = f"""LSAP_CozyEvents v{PLUGIN_VERSION}

小说：
  /novel search <关键词>       搜索本地书库
  /novel info <ID>             查看目录
  /novel read <ID> [章节] [模式]  阅读章节（章节从 1 开始）
  /novel continue              继续上次阅读
  /novel shelf                 查看书架
  /novel scan                  重新扫描本地书库
  /novel interests             同步 Pixiv 收藏/关注，生成兴趣画像

视频：
  /video search <关键词>       搜索视频
  /video info <ID>             查看视频信息
  /video watch <ID> [问题]     获取字幕并讨论
  /video frames <ID> [数量]    抽取关键帧
  /video analyze <ID> [问题]   关键帧 + 字幕多模态分析

游戏：
  /game list                   游戏列表
  /game start <名称>           开始游戏
  /game status                 当前状态
  /game <动作>                 执行游戏动作
  /game quit                   退出当前游戏

Bot 自身：
  /memory list|search|add|forget  查看/添加/遗忘记忆
  /autonomy status|run         查看/手动触发自主活动

模式：excerpt（节选，默认）/ full（全文分段）/ summary（开头摘要）
状态：/cozyevents
"""


class CozyEventsPlugin(Star):
    """LSAP 系列的活动、阅读与娱乐插件。"""

    def __init__(self, context: Context, config: AstrBotConfig | None = None) -> None:
        super().__init__(context)
        self.config = CozyConfig(config)
        self.storage = Storage(self.config.db_path)
        self.local_source = LocalNovelSource(
            self.config.library_paths,
            max_chars=self.config.max_chapter_chars,
        )
        novel_sources = [self.local_source]
        self.pixiv_source: PixivNovelSource | None = None
        if self.config.pixiv_enabled:
            self.pixiv_source = PixivNovelSource(
                self.config.pixiv_refresh_token,
                user_id=self.config.pixiv_user_id,
                request_interval=self.config.pixiv_request_interval,
                allow_r18=self.config.pixiv_allow_r18,
                allow_r18g=self.config.pixiv_allow_r18g,
                cache=self.storage,
            )
            novel_sources.append(self.pixiv_source)
        video_sources = []
        self.youtube_source: YouTubeVideoSource | None = None
        if self.config.youtube_enabled:
            self.youtube_source = YouTubeVideoSource(
                languages=self.config.youtube_languages,
                allow_ytdlp=self.config.youtube_allow_ytdlp,
                request_interval=self.config.youtube_request_interval,
            )
            video_sources.append(self.youtube_source)
        self.bilibili_source: BilibiliVideoSource | None = None
        if self.config.bilibili_enabled:
            self.bilibili_source = BilibiliVideoSource(
                sessdata=self.config.bilibili_sessdata,
                bili_jct=self.config.bilibili_jct,
                request_interval=self.config.bilibili_request_interval,
            )
            video_sources.append(self.bilibili_source)
        self.adapter = MediaAdapter(self.storage, novel_sources, video_sources)
        self.games = {
            name: GAMES[name] for name in self.config.games_enabled if name in GAMES
        }
        self._autonomy_task: asyncio.Task[None] | None = None
        self._ready = False

    async def initialize(self) -> None:
        """打开数据库并扫描本地书库。"""
        if not self.config.enabled:
            logger.info("%s is disabled by config.", PLUGIN_ID)
            return
        for path in self.config.library_paths:
            path.mkdir(parents=True, exist_ok=True)
        await self.storage.initialize()
        count = await self.adapter.refresh()
        if (
            self.pixiv_source is not None
            and self.pixiv_source.enabled
            and self.config.update_pixiv_refresh_token(self.pixiv_source.refresh_token)
        ):
            logger.info("Pixiv refresh token rotated and saved to plugin config.")
        self._ready = True
        logger.info(
            "%s v%s initialized; local library indexed %s file(s).",
            PLUGIN_ID,
            PLUGIN_VERSION,
            count,
        )
        if self.config.autonomy_mode == "scheduled":
            self._autonomy_task = asyncio.create_task(self._autonomy_loop())

    async def terminate(self) -> None:
        """关闭数据库连接与自主任务。"""
        if self._autonomy_task is not None:
            self._autonomy_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._autonomy_task
            self._autonomy_task = None
        await self.storage.close()
        logger.info("%s terminated.", PLUGIN_ID)

    @filter.on_llm_request()
    async def inject_bot_memories(
        self, event: AstrMessageEvent, req: ProviderRequest
    ) -> None:
        """把 Bot 自己的相关记忆注入本轮上下文。"""
        if not self._ready:
            return
        prompt = str(getattr(req, "prompt", "") or "")
        memories = await self.storage.search_memories(
            self.config.agent_id, prompt, limit=self.config.memory_inject_limit
        )
        if not memories:
            memories = await self.storage.list_memories(
                self.config.agent_id, limit=min(3, self.config.memory_inject_limit)
            )
        if not memories:
            return
        lines = [
            "<bot_memory>",
            "以下是 bot 自己的经历记忆，可在回答时自然引用；不要机械复述：",
        ]
        for memory in memories:
            lines.append(f"- [{memory.kind}] {memory.content}")
        lines.append("</bot_memory>")
        parts = getattr(req, "extra_user_content_parts", None)
        if parts is None:
            req.extra_user_content_parts = []
            parts = req.extra_user_content_parts
        parts.append(TextPart(text="\n".join(lines)))
        await self.storage.touch_memories([memory.id for memory in memories])
        logger.debug("Injected %s bot memories into LLM request.", len(memories))

    @filter.command("cozyevents", alias={"cozy"})
    async def cozyevents(self, event: AstrMessageEvent):
        """查看插件状态与本地书库。"""
        if not self._ready:
            yield event.plain_result("LSAP_CozyEvents 未启用或尚未初始化。")
            return
        shelf = await self.adapter.list_shelf(limit=5)
        indexed = self.adapter.count_indexed()
        known = await self.adapter.count_known()
        interests = await self.storage.count_interests()
        memories = await self.storage.count_memories(self.config.agent_id)
        today = await self.storage.count_activities_today(self.config.agent_id)
        paths = "\n".join(f"- {path}" for path in self.config.library_paths)
        source_names = "、".join(
            source.display_name for source in self.adapter.sources.values()
        )
        yield event.plain_result(
            f"LSAP_CozyEvents v{PLUGIN_VERSION}\n"
            f"媒体源：{source_names}\n"
            f"本地书库文件：{indexed} 个\n"
            f"书架已记录：{known} 本\n"
            f"兴趣条目：{interests} 本\n"
            f"Bot 记忆：{memories} 条 | 今日活动：{today} 次\n"
            f"书架最近：{len(shelf)} 本\n"
            f"书库目录：\n{paths}\n\n"
            "发送 /novel 查看指令。"
        )

    @filter.command("novel", alias={"books"})
    async def novel(self, event: AstrMessageEvent):
        """本地小说搜索与阅读。"""
        if not self._ready:
            yield event.plain_result("LSAP_CozyEvents 未启用或尚未初始化。")
            return
        args = self._command_args(event, "novel")
        if not args or args[0].lower() in {"help", "?", "帮助"}:
            yield event.plain_result(HELP_TEXT)
            return
        action = args[0].lower()
        try:
            if action == "search":
                yield event.plain_result(await self._novel_search(args[1:]))
            elif action == "scan":
                count = await self.adapter.refresh()
                yield event.plain_result(f"本地书库已重新扫描：{count} 个文件。")
            elif action == "info":
                yield event.plain_result(await self._novel_info(args[1:]))
            elif action == "read":
                async for message in self._novel_read(event, args[1:]):
                    yield event.plain_result(message)
            elif action == "continue":
                async for message in self._novel_continue(event):
                    yield event.plain_result(message)
            elif action == "shelf":
                yield event.plain_result(await self._novel_shelf())
            elif action == "interests":
                yield event.plain_result(await self._novel_interests(args[1:]))
            else:
                yield event.plain_result(f"未知子指令：{action}\n\n{HELP_TEXT}")
        except CozyError as exc:
            yield event.plain_result(f"❌ {exc}")
        except Exception:  # noqa: BLE001 - keep the chat alive on source failures
            logger.exception("novel command failed")
            yield event.plain_result("❌ 处理失败，请查看 AstrBot 日志。")

    @filter.command("video", alias={"videos"})
    async def video(self, event: AstrMessageEvent):
        """YouTube 视频搜索、信息与字幕讨论。"""
        if not self._ready:
            yield event.plain_result("LSAP_CozyEvents 未启用或尚未初始化。")
            return
        if not self.adapter.video_sources:
            yield event.plain_result("没有启用的视频源；请先在插件配置中开启 YouTube。")
            return
        args = self._command_args(event, "video")
        if not args or args[0].lower() in {"help", "?", "帮助"}:
            yield event.plain_result(HELP_TEXT)
            return
        action = args[0].lower()
        try:
            if action == "search":
                yield event.plain_result(await self._video_search(args[1:]))
            elif action == "info":
                yield event.plain_result(await self._video_info(args[1:]))
            elif action == "watch":
                yield event.plain_result(await self._video_watch(args[1:]))
            elif action == "frames":
                text, paths = await self._video_frames(args[1:])
                yield event.plain_result(text)
                for path in paths:
                    yield event.image_result(path)
            elif action == "analyze":
                yield event.plain_result(await self._video_analyze(event, args[1:]))
            else:
                yield event.plain_result(f"未知子指令：{action}\n\n{HELP_TEXT}")
        except CozyError as exc:
            yield event.plain_result(f"❌ {exc}")
        except Exception:  # noqa: BLE001
            logger.exception("video command failed")
            yield event.plain_result("❌ 处理失败，请查看 AstrBot 日志。")

    @filter.command("memory", alias={"memories"})
    async def memory(self, event: AstrMessageEvent):
        """Bot 自身记忆：查看、搜索、添加、遗忘。"""
        if not self._ready:
            yield event.plain_result("LSAP_CozyEvents 未启用或尚未初始化。")
            return
        args = self._command_args(event, "memory")
        if not args or args[0].lower() in {"help", "?", "帮助"}:
            yield event.plain_result(self._memory_help())
            return
        action = args[0].lower()
        try:
            if action == "list":
                yield event.plain_result(await self._memory_list())
            elif action == "search":
                yield event.plain_result(await self._memory_search(args[1:]))
            elif action == "add":
                yield event.plain_result(await self._memory_add(args[1:]))
            elif action == "forget":
                yield event.plain_result(await self._memory_forget(args[1:]))
            else:
                yield event.plain_result(
                    f"未知子指令：{action}\n\n{self._memory_help()}"
                )
        except CozyError as exc:
            yield event.plain_result(f"❌ {exc}")
        except Exception:  # noqa: BLE001
            logger.exception("memory command failed")
            yield event.plain_result("❌ 处理失败，请查看 AstrBot 日志。")

    @filter.command("autonomy")
    async def autonomy(self, event: AstrMessageEvent):
        """Bot 自主活动状态与手动触发。"""
        if not self._ready:
            yield event.plain_result("LSAP_CozyEvents 未启用或尚未初始化。")
            return
        args = self._command_args(event, "autonomy")
        if not args or args[0].lower() in {"help", "?", "帮助"}:
            yield event.plain_result(self._autonomy_help())
            return
        action = args[0].lower()
        try:
            if action == "status":
                yield event.plain_result(await self._autonomy_status())
            elif action == "run":
                yield event.plain_result(await self._autonomy_cycle(force=True))
            elif action == "target":
                yield event.plain_result(await self._autonomy_target(args[1:]))
            else:
                yield event.plain_result(
                    f"未知子指令：{action}\n\n{self._autonomy_help()}"
                )
        except CozyError as exc:
            yield event.plain_result(f"❌ {exc}")
        except Exception:  # noqa: BLE001
            logger.exception("autonomy command failed")
            yield event.plain_result("❌ 处理失败，请查看 AstrBot 日志。")

    @filter.command("game", alias={"games"})
    async def game(self, event: AstrMessageEvent):
        """经典文字游戏。"""
        if not self._ready:
            yield event.plain_result("LSAP_CozyEvents 未启用或尚未初始化。")
            return
        args = self._command_args(event, "game")
        if not args or args[0].lower() in {"help", "?", "帮助"}:
            yield event.plain_result(self._game_help())
            return
        action = args[0].lower()
        user_id = self._user_id(event)
        try:
            if action == "list":
                yield event.plain_result(await self._game_list(user_id))
            elif action == "start":
                yield event.plain_result(await self._game_start(args[1:], user_id))
            elif action == "status":
                yield event.plain_result(await self._game_status(user_id))
            elif action == "quit":
                yield event.plain_result(await self._game_quit(user_id))
            else:
                yield event.plain_result(await self._game_action(args, user_id))
        except CozyError as exc:
            yield event.plain_result(f"❌ {exc}")
        except Exception:  # noqa: BLE001
            logger.exception("game command failed")
            yield event.plain_result("❌ 处理失败，请查看 AstrBot 日志。")

    @filter.llm_tool(name="game_action")
    async def game_action_tool(self, event: AstrMessageEvent, action: str):
        """对当前文字游戏执行一个动作。

        Args:
            action(string): 游戏动作，例如 move 3、shoot 5、next、look。
        """
        if not self.games:
            yield event.plain_result("没有启用的游戏。")
            return
        try:
            yield event.plain_result(
                await self._game_action(action.strip().split(), self._user_id(event))
            )
        except CozyError as exc:
            yield event.plain_result(f"❌ {exc}")

    @filter.llm_tool(name="game_start")
    async def game_start_tool(self, event: AstrMessageEvent, game: str):
        """开始一个文字游戏。

        Args:
            game(string): 游戏名，可选 wumpus、hammurabi、adventure。
        """
        try:
            yield event.plain_result(
                await self._game_start([game], self._user_id(event))
            )
        except CozyError as exc:
            yield event.plain_result(f"❌ {exc}")

    @filter.llm_tool(name="game_status")
    async def game_status_tool(self, event: AstrMessageEvent):
        """查看当前文字游戏状态。"""
        try:
            yield event.plain_result(await self._game_status(self._user_id(event)))
        except CozyError as exc:
            yield event.plain_result(f"❌ {exc}")

    @filter.llm_tool(name="game_quit")
    async def game_quit_tool(self, event: AstrMessageEvent):
        """退出当前文字游戏。"""
        try:
            yield event.plain_result(await self._game_quit(self._user_id(event)))
        except CozyError as exc:
            yield event.plain_result(f"❌ {exc}")

    @filter.llm_tool(name="memory_add")
    async def memory_add_tool(
        self,
        event: AstrMessageEvent,
        content: str,
        kind: str = "fact",
        importance: int = 3,
    ):
        """为 Bot 自己添加一条长期记忆。

        Args:
            content(string): 要记住的事情，例如“今天读完了《星尘邮差》第三章”。
            kind(string): 记忆类型，如 fact、reading、watch、game、preference。
            importance(number): 重要度 1-5，默认 3。
        """
        memory = await self.storage.add_memory(
            self.config.agent_id,
            content,
            kind=kind or "fact",
            source="tool",
            importance=max(1, min(int(importance), 5)),
        )
        yield event.plain_result(f"已记住（{memory.id}）：{memory.content}")

    @filter.llm_tool(name="memory_search")
    async def memory_search_tool(
        self, event: AstrMessageEvent, query: str, limit: int = 5
    ):
        """搜索 Bot 自己的长期记忆。

        Args:
            query(string): 搜索关键词。
            limit(number): 返回条数，1-10，默认 5。
        """
        memories = await self.storage.search_memories(
            self.config.agent_id, query, limit=max(1, min(int(limit), 10))
        )
        yield event.plain_result(self._format_memories(memories))

    @filter.llm_tool(name="memory_forget")
    async def memory_forget_tool(self, event: AstrMessageEvent, memory_id: str):
        """遗忘一条 Bot 记忆。

        Args:
            memory_id(string): 记忆 ID，来自 memory_search 或 memory_add。
        """
        deleted = await self.storage.delete_memory(self.config.agent_id, memory_id)
        yield event.plain_result("已遗忘。" if deleted else "没有找到这条记忆。")

    @filter.llm_tool(name="autonomy_status")
    async def autonomy_status_tool(self, event: AstrMessageEvent):
        """查看 Bot 自主活动状态。"""
        yield event.plain_result(await self._autonomy_status())

    @filter.llm_tool(name="autonomy_run")
    async def autonomy_run_tool(self, event: AstrMessageEvent):
        """立刻触发一次 Bot 自主活动。"""
        yield event.plain_result(await self._autonomy_cycle(force=True))

    @filter.llm_tool(name="novel_search")
    async def novel_search_tool(
        self, event: AstrMessageEvent, query: str, limit: int = 5
    ):
        """搜索本地小说库。

        Args:
            query(string): 搜索关键词，例如书名或作者。
            limit(number): 返回条数，1-10，默认 5。
        """
        if not self._ready:
            yield event.plain_result("本地书库尚未初始化。")
            return
        try:
            results = await self.adapter.search_novels(
                query, max(1, min(int(limit), 10))
            )
            yield event.plain_result(format_search_results(results))
        except CozyError as exc:
            yield event.plain_result(f"❌ {exc}")

    @filter.llm_tool(name="novel_read")
    async def novel_read_tool(
        self, event: AstrMessageEvent, novel_id: str, chapter: int = 1
    ):
        """读取本地小说的一个章节。

        Args:
            novel_id(string): 小说 ID，来自 novel_search 的结果。
            chapter(number): 章节序号，从 1 开始。
        """
        if not self._ready:
            yield event.plain_result("本地书库尚未初始化。")
            return
        try:
            detail = await self.adapter.get_novel(novel_id)
            index = max(1, int(chapter)) - 1
            if index >= detail.chapter_count:
                raise InvalidInput(
                    f"章节不存在：{chapter}，本书共 {detail.chapter_count} 章"
                )
            content = await self.adapter.get_chapter(novel_id, index)
            messages = build_chapter_messages(
                detail,
                content,
                mode="excerpt",
                excerpt_chars=self.config.excerpt_chars,
                chunk_chars=self.config.max_chapter_chars,
                max_chunks=1,
            )
            await self.adapter.save_progress(self._user_id(event), novel_id, index)
            yield event.plain_result(messages[0])
        except (CozyError, ValueError) as exc:
            yield event.plain_result(f"❌ {exc}")

    @filter.llm_tool(name="novel_interests")
    async def novel_interests_tool(self, event: AstrMessageEvent, limit: int = 20):
        """同步 Pixiv 兴趣画像并返回高频标签与书目。

        Args:
            limit(number): 返回/同步数量，1-100，默认 20。
        """
        try:
            yield event.plain_result(
                await self._novel_interests([str(max(1, min(int(limit), 100)))])
            )
        except (CozyError, ValueError) as exc:
            yield event.plain_result(f"❌ {exc}")

    @filter.llm_tool(name="video_search")
    async def video_search_tool(
        self, event: AstrMessageEvent, query: str, limit: int = 5
    ):
        """搜索 YouTube / Bilibili 视频。

        Args:
            query(string): 搜索关键词。
            limit(number): 返回条数，1-10，默认 5。
        """
        if not self.adapter.video_sources:
            yield event.plain_result("没有启用的视频源。")
            return
        try:
            results = await self.adapter.search_videos(
                query, max(1, min(int(limit), 10))
            )
            yield event.plain_result(format_video_results(results))
        except CozyError as exc:
            yield event.plain_result(f"❌ {exc}")

    @filter.llm_tool(name="video_watch")
    async def video_watch_tool(
        self,
        event: AstrMessageEvent,
        video_id: str,
        question: str = "",
    ):
        """获取 YouTube / Bilibili 视频信息与字幕节选，以便总结或回答用户问题。

        Args:
            video_id(string): 视频 ID，来自 video_search 的结果。
            question(string): 用户想了解的问题，可为空。
        """
        if not self.adapter.video_sources:
            yield event.plain_result("没有启用的视频源。")
            return
        try:
            detail = await self.adapter.get_video(video_id)
            transcript = await self.adapter.get_transcript(video_id)
            text = build_video_watch_text(
                detail,
                transcript,
                max_chars=self.config.excerpt_chars * 2,
                question=question.strip(),
            )
            yield event.plain_result(text)
        except (CozyError, ValueError) as exc:
            yield event.plain_result(f"❌ {exc}")

    @filter.llm_tool(name="video_frames")
    async def video_frames_tool(
        self, event: AstrMessageEvent, video_id: str, count: int = 4
    ):
        """抽取视频关键帧并发送图片。

        Args:
            video_id(string): 视频 ID，来自 video_search 的结果。
            count(number): 关键帧数量，1-6，默认 4。
        """
        try:
            text, paths = await self._video_frames(
                [video_id, str(max(1, min(int(count), 6)))]
            )
            yield event.plain_result(text)
            for path in paths:
                yield event.image_result(path)
        except (CozyError, ValueError) as exc:
            yield event.plain_result(f"❌ {exc}")

    @filter.llm_tool(name="video_analyze")
    async def video_analyze_tool(
        self,
        event: AstrMessageEvent,
        video_id: str,
        question: str = "",
    ):
        """结合关键帧与字幕进行多模态视频分析。

        Args:
            video_id(string): 视频 ID，来自 video_search 的结果。
            question(string): 想了解的问题，可为空。
        """
        try:
            args = [video_id]
            if question.strip():
                args.append(question.strip())
            yield event.plain_result(await self._video_analyze(event, args))
        except (CozyError, ValueError) as exc:
            yield event.plain_result(f"❌ {exc}")

    def _memory_help(self) -> str:
        return (
            "Bot 自身记忆：\n"
            "  /memory list                 最近记忆\n"
            "  /memory search <关键词>       搜索记忆\n"
            "  /memory add [类型] <内容>     添加记忆\n"
            "  /memory forget <ID>           遗忘记忆"
        )

    @staticmethod
    def _format_memories(memories: list[Any]) -> str:
        if not memories:
            return "没有找到记忆。"
        lines = ["Bot 记忆："]
        for memory in memories:
            lines.append(f"- [{memory.kind}] {memory.content}\n  ID: {memory.id}")
        return "\n".join(lines)

    async def _memory_list(self) -> str:
        memories = await self.storage.list_memories(self.config.agent_id, limit=20)
        return self._format_memories(memories)

    async def _memory_search(self, args: list[str]) -> str:
        query = " ".join(args).strip()
        if not query:
            raise InvalidInput("用法：/memory search <关键词>")
        memories = await self.storage.search_memories(
            self.config.agent_id, query, limit=10
        )
        return self._format_memories(memories)

    async def _memory_add(self, args: list[str]) -> str:
        if not args:
            raise InvalidInput("用法：/memory add [类型] <内容>")
        kinds = {"fact", "reading", "watch", "game", "preference", "todo", "rule"}
        kind = "fact"
        if args[0].lower() in kinds:
            kind = args[0].lower()
            args = args[1:]
        content = " ".join(args).strip()
        if not content:
            raise InvalidInput("记忆内容不能为空。")
        memory = await self.storage.add_memory(
            self.config.agent_id,
            content,
            kind=kind,
            source="command",
        )
        return f"已记住（{memory.id}）：{memory.content}"

    async def _memory_forget(self, args: list[str]) -> str:
        if not args:
            raise InvalidInput("用法：/memory forget <ID>")
        deleted = await self.storage.delete_memory(self.config.agent_id, args[0])
        return "已遗忘。" if deleted else "没有找到这条记忆。"

    def _autonomy_help(self) -> str:
        return (
            "Bot 自主活动：\n"
            "  /autonomy status       查看模式、今日活动与最近记忆\n"
            "  /autonomy run          立刻执行一次自主活动\n"
            "  /autonomy target [UMO] 查看/设置主动消息目标；clear 清除\n"
            "配置：autonomy.mode=scheduled 时后台按间隔运行。"
        )

    async def _autonomy_target(self, args: list[str]) -> str:
        if not args:
            target = self.config.autonomy_target_umo
            return f"当前目标会话：{target or '未配置（只记录记忆，不主动发送）'}"
        umo = " ".join(args).strip()
        if umo.lower() in {"clear", "off", "none"}:
            umo = ""
        if umo and umo.count(":") < 2:
            raise InvalidInput(
                "UMO 格式应为 webchat:FriendMessage:... 或平台对应的 unified_msg_origin。"
            )
        self.config.update_autonomy_target(umo)
        return (
            f"已设置目标会话：{umo}"
            if umo
            else "已清除目标会话；之后只记录记忆，不主动发送。"
        )

    async def _autonomy_status(self) -> str:
        activities = await self.storage.recent_activities(self.config.agent_id, limit=5)
        memories = await self.storage.count_memories(self.config.agent_id)
        today = await self.storage.count_activities_today(self.config.agent_id)
        lines = [
            f"模式：{self.config.autonomy_mode}",
            f"身份：{self.config.agent_id}",
            f"今日活动：{today}/{self.config.autonomy_daily_limit}",
            f"记忆条目：{memories}",
            f"目标会话：{self.config.autonomy_target_umo or '未配置（只记录不发送）'}",
        ]
        if activities:
            lines.append("\n最近活动：")
            for activity in activities:
                lines.append(
                    f"- {activity.activity_type} · {activity.title or activity.ref_id} "
                    f"({activity.created_at})"
                )
        return "\n".join(lines)

    async def _autonomy_loop(self) -> None:
        await asyncio.sleep(10)
        while self.config.autonomy_mode == "scheduled":
            try:
                await self._autonomy_cycle()
            except asyncio.CancelledError:
                raise
            except Exception:  # noqa: BLE001
                logger.exception("autonomy cycle failed")
            await asyncio.sleep(max(60, self.config.autonomy_interval_minutes * 60))

    async def _autonomy_cycle(self, force: bool = False) -> str:
        if not self._ready:
            return "插件尚未初始化。"
        today = await self.storage.count_activities_today(self.config.agent_id)
        if not force and today >= self.config.autonomy_daily_limit:
            return "今日自主活动已达上限。"
        index = today % 3
        try:
            if index == 0:
                return await self._autonomy_novel()
            if index == 1:
                return await self._autonomy_video()
            return await self._autonomy_game()
        except CozyError as exc:
            return f"自主活动失败：{exc}"

    async def _autonomy_novel(self) -> str:
        interests = await self.storage.list_interests(limit=5)
        novel_id = interests[0].novel.id if interests else ""
        if not novel_id:
            shelf = await self.adapter.list_shelf(limit=5)
            novel_id = shelf[0].id if shelf else ""
        if not novel_id:
            results = await self.adapter.search_novels("", limit=5)
            novel_id = results[0].id if results else ""
        if not novel_id:
            return "没有可读的小说。"
        detail = await self.adapter.get_novel(novel_id)
        progress = await self.storage.get_progress(self.config.agent_id, novel_id)
        index = 0 if progress is None else progress + 1
        if index >= detail.chapter_count:
            index = 0
        content = await self.adapter.get_chapter(novel_id, index)
        await self.storage.save_progress(self.config.agent_id, novel_id, index)
        message = (
            f"读完了《{detail.title}》第 {index + 1} 章「{content.title}」。\n"
            f"{content.text[:300]}"
        )
        await self._record_activity(
            "novel", novel_id, detail.title, content.text[:500], message
        )
        return message

    async def _autonomy_video(self) -> str:
        results = await self.adapter.search_videos(
            self.config.autonomy_video_query, limit=5
        )
        if not results:
            return "没有可看的视频。"
        item = results[0]
        detail = await self.adapter.get_video(item.id)
        try:
            transcript = await self.adapter.get_transcript(item.id)
            summary = transcript.text[:500]
        except CozyError:
            summary = "（无可用字幕）"
        message = f"看完了视频《{detail.title}》。\n{summary}"
        await self._record_activity("video", item.id, detail.title, summary, message)
        return message

    async def _autonomy_game(self) -> str:
        if not self.games:
            return "没有启用的游戏。"
        active = await self.storage.get_active_game(self.config.agent_id)
        if not active:
            name = next(iter(self.games))
            state = self.games[name].new(random.Random())
            await self.storage.save_game(self.config.agent_id, name, state)
            await self.storage.set_active_game(self.config.agent_id, name)
            message = (
                f"开始玩 {self.games[name].title}。\n{self.games[name].status(state)}"
            )
            await self._record_activity(
                "game", name, self.games[name].title, message[:500], message
            )
            return message
        game = self.games.get(active)
        if game is None:
            await self.storage.clear_active_game(self.config.agent_id)
            return f"游戏 {active} 已停用。"
        state = await self.storage.load_game(self.config.agent_id, active)
        if state is None:
            return "游戏存档不存在。"
        state, text, finished = game.handle(state, "look")
        await self.storage.save_game(self.config.agent_id, active, state)
        if finished:
            await self.storage.clear_active_game(self.config.agent_id)
        message = f"{game.title}：{text}"
        await self._record_activity("game", active, game.title, text[:500], message)
        return message

    async def _record_activity(
        self,
        activity_type: str,
        ref_id: str,
        title: str,
        summary: str,
        message: str,
        *,
        send: bool = True,
    ) -> None:
        await self.storage.add_activity(
            self.config.agent_id,
            activity_type,
            ref_id=ref_id,
            title=title,
            summary=summary,
        )
        await self.storage.add_memory(
            self.config.agent_id,
            message[:800],
            kind=activity_type,
            source=ref_id,
            importance=3,
        )
        target = self.config.autonomy_target_umo
        if send and target:
            try:
                await self.context.send_message(
                    target, MessageChain().message(message[:1500])
                )
            except Exception:  # noqa: BLE001
                logger.exception("Failed to send autonomy message to %s", target)

    def _game_help(self) -> str:
        if not self.games:
            return "没有启用的游戏；请在插件配置 games.enabled 中添加。"
        lines = ["可用游戏："]
        for name, game in self.games.items():
            lines.append(f"  {name}：{game.title}")
        lines.append("\n/game start <名称> 开始；/game <动作> 执行；/game quit 退出。")
        return "\n".join(lines)

    async def _game_list(self, user_id: str) -> str:
        if not self.games:
            return "没有启用的游戏。"
        active = await self.storage.get_active_game(user_id)
        lines = ["游戏列表："]
        for name, game in self.games.items():
            lines.append(f"  {name}：{game.title}")
        if active:
            lines.append(f"\n当前游戏：{active}")
        lines.append("\n/game start <名称> 开始。")
        return "\n".join(lines)

    async def _game_start(self, args: list[str], user_id: str) -> str:
        if not args:
            raise InvalidInput("用法：/game start <名称>")
        name = args[0].lower()
        game = self.games.get(name)
        if game is None:
            raise InvalidInput(f"没有这个游戏：{name}\n{self._game_help()}")
        state = game.new(random.Random())
        await self.storage.save_game(user_id, name, state)
        await self.storage.set_active_game(user_id, name)
        message = f"{game.title}\n{game.status(state)}\n\n{game.help_text()}"
        await self._record_activity(
            "game", name, game.title, message[:500], message, send=False
        )
        return message

    async def _game_status(self, user_id: str) -> str:
        active = await self.storage.get_active_game(user_id)
        if not active:
            return "当前没有进行中的游戏。用 /game start <名称> 开始。"
        game = self.games.get(active)
        if game is None:
            await self.storage.clear_active_game(user_id)
            return f"游戏 {active} 已不在启用列表，已退出。"
        state = await self.storage.load_game(user_id, active)
        if state is None:
            return f"{game.title} 没有存档。"
        return f"{game.title}\n{game.status(state)}"

    async def _game_quit(self, user_id: str) -> str:
        active = await self.storage.get_active_game(user_id)
        if not active:
            return "当前没有进行中的游戏。"
        await self.storage.clear_active_game(user_id)
        return f"已退出 {active}；存档保留，可用 /game start {active} 重新开始。"

    async def _game_action(self, args: list[str], user_id: str) -> str:
        uid = user_id
        active = await self.storage.get_active_game(uid)
        if not active:
            raise InvalidInput("当前没有进行中的游戏。用 /game start <名称> 开始。")
        game = self.games.get(active)
        if game is None:
            raise InvalidInput(f"游戏 {active} 未启用。")
        state = await self.storage.load_game(uid, active)
        if state is None:
            raise InvalidInput("存档不存在，请重新开始。")
        if not args:
            return game.status(state)
        state, text, finished = game.handle(state, " ".join(args))
        await self.storage.save_game(uid, active, state)
        if finished:
            await self.storage.clear_active_game(uid)
            text += "\n\n游戏结束。用 /game start <名称> 重新开始。"
        await self._record_activity(
            "game", active, game.title, text[:500], text, send=False
        )
        return text

    async def _video_search(self, args: list[str]) -> str:
        query = " ".join(args).strip()
        if not query:
            raise InvalidInput("用法：/video search <关键词>")
        results = await self.adapter.search_videos(query, limit=10)
        return format_video_results(results)

    async def _video_info(self, args: list[str]) -> str:
        if not args:
            raise InvalidInput("用法：/video info <ID>")
        detail = await self.adapter.get_video(args[0])
        return format_video_detail(detail)

    async def _video_watch(self, args: list[str]) -> str:
        if not args:
            raise InvalidInput("用法：/video watch <ID> [问题]")
        detail = await self.adapter.get_video(args[0])
        transcript = await self.adapter.get_transcript(args[0])
        text = build_video_watch_text(
            detail,
            transcript,
            max_chars=self.config.excerpt_chars * 2,
            question=" ".join(args[1:]).strip(),
        )
        await self._record_activity(
            "video", args[0], detail.title, transcript.text[:500], text, send=False
        )
        return text

    async def _video_frames(self, args: list[str]) -> tuple[str, list[str]]:
        if not args:
            raise InvalidInput("用法：/video frames <ID> [数量]")
        count = 4
        if len(args) > 1:
            try:
                count = max(1, min(int(args[1]), 6))
            except ValueError as exc:
                raise InvalidInput("关键帧数量必须是数字，1-6。") from exc
        detail = await self.adapter.get_video(args[0])
        paths = await self.adapter.get_keyframes(args[0], count)
        text = f"《{detail.title}》关键帧：{len(paths)} 张（前 3 分钟内均匀抽取）"
        await self._record_activity(
            "video", args[0], detail.title, text, text, send=False
        )
        return text, paths

    async def _video_analyze(self, event: AstrMessageEvent, args: list[str]) -> str:
        if not args:
            raise InvalidInput("用法：/video analyze <ID> [问题]")
        video_id = args[0]
        question = (
            " ".join(args[1:]).strip() or "请总结这个视频的内容，并指出关键画面。"
        )
        detail = await self.adapter.get_video(video_id)
        frames = await self.adapter.get_keyframes(video_id, 4)
        transcript_text = ""
        try:
            transcript = await self.adapter.get_transcript(video_id)
            transcript_text = transcript.text[:4000]
        except CozyError:
            transcript_text = "（字幕不可用，仅根据关键帧分析）"
        provider = await self.context.get_using_provider_async(event.unified_msg_origin)
        if provider is None:
            raise InvalidInput("没有可用的对话模型提供商。")
        prompt = (
            "请作为视频内容分析助手，结合关键帧和字幕回答问题。\n"
            f"视频：{detail.title}\n"
            f"频道：{detail.channel}\n"
            f"问题：{question}\n\n"
            f"字幕节选：\n{transcript_text}"
        )
        response = await provider.text_chat(prompt=prompt, image_urls=frames)
        text = str(getattr(response, "completion_text", "") or "").strip()
        if not text:
            raise InvalidInput("模型没有返回分析结果。")
        await self._record_activity(
            "video", video_id, detail.title, text[:500], text, send=False
        )
        return text

    async def _novel_search(self, args: list[str]) -> str:
        query = " ".join(args).strip()
        if not query:
            raise InvalidInput("用法：/novel search <关键词>")
        results = await self.adapter.search_novels(query, limit=10)
        return format_search_results(results)

    async def _novel_info(self, args: list[str]) -> str:
        if not args:
            raise InvalidInput("用法：/novel info <ID>")
        detail = await self.adapter.get_novel(args[0])
        return format_detail(detail)

    async def _novel_shelf(self) -> str:
        shelf = await self.adapter.list_shelf(limit=30)
        if not shelf:
            return "书架为空。把 TXT/Markdown 放进书库后发送 /novel scan。"
        lines = ["书架："]
        for index, item in enumerate(shelf, start=1):
            author = f" — {item.author}" if item.author else ""
            lines.append(f"{index}. {item.title}{author}\n   ID: {item.id}")
        return "\n".join(lines)

    async def _novel_interests(self, args: list[str]) -> str:
        if self.pixiv_source is None or not self.pixiv_source.enabled:
            raise InvalidInput("Pixiv 未启用；请先在插件配置中填写 refresh_token。")
        limit = 50
        if args:
            try:
                limit = max(1, min(int(args[0]), 100))
            except ValueError as exc:
                raise InvalidInput("用法：/novel interests [数量]") from exc
        items = await self.pixiv_source.sync_interests(limit=limit)
        await self.storage.replace_interests("pixiv", items)
        tags = await self.storage.interest_tags(limit=15)
        if not items:
            return "Pixiv 收藏/关注为空；先关注或收藏一些小说再同步。"
        lines = [
            f"Pixiv 兴趣画像：{len(items)} 本",
            "高频标签："
            + ("、".join(f"{tag}({count})" for tag, count in tags) or "无"),
            "",
        ]
        for index, item in enumerate(items[:10], start=1):
            novel = item.novel
            author = f" — {novel.author}" if novel.author else ""
            lines.append(
                f"{index}. {novel.title}{author}\n"
                f"   权重 {item.score:g} | ID: {novel.id}"
            )
        lines.append("\n已写入本地兴趣表；后续可用它做推荐。")
        return "\n".join(lines)

    async def _novel_read(self, event: AstrMessageEvent, args: list[str]):
        if not args:
            raise InvalidInput("用法：/novel read <ID> [章节] [模式]")
        novel_id = args[0]
        detail = await self.adapter.get_novel(novel_id)
        if detail.chapter_count <= 0:
            raise InvalidInput("这本书没有可读章节。")

        chapter_arg = args[1] if len(args) > 1 else None
        mode = self.config.output_mode
        if chapter_arg and chapter_arg.lower() in OUTPUT_MODES:
            mode = chapter_arg.lower()
            chapter_arg = None
        elif len(args) > 2 and args[2].lower() in OUTPUT_MODES:
            mode = args[2].lower()

        if chapter_arg:
            try:
                index = int(chapter_arg) - 1
            except ValueError as exc:
                raise InvalidInput("章节序号必须是数字，从 1 开始。") from exc
        else:
            progress = await self.adapter.get_progress(self._user_id(event), novel_id)
            index = progress if progress is not None else 0
        if index < 0 or index >= detail.chapter_count:
            raise InvalidInput(f"章节不存在：本书共 {detail.chapter_count} 章。")

        content = await self.adapter.get_chapter(novel_id, index)
        messages = build_chapter_messages(
            detail,
            content,
            mode=mode,
            excerpt_chars=self.config.excerpt_chars,
            chunk_chars=self.config.max_chapter_chars,
            max_chunks=self.config.max_full_chunks,
        )
        await self.adapter.save_progress(self._user_id(event), novel_id, index)
        await self._record_activity(
            "novel",
            novel_id,
            detail.title,
            content.text[:500],
            f"阅读了《{detail.title}》第 {index + 1} 章「{content.title}」。",
            send=False,
        )
        for message in messages:
            yield message

    async def _novel_continue(self, event: AstrMessageEvent):
        progress = await self.adapter.get_last_progress(self._user_id(event))
        if progress is None:
            raise InvalidInput("没有阅读记录。先用 /novel read <ID> 开始阅读。")
        novel_id, last_index = progress
        detail = await self.adapter.get_novel(novel_id)
        next_index = last_index + 1
        if next_index >= detail.chapter_count:
            next_index = last_index
        content = await self.adapter.get_chapter(novel_id, next_index)
        messages = build_chapter_messages(
            detail,
            content,
            mode=self.config.output_mode,
            excerpt_chars=self.config.excerpt_chars,
            chunk_chars=self.config.max_chapter_chars,
            max_chunks=self.config.max_full_chunks,
        )
        await self.adapter.save_progress(self._user_id(event), novel_id, next_index)
        await self._record_activity(
            "novel",
            novel_id,
            detail.title,
            content.text[:500],
            f"继续阅读了《{detail.title}》第 {next_index + 1} 章「{content.title}」。",
            send=False,
        )
        for message in messages:
            yield message

    def _user_id(self, event: AstrMessageEvent) -> str:
        """Return the bot identity, not the human sender."""
        _ = event
        return self.config.agent_id

    @staticmethod
    def _command_args(event: AstrMessageEvent, command: str) -> list[str]:
        parts = (event.message_str or "").strip().split()
        if parts:
            parts[0] = parts[0].lstrip("/").split("@", 1)[0]
        if parts and parts[0].lower() in {
            command,
            "books",
            "videos",
            "games",
            "memories",
            "autonomy",
        }:
            parts = parts[1:]
        return parts
