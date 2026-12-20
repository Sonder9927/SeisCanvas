# SeisCanvas v0.1.0 — Geographic Layer Default Styling

- 日期：2026-12-20（Asia/Shanghai）；HEAD 为 `6ccb776`。工作树起始时已带上一轮未提交的
  split-colorbar 下方同排和 Greys/fault 黑色默认改动；本轮保留它们并继续完成统一
  地理线层级（这两项分别有 [SPLIT-COLORBAR-BOTTOM](SPLIT-COLORBAR-BOTTOM.md) 与
  [TERRAIN-FAULT-COLORS](TERRAIN-FAULT-COLORS.md)）。本报告是地理默认样式的统一记录。
- 范围：默认样式、Schema/UI/示例/文档一致、可选断裂白色细描边（实现成本小，已实现）、
  实际图件与导出检查。版本保持 **0.1.0**，无新依赖，不改投影/采样/值域统计/色带算法，
  未 push/tag/发布。
- 环境：macOS arm64；Python 3.12.11（uv）；Matplotlib 3.11.2；Node v24.24.0；
  Chrome Playwright；Poppler `pdftoppm`/`pdftocairo` 用于 PDF 交叉检查。

## 0. 交付摘要

| 项目 | 结果 |
|---|---|
| 线型默认 | 海岸线 `#454545` 0.50 pt solid；断裂 `#000000` 0.85 pt solid；国界 `#777777` 0.35 pt dashed；省界 `#999999` 0.25 pt dashed；湖岸 `#808080` 0.30 pt solid |
| 地形 | 保持 `Greys` + `hillshade=true`；未改填色/数值映射/地形采样 |
| 绘制层级 | 速度 pcolormesh z10；边界 z18；海岸线 z20；断裂 z25（在速度场与一般地理边界之上） |
| 可选断裂描边 | `FaultLayer.halo: bool = false`；`true` 时在同一 path 下加白色底线，总宽 `linewidth + 0.6 pt`（两侧各约 0.3 pt），zorder−0.01；不改其它层、不使用新框架 |
| 用户样式 | 所有新增/变更字段均可编辑；旧 TOML 显式 color/linewidth/linestyle/halo 永不覆盖；仅省略字段取新默认 |
| Schema/UI/示例 | Schema、默认打包模板、`examples/velocity_3d`、前端向导与 Inspector fallback 共用规则；双语文档和 AI schema snapshot 已同步 |
| 真实样例 | 合成 `fft` vs 300 km、RdBu `[-5,5]`、Greys terrain、已有 fault 数据；浅色/深色/可选 halo/灰度 PNG + PDF/SVG；见 §3 |
| 全量回归 | **341 passed, 2 skipped in 147.82s**；Vitest **23 passed (4 files)**；Chrome E2E **48 passed (5.4m)**；packaging **2 passed in 126.19s** |
| 文档/构建 | ruff clean；docs links **464 relative Markdown links (1 image) in 51 files, all resolve**；AI guide parity + schema check；`uv build` 成功，wheel **2,470,560 B** / sdist **~3.91 MB (3,909,569 B at capture)** |

## 1. 实现与兼容性

### 1.1 统一默认

`schema.py` 的字段默认与 `BoundaryLayer` 的 admin-level 默认共同成为后端真源：

- `CoastlineLayer`: `color="#454545"`, `linewidth=0.50`, 新增 `linestyle="solid"`。
- `FaultLayer`: `color="#000000"`, `linewidth=0.85`, 新增 `linestyle="solid"` 与
  `halo=False`。默认 zorder 25 高于 boundary 18、coastline 20 与 model 的 10。
- `BoundaryLayer`: 国界默认 `#777777/0.35 pt/dashed`；`admin1` 在 `model_validator(mode="before")`
  中只为缺失字段填 `#999999/0.25 pt/dashed`。显式提供的 `color`/`linewidth`/`linestyle`
  保持原值（TOML 写入的旧样式也不会被迁移）。前端切换 admin level 时，只对仍等于旧层
  默认值的字段应用新层默认；自定义值保留。
- `LakeLayer`: 新增湖岸 `edgecolor="#808080"`, `linewidth=0.30`, `linestyle="solid"`;
  湖面 `color="#9ecae1"` 不变。`render/engine.py` 的 area `PathPatch` 现在接收可选
  edgecolor/linewidth/linestyle；所有点按同一 physical pt 单位绘制（Matplotlib）。
