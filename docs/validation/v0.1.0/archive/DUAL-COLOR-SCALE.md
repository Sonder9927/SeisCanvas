# SeisCanvas v0.1.0 — 垂直剖面分区双色标 DS-1 → DS-5 验证

| 项目 | 内容 |
|---|---|
| 阶段 | DS-1 固定深度 → DS-2 Moho 动态 → DS-3 Inspector/持久化/缓存 → DS-4 Publication Style 导出 → DS-5 完整验证 |
| 日期 | 2026-12-18（Asia/Shanghai） |
| 状态 | **DS-1 至 DS-5 完成，合成验证通过，等待用户审核；未发布** |
| 版本 | **0.1.0**（不升版；未 push、未打 tag、未发布） |
| 依据 | 原始 [`Design`](../../../design/SeisCanvas-v0.1.0-Design.md)（SHA-256 `90982969ed95ff5f36624f94f2d0c95df25394ab3c4dfc89c54cd1bd643c244b`，未改）、[`ADR-0010`](../../../adr/ADR-0010-dual-color-scale.md)、[`ADR-0009`](../../../adr/ADR-0009-release-candidate.md)、[`RELEASE-CANDIDATE.md`](RELEASE-CANDIDATE.md) |
| 数据 | 原始 `tests/fixtures/synthetic/` 的 24 文件不改；新增的 `tests/fixtures/dual_color_scale/` 是明确标注的**合成** Moho 公式夹具，不是观测 |

**结论。** 固定深度和起伏 Moho 两种剖面双色标已接入同一科学/绘图路径，两个
色标各自有独立 cmap、反转、自动/百分位/固定范围、标签、刻度和显示开关；边界
线可独立显示/隐藏/设颜色/线宽/线型。Moho 使用既有 `[[models]]` 二维模型管线，
沿实际 A–A′ 地理采样路径线性插值、进行单位与显式 datum 校验，缺测不外推、
不回落固定深度。原速度数组不变；普通统一色标/地图色标行为和旧工程默认值保持。
代码、默认值、前后端类型、CPT 迁移、缓存、导出、文档和测试均在本地，未发布。

## 1. 科学定义（实现的权威摘要）

- `section_color_scale.mode = uniform` 是默认且旧工程无需迁移。它原样使用
  `config.colormap`，`metadata.section_color_scale` 为 `null`，因此旧地图/剖面
  行为和图片不变。
- `split_depth`：`boundary_depth` 必须有限且严格处于剖面实际深度范围
  `(min(depths), max(depths))`。`upper = depth < boundary`；
  `lower = depth >= boundary`。越界返回 `section_split_boundary_out_of_range`。
- `split_moho`：`moho_model` + `moho_variable` 指向已加载的二维标量模型
  （`level_axis is None`），沿用现有 CSV/NetCDF 表或 NetCDF 的列映射、单位、
  datum 和 topology 读取。沿导出剖面的同一条 WGS84 测地线样点 `longitude`/
  `latitude` 调用 `sample_points(..., method="linear")`，并用 `convert_depth`
  转换为 km；`depth_positive == "up"` 时取负。非正 Moho 深度视为缺测。
  速度模型与 Moho 模型都必须声明显式且规范化后相等的 `depth_datum`：
  缺失/`unspecified` → `section_moho_depth_datum_required`，不等 →
  `section_moho_depth_datum_mismatch`。不存在的模型/变量、非二维模型、缺单位
  都有各自显式错误；没有回退到内置或固定边界。
- 分区在**native 深度采样中心**判定。速度值数组仍是 `vertical_section` 的同一个
  `values`，只按掩膜 `np.where(mask, values, NaN)` 着色；不改变插值、参考速度、
  掩膜、距离轴或速度公式，不在边界插值新的速度。两区像素数/有效值/缺测值
  分别计数，`sample_count` 是区内的剖面网格单元数。
- 每区是完整独立的 `ColormapSettings`；`scope` 仅允许 `current_slice`。范围
  在各自区域有限值上独立计算：auto=min/max、percentile=有限值百分位、fixed=
  用户范围；标签 default 为固定深度的 `Upper (<x km)` / `Lower (>=x km)`，或
  Moho 的 `Crust` / `Mantle`，都在标签中带 `· 变量 (单位)`，显式
  `colorbar_label` 覆盖默认值。某区无有限速度时不制造范围/色条并警告。
