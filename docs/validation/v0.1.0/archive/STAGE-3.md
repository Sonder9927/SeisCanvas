# SeisCanvas v0.1.0 — Stage 3 验证报告

| 项目 | 内容 |
|---|---|
| 阶段 | Stage 3：完整 Web 工作台 |
| 日期 | 2026-12-17（Asia/Shanghai） |
| 验收状态 | **本机自测验收通过；按用户授权继续 Stage 4** |
| 版本 | 0.1.0（Stage 3 验收候选，不是已完成的 v0.1.0 发布） |
| 规范基线 | [`docs/design/SeisCanvas-v0.1.0-Design.md`](../../../design/SeisCanvas-v0.1.0-Design.md)，SHA-256 `90982969ed95ff5f36624f94f2d0c95df25394ab3c4dfc89c54cd1bd643c244b` |
| 实现决策 | [`ADR-0004`](../../../adr/ADR-0004-stage3-workbench.md) |
| 前置阶段 | [`STAGE-0.md`](STAGE-0.md)、[`STAGE-1.md`](STAGE-1.md)、[`STAGE-2.md`](STAGE-2.md) |
| 主要变化 | 新三栏前端、配置编辑/撤销、导入向导、Split/剖面选点、工程保存/恢复、主题、真实浏览器 E2E |

> 本报告只声称 Stage 3 的结果。**没有真实 TPWT、FFT 或 MCMC 数据**；没有完整
> 用户精选 CPT 资产或 `seis` 白名单原件；没有声称 Windows/Linux 实测、没有
> 性能基准、没有发布到 PyPI 或创建远端 Release。真实数据验收保持 pending。
> 本报告中的“模型”是 E2E 临时目录内通过真实上传控件导入的**明确标注的合成
> 3-D 表格**，不是实测成果。

## 1. 目标、边界与完成情况

Stage 3 按规范 §8、§9、§12 把 Stage 2 的绘图/工程 API 接入完整工作台：
固定视口三栏、分类 Inspector、高频控件、模型/图层向导、剖面选点、
地理资源与 CPT 管理、主题、工程保存/恢复、实时预览、加载/错误状态。

本阶段**完成**：

- [x] `1280×800`、`1440×900 @ DPR 2` 两个桌面视口的固定三栏工作台：模型/图层
  左栏、中央画布、分类 Inspector 右栏；`body` 不滚动，左右面板独立滚动，
  中央图件始终保持可见。
- [x] 顶栏/快速栏：模型、变量、depth/period 原生层下拉与数值输入、absolute/
  relative、Map/Section/Split、选 A / 选 A′、“应用”、保存、打开、另存为、
  导出、主题、撤销/重做、面板折叠；列宽分隔条可拖动。
- [x] Inspector 五类页签 `色标 / 地图 / 数据 / 样式 / 导出`：真实色带 swatch
  选择、reverse、auto/minmax/percentile/fixed、scope、symmetric、center、
  colorbar 开关/标签、CPT 上传；区域/投影/中央参数/剖面端点；插值、采样
  间距、显示掩膜、参考速度规则；字体/字号/图件背景/剖面 aspect；导出
  目标/格式/DPI/目录与结果下载链接。
- [x] 模型向导：上传或本地路径 → `/api/models/inspect` 预览表头/前几行或
  NetCDF 维度/变量 → 显式声明单位、表示形式、深度方向、列/变量/轴映射后
  添加。图层向导：station/fault/earthquake 上传引用，topography/coastline
  本地/auto 配置。左侧模型/图层激活、显示开关、排序、删除与属性编辑。
- [x] 色彩管理：从 `/api/colormaps` 加载白名单真实 swatch；`seis` 保持
  unresolved 并提示；上传 CPT 写 `colormap.cpt_path`，由 Stage 2 parser
  返回真实 descriptor（E2E 用自定义红蓝 CPT 核对）。
- [x] 地理资源面板：显示地形/海岸线状态、provider attribution 和显式下载
  按钮；不在无操作时联网。无缓存/无网仍可显示坐标框与 `unavailable`。
