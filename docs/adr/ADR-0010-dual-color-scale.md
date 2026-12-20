# ADR-0010：垂直剖面分区双色标（固定深度 / Moho）

- 日期：2026-12-18
- 状态：已实现并验证的 DS-1 → DS-5 决策；2026-12-19 扩展 split band colorbar_position（下方同排）；原始 design baseline 未修改
- 验证：[`docs/validation/v0.1.0/archive/DUAL-COLOR-SCALE.md`](../validation/v0.1.0/archive/DUAL-COLOR-SCALE.md)
- 前置：[`ADR-0009`](ADR-0009-release-candidate.md)

## 1. 科学语义：只改变着色分区，不改变速度样本

`ProjectConfig.section_color_scale.mode` 有三个值：

- `uniform`（默认）：保持原 RC 的统一色标、`metadata.color_scale` 与
  `metadata.section_color_scale = null`；旧工程不写此字段也自动得到此模式。
- `split_depth`：`boundary_depth` 必须是有限正数，并严格位于剖面实际深度范围
  的开区间内。深度 `< boundary` 为 `upper`，`>= boundary` 为 `lower`。
  标签默认为 `Upper (<x km)` / `Lower (>=x km)`。
- `split_moho`：`moho_model` + `moho_variable` 指向一个已加载的 **二维标量
  模型**（`level_axis is None`），不是新文件格式、也不是只读内置地名边界。
  该模型沿用现有 `[[models]]` 的 CSV/NetCDF/GMT 栅格导入、列映射、单位、datum
  与 representation 管线；也可以在 Inspector 里打开已有的“添加模型”向导导入。

Moho 采样使用导出剖面的同一条 WGS84 测地线样点（`profile.longitude` /
`profile.latitude`），调用现有 `sample_points(..., method="linear")` 按模型
topology 做规则网格双线性或散点三角线性插值，并 `convert_depth` 到 km。
`depth_positive == "up"` 时取负；非正 Moho 深度视为缺测。速度模型和 Moho 模型
都必须声明显式且规范化后相同的 `depth_datum`（`sea_level` 等）；任一方为
`unspecified`/`unknown` 或缺 datum 直接失败，不猜测、不对齐到海平面。

分区掩膜按**每个 native 深度采样中心**判定（深度层不额外插值）：速度值
`values` 本身始终是原 `vertical_section` 的同一数组，只被 `np.where(mask,
values, NaN)` 着色；不重算、不横向平滑、不增加边界处速度样本。Moho 缺测列
上下两区都不包含其速度样本；这些原本有效的速度样本被保留为未分区，显示浅灰
斜线（`No Moho partition` 图例）并同时从两区的范围/色标统计中排除。警告写明
缺测样点数和未分区速度样本数。Moho 缺测不向外推、不回落固定深度。固定深度分区
的边界同样不表示真实 Moho，标签使用 Upper/Lower 而不是 Crust/Mantle。

两区的 `ColormapSettings` 是相互独立的完整色标设置：cmap、reverse、范围模式
（自动 / 有效值 / 百分位 / 固定）、范围、标签、刻度、是否显示色条。现有
`_color_scale` 被复用，所以范围计算只在各自区域的有限速度值上做；`scope`
额外限制为 `current_slice`（模型域统计对剖面分区没有意义）。色标信息放在
`metadata.section_color_scale`：每区一个 `SectionBandScaleInfo`（含 `key`
`upper/lower`、`label`、`show_colorbar`、`sample_count` 及原 `ColorScaleInfo`
的 vmin/vmax/valid/missing 等），另有 `boundary_depths_km`（固定边界时也可
省略为 null）、有效/缺测/未分区计数、Moho 标识、边界线样式和 warnings。
split 模式下 `metadata.color_scale = null`，避免把全局单色标误当成实际图例。

## 2. 持久化、迁移与兼容性

`SectionColorScaleSettings` 是 `ProjectConfig` 的顶层字段，默认
`[section_color_scale] mode = "uniform"`（已写入 `defaults.toml`），所以旧
TOML 无需迁移。split 的 band 设置也是普通 `ColormapSettings`（含 `cpt_id` /
旧 `cpt_path`）。打开时 `migrate_legacy_colormap` 对顶层、upper、lower 三处
旧 `cpt_path` 都尝试迁移到工程级 `cpt_id` 存储，失败按原语义显式 warning；
Save As 的路径 rebasing 同时覆盖两区 `cpt_path`。不存在新的全局状态或单独
Moho 数据库；模型仍是当前工程的一个 `[[models]]` 条目，Save As 后路径仍相对、
重启后仍可复现。缺少 `cpt_id` 仍 `cpt_missing`，不换成内置名。

## 3. Publication Style 的布局与边界线