- Moho 缺测（NaN、覆盖范围外、非正）不向外推：该列两区掩膜都不包含，原本
  有效的速度样本记为 `unpartitioned_samples`，画浅灰斜线 + `No Moho partition`
  图例并排除出两区范围和计数，同时 warning 写明确切数量。`boundary_missing`
  是整条剖面的 Moho 缺测列数；`boundary_valid_samples + boundary_missing_samples
  = section.samples`。

split 的预览 metadata 新增 `SectionColorScaleInfo`：`mode`，`upper`/`lower`
（每个是带 `key, label, show_colorbar, sample_count` 的
`SectionBandScaleInfo`，并保留原 `ColorScaleInfo` 的 vmin/vmax/valid/missing/
clamped/range_mode/colormap 等），`boundary_depth_km`、
`boundary_depths_km`（逐采样点的 Moho 深度；固定深度时为 null）、
`boundary_valid_samples`、`boundary_missing_samples`、`unpartitioned_samples`、
`moho_model`、`moho_variable`、`moho_depth_datum`、边界线样式及 warnings。
split 时旧 `metadata.color_scale = null`，避免把全局 colorbar 误认为双色标。
schema 字段、默认值 `[section_color_scale] mode="uniform"`、band
`cpt_id`/旧 `cpt_path` 迁移与 Save As 重定位见 ADR-0010。

## 2. DS-1 — 固定深度分区与独立范围

**实现位置。** [`project/schema.py`](../../../../src/seiscanvas/project/schema.py) 的
`SectionColorScaleSettings`/`section_color_scale`；[`render/engine.py`](../../../../src/seiscanvas/render/engine.py)
的 `_section_split_partition`、`_section_band_scale`、`_section_band_label`、
`_split_section_colorbar_layouts`、split 分支的 `build_section_figure`；
[`render/models.py`](../../../../src/seiscanvas/render/models.py) 的
`SectionBandScaleInfo`/`SectionColorScaleInfo`。

**实际数值**（合成 MCMC `mcmc/vs`，A=(109,33)→A′=(115,37)，0–200 km，201
采样；不改原数组，边界 60 km；两区 RdBu/coolwarm，auto 范围，symmetric=false）：

| 区域 | vmin–vmax (km/s) | valid / missing / sample_count（split 区域单元数） | 默认标签 |
|---|---|---|---|
| uniform | 3.458817–4.501512 | 1472 / 136 / — | （原全局色标，`vs (km/s)`） |
| upper (<60 km) | 3.458817–4.084474 | 736 / 68 / 804 | `Upper (<60 km) · vs (km/s)` |
| lower (>=60 km) | 4.136784–4.501512 | 736 / 68 / 804 | `Lower (>=60 km) · vs (km/s)` |

- 全剖面 uniform `SectionInfo.valid_samples=1472`（原生 8×201=1608，station-hull
  mask 后有效/缺测与 RC 基线一致）。split 两区数组拼接后与 uniform 的有限值
  **逐元素相等**（NaN-aware），有效样本数不变。
- 独立范围由区域有限值独立算出；`percentile(10,90)` 上区与 `fixed [4.0,4.5]`
  下区同时存在时各自 metadata 正确并报告 clamped 计数。`color_scale is null`，
  两区 `SectionBandScaleInfo` 正确。
- 边界 `0`/`200`（端点）或范围的等值被拒绝；完全在内部的值成功。边界线样式
  `#c0392b / 1.7 pt / dotted` 在 axes 中是可验证的实际 Line2D；隐藏时不画。
- 色条显示可独立开关：两开=3 个 axes（主图+2 colorbar），只开一个=2，全关=1；
  未显示色标不删除其保存的 range。固定深度边界不是真实地质界面，默认标签特意
  不用 Crust/Mantle。

测试：[`tests/integration/test_dual_color_scale_section.py`](../../../../tests/integration/test_dual_color_scale_section.py)
的 9 个用例（与 DS-2 同文件）；其中 uniform 回归也验证 `color_scale` 未变。
`uv run pytest -q tests/integration/test_dual_color_scale_section.py`：
**9 passed**（新增 gap 网格用例后；首跑为 8 passed in 4.84s）。

