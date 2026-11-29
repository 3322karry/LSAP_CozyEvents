# LSAP_CozyEvents 实施计划

状态：已确认方向，按阶段实施。当前代码版本见 `metadata.yaml`；P0 本地小说已完成（v0.2.0）。

## 已确认决策（2026-11-28）

| 项目 | 决策 |
| --- | --- |
| 总体 | 按推荐架构与 MVP 顺序；P0→P1→P3→P6，番茄/B站二期 |
| Pixiv | `pixivpy3` + 专用 bot 账号 + 允许写入（收藏/关注能力按配置开启） |
| 番茄 | 先 spike 逆向接口，MVP 用本地导入；接受 ToS/失效风险 |
| YouTube | Data API v3 + 字幕；需要申请 API Key |
| Bilibili | 自研 WBI + SESSDATA，保持 MIT；不使用 GPL 库 |
| 视频深度 | 首版包含关键帧多模态 |
| 游戏 | clean-room 重写 3 款经典：Wumpus、Hammurabi、迷你 Adventure |
| 自主性 | 被动、推荐、定时主动全部可配置 |
| 源形态 | 每种媒体一个媒体源，全部在插件内 |
| 凭据 | 只放 AstrBot 插件配置（WebUI/配置文件） |
| 小说输出 | 按用户/源可配置（摘要/节选/全文） |
| 测试 | 自动测试每次跑真实公开内容；CI 保留 mock 门禁 |

## Bot 自主活动（2026-11-29 修正）

插件目标是让 Bot 自己活动，不是让真人通过 Bot 点播。真人指令只作为管理和调试入口。

- Bot 身份：`autonomy.agent_id`（默认 `lsap_bot`）；阅读进度、游戏、记忆都按该身份保存。
- 自主模式：`autonomy.mode=scheduled` 时后台按 `interval_minutes` 活动，`daily_limit` 限制每日次数。
- 活动类型轮转：读小说 / 看视频 / 玩游戏；每次写入 `bot_activities` + `bot_memories`。
- 主动消息：`autonomy.target_umo` 可选；留空只记录记忆，不向真人会话推送。运行时可用 `/autonomy target [UMO]` 查看/设置/清除，配置会持久化。
- 上下文：`on_llm_request` 把相关 Bot 记忆注入 `extra_user_content_parts`；实测检索命中后 `last_used_at` 更新。
- 记忆工具：`memory_add` / `memory_search` / `memory_forget`；自主工具：`autonomy_status` / `autonomy_run`。

## 架构

```text
命令 / LLM Tools
      │
CozyEventsPlugin
      │
MediaAdapter（注册、选择、缓存、限速、错误归一）
      │
NovelSource / VideoSource
  ├─ local（TXT/MD/EPUB）
  ├─ pixiv（App API + refresh token）
  ├─ fanqie（spike 后决定）
  ├─ youtube（Data API + transcript）
  └─ bilibili（WBI + SESSDATA）
```

约束：

- 插件只依赖适配层，不直接散落平台逻辑。
- 平台错误统一为 `AuthRequired` / `RateLimited` / `NotFound` / `Unsupported` / `SourceUnavailable`。
- 同步库调用放入 `asyncio.to_thread`，不阻塞 AstrBot 事件循环。
- 不整本缓存、不批量下载、不二次分发；缓存只存索引、进度、字幕/摘要等必要数据。
- 凭据只进 AstrBot 插件配置；日志脱敏；仓库与测试 fixture 不含真实凭据。

## P0（当前阶段）

范围：

- 插件内包结构、模型、适配器、SQLite、配置 schema
- 本地小说源：TXT/Markdown（EPUB 随后补）
- 指令：`/novel search|info|read|continue|shelf|scan`
- LLM Tools：`novel_search`、`novel_read`
- `/cozyevents` 状态与帮助
- 单元测试 + OpenAPI 基线用例
- 开发实例端到端验证

不做：Pixiv/番茄/YouTube/Bilibili/关键帧/游戏实现（后续阶段）。

验收：

- 本地示例书可搜索、看详情、读章节、续读
- 插件重载不报错，OpenAPI 用例通过
- `ruff format/check`、单元测试通过
- 真实聊天 `/novel` 回环通过

## 后续阶段

- **P1 Pixiv**：已完成并实测（refresh token 登录、搜索、详情、正文、收藏/关注/推荐读取、兴趣画像）；真实账号 `131461718` 验证通过。`pixivpy3` 未提供小说收藏/关注写入接口，`interest_write` 仅预留，暂不执行写操作。
- **P2 番茄**：1–2 天 spike 报告；MVP 保持本地导入，逆向源可选且默认关闭。
- **P3 YouTube**：官方 Data API 有配额/审批门槛，当前已完成 yt-dlp 搜索/元数据 + 字幕（`youtube-transcript-api`，失败回退 yt-dlp `json3`）；官方 API 作为未来可选。真实视频已实测。
- **P4 Bilibili**：自研 WBI 签名、搜索/详情已完成并实测；字幕接口已实现，需有效 SESSDATA/bili_jct 且视频有字幕。当前开发实例 Cookie 已过期，公开搜索/详情可用。
- **P5 视频关键帧**：已完成 Bilibili 公开视频抽帧 + 多模态分析（`/video frames`、`/video analyze`）；YouTube 抽帧已实现但下载触发 bot 校验，需要 cookies/官方 API。
- **P6 游戏**：已完成 3 款 clean-room 文字游戏（Wumpus、Hammurabi、遗迹探险）+ SQLite 存档 + `/game` 指令 + `game_action` 工具，真实聊天实测通过。
- **P7 发布**：限速、错误处理、文档、CI、0.2.x。

## 测试策略

- 单元测试：mock HTTP、临时书库、临时 SQLite；不提交版权内容。
- OpenAPI/真实内容测试：每次运行使用真实公开内容，允许网络失败重试；报告记录源、耗时、失败原因。
- CI：ruff + unittest + mock 门禁；真实平台测试不阻塞 CI，避免账号/风控影响开发。
- 测试账号与 Cookie 只从本机配置读取，不写入报告。

## 许可证

保持 MIT。禁止引入 GPL/AGPL 代码或库；Bilibili 使用自研 WBI。第三方库与游戏素材在 `THIRD_PARTY_NOTICES.md` 中登记。