split 色标的位置取自各 band 的 `ColormapSettings.colorbar_position`（默认
`right`）；Inspector 的 `双色条位置` 同时设置 upper/lower 两区，保证两条同区。
`left`/`right` 时两个条在相应侧竖排并列，条高为坐标轴高度的
`style.colorbar_length_ratio`，宽为 `style.colorbar_width_cm`；每增加一个可见
条，该侧外边距额外增加 `色条宽 + 0.55 in`。`top`/`bottom` 时两个条水平排列
在**同一行**（`bottom` 即下方同排）：整行居中于剖面坐标轴，总长为
`axes_width × colorbar_length_ratio`，两条等宽、之间留 0.55 in，upper 在左、
lower 在右；只有一条可见时该条用完整一行长度。这是物理尺寸，不随预览 DPI
或 UI 主题改变。隐藏任一则只保留剩下一个，不再为不可见色条留位；四侧外边距
按可见条的实际 position 预留（right 1.30 in / left 1.55 in / top 1.15 in /
bottom 1.55 in，再加并排条所需宽度）。窄图幅下如果水平两条的标签相交，只在
绘制的 xlabel 上插入换行（metadata label 不变）。布局引擎仍只为上下两个 band
设计，不提供任意 N 段色标。
`show_colorbar` 等现有 Publication Style 色条字号/背景/边线规则继续复用。

边界线单独由 `boundary_visible/color/linewidth/linestyle` 控制（默认 0.8 pt
`#111827` dashed）。固定深度用水平线，Moho 用逐列 `boundary_depths_km` 折线
（NaN 断开）；zorder 在速度层之上、图例/标注之下。图例用 publication 的
annotation 字体；未分区斜线由 `PolyCollection` 的四边形实现，因为当前
Matplotlib 3.11 的 `pcolormesh(hatch=...)` 接受参数但不画出 hatch（见验证）。

## 4. 状态、缓存与失效

`ProjectState` 新增按 `(revision, data signature, base_dir)` 键的最后一个
section 渲染缓存，`cache_stats()` 暴露 `section_render_hits/misses`。任何配置
（包括 band 颜色、边界线、Moho 设置）通过 `update_config` 成功都会 bump
revision，因而不会复用旧 section；`clear_caches()` 同时清 map/section。
`_signature_for` 现在还在 JSON config 之外对模型与台站文件记录
`(size, mtime_ns)`：同路径 Moho 文件被改写后，下一次 update 会重载数据、清
缓存并取新边界，不用改配置路径。代价是 `update_config` 增加少量 stat 调用；
这是本地文件系统指纹，不声称能检测相同大小/相同 mtime 的恶意改写。

Map preparation key 额外排除了 `section` 与 `section_color_scale`：地图采样
与剖面双色标无关，取消这两个装饰字段可以让“改剖面颜色/边界”复用 map
preparation；模型、slice、mask、reference 等所有科学输入仍在 key 中，深度/
模型等科学变化照样 miss。边界/范围 metadata 变化时 section 缓存不走快路径，
而 map 科学数组和 `metadata.scientific.color_scale` 不受 split 影响。

## 5. Inspector 交互

在垂直剖面的 `色标` 页顶部新增“剖面分区色标”卡片：模式选择、动态的边界
字段、Moho 模型/变量/深度基准/方向、两区独立色标编辑器、边界线样式、当前
范围与有效/缺测/分区计数。`双色条位置` 在 `uniform` 时保持可见但禁用，并
提示需先选择分区模式；选中 split 后启用。只有选中 split 才出现边界与两区
表单。专用 `剖面` 视图且 mode 为 split 时，隐藏只属于地图的顶层 `色标方案` /
`数值范围` / `色条` / 范围详情（`自定义色标` CPT 导入保留，供两区选择），
因此剖面视图不会出现无效的地图色标设置；`分屏` 视图仍显示顶层组，因为地图
也在画面上，提示文字明确其为地图色标。为不改变历史 `分屏` 的 density gate，纯 `uniform` 的分屏隐藏此卡片
（在专用 `剖面` 视图配置后，已启动 split 的分屏会显示它）；`.inspector-scroll`
用 `contain: paint` 约束内部长内容不扩大 document scrollHeight，固定三栏
视口在新增内容下仍无 page scroll。Moho 候选仅列当前工程的二维模型，并保留“添加二维模型（Moho）”入口
直接打开原有通用向导；向导的 `depth_datum` 默认 `unspecified`，服务端会报
`section_moho_depth_datum_required`，用户在本卡片显式填 `sea_level` 后才渲染，
避免了隐式猜 datum。错误/警告在现有 error banner 与卡片内展示，非法边界或
缺测不会展示一个用旧范围伪造的预览。

## 6. 非目标与残差

- 不改科学公式、速度插值、参考速度、mask、剖面几何/距离轴或原始合成数据。
- 不做真实 Moho 数据验收；所有示例来自明确标注的合成 Moho 公式 fixture，真实
  数据仍 pending。没有自动获取全球模型、没有改成新数据解析器。
- 不做边界处的速度垂直重采样：native depth-center 分区与 Matplotlib nearest
  着色单元的几何边界可能和连续边界线差半个层间距以内；边界线是解释参考，
  不是速度值发生不连续的证明。若未来需要逐单元精确相交，应作为独立 design
  变更而非在着色代码里插值速度。
- 不支持任意 N 段色标、Moho 2-D 网格之外的 dedicated 格式或多 Moho 并行分区。
  版本保持 0.1.0，未 push/tag/发布。