## 3. DS-2 — Moho 导入、路径采样与动态分区

**Moho 不是新格式。** 用的是现有 `[[models]]`；测试通过 `ModelSettings` 读取
CSV 表（`longitude,latitude,depth` 映射为 `longitude,latitude,moho_depth`）、
带变量的 NetCDF，以及散点 CSV；`depth_datum="sea_level"`、`representation=
"absolute"`、`unit=km`。另用临时米制副本声明 `moho_depth=m` 与 `depth_positive
="down"` 验证 `convert_depth`；上/下方向由已有 `depth_positive` 处理。

**合成 Moho 真值。** 夹具在 107–117°E/30–40°N 上
`moho_depth = 42 + 22*sin(2π*(lon-107)/10) + 4*cos((lat-30)/10*π)` km；
11×11 网格、70 个确定性抖动散点、西半覆盖散点、含 3×3 空值块的网格五份文件，
详见 [`tests/fixtures/dual_color_scale/README.md`](../../../../tests/fixtures/dual_color_scale/README.md)。
沿 A–A′ 其界值从约 **65.27 km 起伏到 18.73 km**，跨越 MCMC 的原生深度层；
`boundary_valid_samples=201`、`boundary_missing_samples=0`、
`unpartitioned_samples=0`。同一剖面动态 split 的 auto 范围：

| 区域（Moho 动态） | vmin–vmax (km/s) | valid / missing / sample_count | 默认标签 |
|---|---|---|---|
| upper / Crust | 3.458817–4.029910 | 624 / 52 / 676 | `Crust · vs (km/s)` |
| lower / Mantle | 3.839704–4.501512 | 848 / 84 / 932 | `Mantle · vs (km/s)` |

与固定 60 km 的 upper valid 736/lower 736 相比可见动态界面确实改变了分区范围；
两区有效值之和 1472=uniform 有效样本。`boundary_depths_km` 长度 201，与
`SectionInfo.samples` 相同。

**精度证据（独立计算）。**

- 规则网格：用 `RegularGridInterpolator((lat, lon), depth_grid)` 在由同一起终点
  独立算出的 201 个地理样点上重算，与 metadata 的 `boundary_depths_km` 在
  `atol=1e-8` 一致；CSV 到 NetCDF 同网格差最大 3.15e-5 km，只来自 CSV 深度保留
  4 位小数。
- 散点：70 点三角线性插值 201/201 有效，与解析曲面最大差 **1.0289 km**（受
  1° 夹具采样分辨率所限，属线性三角化误差，不是外推）；actual geometry
  样点由 `geodesic_samples` 独立重算。
- split 的 upper/lower 数组分别等于 `Uniform` 原数组在 `depth < boundary[列]`
  与 `>=` 的掩膜结果；没有新速度、没有额外垂直插值。两区范围仅取各自区域
  finite 值。
- 覆盖不完整（`moho_scatter_west_only.csv`）：`boundary_valid=89`、
  `boundary_missing=112`、`unpartitioned=832`，warning 原文：
  `Moho is missing at 112/201 section samples; 832 valid speed samples are
  unpartitioned (hatched) and excluded from both colour ranges`。缺失列上下两区
  数组均为 NaN；不向覆盖外推算、不调用固定深度。修复中发现 Matplotlib 3.11
  的 `pcolormesh(hatch=...)` 不显示 hatch，改用与 nearest 单元同边的真实
  `PolyCollection` 斜线四边形；验证图像见 DS-4 的 missing 图，图例与斜线都可见。
- 单位 `m`⇄`km` 转换后边界一致；datum 不一致返回
  `section_moho_depth_datum_mismatch`，未声明返回
  `section_moho_depth_datum_required`；把三维 `fft` 当 Moho 返回
  `section_moho_model_not_2d`。原始速度在 uniform 与 split 间未被修改。
- 含 gap 的网格 fixture 也已加入，用于 NaN-aware 网格路径的回归；散点西半覆盖
  用例覆盖了同样的 no-extrapolation 契约。

