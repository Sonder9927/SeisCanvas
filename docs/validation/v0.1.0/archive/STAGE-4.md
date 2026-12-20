# SeisCanvas v0.1.0 — Stage 4 验证与发布准备报告

| 项目 | 内容 |
|---|---|
| 阶段 | Stage 4：真实模型验收与发布准备 |
| 日期 | 2026-12-17（Asia/Shanghai） |
| 验收状态 | **本地加固/发布准备验证通过；最终判定：v0.1.0 开发候选版（development candidate），不是全面验收或已发布版本** |
| 版本 | 0.1.0（未上传、未打 tag、未创建远端 Release） |
| 规范基线 | [`docs/design/SeisCanvas-v0.1.0-Design.md`](../../../design/SeisCanvas-v0.1.0-Design.md)，SHA-256 `90982969ed95ff5f36624f94f2d0c95df25394ab3c4dfc89c54cd1bd643c244b` |
| 实现决策 | [`ADR-0005`](../../../adr/ADR-0005-stage4-release.md) |
| 前置阶段 | [`STAGE-0.md`](STAGE-0.md)、[`STAGE-1.md`](STAGE-1.md)、[`STAGE-2.md`](STAGE-2.md)、[`STAGE-3.md`](STAGE-3.md) |
| 主要变化 | 本地安全中间件、导出 allowlist、上传边界测试、性能 JSON、sdist 验收、架构/用户/开发/发布指南、示例与 CHANGELOG |

> **阻塞性事实必须先读**：没有用户提供的真实 TPWT（12 周期、混合网格、
> NZ 跨日界线）、FFT（P/S 深度切片）或 MCMC（Vs/Vsv/Vsh/各向异性、
> 不确定度）文件；没有完整用户精选 CPT 资产或 `seis` 原始资产；Windows/
> Linux 没有实际安装运行环境（本机没有 Docker/Podman，只有 macOS arm64）。
> 因此真实数据验收、完整白名单和跨平台安装保持 **pending**，本报告不编造
> 实测结果、不把它们标成通过。v0.1.0 只能判为 **development candidate**。
> 完整设计基线 SHA-256 运行前再核对未变。

## 1. 阶段目标、完成与未完成

Stage 4 按规范 §12 做真实模型验收与发布准备。由于真实数据和平台不可得，
按任务要求只能完成合成/代表性模拟及可执行的发布前工程工作，并把不可得的
项明确标记 pending。

本阶段**完成**：

- [x] 本地 API 安全边界：Host 白名单、Origin/Sec-Fetch-Site 检查、对浏览器
  写请求强制 `X-SeisCanvas-Request: 1`（前端自动发）、无 permissive CORS；
  CSP、nosniff、no-referrer、X-Frame-Options、Permissions-Policy。
- [x] `/api/exports/{filename}` 只服务当前进程实际导出并注册的文件；
  绝对 `export.directory` 不再成为任意文件读取入口。
- [x] 上传目录 symlink 逃逸拒绝、解析路径 containment、流式大小限额
  （默认 200 MiB，`create_app(max_upload_bytes=...)` 可测试为小值）与失败
  清理测试；chunk 写入临时文件再原子替换。
- [x] 新增 `tests/integration/test_stage4_security.py` 6 个测试；
  `tests/packaging` 现同时验收 wheel clean-venv install/无 Node 运行和
  sdist 内容。
- [x] 可重复的性能脚本 `scripts/benchmark_stage4.py` 与 JSON 证据：
  33×33×15 合成网格、10°×10°、无地形缓存、20 样本、中位/p95 及明确边界。
- [x] 本地 macOS 实测记录、Linux/Windows **仅解析器 dry-run** 的记录（不
  冒充实机安装）；发布检查清单。
- [x] README 重写为完整 v0.1.0 工作台说明；新增/
  更新 `docs/ARCHITECTURE.md`、`docs/user-guide/README.md`、
  `docs/user-guide/DATA-TEMPLATES.md`、`docs/DEVELOPMENT.md`、
  `docs/RELEASE.md`、`CHANGELOG.md`、ADR-0005；
  `examples/velocity_3d/` 可验证合成工程与 `docs/user-guide/data-templates/` 模板。
- [x] 最终发布判定：本地功能/安全/打包检查通过，**真实数据、完整 CPT、
  Windows/Linux 为 pending；不宣称 DoD 全面满足；不发布**。