- [x] Split 视图和剖面选点：地图点击走 `/api/query` 得到真实经纬度，写入
  A/A′；随后用同一配置渲染地图与剖面。保存、reload 后端点、深度、色标、
  插值与视图类型准确恢复。
- [x] 实时预览 + 手动“应用”：320ms debounce 自动应用；有 `applySequence`
  守卫，延迟的旧 preview 不会覆盖新配置；顶部“应用”可立即触发同一管线。
- [x] 错误与状态：加载占位、更新遮罩、422 错误条显示服务端验证原因、重试
  按钮、撤销恢复；无模型/no geography 状态诚实；无自动下载。
- [x] 键盘与持久化：`Ctrl/Cmd+S`、文本输入外的 `Ctrl/Cmd+Z|Shift+Z`、
  `Ctrl/Cmd+Y`、`Esc` 取消剖面选点；dirty 时 `beforeunload` 提示；主题和
  面板宽度写入 localStorage；`file_exists` 冲突需显式“确认覆盖保存”。
- [x] 真实浏览器 E2E 完整流程（见 §3）：空工程 → 上传/检查/添加合成 3-D
  模型 → 选模型/变量/深度 → coolwarm → fixed 范围 + reverse → 最近邻插值
  → 撤销/重做 → Split → 地图选 A/A′ → Ctrl+S → reload → 核对磁盘状态 →
  CPT 上传 → PNG 导出并下载校验。
- [x] 其它 E2E：两个视口的布局/无滚屏/面板折叠与拖动/明暗主题；地图像素
  ↔ 经纬度查询；缺文件 422 后撤销恢复；人为延迟第一张 preview 的乱序
  旧响应守卫。

本阶段**未完成/不声称**：

- 真实 TPWT（12 周期/混合网格/NZ 跨越日界线）、FFT、MCMC 及其不确定度：
  **pending（没有用户文件）**；本阶段只用明确标注的合成模型验证工作台。
- 地理 provider 下载未在浏览器 E2E 中实际联网点击；provider 下载、SHA pin、
  ETOPO/Natural Earth 缓存仍由 Stage 2 的单元/集成测试与隔离 live 下载
  证据覆盖。本阶段 E2E 验证资源面板和无资源状态。
- 完整用户精选 CPT 资产和 `seis` 原件缺失，保持 unresolved；Stage 4 继续
  核对。
- WCAG 定量对比度审计、性能基准、跨平台安装、sdist 最终检查、README/
  用户指南/示例与发布判断属于 Stage 4。
- 移动端/窄屏响应式重排未承诺；工作台面向桌面视口。

## 2. 实现清单

| 部分 | 位置 | 内容 |
|---|---|---|
| 应用外壳/顶栏/左栏/快速栏/状态栏 | [`frontend/src/App.tsx`](../../../../frontend/src/App.tsx) | 固定视口三栏、模型/图层列表、资源/工程面板、快速控件、modal、快捷键 |
| 状态与命令管线 | [`frontend/src/store.ts`](../../../../frontend/src/store.ts) | Zustand draft、历史/撤销、debounce、序列守卫、preview/section/查询、save/open/export |
| 类型契约 | [`frontend/src/types.ts`](../../../../frontend/src/types.ts) | 阶段 2/3 API JSON 的完整 TS 类型（config、metadata、section、inspection 等） |
| API 客户端 | [`frontend/src/api.ts`](../../../../frontend/src/api.ts) | update/save/open/section/export/upload/inspect/colormaps/geo |
| Inspector | [`components/Inspector.tsx`](../../../../frontend/src/components/Inspector.tsx) | 色标/地图/数据/样式/导出面板与图层属性、参考规则、CPT 上传 |
| 画布组件 | [`components/MapPreview.tsx`](../../../../frontend/src/components/MapPreview.tsx)、[`SectionView.tsx`](../../../../frontend/src/components/SectionView.tsx) | 矢量/位图 fit、像素→自然像素点击、selection、剖面图 |
| 输入控件 | [`components/fields.tsx`](../../../../frontend/src/components/fields.tsx) | blur/Enter 提交的数字/文本字段、键值解析 |
| 主题/布局 | [`frontend/src/styles.css`](../../../../frontend/src/styles.css) | CSS variables、light/dark 主题、三栏固定布局、卡片/弹窗/表格 |
| 模型检查 | [`src/seiscanvas/io/inspect.py`](../../../../src/seiscanvas/io/inspect.py)、`server/app.py`、`server/schemas.py` | `/api/models/inspect` 表格/NetCDF 检查与建议列映射 |
| 工程写 API 的 UI 接入 | `store.ts` / `App.tsx` | Stage 2 已提交的 config/save/open API 由工作台调用；不新增第二套保存语义 |
| 浏览器测试 | [`frontend/e2e/stage3.spec.ts`](../../../../frontend/e2e/stage3.spec.ts) | 5 个测试 × 2 视口；旧 Stage 1 页面 spec 在 git 历史中，后端 Stage 0/1 pytest 保留 |
| 后端测试 | [`tests/integration/test_stage3_project_api.py`](../../../../tests/integration/test_stage3_project_api.py) | config 更新、保存/另存为争议、打开、上传、检查接口 |
| 文档 | 本报告、ADR-0004、assets 中 Stage 3 截图 | 可复现证据与边界 |

