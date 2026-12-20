# SeisCanvas v0.1.0 — CLI Terminal UX Validation

> 2026-12-19 Final Polish note: 本报告记录的“revision watcher”已被显式 `reload_generation` 取代；最新统一验证见 [FINAL-POLISH](FINAL-POLISH.md)。此文件保留下方 2026-12-18 的原始过程记录。

- 日期：2026-12-18（Asia/Shanghai）；实现基于前一轮 `7eb026e` 之后的未提交本地改动，本报告随本轮本地提交。
- 范围：统一英文 CLI 输出、Rich 轻量终端呈现、启动摘要、`q/r/o/h` 快捷键、安全 reload、
  非交互降级与浏览器 revision 更新。版本保持 **0.1.0**，没有正式 Release/tag/push。
- 环境：macOS 27.2.1 arm64；Python 3.12.11（uv）；Rich 15.0.0；Typer 0.29.4；Uvicorn 0.58.0；
  Click 8.5.1；Node v24.24.0；Chrome Playwright。未在 Windows/Linux 真机执行（见 §5）。

## 1. 实际执行的结果

| 检查 | 实际结果 |
|---|---|
| `uv run ruff check src tests scripts` | exit 0；All checks passed |
| `uv run pytest -q` | **325 passed, 2 skipped in 150.32s** |
| `uv run python scripts/check_docs_links.py` | 429 relative links in 47 files relative links (1 image), all resolve |
| `uv run python scripts/check_ai_configuration_guides.py` | 6 pass, 8 fail; parity OK（2 guides） |
| `uv run python scripts/export_ai_config_schema.py --check` | exit 0 |
| `cd frontend && npm run typecheck` | exit 0（含原有 geography E2E 类型修复） |
| `cd frontend && npm test` | 12 passed（2 files） |
| `cd frontend && npm run build` | exit 0；新 `index-*.js` / CSS 写入 `src/seiscanvas/web/dist` |
| `cd frontend && npx playwright test` | **42 passed**（3.2m；原 40 + CLI-revision watcher 2） |
| `SEISCANVAS_RUN_PACKAGING=1 … uv run pytest tests/packaging -q` | **2 passed in 192.88s**（clean venv、无 Node、socket-blocked wheel、installed CLI smoke） |
| `uv build` | success；wheel **2,465,052 B** / sdist **~3.87 MB (3,865,207 at capture) B**（sdist 受本报告文本影响可有小几字节浮动） |

## 2. Rich 启动摘要与英文输出的实际观察

命令行帮助/应用入口通过 Rich 打印同一格式的英文状态；实际运行非交互的
`python -m seiscanvas web --no-browser --port <free>` 后（隔离 MPL 缓存）看到：

```text
SeisCanvas 0.1.0
Config  /private/var/folders/.../seiscanvas.toml
Models  0
URL  http://127.0.0.1:63654
Status  running
Press Ctrl+C to stop. Keyboard shortcuts are disabled in this non-interactive
terminal.
```

缺少工程文件时 `Config  No seiscanvas.toml found; using an in-memory project
(nothing written).`，仍打印同一摘要。`Config` 使用 Rich `soft_wrap`，真实完整路径可
作为连续字符串读取，不被固定 80 列 truncate。启动摘要只在 Uvicorn `server.started`
为 true 后打印；`log_level="warning"` + `access_log=False` 去掉重复的 Uvicorn
startup/access 信息，实际 warning/error 保留。`NO_COLOR`/非 TTY 由 Rich 自动降级，
但文本与格式不变。

测试证据（`tests/unit/test_cli_ui.py`，11 cases）：

- `Success` / `Warning` / `Error` 分别用绿/黄/红的 ANSI 样式；强制 standard 颜色
  捕获可验证（当前会话有 `NO_COLOR=1`，故普通捕获无颜色是预期的 NO_COLOR 行为）。
- `print_startup` 包含 `SeisCanvas 0.1.0`、完整 Config 路径、Models/数字、URL、
  Status/running 和交互按键提示；非交互版本只提示 Ctrl+C 且明确“shortcuts are
  disabled”，不含 `Press h for shortcuts`。
