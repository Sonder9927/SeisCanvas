# SeisCanvas v0.1.0 — Stage 2 验证报告

| 项目 | 内容 |
|---|---|
| 阶段 | Stage 2：二维科研绘图引擎及资源 |
| 日期 | 2026-12-17（Asia/Shanghai） |
| 验收状态 | **本机自测验收通过；继续 Stage 3** |
| 版本 | 0.1.0（Stage 2 验收候选，不是已完成的 v0.1.0 发布） |
| 规范基线 | [`docs/design/SeisCanvas-v0.1.0-Design.md`](../../../design/SeisCanvas-v0.1.0-Design.md)，SHA-256 `90982969ed95ff5f36624f94f2d0c95df25394ab3c4dfc89c54cd1bd643c244b` |
| 实现决策 | [`ADR-0003`](../../../adr/ADR-0003-stage2-renderer.md) |
| 前置阶段 | [`STAGE-0.md`](STAGE-0.md)、[`STAGE-1.md`](STAGE-1.md) |
| 主要变化 | `render/engine.py`、`render/colormaps.py`、`geo/*`、Pydantic schema、HTTP API |

> 本报告只声称 Stage 2 的结果。Stage 3 的完整工作台尚未实现；本报告不把
> “引擎已渲染”写成“工作台已可用”。没有真实 TPWT/FFT/MCMC 文件，真实数据
> 验收为 pending。实际下载过的只有 Natural Earth 110m 海岸线与 ETOPO 15″
> 小区域子集，详见 §4；没有下载 ETOPO 60″ 或 GEBCO。

## 1. 目标、边界与完成情况

Stage 2 的目标是把 Stage 1 的科学计算接入唯一二维绘图路径，并完成投影、
色标/CPT、地图与剖面、地理资源读出、图层和导出；Stage 3 才做完整工作台。

本阶段**完成**：

- [x] `ProjectConfig` 作为可序列化 PlotSpec，`MapPreparation` 作为 prepared data；
  map / coordinate-frame / section 共用 Figure builder，preview/export 共用同一路径。
- [x] 4 个投影：Mercator（Stage 0 EPSG:3395 `+over` 保持）、Plate Carrée、
  Lambert Conformal、Orthographic；投影定义、中心/标准纬线、真实投影包络与
  像素↔经纬度查询。
- [x] 模型水平切片图上色：linear/nearest/none、原生/插值层、显示网格、
  `valid_mask`/station_hull/polygon 掩膜、NaN 透明。
- [x] 色标：默认 RdBu 原始方向、reverse、auto/minmax/fixed/percentile、
  current_slice/model、relative 默认对称于 0、常数场、空数据、colorbar。
- [x] `cmap` registry 白名单；CPT RGB/HSV/连续/跳变/B-F-N 解析、路径引用、
  API 导入/色带 swatch、源文件 SHA-256；`seis` 未核实，不冒充 `seismic`。
- [x] 地理 provider 目录、HTTPS 下载、SHA/格式校验、原子缓存 manifest、
  显式用户下载，不自动联网；Natural Earth 1:110m/50m/10m 和 ETOPO 15″
  ERDDAP 子集；本地地形 NetCDF/GeoTIFF、海岸线 ZIP/SHP/GeoJSON、断裂
  DAT/GeoJSON/SHP、台站与地震 CSV/DAT 图层 reader。
- [x] 图层绘制与 zorder/可见性/样式、地形灰度 hillshade、海岸线、断裂、台站、
  地震；资源状态与 metadata.warnings。
- [x] 基础垂直剖面：WGS84 geodesic、累计距离、depth 向下、depth_range、
  `section.aspect`、同变量/参考/色标/掩膜；地图可叠加剖面线与端点。
- [x] PNG/PDF/SVG 导出：同一 Figure builder、可选 DPI、不覆盖命名、元数据
  sidecar、SHA、下载 URL；同一 150 DPI 下 PNG 与 preview 像素逐像素相同。
