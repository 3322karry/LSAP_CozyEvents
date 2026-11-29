# Changelog

## [0.8.1] - 2026-11-29

### Added

- `/autonomy target [UMO]`：查看/设置 Bot 主动活动消息的目标会话；支持 `clear`。
- 目标 UMO 持久化到插件配置。
- 实测：设置 WebChat 目标后，自主活动消息成功写入目标会话。

### Changed

- 版本从 0.8.0 升至 0.8.1。
- 开发实例当前目标为 WebChat 测试会话；接入 QQ/Telegram 等平台后应替换为真实 UMO。

## [0.8.0] - 2026-11-29

### Added

- Bot 自身身份 `autonomy.agent_id`；阅读进度、游戏、记忆按 Bot 身份保存。
- `bot_memories` / `bot_activities` 数据库表；记忆支持添加/搜索/遗忘/注入。
- `on_llm_request` 钩子把相关 Bot 记忆注入 `extra_user_content_parts`。实测记忆 `last_used_at` 已更新。
- `/memory list|search|add|forget` 与 `/autonomy status|run`。
- 自主活动调度：`autonomy.mode=scheduled` 时按间隔读小说/看视频/玩游戏；`target_umo` 可选主动发送。
- LLM Tools：`memory_add`、`memory_search`、`memory_forget`、`autonomy_status`、`autonomy_run`。
- 自动记录阅读/视频/游戏活动到记忆与活动表。

### Changed

- 插件定位修正为 **Bot 自主活动**，真人指令作为管理/调试入口。
- 日志记录器统一为 `from astrbot.api import logger`，移除内置 `logging`。
- 版本从 0.7.0 升至 0.8.0。

## [0.7.0] - 2026-11-29

### Added

- 注册完整的 LLM Tools：`game_start`、`game_status`、`game_quit`、`novel_interests`、
  `video_frames`、`video_analyze`。
- 工具描述更新为 YouTube / Bilibili 双源。

### Changed

- 版本从 0.6.0 升至 0.7.0。
- 插件工具总数 11 个，均已在 AstrBot `/api/v1/tools` 中验证为 active。

## [0.6.0] - 2026-11-29

### Added

- `/video frames <ID> [数量]`：yt-dlp 下载前 3 分钟低清片段，ffmpeg 抽帧并发送图片。
- `/video analyze <ID> [问题]`：关键帧 + 字幕交给当前对话模型做多模态总结/问答。
- Bilibili 关键帧：公开视频下载/抽帧实测通过。
- YouTube 关键帧：实现完成，但下载触发 YouTube bot 校验，需后续配置 cookies。
- 多模态实测：Bilibili 视频 3 张关键帧成功分析出教程步骤。

### Changed

- 版本从 0.5.0 升至 0.6.0。

### Known limitations

- YouTube 抽帧需要 cookies/官方 API；当前会提示 `Sign in to confirm you're not a bot`。
- Bilibili 字幕仍依赖新鲜 Cookie。
- 番茄尚未实现。

## [0.5.0] - 2026-11-29

### Added

- Bilibili 视频源：自研 WBI 签名、搜索、详情；可选 SESSDATA/bili_jct 字幕。
- `/video` 自动合并 YouTube + Bilibili 结果，按 `bilibili:BV...` 路由。
- Bilibili 单元测试（WBI 签名、搜索、详情、时长解析）。

### Changed

- 版本从 0.4.0 升至 0.5.0。
- 开发实例启用 Bilibili；当前 Cookie 已过期，公开搜索/详情仍可用。

### Known limitations

- Bilibili 字幕依赖有效登录 Cookie 和视频自身字幕；当前实例 Cookie 过期。
- 视频关键帧、番茄尚未实现。

## [0.4.0] - 2026-11-29

### Added

- Pixiv R-18 / R-18G 可选配置；默认关闭，本地缓存筛选。
- Pixiv 搜索结果本地缓存（SQLite `source_cache`，6 小时 TTL）；切换 R18 开关不重新请求。
- 三款 clean-room 文字游戏：Wumpus、Hammurabi、遗迹探险。
- `/game` 指令组：`list`、`start`、`status`、`quit`、动作；SQLite 存档按用户隔离。
- LLM Tool：`game_action`。
- 游戏与缓存单元测试。

### Changed

- 版本从 0.3.0 升至 0.4.0。
- 开发实例开启 `pixiv.allow_r18` 与 `allow_r18g`（发行默认仍为关闭）。

### Known limitations

- 视频关键帧尚未实现。
- Bilibili、番茄尚未实现。

## [0.3.0] - 2026-11-29

### Added

- Pixiv 只读小说源（`pixivpy3` + refresh token）：搜索、详情、正文、收藏/关注/推荐读取。
- Pixiv 兴趣画像：`/novel interests`，写入 SQLite 并统计高频标签。
- YouTube 视频源：`yt-dlp` 搜索/元数据 + `youtube-transcript-api` 字幕；字幕失败回退 yt-dlp `json3`。
- `/video` 指令组：`search`、`info`、`watch`。
- LLM Tools：`video_search`、`video_watch`。
- 凭据配置文档 `docs/CREDENTIALS.md`。
- 测试：Pixiv fake client、YouTube fake client、兴趣画像、视频格式化、源排序。

### Changed

- 版本从 0.2.0 升至 0.3.0。
- 搜索排序改为“本地源优先”，避免远端结果淹没本地书。
- Pixiv 描述清洗 HTML；过滤官方公告与 R18 结果；过滤官方公告作者。

### Known limitations

- Pixiv 小说收藏/关注写入尚未实现；`pixivpy3` 未提供对应接口，配置开关仅预留。
- YouTube 官方 Data API 有配额/审批门槛；当前走 yt-dlp。
- 视频关键帧、Bilibili、番茄、文字游戏尚未实现。

## [0.2.0] - 2026-11-28

### Added

- 本地小说源：TXT / Markdown 扫描、搜索、目录、章节读取、阅读进度。
- `/novel` 指令组：`search`、`info`、`read`、`continue`、`shelf`、`scan`。
- LLM Tools：`novel_search`、`novel_read`。
- SQLite 书架与阅读进度。
- 插件配置 schema：小说输出模式、书库路径、后续媒体源占位配置。
- 单元测试：本地源解析、SQLite、配置 schema。
- 实施计划 `docs/IMPLEMENTATION.md`。

### Changed

- 版本从 0.1.0 升至 0.2.0。
- 开发实例目标版本固定为 AstrBot 4.29.4。

## [0.1.0] - 2026-11-28

### Added

- 初始化 AstrBot 插件骨架。
- 添加 `/cozyevents`（别名 `/cozy`）自检指令。
- 添加元数据校验测试与 GitHub Actions CI。