- [x] 示例 smoke 测试实际调用 `/api/render/preview`，暴露并修复了
  `station.show_labels=true` 时把长度 1 数组传给 Matplotlib annotate 导致 500
  的 bug；修复后示例与 station 图层回归通过。

本阶段**未完成（pending/不可验证）**：

- 真实 TPWT/FFT/MCMC 的数值验收、失败模式与真实输入对照：**pending**；
  没有用户文件不能制造。`STAGE-3`/§5 的合成 E2E 和本阶段 33×33×15 合成
  基准不能冒充实测。
- 用户精选 CPT 白名单的完整原件与 `seis` 的来源：**pending**；
  unresolved 保持可见，不用 seismic 等相似色带替代。
- Windows、Linux 真实安装/启动/浏览器验收：**未实际覆盖**；只有非执行的
  依赖解析 dry-run。没有声称跨平台通过。
- 设计建议“简单色标 ≤300ms”在“改色后整图重绘”的宽解释下未达到
  （中位约 0.94 s）；仅 lookup 解释达标。见 §3.2 与 ADR-0005。
- WCAG 定量对比度审计、长时间/并发/多用户压力测试、真实低分地形缓存后的
  warm preview（本阶段无地形缓存）没有做；不声称其通过。
- 没有上传 PyPI、创建远端 Release 或推送；没有名称所有权/发布凭据核验。

## 2. 实现清单

| 部分 | 位置 | 内容 |
|---|---|---|
| 本地安全中间件 | [`server/app.py`](../../../../src/seiscanvas/server/app.py) | Host/Origin/Sec-Fetch guard、required header、CSP/安全响应头；`allowed_hosts`、`max_upload_bytes` 测试参数 |
| 导出 allowlist | [`server/state.py`](../../../../src/seiscanvas/server/state.py) | `_exported_files` / `resolve_exported_file`，只在导出成功后注册；下载路由只读该表 |
| 上传边界 | `server/app.py` | symlink uploads 拒绝、resolved containment、流式限额、temp+replace、错误清理 |
| 前端写请求 | [`frontend/src/api.ts`](../../../../frontend/src/api.ts) | 不安全方法自动附 `X-SeisCanvas-Request: 1`；重新 build `web/dist` |
| 安全测试 | [`tests/integration/test_stage4_security.py`](../../../../tests/integration/test_stage4_security.py) | host/Origin/header、CSP、导出 allowlist、symlink、上传限额 |
| 性能脚本 | [`scripts/benchmark_stage4.py`](../../../../scripts/benchmark_stage4.py) | 生成合成 33×33×15；warm map、slice、colormap lookup、改色+重绘、section、cold load、RSS |
| 性能证据 | [`../assets/stage-4-benchmark.json`](../assets/stage-4-benchmark.json) | 本次运行的真实 JSON（机器/参数/全部样本统计） |
| sdist 验收 | [`tests/packaging/test_wheel_acceptance.py`](../../../../tests/packaging/test_wheel_acceptance.py) | 原有 wheel 安装/无 Node 启动 + sdist 必需文件与禁止 dev 产物检查 |
| 示例/模板 | [`examples/velocity_3d/`](../../../../examples/velocity_3d/)、[`docs/user-guide/data-templates/`](../../../../docs/user-guide/data-templates/) | 明确合成的 3-D model/station example、2D/3D CSV、station/earthquake/fault 模板 |
| 文档 | README、ADR-0005、ARCHITECTURE、user-guide、DEVELOPMENT、RELEASE、CHANGELOG | 使用、架构、维护、发布判定与限制 |

## 3. 关键行为和独立验证

### 3.1 安全与离线

- **Host**：`Host: evil.example` 返回 400 `invalid_host`；`localhost:8765`、
  `127.0.0.1:8765` 通过。中间件先于路由/状态改变执行（安全测试中断言
  `/api/render/preview` 被拒且没有副作用）。
- **跨站**：恶意 `Origin: https://evil.example`、`Origin: null` 返回 403；
  `Sec-Fetch-Site: cross-site` 返回 403；同源浏览器上下文但缺
  `X-SeisCanvas-Request` 返回 403 `missing_request_header`；同源头 + header
  成功 200。普通无浏览器头的 TestClient/本地脚本继续工作；响应不含
  `Access-Control-Allow-Origin`。
