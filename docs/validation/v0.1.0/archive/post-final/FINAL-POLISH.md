# SeisCanvas v0.1.0 — FINAL-POLISH

- 日期：2026-12-19（Asia/Shanghai）；基于 `96f3dbf`（CLI terminal UX）之后的本地改动。
- 范围：Colorbar 数值输入步长、地形启动/改区域获取审计、CLI reload 与浏览器 revision 更新
  的未保存设置保护；只做易用性修正。版本保持 **0.1.0**，无新依赖、无新增科学/绘图功能、
  未 push/tag/发布，等待真实模型最终验收。
- 环境：macOS 27.2.1 arm64，Python 3.12.11（uv），Node v24.24.0，Chrome Playwright。
- 相关历史：前轮 [GEOGRAPHIC-RESOURCES](GEOGRAPHIC-RESOURCES.md) 的真实 ETOPO/Natural Earth
  网络证据仍有效；前轮 [CLI-UX](CLI-UX.md) 的快捷键/重载证据仍有效，但其“按 revision
  刷新”做法被本报告 §3 的显式 `reload_generation` 取代。旧报告保留原始过程记录并加
  了 supersession note。

## 0. 摘要

| 项目 | 实际结果 |
|---|---|
| 共享色标步长 | 新 `frontend/src/numericSteps.ts`；按 quantity / variable / units / representation / current range 计算；无硬编码 per-field 分支 |
| 适用界面 | 地图/统一剖面 `最小值/最大值/中心值`、上/下区双色标 `最小值/最大值` 共用；水平切片、垂直剖面、split-depth/split-Moho 双色标覆盖 |
| 自由精度 | `step` 仅作 HTML arrow/spinner 提示；输入 `4.123456` / `100.123456` 原样提交；`ticks` 逗号列表独立、不按步长取整 |
| 地形修复 | startup（含 saved project 已有 visible auto topography）、open/reload、enable、map.region change 均按缺失 provider/region 自动排后台任务；有效缓存、active job、无关编辑不会重复下载；不阻塞 drawing |
| reload 修复 | 普通 revision 不再驱动浏览器 load；只有成功 `open_project` 递增的 `reload_generation` 会刷新；资源下载完成不会覆盖未保存草稿 |
| 全量 Python | **327 passed, 2 skipped in 143.34s**（opt-in packaging 单独运行） |
| 前端 | typecheck 0；Vitest **20 passed**（3 files）；Chrome E2E **44 passed**（5.1m） |
| 打包 | `SEISCANVAS_RUN_PACKAGING=1 …` → **2 passed in 47.11s** |
| 文档/格式 | ruff clean；`check_docs_links.py` **444 relative links (1 image) in 48 files, all resolve**；AI guide 6 pass/8 fail parity OK；schema snapshot --check exit 0 |
| 最终构建 | `uv build` 成功；wheel **2,466,769 B**；sdist **~3.88 MB (3,879,603 B at capture)** |

## 1. Colorbar 数值输入步长（共享逻辑）

### 1.1 之前的缺口

`NumberField` 的 `step` 默认为 `"any"`，Colorbar 的 min/max/center 没有给上下文步长；
虽然 `NumberField` 的 `onCommit(Number(trimmed))` 原本不会把输入按步长量化，但箭头微调也没有
按物理量/单位给出合理增量。只有数值输入，没有统一的字段语义判定。

### 1.2 实现

- 新增 `frontend/src/numericSteps.ts`，导出 `colorbarInputStep(context)` 与
  `ColorbarStepContext`。输入来源为当前预览的 variable/quantity、canonical display unit、
  representation、mode、vmin/vmax；quantity 从 resolved `ProjectSummary` 或 config 的
  variable/model quantity 取得。
- 规则顺序：**相对表示或 `%` 相对单位** → 0.1 percentage points；velocity-unit 的
  **misfit** → 10 m/s（canonical km/s 时为 0.01）；velocity-unit 的 **uncertainty/error/stddev**
  → 0.01 km/s 或 10 m/s；**absolute velocity** → 0.1 km/s 或 100 m/s；其他变量用当前
  显示范围约 1/100 的 1‑2‑5 nice step。单位支持 canonical (`km/s`, `m/s`, `%`) 及常见
  非 canonical 写法（`km s-1`, `m s^-1` 等）。
