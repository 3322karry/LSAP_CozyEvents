# Changelog

## [Unreleased]

### Added

- Pixiv 只读小说源（`pixivpy3` + refresh token）：搜索、详情、正文、收藏读取。
- Pixiv 单元测试（fake App API client）。
- 凭据配置文档 `docs/CREDENTIALS.md`。

### Known limitations

- Pixiv 小说收藏/关注写入尚未实现；`pixivpy3` 未提供对应接口，配置开关仅预留。
- Pixiv 真实账号测试待 refresh token 提供后执行。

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