## 3. 关键行为和独立验证

完整实现理由见 [ADR-0004](../../../adr/ADR-0004-stage3-workbench.md)。

1. **唯一配置与唯一绘图路径**：所有编辑器改 `ProjectConfig`，HTTP
   `/api/project` 验证/保存它；地图和剖面始终由服务端 Stage 2 的
   `build_*_figure` 渲染。前端只显示 image URL、不重画科学图层。E2E 上传的
   是真实 CSV 文件（通过 UI 文件控件），检查/预览和导出由同一服务端配置
   驱动。
2. **旧结果不覆盖**：`applySequence` 在每次排队的 apply 开始前自增，并在
   PUT 后、preview 后再次比较。E2E 用 Playwright 路由把第一次
   `/api/render/preview` 延迟 1500ms，在它仍在飞时修改东经度触发第二次
   应用，断言最终 `map-figure[data-render-id]` 等于较高 revision 的响应、
   当前 map_bounds.east 是 119，而不是后到的旧响应。正常快速编辑也由
   同一条机制保护。
3. **剖面端点精确恢复**：E2E 点击地图上的 A 和 A′，从 `/api/query` 的
   经纬度结果写入 section；`Ctrl+S` 后用 `savedProject.config.section`
   与重新请求的 `/api/render/section` 元数据分别核对 start/end 到 1e-3°。
   保存/reload 后 `quickbar` 仍是 Split、depth=10、colormap=stage3-demo
   （CPT 上传前先验证过 coolwarm）、`section-image` 仍可见。
4. **真 E2E 与输出文件**：PNG 导出通过 `/api/export` 得 filename/path/
   sidecar/sha256/download_url；E2E 真实 HTTP 下载并断言 PNG magic
   `89504e470d0a1a0a`、bytes 与响应一致、sidecar 与输出文件存在。不是只
   检查按钮存在。
5. **错误可恢复**：在模型向导中填一个不存在的本地路径并添加，PUT 返回
   422；画布上方显示“更新被拒绝”，上一张预览保留，模型列表不出现假模型；
   点撤销后下一次 PUT 200、错误条消失、回到空模型。无模型状态和
   no-geography 状态仍在空工程测试中验证。
6. **视口与主题**：E2E 在 1280×800（DSF 1）和 1440×900（DSF 2）两个项目跑；
   断言 `scrollWidth<=clientWidth`、`scrollHeight<=clientHeight`、
   `#root` 高度、canvas 宽高、preview image 盒子在视口内；面板折叠/展开
   和拖动真实改变宽度；浅色、深色分别截图（`data-theme=dark` 的 CSS
   variable 生效）。没有做数值化的 WCAG 对比度审计。
