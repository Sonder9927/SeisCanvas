# SeisCanvas v0.1.0 — UI-Refinement 逐步验证报告

| 项目 | 内容 |
|---|---|
| 专题 | UI-Refinement：工作台 UI、通用模型管理与交互优化 |
| 日期 | 2026-12-18（Asia/Shanghai） |
| 状态 | **UI-0 至 UI-5 全部完成，等待用户审核**；未发布 |
| 版本 | **0.1.0**（未升级、未打 tag、未 push、未上传/发布） |
| 依据 | [`Design`](../../../design/SeisCanvas-v0.1.0-Design.md)、[`UI-Refinement 专项方案`](../../../archive/prompts/SeisCanvas-v0.1.0-UI-Refinement-Prompt.md) |
| 决策 | [`ADR-0008`](../../../adr/ADR-0008-ui-refinement.md) |
| 基线文档 | [`STAGE-5-FINAL.md`](STAGE-5-FINAL.md)（未修改原始合成数据/expected） |
| 数据范围 | 只用已有 `tests/fixtures/synthetic/`；ANT/深度/2D 测试数据是现有合成数据的临时、明确命名的列重映射副本 |

**结论：** 原设计基线的科学计算、投影、插值、参考速度、凸包掩膜、色标方向、
默认 RdBu、导出和 wheel/sdist 分发保持；本次只优化 UI/交互。已解决普通用户看到
的内部工程文案、模型方法名暗示、双侧栏折叠入口、深度/周期控制和 Inspector
排版问题。最终验证为 **230 Python passed / 2 opt-in skipped、12 frontend tests、
30 real-Chrome E2E、wheel/sdist 验收通过**。真实科研数据、完整 CPT 和
Windows/Linux 仍按原验收定义 pending；本轮不改变该状态，也不发布。

## UI-0 — 阅读、审计与真实基线

### 0.1 文档和代码审计

- 已读 Design（尤其 §4、§5、§8、§9、验收/Definition of Done）、UI-Refinement
  Prompt、STAGE-3/STAGE-5/STAGE-5-FINAL、当前配置/前端/API/测试/截图。
- 用实际服务 `uv run seiscanvas web --no-browser --port 8792` 启动，用 Chrome
  Playwright 截图；未用设计稿代替实际运行。
- 源码审计（排除构建产物）：
  - `grep -rInE '\b(TPWT|FFT|MCMC|ANT)\b' src/seiscanvas --exclude-dir=dist`
    未发现方法名分支（唯一相关词是 `core/reference.py` 的合法 quantity
    词表 `phase_velocity`）；
  - 前端也没有 model-name 分支；能力判断基于
    `selectedModel.level_axis == "depth" | "period" | null`；模型列表由
    `ProjectResponse.models` 动态生成；视图/变量/参考/掩膜均由元数据判断。
  - **结论：原代码硬编码的是数据坐标能力，不是反演方法名称；没有为 ANT
    写专用分支。** 但左栏仍展示大量实现细节，命名/能力解释不够清楚，
    这是 UI-1 要修复的根因层面展示问题。

### 0.2 实际基线测量与截图

基线截图（未修改旧 UI 时实际捕获）在
[`../assets/ui-refinement/baseline/`](../assets/ui-refinement/baseline/)：

- `1280x800-empty.png`, `1280x800-model-wizard.png`, `1280x800-fft-main.png`,
  `1280x800-tpwt.png`, `1280x800-fft-dark.png`；
- `1440x900-dpr2-*` 对应 DPR2 版本；
- `metrics.json`、`frontend-tests.txt`。

实测 1280×800 主工程：titlebar 46 px、quickbar **68 px 两行换行**、
left 252 px、right 310 px、centre 706 px、canvas 686×644 px；页面
`scrollWidth=1280`、`scrollHeight=800`。观感问题：

1. 顶栏同时出现两个 `v0.1.0` chip，undo/redo/collapse 用不统一字符；
2. quickbar 的层级下拉 + 数字框很小、控件无层级、`Map/Section/Split` 英文；
3. 色标页常驻“白名单来自…registry”“未核实项 seis”“code colorbrewer:RdBu”、
   `auto/current_slice/fixed` 等工程词；“反转 色带”“显示 色条”被 2 列挤成
   竖排；file input 是原生外观；