- [x] 新 API：section、export/download、colormaps/CPT、geo providers/download、
  upload；`/api/project` 获真实资源 available 状态；`/api/query` 在模型图上
  返回 `ok/unavailable/outside`、`value_source` 与 `level_interpolated`。

本阶段**未完成**：完整三栏 Web 工作台、模型/图层向导与项目保存/恢复 UI、
Light/Dark 主题、联动画布控件、分类 Inspector 与实时编辑状态（Stage 3）；
性能基准、跨平台安装、真实 TPWT/FFT/MCMC 验收和发布准备（Stage 4）。

## 2. 实现清单

| 部分 | 位置 | 内容 |
|---|---|---|
| 投影 | [`render/projection.py`](../../../../src/seiscanvas/render/projection.py) | 4 投影 PROJ 定义、真实包络、批量正反算、中心参数默认 |
| 绘图引擎 | [`render/engine.py`](../../../../src/seiscanvas/render/engine.py) | `MapPreparation`、颜色域、地图/剖面 figure builder、PNG、导出、查询取值 |
| 色标/CPT | [`render/colormaps.py`](../../../../src/seiscanvas/render/colormaps.py) | cmap 白名单、真实 swatch、CPT 解析/颜色模型/缺测/哈希 |
| 地理资源 | [`geo/providers.py`](../../../../src/seiscanvas/geo/providers.py)、`cache.py`、`readers.py`、`resources.py`、`errors.py` | provider、下载、缓存、清单、ZIP/NetCDF/GeoTIFF/折线/地震 reader |
| 数据配置 | [`project/schema.py`](../../../../src/seiscanvas/project/schema.py) | projection、CPT、colorbar、图层类型/样式、mask、section aspect、colormap 细项 |
| API | [`server/app.py`](../../../../src/seiscanvas/server/app.py)、`schemas.py`、`state.py` | section/export/query 数值、geo/colormap/upload、资源状态、导出 sidecar |
| 前端 | 仍为 Stage 1 状态（Stage 3 重构） | 未把 Stage 2 接入工作台控件，本报告不声称 UI 完成 |
| 测试 | `tests/unit/test_render_engine.py`、`test_colormaps.py`、`test_geo_providers.py`、`tests/integration/test_stage2_api.py` | 见 §3–§5 |
| 文档 | 本报告、ADR-0003、assets 中 Stage 2 渲染快照 | 证据与限制 |

## 3. 关键行为和独立验证

完整理由见 [ADR-0003](../../../adr/ADR-0003-stage2-renderer.md)。

1. **唯一绘图路径**：`build_model_map_figure` / `build_coordinate_map_figure` /
   `build_section_figure` 是同一 Figure 构建；`render_export_bytes` 调用它们，
   不经过前端重画。150 DPI 的 export PNG 像素与 preview PNG 逐像素一致。
2. **投影**：Cartopy `ccrs.Projection`/`transform_points` 负责地图几何；轴以
   PROJ 投影米线性显示，保留像素/轴框/查询的单一契约。Mercator 默认仍通过
   Stage 0 的独立椭球公式；新投影在图内/图外做正反算回环、中心点、(投影
   包络宽高)/(axes bbox 宽高) 的等比例校验。宽度比例误差测试阈值 `1e-6`。
3. **深度轴**：剖面 y 轴范围是 `(maxDepth, 0)`；3 层 0/10/20 km 的图在测试中
   直接断言 `axes.get_ylim() == (20.0, 0.0)`，深度向下。
4. **数据一致性**：2-D 制图准备使用解析线性场，目标网格也逐一对照；3-D
   native/插值 depth 输出对应解析场。slider 的实际层读取（非等距）来自
   Stage 1 `native_levels`/`horizontal_slice`。
