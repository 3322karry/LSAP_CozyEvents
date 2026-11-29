"""LSAP_CozyEvents — AstrBot 插件入口。

当前实现本地小说源的搜索、目录、章节阅读与进度；Pixiv、番茄、视频和游戏
按 `docs/IMPLEMENTATION.md` 分阶段接入。
"""

from __future__ import annotations

import random

from astrbot.api import AstrBotConfig, logger
from astrbot.api.event import AstrMessageEvent, filter
from astrbot.api.star import Context, Star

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

    async def terminate(self) -> None:
        """关闭数据库连接。"""
        await self.storage.close()
        logger.info("%s terminated.", PLUGIN_ID)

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
        return f"{game.title}\n{game.status(state)}\n\n{game.help_text()}"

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
        return build_video_watch_text(
            detail,
            transcript,
            max_chars=self.config.excerpt_chars * 2,
            question=" ".join(args[1:]).strip(),
        )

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
        return (
            f"《{detail.title}》关键帧：{len(paths)} 张（前 3 分钟内均匀抽取）",
            paths,
        )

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
        for message in messages:
            yield message

    @staticmethod
    def _user_id(event: AstrMessageEvent) -> str:
        try:
            return str(event.get_sender_id())
        except Exception:  # noqa: BLE001 - fall back for unusual event sources
            return "unknown"

    @staticmethod
    def _command_args(event: AstrMessageEvent, command: str) -> list[str]:
        parts = (event.message_str or "").strip().split()
        if parts:
            parts[0] = parts[0].lstrip("/").split("@", 1)[0]
        if parts and parts[0].lower() in {command, "books", "videos", "games"}:
            parts = parts[1:]
        return parts
