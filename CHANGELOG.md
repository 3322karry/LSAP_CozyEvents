# Changelog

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