- `ColorPanel` 的 `最小值`、`最大值`、`中心值` 均用该 step；`colorbarQuantity` 优先用
  resolved variable quantity，失败回退到 config model/variable quantity。统一剖面时使用
  `sectionPreview.metadata.section` 的 model/variable/units/representation/mode 与
  section color_scale 的范围（避免误用地图变量 context）；split 模式下 global colorbar
  仍按 map context，双色标由各 band 自己计算。
- `SectionBandEditor` 接受同一个 `ColorbarStepContext`；上区/下区 band 的单位与
  preview vmin/vmax 合并传入 `colorbarInputStep`。split_depth 与 split_moho 都走同一组件，
  因而没有单独硬编码。
- `NumberField` 原样提交 `Number(text)`，不按 `step` 取整；浏览器只把 step 用作
  arrow/spinner increment。明确的 `色条刻度` 仍是独立逗号分隔文本，后端没有用步长生成
  或量化 ticks。ColorPanel 增加一句界面提示，明确“步长只作微调，可输入任意合法精度，
  色标范围与色条刻度分别设置”。
- 未改变 `ProjectConfig` schema、colorbar 色彩/数值计算、backend color scale 或导出。

### 1.3 针对性验证

```bash
cd frontend && npm test
# 3 files / 20 passed: format 3 + geometry 9 + numericSteps 8
cd frontend && npx playwright test e2e/colorbar-steps.spec.ts
# 2 passed (two viewports, 55.0s standalone)
```

`numericSteps.test.ts` 的 8 cases 覆盖：absolute velocity km/s 0.1 与 m/s 100；relative
velocity anomaly 0.1；uncertainty km/s 0.01 与 m/s 10；misfit m/s 10 与 km/s 0.01；
uncertainty/misfit 不与 absolute velocity 混淆；anisotropy `%` 0.1；generic density 2–3→0.01、
depth 0–100→1、temperature −10…10→0.2；空/退化范围不产生 0/NaN；非 canonical velocity unit。
`NumberField` 已有 commit 路径不做取整。

`colorbar-steps.spec.ts`（Chrome）实际验证了：合成 MCMC/FFT 工程初态相对速度 step `0.1`；
`中心值` step `0.1`；切换模型/变量后 absolute vsv `0.1`、uncertainty `0.01`、anisotropy
`0.1`；section uniform `0.01`；切 split_depth 后上/下区 min/max 均 `0.01`。它还填写
最小值 `4.123456`、最大值 `100.123456`、ticks `4.123456, 50.654321, 100.123456`，通过
`GET /api/project` 断言 config 中三组数值**完全原样**，未被 step 取整。`H` 的 E2E helper
曾把返回 string[] 的 selectOption 回调标成 Promise<void> 导致 build 失败，已改为
Promise<unknown>；重新 build 后才运行 E2E。

## 2. 地形资源获取机制检查

### 2.1 发现的实际缺口

原实现只在 `PUT /api/project` 后调用 `schedule_auto_terrain_downloads(previous)`，且逻辑是
“只有从隐藏变显示才排任务”。因此：

1. 启动时已有可见 `source="auto"` `topography` 且缓存缺失 → **不排队**（`create_app` 未调度）；
2. 已可见地形，用户把 `map.region` 改到无缓存区域 → **不排队**（前后都 visible，旧判断跳过）；
3. 通过 CLI `r`/打开工程读到可见 auto 地形 → 同样没有启动需求调度。
4. 仅因为“可见性未变”跳过，也掩盖了缓存实际缺失的重试场景。

### 2.2 修复

- `state._missing_auto_terrain_requests(config)`：扫描可见且 `source="auto"` 的 terrain layer，
  解析 provider（缺省 60s），用 `valid_cache_entry(...)` 验证 provider + dataset version
  + 当前 `map.region` 的完整 manifest 和文件 SHA；只有 verified cache 缺失才记为
  `(provider_id, rounded_region)` 需求集合（去重）。
- `schedule_auto_terrain_downloads(previous)` 改为 `after_missing - before_missing`：每次只在
  “新增的缺失 provider/region 需求”上调用后台 manager.start。`previous=None` 用于 startup
  或显式新工程；同待下区重复调用、同缓存命中、无关色标/深度/样式更新都不会重复下载。
  未变化且失败的请求不会在无关 PUT 后自动反复重试；用户可以按既有重试按钮显式重试。
  `GeoDownloadManager` 的 active provider+bounds 去重仍是第二道保险。