4. 模型列表把 id、全部变量挤进卡片；图层状态是英文 `unavailable`；
5. 左/右折叠按钮只在顶栏的小字符里，没有侧栏内明确入口/折叠轨；
6. 深/浅色 token 有，但控件密度、字体/间距/层级未成统一系统；
7. 基线验证来自 STAGE-5-FINAL：228 Python passed / 2 opt-in skipped，E2E 20
   passed；本次 UI-0 重新运行前端 `npm run typecheck` 和 `npm test`：通过，
   `2 files/12 tests passed`（见 baseline/frontend-tests.txt）。

## UI-1 — 通用模型选择、导入和能力判断

### 1.1 改动

- 新增 [`frontend/src/labels.ts`](../../../../frontend/src/labels.ts)：全部能力/枚举→
  用户可读中文标签由数据结构驱动，无方法名。
- 左栏改为动态 model card：显示用户名称、`深度模型/周期模型/二维模型` 与层数；
  展开“模型详情”看稳定 ID、网格拓扑、轴、来源，并保留变量快捷切换。
- 导入向导文案明确“任意 ID/名称；能力由坐标和声明单位决定”；不创建预置的
  TPWT/FFT/MCMC 用户模型。
- 新增独立后端测试
  [`tests/integration/test_ui_refinement_generic_models.py`](../../../../tests/integration/test_ui_refinement_generic_models.py)：
  - `combined.csv` 临时重命名列为 `lon,lat,period,c`，映射为
    `longitude,latitude,period,phase_velocity` 后，任意 ID/名称
    `ant-rayleigh-synthetic` 正常加载为 12 层周期模型；值逐项与原合成场一致；
  - 任意名称深度模型 `arbitrary-depth-a/b`、二维模型 `plain-2d-field`；
    列 `lon,lat,z,p,s` → 任意变量 `wave_speed`，视深度 250 km 可渲染；
  - 同类型双模型、一维/二维模型混装同一工程并分别加载；
  - 无 TPWT/FFT/MCMC 名称作为模型类型的特殊逻辑。
- 新增真实浏览器场景
  [`frontend/e2e/ui-refinement.spec.ts`](../../../../frontend/e2e/ui-refinement.spec.ts)
  第 1 测试：从空工程经**实际导入向导**上传临时 `ant_phase.csv`，填任意 ID
  `ant-rayleigh` / 名称 `ANT Rayleigh synthetic`；检查表头/列映射/单位，添加
  后选模型；依次切周期 10→60→40；从真实地图 PNG 导出并检查文件/字节/头；
  Ctrl+S 保存、页面 reload 后选中的模型/层级保持；再添加同类型 ANT 双目
  模型、任意深度模型与二维模型，切换变量与模型并验证周期/深度/二维能力。
  重映射数据全部由现有合成数据临时代理生成，不写回原 suite。

### 1.2 验证

```text
uv run pytest -q tests/integration/test_ui_refinement_generic_models.py
2 passed in 0.81s
npm run e2e -- e2e/ui-refinement.spec.ts --project desktop-1280x800  # UI-1 initial
1 passed (16.4s) → 后续完整 UI 文件 10 passed (1.2m)
```

**ANT 通用导入证据**：模型名字不是 `TPWT`，列为 `c`，由显式列映射和 `period`
轴决定它是周期地图模型；实际切了 10/60/40 s、导出 PNG、保存重开，随后添加了
第二个同类模型以及深度/二维模型；没有新增任何 ANT 专用分支。

## UI-2 — 固定视口、三栏、双侧栏折叠/拖宽和图像适配

### 2.1 改动

- 仍为原固定三栏，但用 flex 布局让中央面板 `flex:1 1 auto`；左/右面板独立滚动，
  root `100dvh`，无页面滚动。默认左 **252**、右 **320** px；可拖动分隔条调整
  （左 200–360，右 250–420）。
- 左右面板各自有固定头部“折叠模型面板/折叠属性面板”按钮；折叠后成为 36 px
  折叠轨（按钮 `展开模型面板/展开属性面板`，图标+竖排文字）。不渲染 `.left-panel`
  / `.right-panel`，展开后恢复原宽度与原 Inspector 标签。