5. **透明和图层不透明**：缺测值 pcolormesh 用透明 bad color，不画伪色；PNG
   的缺测像素是页面白 (255,255,255,255)，有效速度像素非白且 alpha=255。
6. **色标**：RdBu 原始方向在 swatch 和 Colormap 对象上都验证为“低端红、
   高端蓝”；reverse 只交换两端。relative 的 auto 范围对称，中心 0；fixed
   范围按配置并记录范围外被裁剪的数；percentile 使用指定 2/98（可配）；
   常数场产生非零带宽且保留数值；空切片不画假色并进入 warnings。
7. **CPT**：`2 255 0 0 12 0 0 255` 的 CPT 用于渲染，min/max 两端颜色方向
   与源文件一致，descriptor hash 等于原始字节 SHA；缺测 N、under B、over F
   在单元测试中逐一比较。
8. **资源**：Natural Earth 110m 实际下载 85,352 B、SHA-256 与 pin 完全一致；
   ETOPO 15″ 实际子集 127,256 B，实际栅格中心 bounds 比请求边界略外扩
   （`112.00208..112.50208`, `33.00208..33.50208`），按已记录容差接受并写
   manifest。用真实缓存、默认投影和该 0.5° 区域成功渲染地形+海岸线；未把
   真实下载的 15″ 子集冒充全球/完整 ETOPO 验证。

## 4. 实际命令、结果和真实下载证据

环境：macOS 27.2.1 arm64、Python 3.12.11（uv）、Node 24.24.0、系统 Chrome 160、
Playwright 1.66.0、Cartopy 0.26.0、rasterio 1.5.2、cftime 暂无要求（netCDF4 1.7.5）。
依赖锁见 `uv.lock`。

### 4.1 Python 测试和 lint

```bash
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" \
  uv run ruff check src tests
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" \
  uv run pytest -q
```

结果：

```text
All checks passed!
193 passed, 1 skipped in 60.53s (0:01:00)
```

唯一 skip 是 opt-in 的 wheel 验收；Stage 2 再次单独运行的结论见 §4.4。全量测试
包含 Stage 0/1 回归和新增 Stage 2 测试。

### 4.2 真实浏览器回归（Stage 1 前端保持）

```bash
cd frontend
MPLCONFIGDIR="$PWD/../.cache/mpl" npm run e2e
```

结果 **10 passed (12.4s)**，两个桌面视口分别跑 5 项。Stage 2 没有改前端编译
产物或工作台；它验证后端改动后现有坐标框/查询/重试/模型 sidebar 仍可用。
Stage 3 会重新构建并测试完整工作台；本报告不以这 10 项证明新工作台。

### 4.3 实际地理资源下载与缓存（非单元测试）

在一个**隔离**缓存目录 `SEISCANVAS_CACHE_DIR=$PWD/.cache/live-geo` 中执行
provider 下载函数（不是应用启动/预览自动发起）：

```text
natural_earth_coastline_110m:
  85,352 B; sha256 664449b39070027e882abb295974d182afec18ca21107273d17e9e8bf6f64817;
  manifest validated=true; CSV/all 7 ZIP member/SHP `.prj` WGS84 checks passed.
etopo_2022_surface_15s bounds=(112.0,112.5,33.0,33.5):
  127,256 B; sha256 c0b384b8709041daa6b76f19e9e4d9309ef9deade77c15c79a92e23bc340a6c3;
  requested [112.0,112.5,33.0,33.5];
  actual [112.00208333,112.50208333,33.00208333,33.50208333];
  manifest validated=true; license_id=CC0-1.0; vertical_datum EGM2008;
  http_status 200; download elapsed ~7 s; no network used by standard tests.
```

随后以该缓存和区域 `[112.0,112.5,33.0,33.5]` 的默认空工程调用 `ProjectState`：
`resources.geographic.available=true`，地形/海岸线两层的 provider 均为
`etopo_2022_surface_15s` / `natural_earth_coastline_110m`，`render_map()` 返回
`basemap.status=terrain_and_coastline`。这是实际 provider 数据的真实图（不是
占位地形）：