- **响应头**：静态 `/` 和 `/api/health` 均带 CSP（含 `default-src 'self'`、
  `frame-ancestors 'none'`）、`nosniff`、`no-referrer`、`DENY` 帧策略；
  E2E 在这个 CSP 下全流程通过，说明 bundled UI 仍可运行（style 允许 inline）。
- **导出 allowlist**：从外部绝对导出目录中的 `secret.txt` 请求
  `/api/exports/secret.txt` 得 404，内容没有泄露；由本进程实际导出的 PNG
  可经返回的 URL 得到 200 且与磁盘字节一致；`%2e%2e%2f...` 不命中。tradeoff：
  重启后旧的下载 URL 不保证可再次命中，文件仍在磁盘；由重新导出生成新的
  文件名/记录。
- **上传**：`uploads` 为指向外部目录的 symlink 时返回 400
  `upload_dir_unsafe`，外部目录没有文件；`max_upload_bytes=32` 时 33 字节
  上传返回 413 `upload_too_large` 且不留下部分文件。原有 traversal/sanitize/
  counter 测试继续通过。
- **离线**：启动、模型渲染、保存、导出不要求网络；没有 CDN/远程字体。
  地理 provider 只在用户显式点击下载时发出 HTTPS 请求，并保留 manifest/SHA；
  Stage 2 的隔离 live 下载证据仍有效，本阶段未重新发起真实 provider 下载。

### 3.2 性能基准（实机、真实输出）

文件：[`../assets/stage-4-benchmark.json`](../assets/stage-4-benchmark.json)；
脚本在临时目录生成合成 `model.csv`；运行参数 `--repeats 20`，预热 2 次。
机器：macOS 27.2.1 arm64、Apple M4、16 GB RAM、Python 3.12.11。
基准配置：33×33×15（16,335 行）、区域 `[0,10,0,10]`、`depth=30 km`、
`linear`，默认 `RdBu`，**无地形缓存**（basemap `coordinate_frame_only`）。
时间为单进程 wall-clock，来自脚本 JSON 的实际测量，不是估算：

| 操作（定义） | n | median | p95 | 建议目标 | 结果 |
|---|---:|---:|---:|---:|---|
| warm map：`ProjectState.render_map()` 含 prepared data + Figure + PNG | 20 | **0.9439 s** | **0.9691 s** | ≤1 s | 本机达到，余量约 3% |
| native horizontal slice：`horizontal_slice(...,30.0)` | 20 | **0.01455 s** | 0.01465 s | ≤0.5 s | 达到 |
| colormap resolve：`resolve_colormap("coolwarm")` | 20 | **0.0000508 s** | 0.0000532 s | ≤0.3 s | 达到（仅 lookup 定义） |
| 改色 + 完整 map redraw：update_config + render_map | 8 | **0.9443 s** | 0.9598 s | ≤0.3 s 若指整图 | **未达到**；见说明 |
| 201-sample section：`render_section()` | 20 | **0.0836 s** | 0.1083 s | ≤1 s | 达到 |
| cold load：`load_project_file` + `ProjectState` | 1 | 0.0606 s | — | 无硬目标 | cold 首张预览 0.9709 s |
| peak RSS（本进程） | — | 276.2 MiB | — | 无硬目标 | 记录值 |

解释与限制：

- 本机另用 TestClient 做 10 次 warm `POST /api/render/preview` spot check：
  median 0.9513 s、p95 0.9704 s，和直接 state 测量接近；HTTP/JSON 开销没有
  把本机 median 推过 1 s。报告主要使用可复现的 state 脚本数字。
- 设计中的“简单色标 ≤300ms”含义有歧义。单独 colormap lookup 远低于 300ms；
  用户从 UI 改色后触发的**整图重绘**实测约 0.944 s，**明确超过 300ms**。
  ADR-0005 记录了这一区别；本报告不把 lookup 达标说成“色标修改端到端达标”。
  当前没有 prepared-data/Figure 缓存；颜色修改仍走科学取样和重绘。要继续
  优化属后续工作，不能用降低科学正确性换速度。
- 没有 cached 低分地形；若加上真实地形插值/绘制，时间会变化，未在本机
  测量。没有真实 33×33×15 数据；未测并发、长时或跨平台，不把这些数字
  外推到生产或 Windows/Linux。