- 宽度、折叠状态、主题和实时/手动预览偏好写入 `localStorage`
  `seiscanvas.*`，不写入工程 TOML；不影响模型、图层、深度、色标、选点、剖面。
- 侧栏、工具条、窗口尺寸变化通过现有 `ResizeObserver` 使地图重新 fit；
  zoom/pan/pointer→natural-pixel 的坐标映射和剖面选点保持原逻辑和测试。
- 标题栏去重版本号，改为品牌/工程上下文/操作组；图标统一为离线内联 SVG
  [`frontend/src/components/Icon.tsx`](../../../../frontend/src/components/Icon.tsx)
  （无远程图标/字体）。

### 2.2 验证

- UI-2 新浏览器测试（两个视口）：分别折叠/展开两侧、记录 canvas 增宽、恢复后
  宽度/选中“数据”标签保留；仅折叠时图仍在 pane 内；双侧折叠后无页面 overflow；
  reload 后折叠状态和拖宽宽度保留，坐标/剖面不重算渲染（`data-render-id` 不变）。
- 加上 UI-1 后 UI 文件首轮 `4 passed (35.1s)`。
- 最终实际 1280×800 主工程测量（`../assets/ui-refinement/final/metrics.json`）：
  titlebar 52、quickbar 95、left 252、right 320、centre 696、canvas 668×608；
  `scrollWidth=1280/clientWidth=1280`、`scrollHeight=800/clientHeight=800`。
  1440×900 DPR2：canvas 828×708，无页面 overflow。
- 可选补查 1024×768：`scrollWidth=1024`、`scrollHeight=768`、无整页 overflow；
  快速栏会换行、画布变小，因此侧栏折叠成为必要操作。v0.1.0 不宣称完整移动/
  小屏响应式。截图 `final/1024x768-fft-main-optional-check.png`。
- 截图：`final/1280x800-both-collapsed.png`、`final/1440x900-dpr2-both-collapsed.png`、
  `final/1280x800-restored-sidebars.png`。

## UI-3 — 深度/周期滑块、数值输入、高频预览调度

### 3.1 实际行为与改动

- 新增 [`frontend/src/components/LevelControl.tsx`](../../../../frontend/src/components/LevelControl.tsx)：
  真实 `<input type="range">`，步进是**原生层索引**；显示真实端点、当前精确
  数值、单位和 `原生层/插值层` 状态。非等距 MCMC 深度实测：
  `0→10→20→40→70`（滑条显示索引 0→1→2→3→4），没有假设均匀物理步长。
- 前一层/后一层按钮基于当前值找相邻原生层；`<input type="text" inputMode="decimal">`
  支持范围任意物理值（125 → 插值层），不推断/外推；越界或空值保留文本、显示
  `role=alert` 可恢复错误（含“恢复”），不发送配置，不改当前图。
- 原生 `<input type=range>` 的方向键可步进相邻层；输入框中不全局劫持键盘。
- 连续拖动的事件立即更新输入与滑条；`queueApply` 继续 320 ms debounce，
  取消旧 timer，后到的最终值触发唯一请求；旧预览一直保留到最后一帧返回。
  已存在的 applySequence/revision 守卫继续阻止过期响应覆盖最新状态。
- `store.mutateConfig` 新增 `history:"replace"`：连续拖动把进行的 undo tip
  替换而不是每次 pointermove 新 push，释放后 undo 回到拖动前（一个步骤）。
  快速连续 pointermove 请求计数实测 **1 PUT / 1 preview POST**（10 个 pointer
  steps），没有逐事件请求。
- 修复旧 `select` 不直观问题：移除层下拉，保留输入框的旧 `aria-label`
  `深度 km` / `周期 s` 以方便屏幕阅读/自动化；2-D 完全不显示 level control。
- 新增状态栏 `实时预览 / 手动应用` 二态；默认实时。手动模式下 `mutateConfig`
  只写草稿，`applyPending` 显示“待应用”，**不产生 PUT/preview 请求**，直到
  点顶栏“应用”；保存/导出仍按原语义对 dirty 先 apply。切回实时且 pending
  才应用；偏好写入本地存储，不进入 TOML。
- 模型/变量切换按新模型有效坐标选项重新选层（不能把上一模型深度当周期）；地图
  深度改变不重设 profile 端点；纯剖面视图不会出现水平切片控件。