- [真实 ETOPO 15″ + Natural Earth 海岸线（112–112.5°E, 33–33.5°N）](../assets/stage-2-etopo-natural-earth-112E-33N-1063x1244.png)

只下载了 0.5° 区域子集；完整 ETOPO 60″/GEBCO 没有下载，见 §7。

### 4.4 前端/wheel（前序回归）

Stage 1 的 `npm run typecheck`、`npm test`（12 passed）、`npm run build` 仍是
当前状态；Stage 2 没有修改前端源码/构建产物。Stage 2 后实际重跑 wheel 验收：

```bash
SEISCANVAS_RUN_PACKAGING=1 UV_CACHE_DIR="$PWD/.cache/uv" \
  MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest tests/packaging -q
```

结果 **1 passed in 48.37s**：在仓库外全新 venv 安装 Stage 2 依赖并运行，无
Node.js 的 PATH 下启动 CLI/预览/查询仍通过。开发中发现新依赖首次冷导入可
超过旧测试的 5 秒 HTTP 超时；将 packaging 测试的 HTTP 等待上限调为 30 秒
（这不改变 warm-cache 性能目标，Stage 4 单独测量 warm median/p95），并把
服务端新的重型 import 改为按需加载，未把测试 timeout 当成性能通过。

## 5. Stage 2 验收逐项对照

| 规范 §12 Stage 2 验收项 | 证据/结果 |
|---|---|
| 合成示例渲染正确、比例正确、投影坐标准确 | `test_map_figure_metadata...`、`test_projection_extents...`、`test_plate_carree_and_lambert...`；axes bbox 比例和投影范围比例相对误差 `<1e-6`；线性场目标网格误差 `1e-12` |
| 深度轴正向、已知地理距离剖面 | `test_section_preview_metadata...`（`ylim=(20,0)`），Stage 1 `vertical_section` 独立 WGS84 子午线对照 110.574388557 km（`test_sections`）；`test_plate...` 与 `test_section...` |
| 默认色标方向、相对以 0 为中心、范围锁定 | `test_default_rdbu...`、`test_relative_mode...`（vmin≈−vmax）、`test_color_scale_modes...`（fixed clamp） |
| CPT 颜色与源文件对照 | `test_parse_continuous_cpt...`、`test_parse_discrete_jump...`、`test_cpt_file_controls...`（B/F/N、HSV/RGB、skip） |
| 断裂/台站/海岸线/地形叠加正确 | `test_local_terrain...`、`test_station_and_fault_layers...`；metadata.layers 状态 + 图差异；真实缓存地图截图 |
| 缺测透明、速度层不透明 | `test_missing_model_cells...`（PNG 像素白、有效像素非白且 alpha=255） |
| 资源下载与离线缓存 | 上面 §4.3 真实下载；`test_coastline_download...`、`test_terrain_download...`（校验失败不发布、缓存 manifest/hash）；`test_erddap_urls...` |
| PDF/SVG/PNG 可打开、文字/轴/图层无裁切 | `test_map...` PNG/PDF/SVG magic、PIL 尺寸、axes bbox；§4.3 截图人工检查；preview 与 export 同 DPI 像素相等 |
| 多种投影、跨经线、不同 DPI、无资源状态 | `test_dateline_model_map...`（3 投影）、`test_plate...`、`test_no_valid_samples...`；不同 DPI 导出尺寸/长宽比仍按投影/Figure 生成（test_map 150 DPI 对比） |
| 真实/合成示例数据来源和对照 | 合成解析场/场景是唯一自动断言输入；实际下载的 ETOPO 15″ 与 NE 只做小区域渲染观察并记录来源/边界/哈希；没有真实 TPWT/FFT/MCMC |

## 6. 已知问题、修复和限制