7. **CPT 管理**：在色标面板用真实 file input 上传含
   `# COLOR_MODEL = RGB / 0 255 0 0 10 0 0 255 / B/F/N` 的 CPT；预览
   ColorScaleInfo 的 colormap 名为 `stage3-demo`（CPT descriptor），上传
   路径写入当前配置。Stage 2 的 CPT 源文件 hash、B/F/N、颜色模型单元测试
   继续作为解析正确性的证据。
8. **真实模型和平台边界**：合成 E2E 模型是 11×11×3 的表格（vs 随
   lon/lat/depth 的解析线性函数），不是实测速度结构；没有声称真实 TPWT/
   FFT/MCMC。provider 下载不纳入浏览器 E2E；隔离 live 下载证据见
   STAGE-2 §4。

## 4. 实际命令、结果和证据

环境：macOS（arm64）、Python 3.12.11（uv）、Node 24.24.0、系统 Chrome 160、
Playwright 1.66.0（沿用 Stage 2 的环境记录）。以下命令均在仓库根目录或
`frontend/` 运行；运行前设计基线 SHA-256 与报告头一致。

### 4.1 Python lint、全量测试和 wheel 验收

```bash
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" \
  uv run ruff check src tests
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" \
  uv run pytest -q
SEISCANVAS_RUN_PACKAGING=1 UV_CACHE_DIR="$PWD/.cache/uv" \
  MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest tests/packaging -q
```

实际结果：

```text
All checks passed!
198 passed, 1 skipped in 62.65s (0:01:02)
1 passed in 45.85s
```

唯一 skip 是未设置 `SEISCANVAS_RUN_PACKAGING=1` 的 opt-in 验收；单独运行
wheel 验收通过。全量包含 Stage 0/1/2 回归、Stage 3 工程 API 测试与新的
`tests/integration/test_stage3_project_api.py`。

### 4.2 前端类型/构建/单元和真实浏览器 E2E

```bash
cd frontend
npm run typecheck
npm run build
npm test
MPLCONFIGDIR="$PWD/../.cache/mpl" npm run e2e
```

实际结果：

```text
tsc --noEmit：通过
vite build：27 modules transformed；JS 288.87 kB (gzip 87.45 kB)；CSS 14.76 kB
Test Files  2 passed (2)
Tests       12 passed (12)
10 passed (1.1m)
```

`playwright.config.ts` 的两个项目分别以 Chrome 在 `desktop-1280x800` 和
`desktop-1440x900-hidpi`（DPR 2）运行；`stage3.spec.ts` 包含 5 个测试：
① 固定工作台/视口/折叠拖动/主题；② 地图点击坐标；③ 完整工作流；
④ 缺文件 422 + 撤销恢复；⑤ 延迟旧 preview 的乱序守卫。两个视口各跑一遍，
共 **10 passed**。

E2E 的完整工作流实际经过：

1. `mkdtemp` 创建独立空 `seiscanvas.toml`，`/api/project/open` 设为当前
   工程，浏览器 reload 页面（不是前端内存重置）。
2. 点“添加模型”→ 真实 `setInputFiles` 上传 363 行
   `lon,lat,depth,vs` 的合成 CSV → “检查文件”看到 `有表头 · comma · 4 列`
   → 填 `depth=km, vs=km/s` → 添加。
3. 选中 `model-1`（vs，depth=0 km），把深度改为 10 km，验证
   `quickbar` 层级、`metadata.scientific.level=10`。
4. 色标选 coolwarm → `range_mode=fixed` → reverse；插值设 nearest；
   撤销/重做一次确认 UI 与预览回到线性/最近邻状态。
5. Split 创建默认剖面；点“选 A”再用真实鼠标在地图上按 `/api/query`
   得到的像素点选 A、A′；剖面图出现。
6. `Ctrl+S` 保存（不是只点按钮）；浏览器 reload；把 reload 后的
   preview/section revision、深度、色标、Split 与端点同保存响应核对。
7. 色标面板上传 CPT；导出面板改为 PNG 点击“导出 地图（PNG）”，下载
   `/api/exports/...png` 验证 magic/bytes/sidecar。
8. 所有步骤生成的截图是真实 Chrome 窗口：见下方文件列表。