### 3.2 验证

- UI-3 浏览器测试（两个视口）：
  1. 1280 主 FFT 初始 slider index 4（300 km），拖到 >300 的实际原生层，
     请求计数聚合为 1/1；focus slider + ArrowRight 到下一原生层；
     `50` 越界显示 `100–500 km` 错误且 render id 不变；`125` 得到
     `level=125, requested_level=125, level_interpolated=true`；前后层按钮
     到 150/100；切 MCMC（非等距 0,10,20,40,70,100,150,200）并确认 ArrowRight
     2 次为 20、再到 70；打开 TPWT 工程用 `周期 s` 输入 60；打开 hole 后
     level control/输入不存在、显示“二维模型 · 无层级”；
  2. 手动模式：切换后 `深度 km` 改 350，等 800 ms 仍 0 个请求、render id
     不变、“待应用”；点“应用”后 preview=350；切回实时 aria-pressed 正确。
- 实际结果：**8 passed (59.8s)**（UI-1/UI-2/UI-3 文件当时 4 个场景×2）。
- 截图：`final/1280x800-depth-slider-mcmc.png` 和 1440 DPR2 版本
  （非均匀层在 70 km，原生层）。MCMC/周期/二维和所有数值语义仍按原 Stage 1–5
  测试，本次没有改 Python 科学代码。

## UI-4 — design tokens、Inspector、工具栏、主题与文案

### 4.1 实现

- [`frontend/src/styles.css`](../../../../frontend/src/styles.css) 采用统一 design tokens：
  中性灰背景/面板、低饱和蓝单一强调色、状态色、radius/space/font token；
  Light/Dark 两套。默认论文图仍白底，UI 主题只改 UI。
  色对比（sRGB 计算）：light `--muted` on panel/input = **5.09 / 5.23:1**；
  dark = **5.72 / 6.12:1**。没有引入外部字体、图标或 CDN。
- 统一控件：30–36 px 高、5–10 px 半径、hover/active/focus-visible/disabled；
  布尔控件用实际 checkbox（视觉 switch），label 同行；divider/按钮层级统一。
- **色标页**重构为：色标方案（真实 gradient 预览、中文名、真实 swatch 下拉
  含搜索与“已导入 CPT”分组）→ 数值范围（范围模式/统计范围/手动 min-max/
  百分位/对称/中心；仅相关条件显示）→ 色条（显示、位置、标签、刻度；关闭
  色条时收起次级字段但保存值）→ 自定义色标（样式化“导入 CPT”按钮、文件名、
  真实校验/去重成功或错误反馈）→ 默认折叠的“范围与数据详情”。
- 移除常驻 `白名单来自已安装的 cmap registry…`、`白名单未核实项…seis`、
  `code colorbrewer:RdBu`、`current_slice/model/fixed/station_hull/
  horizontal_mean/area_weighted` 等内部枚举展示；改为中文标签和用户可理解的
  范围/状态。`seis` 仍不冒充有效色标；若打开引用缺失色标的工程，仅在色标页
  显示简短可操作 callout 且不静默替换原配置。
- 其他 tab 同步使用分组、分组标题、Switch、动态字段和详情折叠：地图（区域/
  投影/剖面端点）、数据（当前数据、插值/掩膜、参考速度/摘要）、样式（字体/
  图件背景/尺寸/剖面纵横比）、导出（导出参数/结果）。选中图层的上下文属性
  也重新设计，不再用“显示”文本框/原始英文 `not rendered`。
- 顶部: 单一 `v0.1.0 · 工作台` chip，工程名称和保存状态成组，文件操作/
  应用/导出/主题用统一图标；快速栏分成主控行和 level/pick 行，按钮改为
  `地图/剖面/分屏` 并带线性图标；数值显示用 tabular numerals。
- 模型/图层配色/间距、可折叠模型详情、图层类型/状态中文标签、项目摘要等同步
  重排。无额外功能/无新依赖。
- 旧 E2E 文案选择器同步到新中文 UI 标签（`地图/剖面/分屏`、短标签
  `色条刻度`等），没有削弱任何断言或删除覆盖。

### 4.2 实际发现并修复的 UI bug

