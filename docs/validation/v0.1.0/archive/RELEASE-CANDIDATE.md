# SeisCanvas v0.1.0 — Release Candidate 专项验证

| 项目 | 内容 |
|---|---|
| 阶段 | Release Candidate 专项：RC-1 → RC-5 |
| 日期 | 2026-12-18（Asia/Shanghai） |
| 状态 | **RC-1 至 RC-5 全部完成，合成验证通过，等待用户审核；未发布** |
| 版本 | **0.1.0**（不升级；未 push、未打 tag、未发布） |
| 依据 | [`Design`](../../../design/SeisCanvas-v0.1.0-Design.md)、[`STAGE-5-FINAL`](STAGE-5-FINAL.md)、[`UI-REFINEMENT`](UI-REFINEMENT.md) 与本轮 Release Candidate 任务 |
| 数据 | 沿用 `tests/fixtures/synthetic/` 原始 24 文件；生成的大规模性能数据在本报告指明并放在被忽略的 `.cache/`；不改原始数据 |

> 章节会随实际实现与验证填入；每一阶段先跑该阶段验证再进入下一阶段。最终合成
> 验收仍受原始 Design 的真实数据、完整 CPT/`seis` 资产、跨平台 pending 约束。

## RC-1 — CPT 持久化

### 1.1 现状与目标

从 Stage 5-Final 已知：自定义 CPT 只在当前服务进程的
`state.imported_colormaps` 里，跨重启的去重/菜单恢复不持久；旧项目只靠
`colormap.cpt_path` 引用 `uploads/*.cpt`，文件被移动、Save As 或删掉就无法复现。
本步要在不改变 CPT 解析、调色算法、名称冲突与自动去重规则的前提下提供：

- 工程内持久化存储与内容寻址的稳定引用；
- 重启恢复（包含 `GET /api/colormaps` 的自定义色标库）；
- 跨重启去重与名称冲突语义保持；
- 旧 `cpt_path` 迁移，Save As 一起迁移色标库；
- 缺失引用显式错误，**绝不**静默用同名内置色标或旧文件路径替代。

### 1.2 实现

- 新模块 [`src/seiscanvas/render/cpt_store.py`](../../../../src/seiscanvas/render/cpt_store.py)：
  - 存储位置：`<project>/.seiscanvas/colormaps/<sha256>.cpt`，旁带
    `<sha256>.json` sidecar（`cpt_id`、用户名称、原文件名、sha256）。
  - `cpt_id` 是**CPT 原始字节的完整 SHA-256**，不依赖文件名/路径；解析后再次
    校验 byte hash 和 `CptColormap.sha256`，损坏 sidecar/CPT 明确报告。
  - 写入为临时文件 + `os.replace`；内容寻址文件对相同 id 幂等。
  - 未保存空工程用内存库，避免在服务 cwd 污染用户工程；`Save As` 将
    当前库复制到目标工程目录。打开其他工程时重新加载该工程的库。
- `ColormapSettings` 增加可选 `cpt_id`（64 位小写十六进制）；保留旧
  `cpt_path`，二者同时存在时 **`cpt_id` 是权威引用**。解析入口
  `resolve_colormap(..., cpt_id=...)` 在缺失时抛出 `cpt_missing`（匹配提示
  "no automatic fallback"）。
- 迁移 `migrate_legacy_colormap()`：打开/更新仅有 `cpt_path` 的旧配置时，读取
  CPT → 验证 → 写入工程 store → 配置加 `cpt_id`；保留原 `cpt_path` 以便兼容
  旧版工具/测试，但以后以 id 为准。缺失旧文件不替换，只记录迁移警告并继续
  原路径错误语义。
- 状态集成（[`server/state.py`](../../../../src/seiscanvas/server/state.py)）：初始、
  open、Save As 时加载/切换 store；旧配置迁移；Save As 复制 store；imported
  清单来自 store。`GET /api/colormaps` 的 `imported` 跨重启可重建；导入接口
  `POST /api/colormaps/import` 将接受并验证的字节写入 store，描述符增加
  `cpt_id`，保持先 `find_cpt_duplicate`（内置优先，然后已导入 store）再
  `cpt_name_conflict` 的原有顺序，冲突时仍不覆盖已存在色标。
