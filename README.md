# LSAP_CozyEvents

LSAP 系列的活动、阅读与娱乐 AstrBot 插件。

> 状态：**v0.8.1**。这是 **Bot 自主活动**插件：Bot 自己读小说、看视频、玩游戏、形成兴趣画像并写入长期记忆，记忆会注入后续 LLM 上下文。真人指令仅作为管理/调试入口。

## 环境要求

- AstrBot `4.29.4`（稳定版，本地开发实例已固定该版本）
- Python 3.12（AstrBot 当前要求）

## 安装

### 方式一：手动克隆

```bash
cd AstrBot/data/plugins
git clone https://github.com/3322karry/LSAP_CozyEvents.git astrbot_plugin_lsap_cozyevents
```

目录名使用插件标识 `astrbot_plugin_lsap_cozyevents`，与 `metadata.yaml` 的 `name` 保持一致。

### 方式二：本地开发实例

在主工作区执行：

```powershell
pwsh -File .\scripts\setup-dev-instance.ps1
pwsh -File .\scripts\start-dev-instance.ps1
```

实例中的插件目录通过 junction 指向本仓库，修改代码后在 WebUI 重载插件即可。

## 使用

### 本地书库

默认书库目录：

```text
AstrBot/data/plugin_data/astrbot_plugin_lsap_cozyevents/library/
```

把 `.txt` / `.md` / `.markdown` 文件放进去，发送 `/novel scan`。也可以在 WebUI 的插件配置里填写 `novel.library_paths`（绝对路径，或相对 AstrBot 根目录）。

### 指令

| 指令 | 说明 |
| --- | --- |
| `/novel search <关键词>` | 搜索本地书库 |
| `/novel info <ID>` | 查看目录 |
| `/novel read <ID> [章节] [模式]` | 阅读章节，章节从 1 开始 |
| `/novel continue` | 继续上次阅读 |
| `/novel shelf` | 查看书架 |
| `/novel scan` | 重新扫描书库 |
| `/novel interests [数量]` | 同步 Pixiv 收藏/关注/推荐，生成兴趣画像 |
| `/video search <关键词>` | 搜索 YouTube 视频 |
| `/video info <ID>` | 查看视频信息 |
| `/video watch <ID> [问题]` | 获取字幕节选并讨论 |
| `/video frames <ID> [数量]` | 抽取关键帧并发送图片 |
| `/video analyze <ID> [问题]` | 关键帧 + 字幕多模态分析 |
| `/game list` | 游戏列表 |
| `/game start <名称>` | 开始游戏（wumpus / hammurabi / adventure） |
| `/game <动作>` | 执行游戏动作 |
| `/game quit` | 退出当前游戏 |
| `/memory list|search|add|forget` | 查看/搜索/添加/遗忘 Bot 自己的记忆 |
| `/autonomy status` | 查看 Bot 自主活动状态 |
| `/autonomy run` | 手动触发一次 Bot 自主活动 |
| `/autonomy target [UMO]` | 查看/设置主动消息目标会话 |
| `/cozyevents`（别名 `/cozy`） | 插件状态与媒体源信息 |

模式：`excerpt`（节选，默认）、`full`（全文分段）、`summary`（开头摘要）。默认值可在 WebUI 配置 `novel.output_mode`。

### Pixiv（实验）

在 WebUI 插件配置中开启 `pixiv.enable` 并填写专用账号的 `refresh_token`，重载插件后即可
把 Pixiv 搜索/正文并入 `/novel`。当前为只读：搜索、详情、正文、收藏/关注/推荐读取；
`/novel interests` 会把兴趣写入本地 SQLite 并输出高频标签。小说收藏/关注写入尚未实现
（`pixivpy3` 未提供对应接口）。获取 token 与安全说明见
[`docs/CREDENTIALS.md`](docs/CREDENTIALS.md)。

R18 / R18G 为**可选配置**，默认关闭：

- `pixiv.allow_r18: true` 才会显示 R-18 作品
- `pixiv.allow_r18g: true` 才会显示 R-18G 作品
- 过滤在本地缓存上执行；切换开关不需要重新请求 Pixiv
- 官方公告和 `pixiv事務局` 始终过滤

### Bot 自主活动与记忆

插件不是“真人通过 bot 点播”，而是让 Bot 自己活动：

- `autonomy.agent_id`：Bot 自身身份，阅读进度、游戏、记忆都按它保存
- `autonomy.mode: scheduled`：后台按间隔自主读小说/看视频/玩游戏
- `autonomy.target_umo`：可选，把 Bot 的活动消息主动发到指定会话；留空则只记录记忆
- 每次活动写入 `bot_activities` 和 `bot_memories`
- `on_llm_request` 会把相关 Bot 记忆注入 `extra_user_content_parts`，影响后续对话
- LLM Tools：`memory_add`、`memory_search`、`memory_forget`、`autonomy_status`、`autonomy_run`

