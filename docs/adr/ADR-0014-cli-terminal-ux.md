# ADR-0014：英文 Rich CLI、启动状态与轻量终端快捷键

- 日期：2026-12-18
- 状态：已实现并本地验证；v0.1.0，无正式发布
- 版本：0.1.0
- 前置：[ADR-0013](ADR-0013-geographic-resources.md)；记录：[CLI-UX](../validation/v0.1.0/archive/post-final/CLI-UX.md)
- 用户文档：[README](../../README.md) · [User guide](../user-guide/README.md) · AI guide：[English](../ai/CONFIGURATION.md) / [简体中文](../ai/CONFIGURATION.zh-CN.md)

## 1. 背景

CLI 此前同时输出中文与英文，`web` 只打印一行混合语言提示和 Uvicorn 的重复日志；
启动后没有统一的程序/版本/配置/模型数/服务地址/状态摘要，也没有终端快捷键。
需求是轻量优化，不改变任何参数、HTTP API 合同、科学计算结果或浏览器双语界面。

## 2. 决定

### 2.1 终端统一英文，Rich 仅做轻量呈现

- `cli.py` 的提示、警告、错误、帮助以及 `cli_ui.py` 新增的标签统一英文并使用一致格式
  （`Success` / `Warning` / `Error` / `Note`，两空格分隔）；不再混用中英双语消息。
  浏览器前端和用户/AI 文档仍保留中英文。
- `cli_ui.py` 是小型 Rich 呈现层：按终端能力显示绿/黄/红状态；不画大型边框、不建表格
  仪表盘、不使用全屏 TUI。`rich` 原本已由 Typer 传递安装，现显式列为运行时依赖；
  没有引入 Textual、prompt_toolkit 等完整 TUI 框架。
- `web` 等 Uvicorn `server.started` 后输出无边框紧凑摘要：`SeisCanvas 0.1.0`、
  `Config`（项目路径或明确的 in-memory 模式）、`Models` 数、`URL`、`Status running`。
  Uvicorn 冗余的启动/访问日志降为 warning，保留真实 warning/error 输出；Rich 颜色
  遵循 TTY 与 `NO_COLOR`，不把颜色泄漏进重定向的输出。
- 颜色提示只在有相应文本时使用；纯非交互输出仍是同一份英文摘要，不显示 spinner。

### 2.2 服务生命周期与基础快捷键

- `web` 仍创建同一个 Uvicorn `Server` 与同一 FastAPI app。为避免主线程被 `server.run()` 独占，
  server 在 daemon 工作线程运行；主线程等待 `server.started`、打印摘要并处理终端输入。
  主线程负责 Ctrl+C：将 `server.should_exit=True`，等待优雅退出，超时才设
  `force_exit`。原有 SIGINT 退出语义与端口探测保持不变。
- `q` 与 Ctrl+C 一样只请求 Uvicorn 优雅关闭；`o` 用 `webbrowser.open` 打开同一
  `http://127.0.0.1:port`（显式 `o` 不受 `--no-browser` 的自动打开限制）；`h` 打印
  q/r/o/h/Ctrl+C 帮助；`r` 调 `ProjectState.open_project` 重新读取当前 `source_path` 的
  TOML、模型/台站数据并重建既有状态（数据、缓存、revision）。无文件的内存工程仅警告。
- `cli_ui.TerminalKeyReader` 是标准库小实现：POSIX 用 `termios` cbreak + `select`
  读单键，Windows 用 `msvcrt.kbhit/getwch`；退出时恢复 POSIX termios 设置。
  `is_interactive_terminal` 要求 stdin/stdout 均为 TTY 且 `TERM != dumb`。管道、重定向、
  CI 等非交互会话自动跳过按键读取和启动 spinner，只保留普通状态文字与 Ctrl+C。
  用户按键中的 Ctrl+C 字符（Windows）也按退出处理，作为信号路径的补充。
- `r` 的读取/校验在修改状态前完成（既有 `open_project` 语义）：任何 TOML/schema/数据
  失败只打印 `Reload failed; keeping the previous project: ...`，旧 config、data、
  revision 和可用预览不变。成功时 `open_project` 清缓存、revision+1。

### 2.3 告知已打开的浏览器

- 没有新增 WebSocket/SSE 或 TUI。新增最小只读路由
  `GET /api/project/revision`，返回 `{"revision": N, "reload_generation": G}`。
  （2026-12-19 Final Polish 修订：此前按 revision 变化刷新会让普通资源状态变化
  覆盖未保存草稿；现在只有 `reload_generation` 驱动 `store.load()`，见
  [FINAL-POLISH](../validation/v0.1.0/archive/post-final/FINAL-POLISH.md)。）