- 前端 `ColormapSettings`/`ColormapDescriptor` 增加 `cpt_id`；
  上传成功设置 `cpt_id` 并兼容保留上传路径；从色标菜单选已导入 CPT 时设置
  `cpt_id`、不强依赖文件路径；色标页显示“工程色标库”，若 `cpt_id` 不在
  已加载库中会显示明确警告，不自动替换。

### 1.3 验证（实际输出）

```text
uv run pytest -q tests/integration/test_release_candidate_cpt_persistence.py
3 passed in 3.19s

uv run pytest -q tests/unit/test_project_config.py tests/unit/test_colormaps.py \
  tests/unit/test_render_engine.py tests/integration/test_stage2_api.py \
  tests/integration/test_stage5_final_review.py
60 passed in 8.22s

uv run ruff check src tests
All checks passed!

npm run build                         # 生成 index-DiHeTYCV.js；cpt_id 后仍有完整前端
npx playwright test e2e/stage5.spec.ts --grep 'FFT project'
2 passed (53.9s)                      # 1280×800 + 1440×900 DPR2
```

新测试覆盖：

1. 从路径导入 CPT 后 store 字节与原始文件一致；设置 `cpt_id`、移除原 CPT
   文件、保存并**重启**后仍能渲染 `synthetic_test`；重启后同一调色板不同文件名
   的导入被 `imported` 去重，并返回同一个 `cpt_id`；Save As 到嵌套目录复制
   store，删除旧库副本后迁入工程仍可渲染。
2. 旧式 `cpt_path` 工程在打开时自动迁移，生成 `cpt_id`；保存后删旧上传文件，
   重启仍正常预览。
3. 指向不存在 `cpt_id` 且名称故意设为 `RdBu` 的配置返回
   `{"code":"cpt_missing"}` 422；直接调用 `resolve_colormap` 同样报错，证明
   没有静默回退到内置 RdBu。

**RC-1 结论：通过。** 本阶段未发现阻断问题；旧 `cpt_path` 仍可读取，新稳定引用
优先且缺失失败显式。前一步回退门槛：未改变科学图件/数据。

## RC-2 — 前端布局与视觉优化（density pass）

### 2.1 改动

在已经完成的 UI-Refinement 视觉系统上继续做密度/层级调整，不更换技术栈、不改
控制语义/可访问名称：

- 顶栏 **52 → 44 px**：品牌标记 27 → 24 px、标题/操作字号略收紧，文件/主题
  按钮统一到 28 px 图标节奏；工程上下文宽度、可编辑工程名和全部 aria/title
  保留。工程上下文仍会利用到 520 px。
- 快捷栏 **95 → 74 px**：两行结构保留，模型/变量选择、绝对/相对、地图/剖面/
  分屏、层级滑块、前后层按钮、精确输入和选点按钮都保留；留白、控件高度、
  分段控件和二阶信息字号统一收紧。滑块仍为真实 `input[type=range]`，可访问
  标签不变。
- 状态栏 **31 → 26 px**；画布容器左右 padding 14 → 10 px，上下 9/5 → 5/4 px，
  图件能利用更多可见空间。
- 默认侧栏宽度 **252/320 → 240/304 px**（用户拖宽/折叠及保存的
  `localStorage` 自定义不受影响）；仍可拖拽、折叠、恢复原状态；面板内部
  12 px 间距、标题/标签层级和滚动内边距更紧凑。折叠轨 36 → 32 px。
- 地图浮动 zoom/fit/pan 按钮从字符 `＋ − Fit ✥` 换成统一的 inline SVG
  图标（`zoomIn/zoomOut/fit/move`），aria-label 仍为“放大/缩小/适合区域/平移”；
  没有引入外部图标库。统一点击按压反馈，控件继续使用同一 focus ring/disabled/
  hover token。
- Light/Dark/System 逻辑保持不变并补 System 真浏览器验收；科学图件白底与
  UI 主题仍然独立。

### 2.2 优化前后实测（同一 1280×800 / 1440×900 DPR2、真实 Chrome）

`docs/validation/v0.1.0/assets/ui-refinement/final/metrics.json`（与整理前 duplicate baseline 的 metrics 字节相同）对
`after/metrics.json`：