- 新的隐藏 CPT file input 使用 `.sr-only`，但全局 `input { min-height:30px }`
  覆盖了 `.sr-only` 的 1 px 高度，导致它在 Inspector 底部有 1px 宽/30px 高的
  absolute box，`document.documentElement.scrollHeight` 从 800 增到 **807**。
  在 UI-4 双视口测试中 1280 捕获失败（1440 不触发）。
  修复：`.sr-only { min-height:0; max-height:1px; }` 且同时保持其可被
  `getByLabel("导入 CPT 文件").setInputFiles` 访问。修复后 UI-4 10 passed，
  1280 的 page scroll 回复 800。此问题被保留在报告而非隐藏。
- 还用 Playwright 确认 1024 无 overflow、工具条换行、图像 fit；这是补查而非
  承诺完整移动布局。

### 4.3 验证

```text
npm run typecheck
npm run build   # 30 modules transformed; JS 309.05 kB (gzip 93.40 kB); CSS 31.51 kB (gzip 6.79 kB)
npm test        # 2 files / 12 tests passed
npm run e2e -- e2e/ui-refinement.spec.ts  # 10 passed (1.2m) on both viewports after fix
npm run e2e -- e2e/stage3.spec.ts e2e/stage5.spec.ts  # 20 passed (1.9m) with new labels/UI
```

UI-4 浏览器测试覆盖：五类 tab 可见/切换/Inspector 内部无横向溢出；无
registry/code 文案；固定范围隐藏对称/中心、切自动后动态显示；隐藏色条收起
位置/标签/刻度并保留刻度值；真实 CPT 上传后从色标菜单 visible/可选；
色标真实 swatch；深色切换后无页面 overflow。截图：
[`final/1280x800-color-inspector-light.png`](../assets/ui-refinement/final/1280x800-color-inspector-light.png)、
[`final/1280x800-color-inspector-dark.png`](../assets/ui-refinement/final/1280x800-color-inspector-dark.png)
及 1440 DPR2 版本。

## UI-5 — 完整回归、wheel/sdist、文档与前后对照

### 5.1 最终门禁

| 命令 | 实际结果 |
|---|---|
| `uv run ruff check src tests` | **All checks passed!** |
| `uv run pytest -q` | **230 passed, 2 skipped in 83.83s**（2 skip 是 opt-in packaging） |
| `npm run typecheck` | 通过 |
| `npm run build` | 30 modules transformed；JS 309.05 kB (gzip 93.40 kB)；CSS 31.51 kB (gzip 6.79 kB) |
| `npm test` | **12 passed**（2 test files） |
| `npm run e2e`（最终） | **30 passed (2.8m)**：Stage3 5 + Stage5 5 + UI-Refinement 5，各×2 视口 |
| `SEISCANVAS_RUN_PACKAGING=1 uv run pytest tests/packaging -q` | **2 passed**（见 §5.3） |
| `shasum -a 256 -c tests/fixtures/synthetic/SHA256SUMS.txt` | **24/24 OK**（未改数据） |
| 设计基线 SHA-256 | `90982969ed95ff5f36624f94f2d0c95df25394ab3c4dfc89c54cd1bd643c244b` 未变 |

说明：全量 Python 包含新增 2 个通用模型测试；E2E 包含新 10 个 UI 测试实例；
Stage3/Stage5 原有 20 个实例全部保留并通过（选择器随中文界面标签更新）。

### 5.2 前后对照与真实截图

基线截图在 [`../assets/ui-refinement/baseline/`](../assets/ui-refinement/baseline/)；
最终截图在 [`../assets/ui-refinement/final/`](../assets/ui-refinement/final/)（浏览器实际
窗口/DPR，不是设计稿）：