测试命令：`uv run pytest -q tests/integration/test_dual_color_scale_section.py`
（9 passed，包含 DS-1+DS-2）。

## 4. DS-3 — Inspector、持久化、CPT 与缓存

**Inspector。** `ColorPanel` 顶部新增“剖面分区色标”任务卡片（在专门的剖面
视图显示；分屏中已有 split 模式也显示，纯统一色的分屏保持旧紧凑布局）：`剖面色标模式` 三选一；`split_depth` 时出现 `分界深度（km）` 与
有效深度范围提示；`split_moho` 时出现 `Moho 模型`、`Moho 深度变量`、
`Moho 深度基准`、`Moho 深度方向`、数据路径/单位。无二维模型时有
`添加二维模型（Moho）` 直接打开原有通用模型向导，并可把列映射为
`moho_depth`。两区编辑器包含 `上区/下区色标`、反转、范围模式、固定最小/最大、
百分位、色条标签、色条刻度、独立显示开关；显示当前 vmin–vmax/有效/缺测/
分区计数和最新 warnings。边界线有显示开关、颜色、线宽（pt）、线型。模式
为 uniform 时这些 split 字段不显示，旧控件和旧默认值保持。

**真实 Chrome E2E。** 新 spec
[`frontend/e2e/dual-color-scale.spec.ts`](../../../../frontend/e2e/dual-color-scale.spec.ts)
在 1280×800 与 1440×900 DPR2 上各执行一次；`npm run e2e -- e2e/dual-color-scale.spec.ts`
实际结果 **2 passed (47.4s)**（最终浏览器门见 §6）。流程不是对状态 store 的
直接拨动，而是实际点击/选择/输入并等待服务应用：

1. 打开原始合成 suite 的临时副本，用真实 MCMC/vs 0–200 km 剖面作为基底；
   `uniform → split_depth` 后断言表单出现、默认边界为 100 km、有效范围提示
   `0–200 km`；修改到 60 km 后检查服务 metadata 的 `boundary_depth_km`。
2. 上区改 `coolwarm`、percentile(10,90)，下区 `fixed [4,4.5]`，检查两套范围
   独立；上区反转、标签 `Upper Picked`，下区色条显示关/开、边界线隐藏/显示、
   `#c0392b/1.3 pt/dotted` 均触发新预览并通过 metadata/表单断言；截图
   [`ds-fixed-depth-inspector-1280x800.png`](../assets/release-candidate/dual-color-scale/ds-fixed-depth-inspector-1280x800.png)
   （另有 1440×900 DPR2）。
3. 点击保存、**浏览器 reload**，断言模式、边界、cmap、范围、标签、百分位、
   线色/线型全部恢复。
4. 点 `添加二维模型（Moho）` 打开原模型向导，填本地路径 `moho_source.csv`、
   列 `longitude, latitude, moho_depth`、单位 `moho_depth=km`，检查表头并添加；
   断言新模型成为唯一二维候选。
5. 选 `Moho 分区`（自动选到 Moho 模型/变量）。模型向导把 `depth_datum` 留为
   `unspecified`，此时 `/api/render/section` 必须返回 **422**
   `section_moho_depth_datum_required`，页面不显示成功剖面；在 Inspector 把
   `Moho 深度基准` 改为 `sea_level` 后才得到 200，`boundary_valid_samples=201`，
   `boundary_depths_km` 长 201、其 min<30、max>60，`split-partition-status`
   显示 `Moho 有效 201/201`。标签清空恢复默认 `Crust · vs (km/s)` /
   `Mantle · vs (km/s)`；截图
   [`ds-moho-split-inspector-1280x800.png`](../assets/release-candidate/dual-color-scale/ds-moho-split-inspector-1280x800.png)
   （另有 1440×900 DPR2）。
6. 再保存/reload，断言 `split_moho`、Moho 模型/变量/基准、percentile/fixed 与
   upper color 均在 TOML 往返后保留，`units.moho_depth=="km"`。

**用现有通用向导导入 Moho 的验证**已在上述 E2E 中实际执行；没有新增专用导入器
或硬编码地名。`moho_model` 选项只列 `level_axis is null` 的已加载模型。