| 指标 | baseline 1280 | after 1280 | baseline 1440 DPR2 | after 1440 DPR2 |
|---|---:|---:|---:|---:|
| titlebar | 52 px | **44 px** | 52 | **44** |
| quickbar | 95 px | **74 px** | 95 | **74** |
| statusbar | 31 px | **26 px** | 31 | **26** |
| left / right 默认宽 | 252 / 320 | **240 / 304** | 252 / 320 | **240 / 304** |
| `.canvas-area` | 668×608 | **704×647** | 828×708 | **864×747** |
| 画布面积变化 | — | **+12.1%**（+36×39 px） | — | **+10.1%**（+36×39 px） |
| 页面 scroll | 1280×800 无溢出 | 无溢出 | 1440×900 无溢出 | 无溢出 |

截图：`docs/validation/v0.1.0/assets/ui-refinement/final/`（RC-2 前的 UI-Refinement 最终界面；整理时去重，保留这一份）
与 `docs/validation/v0.1.0/assets/release-candidate/after/`（同场景的 RC-2 结果）各有 1280/1440
DPR2 的 empty、model wizard、FFT main light、TPWT、FFT dark。基线截图未做
图像处理；`after/` 由真实 Playwright Chrome 保存。RC-2 的新增浏览器测试也
保存 `docs/validation/v0.1.0/assets/release-candidate/rc2-density-1280x800.png` 和 `...1440x900-dpr2.png`。

### 2.3 验证

```text
cd frontend && npm run typecheck    # 通过
npm run build                       # index-ChlAWaiU.css / index-C5DqGUsh.js
npm run e2e -- e2e/release-candidate.spec.ts e2e/ui-refinement.spec.ts
12 passed (1.2m)                    # 6 个场景 × 2 视口
```

新 `frontend/e2e/release-candidate.spec.ts` 的 RC-2 场景断言：顶栏 ≤44 px、
快捷栏 ≤76 px、状态栏 ≤27 px，1280 canvas ≥700×640、1440 canvas ≥860×740；
页面无 overflow；四个地图 zoom 控件包含 inline SVG 且无可读字形泄漏；
在 `emulateMedia(colorScheme="dark")` 新上下文中默认 System 显示 dark，
随后点主题按 Light → Dark → System 切换并恢复跟随系统，再切系统 light 时
页面跟随 light。视觉检查：1280 light/dark、1440 DPR2 无文字截断或控件遮挡；
`ui-refinement.spec.ts` 的 5 个旧场景 ×2 视口全部通过，未牺牲旧 UI 功能。

**RC-2 结论：通过。** 中央科学图区在两个断点分别增加约 12.1% / 10.1%，
保留所有操作，并把剩余字形控制统一为图标。

## RC-3 — Publication Style 与科研图件优化

### 3.1 实现

新增 [`src/seiscanvas/render/publication.py`](../../../../src/seiscanvas/render/publication.py)：
`PublicationStyle.from_settings(config.style)` 是图框/字号/色条/剖面线宽的单一
派生对象，四个图件 builder（默认坐标框、有模型地图、空图+地理资源、垂直剖面）都
读同一个对象，不再各自硬编码点数字号。要点：

| Publication Style 字段 | 默认值 | 用途 |
|---|---:|---|
| `font_family` | `Helvetica` | 请求族；实际按 Helvetica → Arial → Liberation Sans → DejaVu Sans 查找 |
| `font_size` | 9 pt | 基础文本（无数据提示等） |
| `axis_label_size` / `tick_label_size` | 9 / 8 pt | 地图/剖面轴标签、经纬/距离/深度刻度 |
| `colorbar_label_size` / `colorbar_tick_size` | 9 / 8 pt | 色条标签、刻度 |
| `annotation_size` | 8 pt | 台站标注等地理注记 |
| `title_size` | 10 pt | 图内标题（地图/剖面） |
| `axis_line_width` / `major_tick_width` | 0.8 / 0.6 pt | 边框轴线、主刻度线宽 |
| `major_tick_length` / `minor_tick_length` | 3.0 / 1.6 pt | 主/次刻度长度 |
| `grid_line_width` / `grid_alpha` | 0.45 pt / 0.62 | 经纬网、剖面深度辅助线 |
| `colorbar_outline_width` | 0.5 pt | 色条外框 |
| `colorbar_width_cm` / `colorbar_length_ratio` / `colorbar_gap_cm` | 0.43 cm / 0.78 / 0.50 cm | 色条物理宽度、沿轴比例、与主轴间距 |
| `section_line_width` / `section_marker_size` | 1.0 pt / 15 pt² | 地图上的剖面路径和 A/A′ 端点 |
| `background` | `white` | 图件背景（与 UI 主题独立） |