### 4.3 截图（浏览器真实渲染，非组件快照）

- [`stage-3-workbench-1280x800.png`](../assets/stage-3-workbench-1280x800.png)
  — 约 1280×800 浅色三栏空工程/坐标框。
- [`stage-3-workbench-1440x900-dpr2.png`](../assets/stage-3-workbench-1440x900-dpr2.png)
  — 1440×900、DPR 2 的相同状态。
- [`stage-3-dark-1280x800.png`](../assets/stage-3-dark-1280x800.png)、
  [`stage-3-dark-1440x900-dpr2.png`](../assets/stage-3-dark-1440x900-dpr2.png)
  — 深色主题。
- [`stage-3-split-1280x800.png`](../assets/stage-3-split-1280x800.png)
  — 合成 3-D 模型、coolwarm、深度 10 km、Split 地图+剖面、A/A′。
- [`stage-3-export-panel-1280x800.png`](../assets/stage-3-export-panel-1280x800.png)
  — 导出面板与 CPT 上传后/导出结果状态。

截图由 `npm run e2e` 用系统 Chrome 输出，可在 `frontend/test-results/`
查看失败时 trace/截图；成功时也用 `page.screenshot` 更新上述资产。

## 5. 复现步骤

```bash
# 1) Python 环境/轮子
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv sync
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest -q

# 2) 前端和真实浏览器（首次需 npm ci；E2E 需要系统 Chrome 或
#    SEISCANVAS_E2E_CHANNEL=chromium 的 Playwright Chromium）
cd frontend
npm_config_cache="$PWD/../.cache/npm" npm ci
npm_config_cache="$PWD/../.cache/npm" npm run typecheck
npm_config_cache="$PWD/../.cache/npm" npm run build
npm_config_cache="$PWD/../.cache/npm" npm test
MPLCONFIGDIR="$PWD/../.cache/mpl" npm run e2e

# 3) 轮子验收
SEISCANVAS_RUN_PACKAGING=1 UV_CACHE_DIR="$PWD/.cache/uv" \
  MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest tests/packaging -q

# 4) 只做浏览器测试的独立重跑
cd frontend
MPLCONFIGDIR="$PWD/../.cache/mpl" npm run e2e
```

E2E 自带的 webServer 会在 127.0.0.1:8791 启动 `seiscanvas web`，使用系统
Chrome；不需要 Node.js 运行构建后的 wheel 的 Python 验收仍由
`tests/packaging` 覆盖。E2E 用临时工程文件，不会把合成数据写进仓库。

## 6. 存在问题、未取得的输入和下一阶段前置条件

| 项 | 当前状态 | 影响/下一步 |
|---|---|---|
| 真实 TPWT/FFT/MCMC 数据 | **pending**：没有用户文件 | Stage 4 只能继续合成/代表性模拟；真实数据验收必须标 pending，不制造实测 |
| 用户精选 CPT 与 `seis` 原始资产 | **pending/unresolved** | 当前 13 个真实 registry 色标可用；`seis` 不冒充 seismic；Stage 4 继续核对 |
| 地理 provider 浏览器联网下载 | 资源 UI 存在；E2E 未触发外网 | Stage 2 的 provider/live 下载证据可用；Stage 4 做安全/离线核对 |
| 性能基准 | 未在本阶段做 | Stage 4 测 warm preview、cold import、内存/并发与上限；当前 E2E 未宣称性能 SLA |
| Windows/Linux 实际安装 | 未实测 | Stage 4 记录 macOS 实测与未覆盖平台，不写“跨平台通过” |
| 跨平台/真实数据发布判定 | 未定 | 在 Stage 4 汇总为 release readiness；本报告不宣布 v0.1.0 已发布 |

Stage 4 前置条件：Stage 3 的 Python 全量、`npm run typecheck`、
`npm run build`、`npm test`、双视口 E2E（10 passed）和 wheel 验收均已通过；
设计基线 SHA-256 仍一致。已按用户授权从 Stage 3 继续 Stage 4，不 push、
不发布。
