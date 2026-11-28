# 凭据配置

插件凭据只保存在 AstrBot 插件配置中（WebUI → 插件 → LSAP_CozyEvents → 配置），
对应文件：

```text
AstrBot/data/config/astrbot_plugin_lsap_cozyevents_config.json
```

`secret: true` 只负责 WebUI 遮罩，**不会加密文件内容**。请使用专用账号，不要把配置截图、
日志或凭据提交到 GitHub。

如果本机访问 Pixiv/YouTube/Bilibili 需要代理，请在 AstrBot 全局配置设置
`http_proxy`（例如 `http://127.0.0.1:7890`）并重启；`no_proxy` 建议只保留
`localhost,127.0.0.1,::1,10.*,192.168.*`，不要加入 `[::1]`（会导致部分 httpx provider
初始化失败）。

## Pixiv

Pixiv 没有面向第三方阅读的公开官方内容 API；本插件通过 `pixivpy3` 使用非官方 App API。

1. 准备一个专用 Pixiv 账号，不要使用主账号。
2. 使用 Pixiv OAuth PKCE 流程获取 `refresh_token`。可参考：
   <https://gist.github.com/ZipFile/c9ebedb224406f4f11845ab700124362>
   （`python pixiv_auth.py login`，登录后从回调 URL 复制 `code`，换取 `refresh_token`）。
3. 在 WebUI 插件配置中设置：
   - `pixiv.enable: true`
   - `pixiv.refresh_token: <refresh_token>`
   - `pixiv.user_id`: 可留空，登录后自动解析
   - `pixiv.request_interval`: 建议 `1.0` 秒以上
   - `pixiv.interest_write`: 当前只读；写入能力待接口验证后再启用
4. 重载插件，查看日志中的 `Pixiv source authenticated`。

当前已实现：搜索、详情、正文、收藏/关注/推荐读取、兴趣画像。小说收藏/关注的写入接口
`pixivpy3` 没有提供，因此 `interest_write` 只是预留开关，尚未执行任何写操作。

R18/R18G 为可选配置，默认关闭：

- `pixiv.allow_r18: true` 才显示 R-18
- `pixiv.allow_r18g: true` 才显示 R-18G
- 过滤在本地搜索缓存（SQLite `source_cache`，6 小时）上执行；切换开关不会重新请求
- 官方公告与 `pixiv事務局` 始终过滤

## YouTube

当前实现**不需要 API Key**：使用 `yt-dlp` 搜索/元数据，`youtube-transcript-api` 读取字幕；
字幕接口失败时自动回退到 yt-dlp 下载 `json3` 字幕。需要 AstrBot 配置可用的
`http_proxy`（如果本机访问 YouTube 需要代理）。

配置：

- `youtube.enable: true`
- `youtube.allow_ytdlp: true`
- `youtube.languages: ["zh-Hans", "zh", "en"]`
- `youtube.request_interval: 1.0`

官方 YouTube Data API v3 有配额/审批门槛，暂不作为主路径。若未来申请到 Key，可再接入：
Google Cloud Console → 启用 YouTube Data API v3 → 创建 API Key → 限制到该 API。
官方配额约 100 次 search/天。

## Bilibili

1. 使用专用 B 站账号登录浏览器。
2. 打开开发者工具 → Application/存储 → Cookies → `https://www.bilibili.com`。
3. 复制 `SESSDATA` 和 `bili_jct` 的值。
4. 在插件配置中设置：
   - `bilibili.enable: true`
   - `bilibili.sessdata: <SESSDATA>`
   - `bilibili.bili_jct: <bili_jct>`
   - `bilibili.allow_download: false`（默认关闭）

Cookie 会过期；`SESSDATA` 的第二个逗号字段是过期时间戳。公开内容可不填 Cookie，
搜索/详情仍可用；字幕通常需要有效登录且视频本身有字幕。当前开发实例的 Cookie 已过期，
需要重新复制。

## 番茄小说

MVP 只使用本地导入（TXT/Markdown），不需要凭据。逆向接口处于研究阶段，
如启用实验模式再单独配置 Cookie，并自行评估 ToS/账号风险。

## 安全建议

- 全部使用专用账号，避免主账号被风控。
- 不在 issue、截图、日志、聊天记录中暴露完整 token。
- 定期轮换 refresh token / API Key / SESSDATA。
- 如凭据泄露，立即在对应平台撤销并重新生成。