- cold load 是同一进程内配置/数据加载，不含 Python 解释器和重依赖导入；
  `cold_first_preview_s` 包含该进程首次预览的 lazy 导入和 render。没有称
  “冷启动 <1s”。

### 3.3 sdist/wheel 与 clean-environment

扩展现有 opt-in packaging 测试：`SEISCANVAS_RUN_PACKAGING=1 uv run pytest
tests/packaging -q` 结果 **2 passed in 60.42s**。

- **wheel**：`uv build --wheel` 建出 0.1.0 wheel；断言包含
  `seiscanvas/web/dist/index.html`、favicon、hashed JS/CSS、
  `project/defaults.toml`、cli 源码和正确 metadata/version，且没有
  `frontend/` 等开发文件。随后在仓库外的新 venv 安装，PATH 中移除 Node.js，
  启动安装的 `seiscanvas` CLI，验证版本/help/init/validate、默认静态 UI、
  `/api/project`、默认 preview、image、query、SIGINT 退出和 init 不覆盖。
- **sdist**：`uv build --sdist` 成功；测试断言 `pyproject.toml`、README、
  LICENSE、CHANGELOG、uv.lock、源树、web dist、frontend source/lock、
  docs(guides)、examples、benchmark script 均在；没有 `.git`/`.venv`/
  `.cache`/`node_modules`/`test-results`/`__pycache__`/`.pyc` 等开发产物。
- wheel 是纯 Python packaging（`py3-none-any`）；依赖仍是平台二进制包。
  这只证明打包结构，不等于 Windows/Linux 运行验证。

### 3.4 跨平台实际范围（不冒充）

- 实际安装/运行：**macOS 27.2.1 arm64、Apple M4、16 GB RAM**（本机）。
- 没有容器/Podman/Docker 或其他可用 Windows/Linux 运行时；未在这些平台
  做实际安装/启动/浏览器验证。
- 额外做了非执行的解析器 dry-run：
  `uv pip install --dry-run --python-platform x86_64-unknown-linux-gnu
  --python-version 3.12 .` 与
  `... --python-platform x86_64-pc-windows-msvc ...` 都 exit 0，
  Linux 解析 52 个包、Windows 解析到对应 wheel（Windows 额外 colorama）。
  **dry-run 不是安装、不是运行、不是兼容性验收**；平台仍标记未验证。

### 3.5 文档、示例与可复现性

- README 从 Stage 1 状态改写为 v0.1.0 development candidate 的完整入口；
  `docs/ARCHITECTURE.md` 记录真实模块、配置→preview 路径、状态失效、渲染、
  前端事件/竞态、安全边界和限制；`docs/user-guide/` 是实际 UI 操作指南与
  数据模板；`docs/DEVELOPMENT.md`/`docs/RELEASE.md` 给维护/发布流程与
  “不 push 不发布”的门槛；CHANGELOG 与 ADR-0005 记录变化/取舍。
- `examples/velocity_3d/seiscanvas.toml` 已用
  `uv run seiscanvas validate examples/velocity_3d/seiscanvas.toml` 验证
  （schema v1、model 1、region [0,2,0,2]）；它和模板都明确标注 synthetic。
- 本轮最终改动后的 Python 全量、前端类型/构建/E2E 和 packaging 还在 §4
  记录；stage 0–3 的报告保持之前证据，不复写历史结论。

### 3.6 示例 smoke 测试发现的问题（已修复）

把 README 的合成示例实际通过 `/api/render/preview` 冒烟渲染时，发现
`station` 图层的 `show_labels=true` 路径把 `_transform_cartopy` 返回的长度 1
数组直接作为 Matplotlib `annotate(xy=...)`，新版 Matplotlib 抛
`TypeError: only 0-dimensional arrays can be converted to Python scalars`，接口
返回 500。修复：按站点索引改传标量 `(float(x[i]), float(y[i]))` 坐标。扩展
`test_station_and_fault_layers_are_drawn_and_reported` 使用真实站名并开启
`show_labels`，并新增 `test_stage4_examples.py` 真正加载/预览
`examples/velocity_3d` 工程（station available、图宽度 > 0、图像可取）。
这不是放宽错误：异常路径没有被吞掉，只是把标注坐标改成绘图 API 要求的标量。
修复后全量 205 passed（含新增示例测试）。

