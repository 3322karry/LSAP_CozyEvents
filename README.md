# LSAP_CozyEvents

LSAP 系列的活动与事件 AstrBot 插件。

> 状态：**骨架版本**（v0.1.0）。可加载、可自检，业务功能等待需求录入。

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

## 指令

| 指令 | 别名 | 说明 |
| --- | --- | --- |
| `/cozyevents` | `/cozy` | 查看插件骨架状态 |

## 目录

```text
.
├─ metadata.yaml        # AstrBot 插件元数据（必需）
├─ main.py              # 插件入口（必需）
├─ requirements.txt     # 第三方依赖（当前为空）
├─ pyproject.toml       # ruff 配置
├─ tests/               # 元数据与静态检查
└─ .github/workflows/   # CI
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

## OpenAPI 自动测试

主工作区提供 OpenAPI 基线测试脚本，会临时创建 API Key、验证插件列表/详情/重载/README/配置 schema，并通过 `/api/v1/chat` 回环测试 `/cozyevents` 与 `/cozy`：

```powershell
..\..\dev\astrbot-src\.venv\Scripts\python.exe ..\..\scripts\openapi_plugin_test.py --project LSAP_CozyEvents
```

测试用例在 [`tests/openapi_cases.yaml`](tests/openapi_cases.yaml)。业务功能用例待需求录入、功能实现后补充。

## 开发规范

- 官方文档：<https://docs.astrbot.app/dev/star/plugin-new.html>
- 主工作区规范：`docs/DEVELOPMENT.md`
- 不使用已废弃的 `@register`；继承 `Star` 即自动注册。
- 持久化数据写入 AstrBot `data/plugin_data/astrbot_plugin_lsap_cozyevents/`，不写入插件目录。
- 网络请求使用 `aiohttp` / `httpx`，不使用 `requests`。

## 许可证

MIT，见 [LICENSE](LICENSE)。