- 浏览器 `App` 在页面可见时每 2 秒做轻量检查（`visibilitychange` 也会立即
  检查）；`reload_generation` 与当前 project 不同时调用既有 `store.load()`，从而刷新
  项目和预览。
  页面有 apply 尚未完毕或 save 进行中时本轮跳过，避免删掉在途请求结果；这些完成
  后若 reload_generation 仍不同则重新检查。因为这是用户显式终端 `r`，已自动应用但尚未保存的
  草稿也会按磁盘内容刷新，而非被“dirty”永久遮挡。之前/之后的文件内容由既有
  `open_project` 决定，未引入第二个状态版本系统。
- 没有修改现有 `/api/project`、`save/open` 或 CLI 参数；`refresh` 只增加一个 GET 路由。

### 2.4 范围与兼容性

- `--version` 输出仍为 `seiscanvas 0.1.0`；`init/validate/web` 名称、参数、退出码、
  错误分类与 loopback 约束不变。所有科学 core、Render 和绘图缓存未改。
- `pyproject.toml` 增加直接 `rich>=14.0` 依赖并更新 `uv.lock`；该包在改动前已是
  Typer 的传递依赖。升级/打包测试仍验证 wheel 依赖元数据与离线 clean install。
- 文档新增：README/userguide 的终端状态和快捷键说明、AI 指南英中各 `§1.1 Terminal
  behavior`（不挤占 3 步 Quick Start 的 1200 字上限）、ARCHITECTURE 的 CLI/Revision
  小节、本 ADR 与 CLI-UX 报告。历史文档与截图不重写。

## 3. 被拒绝的替代方案

- 自建全屏 TUI、Textual/prompt_toolkit：超出范围、增加平台/依赖/测试面，拒绝。
- 保留 Uvicorn 全部 INFO 日志再叠加横幅：重复、噪声大，改为 warning 级并仅保留
  我们的一份状态摘要。
- 后台 reload 线程或变更状态后再校验：失败可能损坏当前可用状态，拒绝；保持
  `open_project` 的先载入验证、后原子替换。
- 用 WebSocket/SSE 长连接通知前端：为了一个低频显式动作引入连接生命周期与关闭
  复杂度，不采用；轻量 reload-generation GET 足够，并与现有应用状态/revision 一致。
- 用普通 revision 变化刷新页面（初版实现，Final Polish 已修正）：资源下载完成等
  状态变化只增 revision，会覆盖用户未保存草稿；现在把显式 reload 专用
  `reload_generation` 独立出来，普通 revision 变化不触发 `load()`。
- 试图在非 TTY 强制启用快捷键、使用 termios 替代或依赖 shell 重定向：会造成 CI/
  Windows 不可用或 noise，拒绝；统一 no-op。
- 把浏览器/文档改成英文：需求明确保留双语，只统一终端输出，拒绝。

## 4. 验证

实际/可复现结果在 [CLI-UX](../validation/v0.1.0/archive/post-final/CLI-UX.md)。范围包括：英文无 CJK 的消息测试；
Rich 成功/警告/错误颜色与启动摘要字段；POSIX/Windows 按键读取模拟、非 TTY no-op；
q/r/o/h dispatch；真实 app 的 r 重新读配置+模型数据、失败保留旧状态+revision；
`/api/project/revision`；Chrome E2E 中修改草稿后显式 reload generation 自动刷新；全量
Python/前端/打包回归。macOS 本机无法分配 pty（`OSError: [Errno 1] Operation not permitted`），
因此未声称做过真实终端逐键 PTY 演示；跨平台逻辑由路径模拟与 Windows 单元验证覆盖。
这不是正式发布，版本保持 0.1.0，未 push/tag。

## 5. 最终发布审计补充（2026-12-20）：普通 revision 的仅预览同步

- 原设计只按 `reload_generation` 调用 `load()`，成功保护了草稿；但 Save 与地理缓存
  到达也递增服务端 revision，旧预览的 render id 会被 `/api/query` 以 `409 stale_render`
  拒绝（地图点选报错），而 `load()` 又会替换未保存草稿。两者不能混为一谈。
- 新增 `store.refreshPreview()`：只重新取 `GET /api/project` 与 preview/section 渲染记录，
  更新 `project`/`preview` 元数据并清空 selection/query；**绝不写回 `config`、history 或
  dirty**。watcher 在 `reload_generation` 不变但 `revision !== preview.revision` 时调用它；
  `save()` 在 `saving` 仍为 true 时等待该刷新，避免紧接着的点选使用旧 render id。
- `/api/query` 的 revision 一致性检查（record.revision == state.revision）保持不变；
  前端用“普通 revision 仅刷新预览”保证客户端记录与服务端一致。新增 Chrome 回归：
  Save 后立即地图点选返回 200，且查询 response 的 revision 等于保存后的 revision；
  外部同配置 PUT 的普通 revision 由 2s watcher 刷新预览后点选也为 200；原有“显式
  reload 不覆盖草稿”和“普通资源 revision 保留草稿”用例继续通过。
- 这是异步同步/一致性修复，不增加配置字段、科学逻辑或用户功能。最终数字与证据见
  [RELEASE-VALIDATION](../validation/v0.1.0/RELEASE-VALIDATION.md)。