## 4. 实际命令、结果和最终证据

环境沿用 Stage 2/3 记录：macOS 27.2.1 arm64、Python 3.12.11（uv）、
Node 24.24.0、Chrome 160、Playwright 1.66.0。命令从仓库根执行，除非注明。

### 4.1 Lint 和 Python 全量

```bash
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv run ruff check src tests
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest -q
```

实际输出：

```text
All checks passed!
205 passed, 2 skipped in 64.33s (0:01:02)
```

2 skipped 都是 opt-in 的 packaging 测试（未设 `SEISCANVAS_RUN_PACKAGING=1`）；
单独运行 packaging 的结果见 §4.3。205 包含之前 198 + 本阶段 6 个安全测试 + 1 个示例 smoke test。
Stage 0/1/2/3 的科学、API、工程与安全回归均在这次全量内。

### 4.2 前端与真实浏览器（安全 header 后的重跑）

```bash
cd frontend
npm run typecheck
npm run build
npm test
MPLCONFIGDIR="$PWD/../.cache/mpl" npm run e2e
```

实际结果：

```text
tsc --noEmit 通过
vite build：27 modules；JS 289.04 kB (gzip 87.53 kB)；CSS 14.76 kB
Test Files 2 passed (2) / Tests 12 passed (12)
10 passed (1.1m)
```

E2E 是 Stage 3 的 5 个场景 × 2 个 Chrome 视口（1280×800 DPR1、1440×900
DPR2），这次在加入 `X-SeisCanvas-Request` 与 Host/Origin 中间件、重新
build 的 dist 上重跑通过。它覆盖完整的空工程→上传/检查/添加模型→色标
固定范围/reverse→nearest→undo/redo→Split→按地图选 A/A′→Ctrl+S→
reload→CPT 上传→PNG 导出/下载，缺文件 422→撤销恢复，以及延迟旧
preview 的序号守卫；真实截图在 `docs/validation/v0.1.0/assets/stage-3-*.png`。
本阶段没有新增截图取代它们。

### 4.3 Packaging（wheel + sdist）

```bash
SEISCANVAS_RUN_PACKAGING=1 UV_CACHE_DIR="$PWD/.cache/uv" \
  MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest tests/packaging -q
```

实际结果：

```text
2 passed in 60.42s
```

其中 1 个是干净环境 wheel 安装/无 Node 启动/CLI+API 验收，1 个是 sdist
内容与禁止产物检查。最终 `uv build` 的本地产物见 §4.4。

### 4.4 构建产物

最终从本轮文档完成后的 clean-ish 工作树运行 `uv build`（输出在 ignored
`dist/`，不提交），并用 `shasum -a 256 dist/*` 记录本地哈希：

`uv build` 退出 0 并输出 `dist/seiscanvas-0.1.0-py3-none-any.whl` 与
`dist/seiscanvas-0.1.0.tar.gz`；`shasum -a 256 dist/*` 由上述命令直接生成。
本报告属于 sdist 内容，若把 sdist 自己的 SHA 写进这份文件，修改文本会立刻
改变该 SHA；因此不内嵌“永久” sdist 哈希，发布时应针对最终冻结 commit/产物
重新计算并单独记录。wheel 是 `py3-none-any`；sdist 的必需内容/禁止 dev 产物
由 §4.3 的 packaging 测试检查（2 passed）。在本次构建时观察到的产物大小约
220 KB (wheel) 与 2.7 MB (sdist)。

### 4.5 性能证据

见 §3.2 与 [`../assets/stage-4-benchmark.json`](../assets/stage-4-benchmark.json)。
再次生成：

```bash
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" \
  uv run python scripts/benchmark_stage4.py --repeats 20 \
  --output docs/validation/v0.1.0/assets/stage-4-benchmark.json
```

JSON 记录 timestamp `2026-12-17T15:27:32Z`、模型尺寸、basemap 状态、n、
min/median/p95/max、cold/Section/RSS；报告 §3.2 直接引用其数字，没有另外
“手调”样本。`cold_load`/`cold_first_preview` n=1，不假装统计显著。

## 5. 规范 §12 Stage 4 验收逐项对照