**持久化与默认。** `_base_config` 的 split 配置经 `state.save_project(None)` 写
TOML 后 `load_project_file`，再建 state 渲染元数据一致；Save As 到嵌套目录后
Moho 的相对路径被重定位，新 state 的 PNG 与保存前一致（相同字节），边界有效
201。旧实际 `seiscanvas.toml`（无 `section_color_scale`）读成 `uniform` 且
`boundary_depth=None`。上层和两 band 的旧 `cpt_path` 现都迁移到工程 store 的
`cpt_id`，顶层 CPT 的既有迁移/缺失语义不变；Save As 同时 rebase 三处 path。

**缓存/失效。** `ProjectState.cache_stats()` 增加
`section_render_hits/misses`；同 revision 第二次 `render_section()` 命中（测试
检查 hits≥1 且 PNG 相同）。配置修改 bump revision 后必 miss。`_signature_for`
把模型（含 Moho）和台站源文件的 `size+mtime_ns` 纳入，所以同一路径 Moho CSV
被改写之后，即使 config 没改，下一次 `update_config` 也重载数据、清缓存并得到
新边界（测试把整个 Moho 深度 +5 km，新边界逐点 `+5` 且 section miss 增一）。
Map preparation 键排除 `section`/`section_color_scale`；split 下改 band cmap/
range 不改变 `metadata.scientific.color_scale`（仍全局 RdBu），并验证 map
metadata 未被 split 干扰。缓存不改变科学结果，只做结果复用。

测试：[`tests/integration/test_dual_color_scale_persistence.py`](../../../../tests/integration/test_dual_color_scale_persistence.py)
**5 passed**（新增 band legacy CPT 迁移用例后；首跑为 4 passed in 3.22s）。前端端到端见 §6。
- **布局回归。** 新任务卡片曾让 stage5 的 colorbar-position 用例在 1440×900 出现
  document scrollHeight 924>900；把纯统一色的 `分屏` 保持旧紧凑布局（专用
  `剖面` 仍显示卡片）并在 `.inspector-scroll` 上加 `contain: paint` 后，所有旧
  布局门与新增 `expectNoPageScroll` 均通过。最终全量 E2E 36/36 通过。

## 5. DS-4 — Publication Style 双色标与导出实物

**布局。** split 分支使用 Publication Style 的物理字号/线宽/色条宽高比。两个
可见 colorbar 在剖面右侧**并列**（upper 左、lower 右），不是上下叠放；每多一
个 visible bar 右边距增加 `style.colorbar_width_cm/2.54 + 0.55 in` 物理空间，
让首个 colorbar 的刻度+竖排标签不压到第二个。隐藏其中一个仅剩一个 bar 且不
预留空位；标签太长时仍使用默认 publication 标签字体与字号。边界线单独样式、
zorder 在速度网格之上；统一模式分支未改原单 colorbar 路径。

**三组实际对比图**（同一合成 MCMC/vs、同一 0–200 km 剖面、同一 style；不是示意
图而是 `build_section_figure`/`render_export_bytes` 的 300 DPI 输出）：

![统一色标、固定深度双色标、Moho 动态双色标对比](../assets/release-candidate/dual-color-scale/figures/three-way-comparison.png)

- 三模式比较 sheet：`../assets/release-candidate/dual-color-scale/figures/three-way-comparison.png`
- `uniform-300dpi.{png,pdf,svg}`：单 RdBu、自动范围 3.4588–4.5015 km/s，
  2126×825 px，300 DPI（300 输出）；单 colorbar。
- `fixed-depth-300dpi.{png,pdf,svg}`：`boundary=60 km`，upper/lower 独立
  RdBu/coolwarm；vmin/vmax 3.4588–4.0845 / 4.1368–4.5015；2126×764 px，300 DPI；
  两 colorbar。默认标签 `Upper (<60 km) · vs (km/s)` /
  `Lower (>=60 km) · vs (km/s)`。
- `moho-dynamic-300dpi.{png,pdf,svg}`：`moho_model=moho`、`moho_depth` 沿 A–A′
  18.73–65.27 km；Crust/Mantle 独立 auto range
  3.4588–4.0299 / 3.8397–4.5015；默认标签 `Crust · vs (km/s)` /
  `Mantle · vs (km/s)`；2126×764 px，300 DPI；边界线为逐列 Moho 折线。