### 游戏

三款 clean-room 文字游戏：

- `wumpus`：洞窟探索、弓箭、陷阱与蝙蝠
- `hammurabi`：十年土地/粮食/人口经营
- `adventure`：迷你遗迹探险，找钥匙、开石门、取宝

存档写入 SQLite，按用户隔离。

### YouTube

当前使用 `yt-dlp` 搜索/元数据 + `youtube-transcript-api` 字幕；官方 Data API 有配额/审批
门槛，暂不作为主路径。开启 `youtube.enable`（默认已启用 `youtube.allow_ytdlp`）即可。
字幕接口失败时会自动回退到 yt-dlp 下载 `json3` 字幕。YouTube 请求同样受 AstrBot 的
`http_proxy` 配置影响。

### Bilibili

Bilibili 使用自研 WBI 签名（无 GPL 依赖）调用 Web API，支持搜索/详情/关键帧；字幕需要
`SESSDATA`/`bili_jct` 且视频本身有字幕。当前开发实例的 Cookie 已过期，公开搜索/详情
仍可用；更新 Cookie 后才能尝试字幕。配置项：`bilibili.enable`、`sessdata`、`bili_jct`。

### 多模态视频

- `/video frames <ID> [数量]`：下载前 3 分钟低清片段，用 ffmpeg 均匀抽取关键帧并发送图片
- `/video analyze <ID> [问题]`：把关键帧 + 字幕交给当前对话模型做多模态总结/问答
- Bilibili 公开视频已实测可用；YouTube 下载会触发 `Sign in to confirm you're not a bot`，
  需要后续配置 YouTube cookies 或使用官方 API 才能抽帧

### LLM Tools

- `novel_search(query, limit)`：搜索本地书库与已启用的 Pixiv 源
- `novel_read(novel_id, chapter)`：读取章节节选
- `novel_interests(limit)`：同步 Pixiv 兴趣画像
- `video_search(query, limit)`：搜索 YouTube / Bilibili 视频
- `video_watch(video_id, question)`：获取视频信息与字幕节选
- `video_frames(video_id, count)`：抽取关键帧并发送图片
- `video_analyze(video_id, question)`：关键帧 + 字幕多模态分析
- `game_start(game)` / `game_status()` / `game_action(action)` / `game_quit()`：文字游戏
- `memory_add(content, kind, importance)` / `memory_search(query, limit)` / `memory_forget(memory_id)`：Bot 自身记忆
- `autonomy_status()` / `autonomy_run()`：Bot 自主活动

## 目录

```text
.
├─ main.py                    # AstrBot 入口：指令 + LLM Tools
├─ metadata.yaml              # 插件元数据
├─ _conf_schema.json          # WebUI 配置 schema
├─ cozyevents/
│  ├─ adapter.py              # MediaAdapter：源注册/选择/持久化
│  ├─ config.py               # 配置访问器
│  ├─ models.py               # 统一媒体模型
│  ├─ storage.py              # SQLite 书架/进度
│  └─ sources/
│     ├─ base.py              # NovelSource / VideoSource 协议
│     ├─ local_novel.py       # 本地 TXT/Markdown 源
│     ├─ pixiv_novel.py       # Pixiv 只读源（pixivpy3）
│     └─ youtube_video.py     # YouTube 搜索/元数据/字幕
│  └─ games/                  # wumpus / hammurabi / adventure
├─ tests/                     # 单元测试（OpenAPI 用例仅开发期使用）
├─ docs/IMPLEMENTATION.md     # 已确认的实施计划
└─ docs/CREDENTIALS.md        # Pixiv / YouTube / Bilibili 凭据说明
```

## 开发

```powershell
ruff format .
ruff check .
python -m unittest discover -s tests -v
```

或使用主工作区脚本：

```powershell
pwsh -File ..\..\scripts\check.ps1 -Project LSAP_CozyEvents
```

## 开发验证

OpenAPI 是 AstrBot 提供的 HTTP 测试接口，**仅用于主工作区的自动化验证，不是插件运行时功能，也不会随插件包发布**。测试脚本与用例在主工作区维护，插件包只包含运行时文件和用户文档。

## 开发规范

- 官方文档：<https://docs.astrbot.app/dev/star/plugin-new.html>
- 主工作区规范：`docs/DEVELOPMENT.md`
- 不使用已废弃的 `@register`；继承 `Star` 即自动注册。
- 持久化数据写入 AstrBot `data/plugin_data/astrbot_plugin_lsap_cozyevents/`，不写入插件目录。
- 网络请求使用 `aiohttp` / `httpx`，不使用 `requests`。
- 保持 MIT；不引入 GPL/AGPL 依赖。

## 许可证

MIT，见 [LICENSE](LICENSE)。
