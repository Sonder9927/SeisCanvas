# ADR-0011：v0.1.0 Final Validation 的缓存失效与窄幅 Publication Style 修复

- 日期：2026-12-18
- 状态：Final Validation 的必要缺陷修复；功能范围冻结，未增加新功能、未改科学算法
- 验证：[`docs/validation/v0.1.0/FINAL-VALIDATION.md`](../validation/v0.1.0/FINAL-VALIDATION.md)
- 前置：[`ADR-0010`](ADR-0010-dual-color-scale.md)；起点提交 `c19f0c3`

## 1. 文件改写后不能继续复用旧科学缓存（FV-1）

**发现。** `ProjectState` 的 data signature 只覆盖 model/station 的配置路径；外
部参考文件、地形/海岸线等图层 path 的变化没有进入签名，而且签名只在
`update_config` 时重新计算。用同一份配置连续 `render_map()` 时如果磁盘上的
`data/fft.csv` 被改写（没有配置编辑），第二次请求会直接命中 last-render
cache，返回旧 PNG；必须先送一次无关的 `update_config` 才会看到新数据。这不是
缓存提速的预期结果，而是科学输入身份不完整。

**决定。**
- `_signature_for` 现在包括模型路径/多文件、模型级和变量级 `reference.path`、
  所有图层的本地 `path`（包括 station / topography / coastline / fault /
  earthquake），以及每个文件的 size 与 `mtime_ns`；仍保留 models/stations 的
  完整 JSON。配置语义变化另有 config 字段参与 map-preparation/ revision key。
- 在 `render_map()`、`render_section()`、`export_file()` 入口（持锁时）重新
  计算签名；若与 `_data_signature` 不同，先 `load_project_data` 并
  `validate_project_data`，成功后才替换 data/signature，清所有缓存并把 revision
  加一。加载或验证失败不会替换当前状态，也不会伪造更早的成功结果。
- `update_config` 继续做同样的校验并在显式模型/参照配置变化时重载；现在
  独立 preview/export 也能发现文件改写，不再要求先改配置。
- 代价是每次 preview/export 多几个 `stat`；没有引入文件监听线程、哈希大文件、
  跨进程缓存或新依赖。signature 是本地 file identity + config，不声称检测
  “大小和 mtime 完全不变的恶意改写”。

**验证。** 新增
[`tests/integration/test_final_validation_science_cache.py`](../../tests/integration/test_final_validation_science_cache.py)
7 个用例覆盖：同路径 FFT CSV 改写后直接 render 的 revision/PNG/cache；
reference weighting 变更；外部 reference CSV 改写；station CSV 改写并对
Shapely 独立凸包；mask full ↔ station_hull 与 linear ↔ nearest；fft↔mcmc↔fft；
`open_project` 到 hole 再回主工程。每个场景都与一个全新 `ProjectState`（从磁盘
重新读）比较 PNG SHA-256、完整 metadata JSON、values/centers 数组相等。结果和
修复前后数值记录在 FINAL-VALIDATION.md 的 FV-1。

## 2. 窄图幅的刻度文字碰撞（FV-2）

**发现。** 8.5 cm 宽的三个合成地图（2-D/period/depth）在最终 Publication
Style 下各出现 4 对经度刻度 bbox 重叠（如 `108°E` 与 `110°E` 重叠 17.7–19.0
px）；这是排版缺陷，不是数据或刻度值错误。figure 的 12 cm 与 17.5 cm 无此
问题。

**决定。** 新增 `_thin_crowded_axis_labels()`，在 map/section 的最终
`canvas.draw()` 后以真实 renderer 的 Text bbox 贪心选择可见标签：从低到高保留
第一个，若与上一次保留文本的横向/纵向间距不足 4 px 就只隐藏该 tick label。
它**不删除 tick/grid line**，不改变 locator、刻度值、标题、地图范围或数据。
8.5 cm 的 5 个经度标签成为 `108/112/116°E`（period map 为
`170/175/180.0°E`），12/17.5 cm 仍保持完整 5 个。阈值 4 px 是几何保护间隙，
不是论文标准；文字仍用真实 font bbox 检查无出界/重叠。结果保存在 FV-2 的
`visible_xticklabels` 字段，并有 7 个参数化 integration 回归用例。

## 3. 窄的 split 双色标长标签被画布裁切（FV-2 附加检查）

**发现。** FV-2 增加 DS-1 双色标 section 的 8.5 cm 300 DPI 检查时，upper/lower
标签（`Upper (<300 km) · vs (%)` 等）是竖直文字，text bbox 超出 figure 的上/
下边约 2.6–13.6 px；当时 section 高 486 px，不能把 21–23 字符的 9 pt 标签放入
63 px 高的色条。12/17.5 cm 无此问题。窄图幅宽和导出数据都正确，缺的只是物理
高度。

**决定。** 对 split section，在实际字体/字号确定后，用 Matplotlib
`TextPath` 量最长可见 band label 的宽度（pt→px），在 `_section_layout` 中为
rotated colorbar label 计算最低 axes 高度（再留 0.10 in 安全余量），只在需要
时增加**物理高度**（不改宽度、数据、字号、标签或轴坐标）。8.5 cm split
section 高度 486→542 px，min text-edge margin 14.7 px；12/17.5 cm 的高度/画面
不变。没有全局改变 uniform section 的布局；label 是带的显式文字或既有默认
Crust/Mantle、Upper/Lower 规则，没有新增标签语义。8.5 cm split **预览**（150
DPI）仍受已有的最小 axes 保护返回 `preview_too_small`；300 DPI 导出支持。

**验证。** 新增 3 个 8.5/12/17.5 cm split-section 的 300 DPI 与 `TextPath`
回归用例；FV-2 15 个 case（4 类核心图件×3 宽 + 双色标 split 追加×3）均无文本
bbox 出界/重叠。图件、JSON 和 contact sheet 见
`docs/validation/v0.1.0/assets/final-validation/publication-widths/`。

## 4. 边界

- 没有新增用户可见功能、配置字段、科学公式、插值/参考/掩膜算法或版本号；
  仍未处理缺失的完整 CPT 资产，仍只用合成数据。没有 push/tag/publish。
- FV-4 的 macOS/Windows/Linux GitHub Actions matrix 已提交但远程 runner 未
  执行（没有 push）；不能标成跨平台通过。见 FV-4 的真实状态与操作指引。
- FV-3 的 stress harness 本身发现并修正了一个 `ru_maxrss` 单位记录错误
  （macOS bytes 被误当 KiB 再乘 1024），修正后的数值与原始测量/复算见报告。
  这是验证脚本的记录修正，不是产品缺陷；当前 RSS 由 libproc 读取，不依赖该值。