- 缺测证据图：`moho-missing-300dpi.{png,pdf,svg}`（西半 scatter 覆盖；89/201
  有效，112 缺测，832 未分区；浅灰斜线与 `No Moho partition` 图例可见，两个
  colorbar 仍分开）。

所有图的机器可读元数据在
[`.../figures/evidence.json`](../assets/release-candidate/dual-color-scale/figures/evidence.json)
（各模式 image metadata、section/section_color_scale、labels/ranges/warnings）。
生成脚本：[`scripts/generate_dual_color_scale_figures.py`](../../../../scripts/generate_dual_color_scale_figures.py)；
采用 `default_project_config().style`（Publication Style，Helvetica 默认，
不用合成 suite 中已有的旧 Arial style 字段），如
`font={requested:"Helvetica",resolved:"Helvetica",substituted:false}`。

**导出一致性与字体。** 测试对 fixed 与 Moho 两种 split 在 300/600 DPI 调用同一
`render_export_bytes`：PNG 的 `image_metadata.section_color_scale` 与 150 DPI
preview 的相同（科学/标签/范围一致），600 像素恰为 300 的 2 倍。PDF 开头
`%PDF`、无 `/Type3`、含 `/CIDFontType2` 与 `/FontFile2`；`pdffonts` 三张 300 DPI
PDF 均显示 embedded `CID TrueType` `Helvetica`（无 Type3）。SVG 含实际
`<text>` 可编辑文字及两区标签/`vs (km/s)`，字体族声明 Helvetica fallback；
300 DPI 三组 SVG `<text>` 数分别为 16/19/20（uniform/fixed/moho），栅格地形层
为 `<image>`，没有把图形标题/legend 文本转成路径。测试：
[`tests/integration/test_dual_color_scale_exports.py`](../../../../tests/integration/test_dual_color_scale_exports.py)
**3 passed**（两个 split 参数化 + 独立显示）。`test_wheel_acceptance` 的 sdist
必需文件清单也增加了 DS 文档/脚本/测试/夹具/三模式与缺测图片。

## 6. DS-5 — 完整门禁与回归（最终实际运行）

以下以本轮最终代码/文档/重新构建 bundle 后的实际输出为准：

| 检查 | 最终实际结果 |
|---|---|
| `UV_CACHE_DIR="$PWD/.cache/uv" uv run ruff check src tests` | **All checks passed!** |
| `UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest -q` | **257 passed, 2 skipped in 105.58s**（2 skipped 为 opt-in packaging） |
| `cd frontend && npm run typecheck` | 通过（含 E2E TypeScript） |
| `cd frontend && npm test` | **12 passed in 141ms**（2 files） |
| `cd frontend && npm run build` | 通过；`index-BxCI3wpv.js` 323.87 kB (gzip 97.10)，`index-BOc_7zR5.css` 33.50 kB (gzip 7.15) |
| `cd frontend && npm run e2e` | **36 passed (3.4m)**：stage3/stage5/ui-refinement/release-candidate/dual-color-scale，两个 viewport |
| `SEISCANVAS_RUN_PACKAGING=1 … uv run pytest tests/packaging -q` | **2 passed in 55.70s**（轮子/ sdist 干净安装 + DS 必需文件） |
| `uv build` | `Successfully built dist/seiscanvas-0.1.0.tar.gz` 与 `…-py3-none-any.whl`（不升版） |
| `cd tests/fixtures/synthetic && shasum -a 256 -c SHA256SUMS.txt` | **24/24 OK**（原始数据未改） |
| design baseline SHA-256 | `90982969ed95ff5f36624f94f2d0c95df25394ab3c4dfc89c54cd1bd643c244b` 未变 |
| `git diff --check` / 版本 | `git diff --check` rc=0；`pyproject.toml` version 仍 **0.1.0**；未 push/tag/publish |

**Python 新增回归：** 3 个新测试文件、17 个新测试：
`test_dual_color_scale_section.py` 9 个（DS-1/DS-2），
`test_dual_color_scale_persistence.py` 5 个（DS-3），
`test_dual_color_scale_exports.py` 3 个（DS-4）。旧测试没有删除或弱化；原有
统一色标、CPT、Publication Style、缓存和 Stage 5 合成数值测试均随全量 suite
通过。E2E 新增 2 个实例（双 viewport），既有 34 个仍通过。