- 调用点：`create_app` 新建 manager 后 `schedule_auto_terrain_downloads(None)`（新增可选
  `auto_terrain` 参数，默认 True；直接构造专用 fixture 的现有测试显式 `auto_terrain=False`），
  `open_project` 成功后调度，`update_config` 仍由现有 app PUT 路由在成功后比较 previous。
  下载在 daemon 作业线程，启动/update/render 不会等待 HTTP；render 仍只读已存在缓存，
  失败时基础地图和模型预览继续画。
- Provider URL/缓存格式未变：区域 bbox 仍四舍五入 4 位小数；同一区域缓存命中不联网；
  更改 depth/period/colormap/linewidth 不会变 cache key。下载完成只 bump revision 并清
  render cache（不改变用于前端 reload 的 reload_generation）。

### 2.3 针对性验证

```bash
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest -q \
  tests/unit/test_geo_builtin.py tests/integration/test_geographic_resources.py
# 10 passed (7 + 3)
```

- `test_auto_terrain_demand_tracks_enable_and_region_change_once`：默认隐藏 topography
  的 startup `schedule(None)` 无 job；启用后才有一个旧区域 job；同配置/同区域再次调度
  无新增；改 `map.region` 产生且仅产生新区域的一次 job。
- `test_startup_schedules_enabled_missing_terrain_but_skips_valid_cache`：把
  `GeoDownloadManager.start` 换成记录替身后 `create_app(visible topo)` 确实排一次
  60s 区域；用 `publish_cache_bytes` 建立同 provider/version/region 的有效 manifest 后
  再 startup 无 job。
- `test_project_put_schedules_missing_terrain_on_enable_and_region_change`：经真实
  `/api/project` PUT（不是只调 state 方法）验证 enable 排一次、region change 排新
  region 一次、重复 latest PUT 不再排；这是 `client` 夹具、无联网替身。
- 既有 `test_missing_or_failed_topography_does_not_block_bundled_basemap` 继续通过：
  visible 但无缓存时 `basemap_and_coastline`、topography `unavailable/no_local_resource`、
  warnings 为空。前轮真实 NOAA 60s 下载/缓存复用证据未重复联网，继续由
  [GEOGRAPHIC-RESOURCES](GEOGRAPHIC-RESOURCES.md) §2 支撑；本轮未宣称新的网络观测。

## 3. CLI reload 与前端 revision 更新保护

### 3.1 发现的问题

CLI `r` 成功调用 `ProjectState.open_project` 后 revision+1；前端 2s watcher 只看
`revision > project.revision` 便调用 load。但**普通资源状态变化也会 bump revision**
（如地理下载完成 `invalidate_geographic_cache`、PUT/预览状态变化），所以未保存草稿可能被
误判为“外部重载”并被 `load()` 用服务器状态覆盖。CLI 的 `q/r/o/h`/失败回退机制本身不变。

### 3.2 修复

- `ProjectState` 新增显式 `reload_generation`（初始 0），**只在成功的 `open_project`**
  递增（CLI `r` 和打开/重载文件走同一路径）。`update_config`、下载完成后的
  `invalidate_geographic_cache`、save、render 只 bump 旧的 revision，不变 generation。
- `ProjectResponse` 和 `GET /api/project/revision` 增加字段，endpoint 现在返回
  `{"revision": N, "reload_generation": G}`（旧 revision 字段继续可用）。前端类型同步。
- `App` 的 2s visible-only 轻量 watcher 改为仅在 `reload_generation` 与当前 project
  不同时调用既有 `store.load()`；普通 revision/资源状态变化不刷新，不覆盖未保存设置。
  apply 在途、applyPending 或 saving 时仍跳过本轮避免丢在途结果；已应用但未保存的
  draft 在显式 reload generation 改变时仍会按磁盘内容刷新（用户显式 `r` 的语义）。
  没有新增 WebSocket、SSE、依赖或第二套状态。
- CLI `_reload_project` 代码与快捷键分发未改语义：无文件仅 warning；失败（含模型数据
  缺失）保留旧 config/data/revision/reload_generation 和可用状态；成功打印
  Reloaded project 并触发调度。`q/o/h/Ctrl+C` 和原单测/CLI 回归通过。

### 3.3 针对性验证

- `tests/integration/test_cli_controls.py`：成功后 generation0→1，revision+1；调用
  `state.invalidate_geographic_cache()` 只令 revision 再+1、generation 仍为1；失败重载后
  config/data/revision/generation 全部不变；内存工程 warning/revision不变。