- `font_family` 若用户指定且可用，仍先使用自定义字体；找不到时按上述公开的
  fallback 链选择，元数据 `font.requested/resolved/substituted` 如实报告。默认
  的 `/System/Library/Fonts/Helvetica.ttc` 在本机实际解析为 `Helvetica`，不是
  只写在文档里。未找到请求字体时 metadata 的 resolved 为链中下一可用字体并
  标 `substituted=true`；新增单元测试用模拟 findfont 验证查找顺序。
- 主/次刻度：对于地图投影像素轴、地图空坐标框、剖面轴统一使用
  `AutoMinorLocator(2)` + `show_minor_ticks`（默认 true）；主刻度间隔由
  `tick_target=5`（用户可在 Inspector 改 3–10）通过既有 nice-step 序列生成。
  经纬度继续用经/纬度半球格式与基于步长的精度控制。刻度标签间距、轴标签间距
  均从 style 读取。主/次刻度和轴线的实际 Matplotlib properties 在新测试中检查。
- 图内标题只保留“变量（单位） · 深度/周期”，去掉旧标题中重复的 `relative`
  和旧 `A → A′` 的箭头（Helvetica 无 U+2192 会导致 glyph 缺失 warning）；
  剖面用 Helvetica 可用的 `A–A′`，不再产生缺字警告。未添加装饰性大标题。
- 色条根据物理图件尺寸计算：宽度 0.43 cm、长度主轴 78%、垂直居中、间隙
  0.50 cm；用户可在样式页调整这些值。色标方向、数值、对称/中心、当前绘图
  范围、ticks 的既有计算未改，RdBu 默认/内置库/CPT 支持保留。
- 图层层级做轻微统一：海岸线默认 0.6 pt，#334155；断裂 0.8 pt、较内敛的
  #6b5b95；台站描边使用样式的次刻度线宽，台站标签使用解析后的 8 pt
  Publication 字体；剖面路径/端点由 style 控制。地形/速度栅格、台站/断裂/
  海岸线仍是实际数据/真实资源，不发明数据。
- 物理图件宽度：保留 `layout.width_cm` 为唯一存储值，新增 `layout.width_unit:
  "cm" | "inch"`（显示/输入单位，写入 TOML）。Inspector 用 cm 或 inch 输入
  并换算，显示由投影/剖面纵横比推导的实际画布 cm 尺寸与预览像素/DPI。宽度
  仍限制 8–45 cm（约 3.15–17.72 inch）；高度由地图投影的真实长宽比/剖面数据
  比决定。`style.background` 仍是图件专用白底，不随 UI Light/Dark/System 变。
- Inspector 样式页新增 Publication Style 字号/轴线/刻度/网格/色条/剖面控件，
  显示“实际使用字体”；导出页加 300 DPI 默认、600 DPI 高质量按钮和自定义
  DPI 数值，继续优先推荐/默认 PDF。没有多面板编号功能，故**不**添加无作用的
  “子图编号”控件（设计中的“如适用”）。
- 导出字体：[`render_export_bytes`](../../../../src/seiscanvas/render/engine.py)
  在局部 `rc_context` 内设置 `pdf.fonttype=42`、`ps.fonttype=42`、
  `svg.fonttype=none`，不改变交互 preview 的全局 Matplotlib 设置。PDF 字体
  是 embed 的 CID TrueType/Identity-H，非 Type3；SVG 保留可编辑 `<text>` 并
  声明 Helvetica 为首的字体 fallback 列表。连续地形/山体阴影栅格（不是线/
  文本/色带）在矢量导出内以像素图嵌入，模型色块同样 rasterized；坐标框、
  等高/网格、海岸线/断裂/台站/剖面 path 和文字保留矢量。此项同时修复了
  原先地图 SVG 21.5 MB、115k 条 quad path 的问题（成本地验证时发现的真实
  瓶颈，见 RC-4）。

### 3.2 代表图件与导出实物