- `print_shortcuts` 包含 q/r/o/h/Ctrl+C 与动作。
- CLI 源码 `cli.py`/`cli_ui.py` 无 CJK 字符；`tests/integration/test_cli.py` 检查
  `--version`、`--help`、`web --help`、init 成功、validate 缺失/无效错误的实际
  output 都不含 CJK。既有 `init`/`validate`/`web` 错误断言已从旧中文更新为英文。

## 3. 快捷键、非交互与 reload 的实际验证

### 3.1 键读取与 dispatch

- `TerminalKeyReader` 的 POSIX 路径：用 fake `termios`/`tty`/`select`/`os.read` 验证
  `tty.setcbreak(fd)`、单键读取、`__exit__` 以 `TCSADRAIN` 恢复原 termios 属性。
- Windows 路径：把 `os.name` 设为 `nt` 并注入 fake `msvcrt`，验证 `kbhit/getwch`、
  跳过 `\x00/\xe0` 功能键码对和单键返回。Windows 上没有做真机验证（§5）。
- `is_interactive_terminal` 要求 stdin 与 stdout 都是 TTY 且 `TERM != dumb`；非 TTY
  reader 是 no-op。普通测试/子进程（stdout pipe）日志含 “Keyboard shortcuts are
  disabled in this non-interactive terminal”，无 spinner / 无快捷键提示。
- `_run_interactive_keys` 用 fake reader 的按键序列 `h,o,r,q`：依次调用 help/browser/
  reload，q 设 `server.should_exit=True` 并退出循环。Ctrl+C 仍由主线程捕获后
  `_stop_server(server, thread)` 优雅关闭；原 `test_web...exits_cleanly_on_sigint`
  仍通过（子进程返回 0）。

### 3.2 重读配置/模型与失败保留

`tests/integration/test_cli_controls.py` 用真实 `create_app`/`ProjectState`：

1. 写入一个合法小表模型（`reload-model`，CSV 最大值 4），加载后 `revision=1`。
2. 改写同名 TOML 的 project name 和模型 CSV（最大值 14），调
   `_reload_project(application)` → True；`state.config.project.name` 变为 After，
   `state.data.models["reload-model"].dataset["vs"]` 最大值变为 **14.0**，
   revision+1，`GET /api/project/revision` 返回该 revision，`GET /api/project`
   project name 为 After；stdout 有 `Reloaded project:`。
3. 再写一个引用缺失模型 CSV 的配置，调用 `_reload_project` → False；原 config/data
   object 和 revision 均未变，stdout 是 `Reload failed; keeping the previous project: ...`。
4. 无 `source_path` 的内存工程 reload → False，状态/revision 不变，提示
   `No project file to reload`。

因此回退语义来自 `open_project` 的“先读完和校验，后原子赋值”；没有先清状态再失败。

### 3.3 浏览器自动更新

- 后端新增最小 `GET /api/project/revision`；不改变 `/api/project` 等旧路由。
- Chrome E2E `frontend/e2e/cli-controls.spec.ts`（两个 viewport，共 2 个新增）：
  page 打开一个磁盘 TOML（Before），用 UI 改成 `Draft before CLI reload` 并等
  `PUT` 完成，使前端处于 dirty/未保存但已应用状态；改写磁盘 TOML 为 After 并调用
  同 `state.open_project` 的 `/api/project/open`（CLI r 的服务器效果），**不刷新页面**，
  2 秒 revision watcher 在约 2–3 s 内将顶栏工程名自动更新为 After，预览仍可用。
  因此该测试覆盖了“显式 CLI reload 即使有已自动应用的 dirty 草稿也会刷新”的
  决策；只有 `applyPending/applyPhase=applying/saving` 在途时才跳过。
- 全量 `npx playwright test` 42 passed（原 40 + 该 2 个）。

## 4. 实现中发现的失败项与修正

1. **旧中文断言过期**：改为英文后最初 7 个 CLI 测试失败（旧中文 output 断言）。
   更新 `tests/integration/test_cli.py`、`test_project_data_and_validation.py`、
   `test_stage1_api.py`、`tests/packaging/test_wheel_acceptance.py` 的断言为英文；
   没有为通过测试保留中文。