- `frontend/e2e/cli-controls.spec.ts`（2 viewport）：在已应用未保存的工程名草稿后，
  用 Playwright route 返回“revision+999、reload_generation 不变”的响应；等过一个
  2.6s watcher 周期，顶栏仍是草稿，证明普通资源 revision 变化不会覆盖；移除 route
  并通过 `/api/project/open`（与 CLI `r` 同 `open_project`）递增 generation 后，顶栏
  自动更新为磁盘的 After，证明显式 reload 仍刷新。
- 全量 E2E 44 passed，原 q/r/o/h 的 CLI 单测仍 4 个通过；无新增 TUI/终端行为变更。

## 4. 全量回归与最终命令

```bash
UV_CACHE_DIR="$PWD/.cache/uv" uv run ruff check src tests scripts
# All checks passed!
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest -q
# 327 passed, 2 skipped in 143.34s
UV_CACHE_DIR="$PWD/.cache/uv" uv run python scripts/check_docs_links.py
# checked 444 relative Markdown links (1 images) in 48 files / all resolve
UV_CACHE_DIR="$PWD/.cache/uv" uv run python scripts/check_ai_configuration_guides.py
# 6 pass, 8 fail; parity OK (2 guides)
UV_CACHE_DIR="$PWD/.cache/uv" uv run python scripts/export_ai_config_schema.py --check
# exit 0
cd frontend && npm run typecheck && npm test
# tsc 0; 20 passed (3 files)
cd frontend && npm run build
# ts --noEmit + vite build; built 31 modules, index-C3… → new index-*.js
cd frontend && npx playwright test
# 44 passed (5.1m)
SEISCANVAS_RUN_PACKAGING=1 UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" \
  uv run pytest tests/packaging -q
# 2 passed in 47.11s
UV_CACHE_DIR="$PWD/.cache/uv" uv build
# wheel 2,466,769 B / sdist ~3.88 MB (3,879,603 B at capture)
```

全量 E2E 重写了历史截图字节，按前几轮约定已恢复旧 tracked screenshot，仅保留源码/测试
/文档改动（本轮没有新增截图），因此无额外巨量二进制 diff。没有新依赖（本轮未改
pyproject/uv.lock）；没有改版本号/设计基线/合成数据。

## 5. 未验证与风险边界

- 没有重复进行真实 NOAA 网络下载；本轮使用前轮已验证的真实 provider/cache 和本轮
  state/route 替身测试。真实失败的现场日志仍以 [GEOGRAPHIC](GEOGRAPHIC-RESOURCES.md) 为准；
  启动/改区域的新触发机制未再以真实网络现场验证。
- 前端仅 Chrome (desktop 1280×800 / 1440×900@2) 实测；其他浏览器和 Windows/Linux
  真机未在本机执行。`numericSteps` 是纯 TS 函数、无平台分支；CLI 平台验证边界沿用
  [CLI-UX](CLI-UX.md) §5（前一环境 pty 不可用）。
- split_moho 的 step 走同一 band 组件/helper（E2E 只直接覆盖 split_depth，Moho 的
  数值分区回归另由 full suite 覆盖）；未单独新增 Moho+step 的浏览器断言。
- 未添加“拖动鼠标滚轮”或其他未要求的颜色条交互。没有 UI 新页面、没有改变导出、
  科学计算、读取器或已有 CLI 参数/API 旧字段语义（仅增加 reload_generation 字段）。

## 6. 相关文件

- 色标：`frontend/src/numericSteps.ts`, `numericSteps.test.ts`,
  `frontend/src/components/Inspector.tsx`, `frontend/e2e/colorbar-steps.spec.ts`
- 地形：`src/seiscanvas/server/state.py`, `server/app.py`, `tests/unit/test_geo_builtin.py`,
  `tests/integration/test_geographic_resources.py`, `tests/integration/test_stage4_examples.py`
- reload：`server/state.py`, `server/schemas.py`, `frontend/src/App.tsx`, `api.ts`,
  `types.ts`, `tests/integration/test_cli_controls.py`, `frontend/e2e/cli-controls.spec.ts`
- 文档：README、`docs/user-guide/README.md`、AI 双语指南 §5.1 的 colorbar note、
  [ARCHITECTURE](../../../../ARCHITECTURE.md)、[ADR-0013](../../../../adr/ADR-0013-geographic-resources.md)
  与 [ADR-0014](../../../../adr/ADR-0014-cli-terminal-ux.md) 的 final-polish note。