脚本 [`scripts/rc_publication_figures.py`](../../../../scripts/rc_publication_figures.py)
从原始合成 suite 的临时副本生成图件，**删除派生配置显式写死的旧 `[style]`**
以让 before 用旧默认 Arial 10、after 用新 Publication 默认；原 suite 未改。
before 图由临时 worktree `f8752fa`（RC-3 前的实际引擎）生成，after 由当前引擎
生成。四类：`hole.toml` 二维缺失值场、`tpwt.toml` 12 周期相速度、FFT 9 层
深度模型地图、FFT 201 采样垂直剖面（A=(109,33)→(115,37)）。

| 图件 | after PNG 300 DPI / 600 DPI | PDF | SVG | 检查 |
|---|---|---|---|---|
| 01 二维 hole | 2126×2194 / — | 56 KiB | 78 KiB | PNG/PDF/SVG 均存在；PDF CID TrueType |
| 02 周期 TPWT | 2126×2124 / — | 45 KiB | 78 KiB | 周期 40 s，相同科学范围/单位 |
| 03 深度 FFT | 2126×2194 / **4252×4389** | 133 KiB | 203 KiB | 600 DPI；PDF/SVG 可编辑/嵌入 |
| 04 垂直剖面 FFT | 2126×1246 / — | 27 KiB | 28 KiB | 深度/距离轴，端点 A–A′ |

具体检查（实际命令和结果）：

- PNG：PIL 读取 after PNG 的 DPI 为 `(300,300)` 或 `(600,600)`；宽 2126=18 cm
  在 300 DPI 的像素宽（4252=600 DPI），高与 150 DPI 预览的比例在 0.001 内。
- PDF：`pdffonts` 显示每张均为 `CID TrueType, Identity-H, emb=yes, sub=yes,
  uni=yes`（实际字体 `Helvetica`），没有任何 Type3；`/CIDFontType2` 和
  `/FontFile2` 存在、`/Type3` 不存在；`pdftotext` 能抽出标题/轴标签/刻度文本
  （如 `vs (%) · depth 300 km`、`vs (%) · A–A′`、`Distance (km)`）。
- SVG：四张均有可编辑 `<text>`（24/18/20/18 个）、`<path>`（24/23/29/22）、
  字体家族首项为 Helvetica 及三档 fallback；连续地形/模型 raster 用
  `<image>`；大小 28–203 KiB，不存在旧 21.5 MB quad-path 爆炸。
- 前后对比：`publication/before/*-300dpi.png`、`publication/after/*` 和
  `publication/comparison/*-before-after.png`。同图同尺寸对比，before Arial10、
  after Publication；after 观察到更小的轴/刻度/色条字号、较细的边框和更克制的
  剖面/断裂线宽；色标、数据、色条位置/范围不改变。`evidence.json` 记录各文件
  哈希、尺寸、DPI、PDF/ SVG 指标。

验证命令：

```text
uv run pytest -q tests/integration/test_release_candidate_publication_style.py
5 passed in 4.41s

cd frontend && npm run typecheck && npm run build
# index-p6eHTyCq.css, index-CvBPyepV.js (before the final duplicate-style file hash update)

npm run e2e -- e2e/release-candidate.spec.ts
4 passed (21.0s)         # 2 scenarios × 1280/1440 DPR2
uv run pytest -q          # final RC gate in RC-5; 240 passed / 2 skipped at this point
```

浏览器 RC-3 场景（新增）：二维 hole（无旧 style 的派生配置）默认字体 Helvetica，
字号字段 9/9/8/9/8/8/10、轴线 0.8、主刻度 0.6；显示实际字体；图件宽 18.0 cm；
切 inch 后输入 6.0 → 实际 PNG 900×898、config 存 15.24 cm 且 `width_unit=inch`；
自定义 DejaVu Sans 后 metadata resolved DejaVu Sans；保存并 reload 后单位、6 inch
和字体都保留；导出页默认 PDF 且有 300/600 预设。此测试的实际截图
`../assets/release-candidate/rc3-publication-inspector-1280x800.png` 与 1440 DPR2。
缺陷/决策记录：pcolorfast 地形快路径曾把地形对比度/像素渲染改坏（before/after
像素对比 mean_abs 约 20/255），立即回退，以 pcolormesh + pcolormesh 栅格化；
没有为性能牺牲绘图正确性。

**RC-3 结论：通过。** Publication Style 作为新项目默认，Inspector/导出联动，
四类代表图通过；旧项目若在 TOML 明确写 `[style]`（如合成主配置），其显式
Arial10 保留，不自动覆盖用户选择；本轮对比用无 style 的派生配置验证默认值。