- 线宽不乘 DPI、不做 px 转换；300 dpi 时 0.25/0.30/0.35/0.50/0.85 pt 约为
  1.04/1.25/1.46/2.08/3.54 px，同一个 fig 换 DPI 后 `Line2D.get_linewidth()` 不变。
- 默认地形仍为 `Greys` + hillshade；不改 Greys 归一化统计、速度 RdBu、scope/range。
- `FaultLayer.halo` 是唯一可选新样式字段：开启时用同一 clipped x/y 在黑色 main line
  之前绘制 `#ffffff`、line width+0.6 pt、zorder−0.01 的底线；同 path 同 linestyle/alpha。
  默认 false 时不产生额外 artist。Dask/Matplotlib 没有新增后端，仍走现有 `axes.plot`。
- 前端 `geoStyles.ts` 集中保存默认表；`LayerWizard` 新建 fault/coastline/lake/boundary
  使用它（boundary 向导可选 country/admin1），Inspector `LayerProperties` 和
  `MapGeographyPanel` fallback 与交互控件同步；新增湖岸颜色/宽度/线型、海岸线线型、
  boundary 线型、fault 线型和“白色细描边”开关。Inspector 中地形色带 fallback 也修正
  为以 `colormap` 读取/提交，而不是误用无意义的 `color` fallback。
- `src/seiscanvas/project/defaults.toml` 与 `examples/velocity_3d/seiscanvas.toml` 显式
  采用这些默认；其余合成配置省略样式，自动解析为相同新默认。双语文档 §5.1 +
  `docs/user-guide/README.md` + `README.md` + `ARCHITECTURE.md` + ADR-0013 §9 同步。
- 新增可选 `halo` 的预算很小（1 schema bool + 1 checkbox + 一条底层 plot），因此没有采用
  “架构明显扩大则跳过”的退路。

### 1.2 为什么不改动其它视觉语义

- 灰白 Greys/hillshade、湖泊填充、海洋/陆地填充和 RdBu 速度色带保持已有定义。
- 仅从图层样式改变字宽/颜色/线型/层序；不改 `_color_scale`、数据读取、mask、插值、
  剖面/色环位置或导出 builder。
- 既有项目若显式写入旧 color/linewidth/linestyle（包括 `gray`），解析后仍按显式值。
  省略这些字段的旧工程采用新默认，这是本次要求的默认更新。UI 的 admin-level 切换
  有“只重设未修改默认”保护。

## 2. 针对性测试

```bash
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest -q \
  tests/unit/test_project_config.py tests/unit/test_render_engine.py
# project config 25 passed；render 加入新层级 test 后通过
cd frontend && npm test
# 23 passed (4 files)（新增 geoStyles.test.ts）
cd frontend && npx playwright test e2e/geographic-resources.spec.ts
# 4 passed (both viewports: 原 2 + 新 2) after npm run build
```

- `test_geographic_line_defaults_form_the_canonical_hierarchy`：默认 config 的五类线值与
  Greys 地形；`test_geographic_style_explicit_values_are_never_overridden`：显式
  admin1 color/width/linestyle、lake edge、coastline linestyle、fault halo 全保留。
- `test_default_geographic_line_hierarchy_lake_outline_and_fault_halo`：用局部实际
  GeoJSON 海岸/边界/湖/断裂走真实 `build_model_map_figure`；断言五类线/面 width、
  color、linestyle、zorder（fault25 > boundary18/coast20；所有 collection <= fault）、
  湖岸 PathPatch edge #808080/0.30/solid、300dpi 宽度仍 0.85、默认没有 white halo；
  显式 halo 有一条 white 1.45pt、z24.99 下线，黑线仍 z25。
- `frontend/src/geoStyles.test.ts`（3 tests，总数 23 Vitest）：常量与 schema 一致、国界/
  省界 admin-level 选择、area/fill、边界层切换只改仍未修改的默认值。
- Chrome 新 spec case：Inspector 初值（coast #454545/0.5/solid、lake edge #808080/0.3/
  solid、国界 #777/.35/dashed、省界 #999/.25/dashed、topo Greys），country→admin1
  切换得到 #999/.25 并切回恢复，coastline 可改 dotted 并恢复，实际“添加图层”向导新
  fault 得到 #000000/.85/solid/halo=false，新 admin1 boundary 得到 #999/.25/dashed。
  两个视口都通过。