**关键复现命令。**

```bash
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv run ruff check src tests
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest -q
cd frontend && npm_config_cache="$PWD/../.cache/npm" npm run typecheck
npm_config_cache="$PWD/../.cache/npm" npm test
npm_config_cache="$PWD/../.cache/npm" npm run build
MPLCONFIGDIR="$PWD/../.cache/mpl" npm_config_cache="$PWD/../.cache/npm" npm run e2e
cd .. && SEISCANVAS_RUN_PACKAGING=1 UV_CACHE_DIR="$PWD/.cache/uv" \
  MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest tests/packaging -q
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" \
  uv run python scripts/generate_dual_color_scale_figures.py
cd tests/fixtures/synthetic && shasum -a 256 -c SHA256SUMS.txt
```

**浏览器实物：** 上方 DS-3 的 1280×800 与 1440×900 DPR2 截图均为真实 Chrome
截图；包含固定深度（percentile+fixed 两区、边界线已改样式）与 Moho 动态
（向导实际导入的二维模型、datum 设为 sea_level、默认 Crust/Mantle 标签）。
新增 E2E 还断言了 422 datum gate、动态表单仅在 split 出现、隐藏一个 colorbar
后输入消失/恢复、保存 reload 和 metadata。视觉上双 colorbar 的竖排标签不再
互相遮挡（改成 full-height 并列后），未发现文字裁切。

**复现图件。** `scripts/generate_dual_color_scale_figures.py` 默认输出到
`docs/validation/v0.1.0/assets/release-candidate/dual-color-scale/figures/`，只读取
原始合成 suite 的临时复制与 fixture（不写原始数据）；重新运行会覆写同一路径
的 14 个图片/证据文件（4 模式 × PNG/PDF/SVG + comparison + evidence）。如只
重新生成证据而保留截图：`uv run python scripts/generate_dual_color_scale_figures.py`。

**原始文件校验。** 运行 `cd tests/fixtures/synthetic && shasum -a 256 -c
SHA256SUMS.txt`：全部 24 个 OK；没有修改任何原始 test fixture 或设计基线。新
Moho fixture 的公式、坐标、单位、种子与用途见其 README；它们完全是合成数据。

## 7. 残差、边界与未宣称事项

- **不是实际 Moho 数据验收。** 所有示例都是 analytic synthetic fixture；未
  声称 Central China 有这些 Moho 深度。真实数据、完整 CPT/`seis` 资源、Windows/
  Linux、长时间压力/泄漏和移动布局仍按 STAGE-5-FINAL 的 pending 状态保留。
- **分区是 native-depth-center 语义。** 不改垂直采样/插值的决定是有意的；
  Matplotlib `shading="nearest"` 的单元几何边界与连续边界线可能差约半个层间距。
  边界线是参考解释，不是速度间断；split 不创造速度样本，也不会改变原始数组。
- **Moho 现有模型限制。** 单个二维标量表面；需要显式单位/datum；缺测/外推区
  以 hatched 标记并排除范围，不回退。覆盖缺口不会自动修补或推断。
- **布局限制。** 双色标只在右侧并列；没有水平双色条、任意 N 段或多 Moho。隐藏
  colorbar 时仍保留其 band 配置；split 模式旧全局 colorbar (`metadata.color_scale`)
  被置 null，地图 colorbar 仍由 `metadata.scientific.color_scale` 报告。
- **缓存观察范围。** section cache 与 file fingerprint 是 process-local、按本地
  stat 的优化，不声称检测同 size/mtime 的恶意改写、跨进程共享或性能上界。
  性能测量来自 macOS arm64 的合成 workload，不能外推到真实大模型。
- 版本保持 0.1.0，未 push、未打 tag、未发布；等待用户审核后决定发布。

**最终判定：DS-1 至 DS-5 在合成验证范围内完成且通过。** 科学数组/范围独立、
Moho 动态分区（含缺测）、Inspector/持久化/缓存以及 Publication Style 图件/
导出均有可复现测试与实物；上述限制保留但不伪装成已解决事项。