## RC-4 — 大规模合成性能验证与优化

### 4.1 数据、环境、方法

[`scripts/generate_rc_benchmark_models.py`](../../../../scripts/generate_rc_benchmark_models.py)
在 ignored `.cache/rc4-large/` 生成确定性 NetCDF + TOML（不写原始 suite）：

| 模型 | 维度/值 | 文件 |
|---|---:|---:|
| 2-D large | 901×1201 = 1.08 M `value` | 4.35 MB |
| 3-D depth | 61×181×241 = 2.66 M `vs`，depth 0–600（10 km 步） | 10.65 MB |
| 3-D period | 12×181×241 = 523k `phase_velocity`，period 10–120 s | 2.10 MB |
| 地形栅格 | 201×201（与实际 suite 相同） | 小 |

三者都带地形、台站、断层图层，原始 source 色标 RdBu、`spacing=auto`
（240×240 目标网格）。环境：macOS 27.2.1 arm64、Apple M4、10 logical CPU、
16 GB RAM、Python 3.12.11、uv；JSON 在
[`performance/`](../assets/release-candidate/performance/)：`before.json`（RC-4 前，
无 prepared cache）、`after.json`（当前）、`summary.json`。样本 n=20（导出 n=8，
warmup 2）；记录 median/p95/max、3 个 cold load/first preview、cache counters 和
进程 peak RSS。命令：

```text
uv run python scripts/generate_rc_benchmark_models.py
uv run python scripts/benchmark_rc.py --repeats 20 \
  --output docs/validation/v0.1.0/assets/release-candidate/performance/before.json
# 加缓存优化后，同一命令写 after.json
```

### 4.2 瓶颈与优化

- `before.json` 中每次相同配置的 `ProjectState.render_map()` 都重新做科学
  preparation；色标/字体/线宽/图件宽度变化（`_map_preparation_key` 中仅排除
  `colormap/style/layout/export`）也重复 slice/reference/mask/插值。大模型上
  `prepare_map_data` 与 PNG/Matplotlib draw 叠加使每次 preview 中位约
  0.30 s、p95 约 0.36 s。
- 新增 [`ProjectState`](../../../../src/seiscanvas/server/state.py) 两级缓存：
  - 科学 preparation LRU（最多 4 项，project-local，键包含 base_dir 与所有
    能影响模型/切片/参考/掩膜/网格/级层/模式的 config；排除纯表现字段）；
  - 同配置 render 结果缓存（按 state revision/data signature/base_dir）。
  - 色标/样式/宽度变化只 `refresh_map_color_scale` 重算颜色，复用已采样数组
    和 mask；深度/周期变化做新的科学 preparation（cache miss），绝不复用到
    不同 level 的结果。数据签名变化清空两级缓存；Save As/open 重新加载。
  - `render_export_bytes` 接受可选 preparation，`ProjectState.export_file` 可复用；
    预览与导出仍调用同一 `build_model_map_figure`，新测试比较“缓存后渲染”和
    “全新 state 重新渲染”的 PNG SHA-256 完全一致。
- 缓存计数：after 的运行中 3-D 模型 `map_prep_hits=86 / misses=24`，period
  `hits=21/misses=23`，2-D 的相同配置命中为 `map_render_hits=22`（每个 state 在
  冷启动后重复请求直接命中）。
- 失败实验（未保留）：为把剩余 Agg draw 的 0.138 s 也压下去，试过对连续
  terrain/hillshade 用 `pcolorfast`；PNG 对比 mean absolute difference 约
  20/255，地形对比度改变，热点计时约 0.214 s 但科学图件不可接受，已
  revert 并使用原 `pcolormesh`（栅格化仍保留在矢量导出内以控制 SVG 大小）。
  这一决定记录为“宁可保留 0.30 s 的透明成本，也不以视觉正确性换速度”。
- 未优化项：剖面渲染（0.34 s）与 600 DPI 导出（0.82 s）基本不变；剖面走
  独立 `build_section_figure`，本轮未加 section cache。没有改低插值网格、
  没有采样减量、没有改参考/掩膜算法。色彩缩放函数拆出后由测试逐位/全图对比。

### 4.3 实测结果（n=20，median / p95 秒）