2. **启动就绪与 SIGINT 的竞态**：server 线程刚设 `started=True` 时测试健康检查已成功，
   SIGINT 可能在主线程打印摘要前到达，导致日志只有 Matplotlib 缓存的提示。修正为
   KeyboardInterrupt 分支若 `server.started` 就仍调用 `report_running()`，并在摘要
   后显式 flush。之后非交互 subprocess 测试持续通过。
3. **Rich 表格把长路径截断**：早期用 grid 改列宽时路径被截到 80 列且标签被缩成 `C…`；
   改用无边框的 Text 行，Config 行用 `soft_wrap=True`，实际日志包含完整路径。
4. **Quick Start 长度回归**：把终端行为加到 AI Guide §1 后该节从约 1099 增至
   1914 字符，被现有 `<1200` 测试拒绝；将终端段移至 `## 1.1 Terminal behavior` /
   `## 1.1 终端行为`，Quick Start 仍 3 步并通过。
5. **TypeScript E2E helper 类型**：加入 revision watcher 后全量 `npm run typecheck`
   揭示上一轮 geography E2E 的未用 `page` 参数与 `Promise<string[]>` 回调类型错误；
   已修 helper 签名，`npm run typecheck`/`build` 均为 0。
6. **真实 PTY 不可用**：曾用 `pty.openpty()` 做逐键实机 smoke，在本环境得到
   `OSError: [Errno 1] Operation not permitted`（此前一次为 `out of pty devices`），
   因此没有伪造通过。按键读取改为 fake termios/msvcrt 单测 + dispatch 单测；
   非交互模式与 Ctrl+C 用真实子进程验证（§1/§3）。真实桌面终端的逐键交互是未验证项。

## 5. 尚未验证 / 明确边界

- **没有在 Windows、Linux 真机运行**本 CLI 的 TTY/msvcrt/信号路径；只有 macOS 上的
  非 TTY 子进程、fake POSIX/Windows 单测。跨平台单元逻辑存在，不等于实机验证。
- **没有真实 TTY 的逐键端到端演示**：本环境不能分配 pty（§4.6）；因此 `q/r/o/h`
  的用户实际按键→长驻服务路径只由 dispatch + key-reader 模拟及浏览器 revision E2E
  组合验证。`o` 的 `webbrowser.open` 失败/成功用 monkeypatch 测；未实际拉起桌面浏览器。
- 非 TTY 时“禁用动态界面”由代码路径与子进程输出确认（无 spinner、非交互提示），
  没有在 Windows CI shell 里另跑。
- 未验证所有终端模拟器（例如 Windows Terminal、tmux、WSL）的颜色/快捷键表现；
  `NO_COLOR` 和 `TERM=dumb` 的降级有测试/分支，不声称覆盖每种 TERM 数据库。
- 未改变正式发布状态、版本号、科学算法、CLI 参数语义、Web API 旧合同或浏览器语言；
  仍为 v0.1.0 local development candidate，等待用户真实模型测试与最终验收。

## 6. 相关文件与文档

- 用户文档：[README](../../../../../README.md) · [用户指南](../../../../user-guide/README.md)；AI 双语指南：
  [English](../../../../ai/CONFIGURATION.md) / [简体中文](../../../../ai/CONFIGURATION.zh-CN.md)
- 决策：[ADR-0014](../../../../adr/ADR-0014-cli-terminal-ux.md)；实现：
  `src/seiscanvas/cli.py`, `src/seiscanvas/cli_ui.py`, `src/seiscanvas/server/app.py`,
  `src/seiscanvas/server/schemas.py`, `frontend/src/App.tsx`, `frontend/src/api.ts`
- 新测试：`tests/unit/test_cli_ui.py`, `tests/unit/test_cli_helpers.py`（新增用例），
  `tests/integration/test_cli_controls.py`, `frontend/e2e/cli-controls.spec.ts`；
  更新了英文输出断言和 `tests/packaging/test_wheel_acceptance.py`
- 复现命令：见 §1；`uv run pytest -q tests/integration/test_cli.py
  tests/integration/test_cli_controls.py tests/unit/test_cli_ui.py
  tests/unit/test_cli_helpers.py`；`cd frontend && npx playwright test e2e/cli-controls.spec.ts`；
  `SEISCANVAS_RUN_PACKAGING=1 … uv run pytest tests/packaging -q`