- 前轮新增的 terrain/fault 颜色断言与 2 个新测试保留；本轮把 fault 线宽从 0.8 改为
  0.85 并覆盖 halo 默认 false。无科学数据或 baseline hash 变化。

## 3. 实际绘图样例与辨识度检查

源数据：既有 `tests/fixtures/synthetic/seiscanvas.toml`（**synthetic, not real
tomography**），`fft` vs、depth 300 km、relative、RdBu fixed [-5,5]。脚本
[`generate_geographic_styling_figures.py`](../../../../../scripts/generate_geographic_styling_figures.py)
不修改原数据；只给展示副本开启原有 topography、coastline、faults，并补上默认 lake、
boundary_country、boundary_admin1；隐藏 stations 仍留在数据里供 station_hull 参考。
`style.background` 分别用 `white` 和 `#111827`；halo 只在深色样例的副本开启。

```bash
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" \
  uv run python scripts/generate_geographic_styling_figures.py
# 所有 PNG/PDF/SVG 与 geographic-styling-evidence.json 写到
# docs/validation/v0.1.0/assets/geographic-styling/
```

产物：

- [`synthetic-rdbu-greys-fault-light.png`](../../assets/geographic-styling/synthetic-rdbu-greys-fault-light.png)
  — 300 dpi，2126×2194 px；浅色背景、Greys 地形、RdBu 构造、黑色断裂、自然后台线。
- [`...light.pdf`](../../assets/geographic-styling/synthetic-rdbu-greys-fault-light.pdf)
  与 [`...light.svg`](../../assets/geographic-styling/synthetic-rdbu-greys-fault-light.svg)
  — 同 config/DPI、同一 figure builder 的矢量导出。
- [`...dark.png`](../../assets/geographic-styling/synthetic-rdbu-greys-fault-dark.png)（halo off）、
  [`...dark-halo.png`](../../assets/geographic-styling/synthetic-rdbu-greys-fault-dark-halo.png)（可选 halo on）；
  [`...light-grayscale.png`](../../assets/geographic-styling/synthetic-rdbu-greys-fault-light-grayscale.png)；
  深色/灰度的对应 PNG（dark grayscale、dark-halo grayscale）。
- 补充的实际 Natural Earth 东亚线层级图
  [`natural-earth-boundary-hierarchy-east-asia.png`](../../assets/geographic-styling/natural-earth-boundary-hierarchy-east-asia.png)
  （区域 103–127°E/23–46°N，200dpi，无速度模型，全部默认边界/海岸/湖可见）及灰度图。
  主合成区域（107–117/30–40）在 Natural Earth 50m admin0 数据中没有 vertex/线穿过，
  所以主图 `#777777` 不出现；补充图实测有 17 条 country line、67 条 admin1 line、
  54 条 coast line，确认国界比省界深/粗且两者都为虚线。
- [`geographic-styling-evidence.json`](../../assets/geographic-styling/geographic-styling-evidence.json)
  记录尺寸、配置样式、文件 SHA/bytes、导出 metadata、SVG/PDF 样式 counts、对比度和
  pt→px 数值。

实际检查结果：

1. **浅色底**：Greys 是低饱和浅灰背景，RdBu 蓝/红异常仍是第一视觉对象；断裂 0.85pt
   黑线明显但不压过色块，海岸 0.50pt 中灰次之，国界/省界更淡更细、虚线可与海岸
   区分；湖岸细线只在湖盆边缘出现。100% 原图经 `read_image` 查看，样图已归档。
2. **深色底**：背景 #111827 时自动切换文字/坐标轴颜色，地形/速度层不受影响；halo
   关闭的黑色断裂在暗色速度异常处有对比风险，开启 `halo` 后原图能看到细白边将断裂
   从暗色 RdBu 中分离（白底上该白边不可见）。默认仍关闭，只有用户选择才开。
3. **灰度打印**：用 Pillow `L` 转换并查看明度图；fault 仍最深/最粗，coast 次之，
   country>admin1 的颜色明度层次与 dashed 仍可读。需要说明：**RdBu 本身在灰度下必
   然丢失红蓝符号信息**，这是色带属性而非线样式；要黑白投稿应另选 grayscale-safe
   色带或用等价标注，未在本次擅改科学色带。线层级的可辨识性通过。