| 任务（定义） | before median/p95 | after median/p95 |
|---|---:|---:|
| 相同配置 warm map (cache hit) | —（当时每次重绘） | **0.0000005 / 0.000001** |
| 强制关缓存重绘 large-2d | 0.2887 / 0.3513 | 0.2887 / 0.3489 |
| 强制关缓存重绘 large-3d | 0.3010 / 0.3628 | 0.3010 / 0.3670 |
| 强制关缓存重绘 large-period | 0.2998 / 0.3667 | 0.2991 / 0.3726 |
| depth switch 300↔310 + map | 0.3010 / 0.3705 | **0.2755 / 0.3386** |
| period switch 40↔60 + map | 0.3002 / 0.3633 | **0.2734 / 0.3355** |
| colour change RdBu↔coolwarm + map | 0.2983 / 0.3624 | **0.2732 / 0.3372** |
| drawing parameter width 18↔17 + map | 0.2948 / 0.3684 | **0.2725 / 0.3328** |
| 30-step slider drag (30 config updates + one final map) | 0.3031 / 0.3732 | **0.2735 / 0.3380** |
| 30 config updates only | 0.0009 / 0.0010 | 0.0008 / 0.0008 |
| section 201 large3d | 0.3392 / 0.4079 | 0.3418 / 0.4097（噪声） |
| export PNG 300 dpi large3d | 0.4251 / 0.4961 | 0.4277 / 0.4294 |
| export PNG 600 dpi large3d | 0.8136 / 0.8971 | 0.8237 / 0.8886 |
| export SVG 300 dpi large3d | 0.4179 / 0.4868 | 0.4198 / 0.4918 |

- 前三行“强制关缓存”与原 before 是 apples-to-apples 的完整重绘成本，基本相同
  （避免把缓存命中微秒误当成计算提速）；中间 5 个实际交互任务约 **1.09×**
  改善（median 0.30→0.27 s，p95 0.36→0.34 s），色标/样式调参受益最大。
- 冷路径（after，单次）：2-D `load_config` 0.0009 s、state/data 0.202 s、
  first preview 0.329 s；3-D 0.0007 / 0.034 / 0.303 s；period 0.0007 /
  0.0089 / 0.299 s。3-D/period 的 NetCDF 数据懒读，所以 state 数很小、首屏
  包含读取；2-D 的 state 包含更大数据读取。均为同一环境。
- 内存：本次完整 harness 峰 RSS **1119.5 → 1395.4 MiB**；after 的 harness 额外
  执行了 60 次强制清缓存重绘，因此这个 peak 包含更多瞬时分配，不等价于缓存
  常驻开销。实际 240×240 preparation 的缓存数组（values+centers+edges）约
  **0.447 MiB/项**（共享 source model 的 20.3 MiB 数据集不计入每项），LRU
  上限 4，最大约 1.8 MiB 切片数组，加 PNG 结果缓存小于 1 MB；3-D after 实测
  `map_prep_entries=3`。没有观察到持续增长；这是 LRU 记录的本地数据，不是
  跨平台/泄漏证明。
- 沿用 Stage5 的合成目标（warm map≤1 s、depth≤0.5 s、color≤0.3 s、section≤1 s）：
  after 各 median 都达到，color median 0.273 s 通过、但 p95 0.337 s 仍未达 0.3 s；
  600 DPI 导出 0.824 s 为记录值（没有宣称硬指标）。

**RC-4 结论：通过（记录范围明确）。** 优化的是重复配色/调参的科学 preparation；
真正重绘仍 ~0.30 s 的方差来自 Matplotlib/Agg 绘制和 PNG 编码。缓存与数值一致性
有独立测试，未以降低采样/精度换性能。

## RC-5 — 完整回归、发布前验收与最终判定

### 5.1 最终门禁（实际运行）