**已发现并修复（Stage 2 开发过程）**

- 引擎首版用 positional `MapBounds(...)`（Pydantic 只接受关键字）在冒烟测试
  中失败，改为单一 `_bounds` 构造器；之后所有 map/section 可使用同一区域。
- 色标单元测试初稿把 RdBu 方向误当成“低值蓝”；核对真实 ColorBrewer
  registry 后确认原方向低端红→高端蓝（`RdBu_r` 才是低蓝），测试按设计
  “保持原始方向”修正，没有为测试方便交换色带。
- 真实 ERDDAP 子集的栅格中心边界会略超出请求 bounds（约 1/480°）；验证按
  文档记录实际 bounds，并用容差检查请求包含，而不是伪造“完全相等”。
- 首次真实地形/海岸线渲染的缓存状态/visual 检查确认可用；没有把临时
  `.cache/live-geo` 数据提交到仓库（只在 `.cache`，已忽略）。

**限制 / pending**

1. 本机 Stage 2 的完整 Web 工作台尚未做；Stage 1 前端保持旧最小状态。
   不能据 Python 测试宣称工作台交互完成。
2. `seis` 白名单未核实；需要用户原始 CPT/色带或确认才能加入，不偷换为
   seismic。完整历史白名单/原始 CPT 资源仍不全。CPT 规范化重复检测/冲突
   命名是后续增强；只保证已支持语法。
3. ETOPO 60″ 全文件 SHA 未取得，GEBCO 未完整验证；本阶段不下载它们，也不
   自动回退到它们。ETOPO 60″ 大文件需要用户明确同意；完整 SHA 补全 pending。
4. 只实测 0.5° 的 ERDDAP 子集；默认整幅 10°×10° 的 15″ 子集未在 Stage 2 下载
   （体积/时间未验证，性能属于 Stage 4）。地形重采样在当前内存/非分块路径。
5. 上传 API 仅做 200 MiB 流式上限/文件名净化/不覆盖；大型文件、多文件批量
   导入体验与完整安全模型（Origin/Host/会话等）在 Stage 3/4 继续。
6. 无数据/无网时默认仍显示坐标框；有真实缓存时会画 terrain/coastline。
   没有做操作系统级物理断网试验（应用级/测试级证据见 Stage 0/4）。
7. 没有真实 TPWT/FFT/MCMC 数据；真实数据验收 pending。未做跨平台 wheel 或
   Windows/Linux 浏览器验证（Stage 4）。
8. 未完成性能基准、内存峰值、长时任务/取消；本报告不声称达到 §11 时间目标。

## 7. 下一阶段前置条件与复现

Stage 2 绘图引擎已通过本机自测并保持 Stage 0/1 回归，可进入 Stage 3。
Stage 3 需完成工作台布局、模型/图层导入向导、分类 Inspector、实时预览、
剖面选点/联动、保存/恢复、主题、导出交互与真实浏览器流程；必须重新构建
前端、重跑本报告命令，并用 1280×800 / 1440×900 真实浏览器确认中央画布
始终可见、无整页滚动。

复现命令：

```bash
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest -q
cd frontend && npm run typecheck && npm test && npm run build
MPLCONFIGDIR="$PWD/../.cache/mpl" npm run e2e
```

Stage 2 图像快照（来自引擎 builder，非 UI 工作台截图）：

- [合成速度场 + 剖面线](../assets/stage-2-synthetic-map-1063x934.png)
- [合成深度剖面（深度向下）](../assets/stage-2-synthetic-section-1063x313.png)
- [真实 ETOPO 15″ 子集 + Natural Earth 海岸线](../assets/stage-2-etopo-natural-earth-112E-33N-1063x1244.png)

以上图片由本次实际运行的 `render_model_map` / `render_section_view` 输出；
成功下载缓存位于被忽略的 `.cache/live-geo`，没有进入仓库/wheel。