4. **颜色对比（对纯白 WCAG 计算，仅作排序参考）**：fault 21.00:1、coast 9.59:1、
   country 4.48:1、lake edge 3.95:1、admin1 2.85:1。数值递减符合“不抢 speed
   anomaly”的层级；行政细线是低优先背景，不将其声称为正文可读文字标准。
5. **PNG/PDF/SVG 一致性**：三格式的 `image_metadata`（image size/axes bbox/
   projection/map bounds/scientific/layers/warnings）完全相等；SVG 内
   `stroke:#454545/#000000/#999999/#808080` 出现次数与图对象一致（本区域无 country
   geometry 故 #777777 为0，补充图已确认它存在）。PDF 用 `pdftocairo -svg` 回读得到
   `#999999` 0.25w、`#000000` 0.85w、`#808080` 0.3w、`#454545` 0.5w 等实际 stroke；
   用 `pdftoppm -r 300` 栅格化 PDF 后与 PNG 同尺寸，平均绝对通道差 0.776/255
   （正常的矢量抗锯齿舍入），说明同 builder 的样式在矢量/栅格输出中一致。

## 4. 全量回归与最终检查

```bash
UV_CACHE_DIR="$PWD/.cache/uv" uv run ruff check src tests scripts
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest -q
# 341 passed, 2 skipped in 147.82s
cd frontend && npm run typecheck && npm test
# typecheck exit 0；23 passed (4 files)
cd frontend && npm run build
# tsc --noEmit + vite build 成功 (32 modules; index-Bwn2Jomf.js)
cd frontend && npx playwright test
# 48 passed (5.4m)
SEISCANVAS_RUN_PACKAGING=1 UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" \
  uv run pytest tests/packaging -q
# 2 passed in 126.19s
UV_CACHE_DIR="$PWD/.cache/uv" uv run python scripts/check_docs_links.py
# 464 relative Markdown links (1 image) in 51 files, all resolve
UV_CACHE_DIR="$PWD/.cache/uv" uv run python scripts/check_ai_configuration_guides.py
# examples: 6 pass, 8 fail; parity OK (2 guides)
UV_CACHE_DIR="$PWD/.cache/uv" uv run python scripts/export_ai_config_schema.py --check
UV_CACHE_DIR="$PWD/.cache/uv" uv build
# wheel 2,470,560 B ; sdist ~3.91 MB (3,909,569 B at capture)
```

全量 E2E 会重写既有历史截图；按 repo 既有约定已把这些已跟踪截图恢复到原字节，只保留
本轮新增的 `geo-styling-inspector-*` 截图与 `geographic-styling/` 下的新样例（均为本轮
明示新增）。原始 `tests/fixtures/synthetic` 数据和设计基线未改。未新增依赖。

**失败与重试记录**：首次 `SEISCANVAS_RUN_PACKAGING=1` 的 wheel clean-venv 安装在
`uv pip install` 下载依赖时达到测试自身的 300 s 超时（`TimeoutExpired`，尚未执行应用
断言）；这是冷 uv 缓存下载超时。使用同一命令重试、缓存已热后 packaging **2 passed in
126.19s**，其余测试与构建均未失败。写入本报告后 docs 链接校验为 464 relative Markdown links (1 image) in 51 files, all resolve。未隐藏或删除失败日志结论。

## 5. 未验证与边界

- 视觉样例取合成 validation 数据（RdBu/relief 都是 synthetic），不是实地地震学结论；
  真实数据的最终视觉验收仍由用户决定。
- 主合成图区域没有 Natural Earth 国界几何，因此国界样式由 schema/render 单测和补充
  实际 Natural Earth 东亚样例支撑，而不是主图可见线段。Moho/任意投影下的层级未单独
  重做视觉验收；全量既有投影/导出回归通过。
- 灰度检查是 Pillow 简单 L 转换，不等价于特定期刊 CMYK 印刷配置；已注明 RdBu 灰度
  的固有红蓝坍缩。没有改科学色带。
- PDF 的精确逐像素比对依赖本机 Poppler；计为本地外部交叉检查，不是 pytest 的跨平台
  断言。纯 pytest 断言覆盖同 builder、style zorder/宽度/矢量 SVG 数据。
- 未验证 Windows/Linux 真机；该实现只用 Matplotlib 已有 point units 和普通 axes.plot，
  无平台专属代码。没有新依赖或新包安装。