| 检查 | 最终实际结果 |
|---|---|
| `uv run ruff check src tests` | **All checks passed!** |
| `uv run pytest -q` | **240 passed, 2 skipped in 93.63s**（2 skipped 为 opt-in packaging） |
| `npm run typecheck` | 通过（含 E2E TypeScript） |
| `npm test` | **12 passed**（2 test files） |
| `npm run build` | 通过；JS `index-CvBPyepV.js` 313.53 kB (gzip 94.87)，CSS `index-p6eHTyCq.css` 32.22 kB (gzip 6.94) |
| `npm run e2e` | **34 passed in 2.8m**：release-candidate 4 + stage3 10 + stage5 10 + ui-refinement 10 |
| `SEISCANVAS_RUN_PACKAGING=1 … uv run pytest tests/packaging -q` | **2 passed in 55.65s**（干净 venv 安装/启动、新 UI bundle marker、sdist 必需文件） |
| `uv build`（最终本地构建） | `Successfully built dist/seiscanvas-0.1.0.tar.gz` 与 `…-py3-none-any.whl`；packaging 的最终复跑 `2 passed in 50.15s` |
| 合成 `SHA256SUMS.txt` | **24/24 OK**，数据未改 |
| design baseline SHA-256 | `90982969ed95ff5f36624f94f2d0c95df25394ab3c4dfc89c54cd1bd643c244b` **未变** |
| `pyproject.toml` version | **0.1.0**（无升版、无 tag、无 push、未发布） |

测试规模相对上一轮的增加完全来自新 RC 覆盖：CPT 持久化 3、Publication
3.2 的 5 个 style 测试（含导出）、性能缓存 2；原有 Python/Frontend/E2E 没有
删除或弱化断言。E2E 旧 spec 中的文案选择器跟随界面中文标签更新，Stage 3/5
仍各有 10 个和 10 个实例、UI-Refinement 10 个、RC 新增 4 个，共 34。

### 5.2 最终可复现证据

- 界面前后对比：`docs/validation/v0.1.0/assets/ui-refinement/final/*.png`（RC-2 前；与整理前 baseline 副本相同）与
  `docs/validation/v0.1.0/assets/release-candidate/after/*.png`（RC-2 后）；实际最终尺寸在
  `after/metrics.json`，标题/快捷栏/画布等尺寸见 §2.2。RC-3 Inspector/
  宽单位/字体实际截图：
  `docs/validation/v0.1.0/assets/release-candidate/rc3-publication-inspector-1280x800.png` 和 1440 DPR2。
- Publication 图件：`docs/validation/v0.1.0/assets/release-candidate/publication/before/`、`.../after/`、四张
  `.../comparison/*-before-after.png`、`.../evidence.json`。
- 性能：`performance/before.json`、`after.json`、`summary.json`；这些 JSON
  包含所有原始样本的 median/p95/max，页面表格为可追溯派生。大模型输入由
  `scripts/generate_rc_benchmark_models.py` 确定性生成并留在 ignored
  `.cache/rc4-large/`，未进 git/sdist。
- RC 源码：`render/cpt_store.py`、`render/publication.py`、engine/state 的
  cache 与 export 分支、`ColormapSettings.cpt_id`、Style/Layout 新字段；
  `defaults.toml` 与 `docs/user-guide/README.md` 已同步。

### 5.3 预览/导出质量与残差风险

- 2-D、周期、深度、剖面四张 after PNG/PDF/SVG 全部打开/解析/检查；PNG 的
  实际像素/DPI 与物理宽度一致，PDF 实际字体为可嵌入抽取的 CID TrueType
  （无 Type3），SVG 文本可编辑并声明 Helvetica fallback；颜色与科学数值
  范围未因样式而改。具体数值与前后图见 §3.2。
- pcolorfast 地形快路径因造成地形视觉差异已撤回；不把不安全的提速写进
  结果。缓存不改变采样：fresh vs cached 的 PNG SHA-256 一致、数组 NaN-aware
  逐位一致、科学 metadata 一致测试通过。
- 仍未完成（不改变原有 Definition of Done）：真实 TPWT/FFT/MCMC 数据验收、
  完整 CPT/`seis` 资产、Windows/Linux 实际安装、真实设备的长时间负载/无泄漏
  证明、移动/超窄屏布局。性能目标中的 color-change p95 仍为 0.337 s > 0.30 s；
  600 DPI 导出 0.824 s 只是记录，不是承诺。所有性能数字属本机 macOS arm64
  的合成 workloads，不能外推到真实数据。

**RC-5 最终判定：Release Candidate 专项（RC-1 至 RC-5）在合成验证范围内
完成，可交用户审核。** 版本保持 0.1.0；未 push、未发布。原始 Design 的真实
数据/完整资产/跨平台待办仍按 STAGE-5-FINAL 的 pending 状态保留，因此不宣称
全面发布就绪，不擅自发布。