| 场景 | 基线 | 优化后 |
|---|---|---|
| 空工程 1280 | `baseline/1280x800-empty.png` | `final/1280x800-empty.png` |
| FFT 主视图 light 1280 | `baseline/1280x800-fft-main.png` | `final/1280x800-fft-main.png` |
| FFT 主视图 light 1440 DPR2 | `baseline/1440x900-dpr2-fft-main.png` | `final/1440x900-dpr2-fft-main.png` |
| FFT 主视图 dark 1280/1440 | baseline `*-fft-dark.png` | final `*-fft-dark.png` |
| TPWT 周期模型 1280/1440 | baseline `*-tpwt.png` | final `*-tpwt.png` |
| 模型导入对话框 1280/1440 | baseline `*-model-wizard.png` | final `*-model-wizard.png` |
| 双侧栏折叠 | baseline 无（旧时只有 0 宽隐藏） | `final/1280x800-both-collapsed.png`、1440 版 |
| 通用 ANT/深度/2D 模型 | baseline 无此场景 | `final/1280x800-generic-models.png`、1440 版 |
| 非均匀深度滑块（MCMC 70 km） | baseline 只有小下拉 | `final/1280x800-depth-slider-mcmc.png`、1440 版 |
| 色标 Inspector light/dark | baseline `*-empty/fft-main.png` 的旧 inspector | `final/1280x800-color-inspector-{light,dark}.png`、1440 版 |
| 1024 补查 | — | `final/1024x768-fft-main-optional-check.png` |

UI-1/2/3/4 的过程截图（`step1…step4…`、`probe-1024x768…`）在发布前仓库整理时
精简（其数值结果保留在本报告，最终验收视图仍保留在 `final/`）；`final/` 是从这些
实际浏览器结果与最终主截图复制/命名的验收视图。`metrics.json` 保存 1280/1440 的
titlebar/quickbar/面板/canvas 尺寸和 scroll 测量。

### 5.3 wheel / sdist 验收

```bash
SEISCANVAS_RUN_PACKAGING=1 UV_CACHE_DIR="$PWD/.cache/uv" \
  MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest tests/packaging -q
```

实际：**2 passed in 43.85s**。验收在全新 venv 安装本仓库构建的
wheel，无 Node 启动；额外查看子进程实际返回的 JS bundle，验证新版字符串
`实时预览` / `模型与图层`，防止因 stale dist/浏览器缓存被误认为通过。sdist
必需清单加入本轮报告/ADR/通用测试/UI E2E/截图，并再次禁止开发产物。

### 5.4 启动、版本与数据

- 仓库新版启动：`uv sync` 后 `uv run seiscanvas web --no-browser`（或
  `uv run seiscanvas web tests/fixtures/synthetic/seiscanvas.toml --no-browser`）。
  新 UI 构建已写入 `src/seiscanvas/web/dist/`（本次哈希资产
  `index-CCzD2v9K.css`、`index-twWkYsit.js`），无需 Node 运行；开发才用
  `cd frontend && npm run build`。
- 版本 `0.1.0` 贯穿 pyproject/frontend/CLI/UI；未 push、未发布、未打 tag。
- 合成 SHA256 24/24 未变；未跑生成器。原设计基线未修改。
- 1024 仅测量/截图，不引入新响应式布局；高 DPR 只有 1440×900 DPR2（以及
  1280×800 DPR1）实测。

## 剩余限制 / 未完成验证

- **真实数据验收仍 pending**（Stage 4 定义）：没有真实 TPWT/FFT/MCMC 输入；
  完整用户 CPT 资产/`seis` 原件和 Windows/Linux 安装仍未取得/实测。本轮合成
  导入和截图不能当作真实科研结果。
- 1024×768 只做过无 overflow 补查；没有完整的移动/窄屏布局。默认 1280 时
  快速栏会显示两行、1440 多一行右侧上下文。宽度不足时使用侧栏折叠入口。
- 手动应用是状态栏本地偏好，不写入 TOML；不是团队共享设置。拖动滑块/侧栏的
  连续输入已在合成/真实浏览器测试，但长时间真实大模型/多核负载性能未重新基准。
- CPT 导入列表仍是本服务进程内存的会话级数据（与 STAGE-5-FINAL 相同），
  刷新后保留的同源文件需在同一次服务运行内；跨服务重启不保证显示历史导入。
- 没有为每台系统的字体逐像素验收；字体缺失/替代逻辑沿用原测试。未要求把
  合成模型加入 `tests/fixtures/synthetic` 原始 24 文件，所以没有修改
  该目录或 SHA256SUMS。
- 体积/依赖：未引入新依赖/远程资源；JS/CSS bundle 比基线增大约 16/16 KB
  （UI code/CSS），这是真实源码增量，不隐藏。