| 规范项 | 证据/实际结果 |
|---|---|
| 真实 TPWT（12 周期、混合网格、NZ 跨日界线） | **pending**：没有用户文件；未用合成结果冒充 |
| 真实 FFT（P/S 深度切片） | **pending**：没有用户文件 |
| 真实 MCMC（Vs/Vsv/Vsh/各向异性/不确定度） | **pending**：没有用户文件；没有做真实不确定度验收 |
| 记录输入来源、参数、对照、失败模式 | 合成示例/模板明确标注来源是合成的；真实输入来源无法记录（pending）；失败模式：缺文件 422、无效上传、section/失败预览、4xx/5xx 错误透传/结构化、Stage 2 的 provider 失败等在测试/报告中 |
| 核对用户精选 CPT 与原始资源 | 证据只有实际 registry 的 13 个色标与 CPT parser；**完整白名单/`seis` pending** |
| 性能基准 | 脚本+JSON 已运行；warm map/slice/lookup/section 达标（本机、无地形）；改色+重绘 0.944s 未达到 ≤300ms 解释；记录而非隐瞒 |
| 跨平台 wheel 安装（macOS/Win/Linux，记录未覆盖） | macOS arm64 实际通过；Windows/Linux **未实际安装**，仅解析器 dry-run，未标通过 |
| 安全与离线检查 | 6 个安全测试通过；loopback/Origin/Host/header/CSP/upload symlink+size/export allowlist；离线启动和渲染路径在 E2E/测试中成立；provider 下载仅显式动作 |
| README/用户指南/示例配置/数据模板/架构/开发/release 文档/CHANGELOG | 全部新增/更新并在 sdist 检查；示例 validate 通过；文档链接到证据与 pending |
| 构建并验证 sdist/wheel、检查包内容 | packaging 2 passed；sdist/wheel 必需内容/禁止产物已断言；无 Node clean install 通过 |
| 实际名称/授权确认后才发布 | 仓库 MIT/author 声明；没有用户对 PyPI/发布后的名称与授权的确认；**未上传/未 tag/未 remote release** |

## 6. 最终发布判定

**判定：v0.1.0 是 development candidate / 本地验收候选；不是全面验收通过的
公开 release。**

- 代码、合成 E2E、Stage 0–3 的数值/科学回归、Stage 4 安全加固、sdist/wheel
  构建检查以及 macOS clean-venv 安装已经自测通过；可用于本机评审和受控试用。
- 由于 §1 的 pending（真实 TPWT/FFT/MCMC、完整 CPT/`seis`、Windows/Linux
  实际安装）以及性能的宽解释未达标，不能按 Definition of Done 宣称
  “全面验收的 v0.1.0”。
- 没有执行 push、tag、PyPI 上传或远端 Release；名称和 MIT 授权只在本仓库
  声明。用户明确确认前不得发布。
- 后续关闭 pending 所需的输入：真实数据文件及来源/许可、精选 CPT 与 `seis`
  原始资产、可用 Windows/Linux 环境；然后重新运行
  `docs/DEVELOPMENT.md` 的全量命令和 `docs/RELEASE.md` 检查，并把结果另记。
  若用户接受以 development candidate 发布，必须显式记录豁免和未被验证项，
  不能自动将它改写成 “fully accepted”。

## 7. 复现命令汇总

```bash
# 仓库根
uv sync
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv run ruff check src tests
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest -q
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" \
  uv run seiscanvas validate examples/velocity_3d/seiscanvas.toml

# frontend（按 DEVELOPMENT.md 的 npm_config_cache/MPLCONFIGDIR 设置）
cd frontend && npm run typecheck && npm run build && npm test
MPLCONFIGDIR="$PWD/../.cache/mpl" npm run e2e

# packaging + performance
cd ..
SEISCANVAS_RUN_PACKAGING=1 UV_CACHE_DIR="$PWD/.cache/uv" \
  MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest tests/packaging -q
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" \
  uv run python scripts/benchmark_stage4.py --repeats 20 \
  --output docs/validation/v0.1.0/assets/stage-4-benchmark.json

# 本地构建（不发布）
rm -rf dist && UV_CACHE_DIR="$PWD/.cache/uv" uv build
```

详细维护/发布门槛见 [`../DEVELOPMENT.md`](../../../DEVELOPMENT.md)、
[`../RELEASE.md`](../../../RELEASE.md) 和 [`../ARCHITECTURE.md`](../../../ARCHITECTURE.md)。
