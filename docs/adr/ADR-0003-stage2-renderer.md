# ADR-0003：Stage 2 二维科研绘图引擎与地理资源的实现决策

- 状态：Accepted（Stage 2 本地验收候选；等待用户确认）
- 日期：2026-12-17
- 范围：仅 Stage 2。不改变规范基线中的科学定义、默认色标或后续阶段范围。
- 规范基线：[SeisCanvas v0.1.0 Design Specification](../design/SeisCanvas-v0.1.0-Design.md)
- 验证记录：[STAGE-2.md](../validation/v0.1.0/archive/STAGE-2.md)
- 前置决策：[ADR-0001](ADR-0001-stage0-skeleton.md)、[ADR-0002](ADR-0002-stage1-data-engine.md)

## 背景

Stage 1 提供了统一的模型、插值、参考值和剖面采样，但没有模型值图、色标、
CPT、投影选择、地理图层或导出。Stage 2 在相同数据对象上建立唯一二维绘图
路径：`ProjectConfig + loaded data -> prepared data -> Figure -> preview/export`。
Stage 3 才负责完整工作台和工程写 API；Stage 2 先用 Python API、HTTP API 和
合成的浏览器截图验证绘图引擎。

## 决策

### D1 — 可序列化的规格与统一绘图路径

- `ProjectConfig` 是可序列化的完整 PlotSpec 配置；`MapPreparation` 是它与
  loaded data 经过同一条 Stage 1 科学路径得到的 prepared data（模型、有效掩膜、
  采样网格、值、色标、参考值、级别状态）。
- 三种构图函数共享同一个 Figure 路径：
  `build_model_map_figure`、`build_coordinate_map_figure`、`build_section_figure`。
  `render_model_map` / `render_section_view` 只是在同一 Figure 上用 Agg 生成
  PNG；`render_export_bytes` 用同一函数以目标 DPI 和格式保存。没有第二条前端
  或导出绘图实现。
- `RenderOptions` 当前是 preview 的 150 DPI 固定预览与 export 的
  format/DPI 参数（`png|pdf|svg`，默认 300 DPI、18 cm 宽）。figure 使用
  面向对象 `Figure`/`FigureCanvasAgg`，不修改 pyplot 全局状态。

### D2 — 投影：Cartopy 变换 + 以投影米为单位的 Matplotlib 轴

- 支持 `mercator`（保持 Stage 0 的 EPSG:3395 + `+over` 定义）、`plate_carree`、
  `lambert_conformal`、`orthographic`。每个投影的 PROJ 定义写入
  `PreviewMetadata.projection`；`project_lonlat` / `unproject_lonlat` 用同一
  定义支持任意批量正反算。
- Cartopy 的 `ccrs.Projection(CRS.from_proj4(definition))` 与
  `transform_points` 用于地图几何/栅格边界的投影。Matplotlib 轴仍以投影米
  坐标为线性轴；这保留了 Stage 0 的 `axes_bbox_px`、像素→投影→经纬度查询
  契约，也让带 `+over` 的日期变更线分支保持一致。没有使用会触发在线
  Natural Earth 下载的 Cartopy feature。
- 默认参数：LCC/Orthographic 中心为区域中心，LCC 的平行圈按区域纬度取；
  也可由 `map.central_longitude/central_latitude/standard_parallels` 明确覆盖。
  非 Mercator 的投影包络由边界大量采样（Orthographic 还采内部格点）得到；
  如果区域在投影中完全无效，报 `projection_failed` 而不是生成空图。
- 轴宽高比按投影包络的真实比例锁定，使用 `set_aspect("equal")`。坐标轴刻度
  与经纬网由同一投影变换生成，跨日期变更线保持工程经度分支（例如 181°E）。

### D3 — 水平切片、掩膜与色标

- `prepare_map_data` 使用 Stage 1 的 `horizontal_slice`/`sample_points`：
  默认 `linear`、可选 `nearest` 或 `none`，永不外推；3-D 层可以是原生或
  线性插值，结果明确写入 `level_interpolated`。3-D 散点仍不支持。
- 默认显示网格沿最长区域方向 240 个单元（可被 `interpolation.spacing` 覆盖，
  上限 600）；**显示网格与科学采样/导出 DPI 独立**。`none` 只对网格的原生
  节点显示，不把最近邻冒充无插值。
- 原生 `valid_mask` 和缺测保持 NaN；显示掩膜按 Stage 1 的 `auto/full/
  station_hull/valid_mask/polygon` 应用。速度层始终用完全不透明色块，NaN
  透明，下方地形/背景可见；没有把缺失值当作色标范围的一部分。
- 色标默认 RdBu，沿用真实 ColorBrewer 原始方向（低值红→高值蓝），`reverse`
  才反转。`range_mode` 支持 auto/minmax/fixed/percentile（Percentile 默认
  2/98）；`scope=current_slice|model`；`symmetric=auto` 在 relative 模式为真、
  absolute 为假；relative 的中心是 0。fixed 范围原样使用，不因层或缩放漂移。
  常数场给非零显示宽度但保留真实值；无有效样本时不画假色块并给出 warning。
- `ColorScaleInfo` 记录 canonical colormap、方向、范围、中心、valid/missing
  数、范围外裁剪数、单位、scope 与模式。色条可选（默认显示），位置独立于
  数据层；terrain 自己的灰度 relief 色带与速度色标互不替代。

### D4 — 白名单与 CPT

- 内置选择器绑定到实际安装的 `cmap` registry，canonical identifier 与真实
  Matplotlib colormap 由同一对象导出。当前可核对并暴露的名单为
  RdBu、RdYlBu、coolwarm、vik、roma、CET_D1、CMasher fusion、curl、delta、
  balance、Spectral、jet、turbo；每项返回真实 17 色 swatch。
- 设计历史名单的 `seis` 在已安装 registry 中只有 `matplotlib:seismic`，无法
  证明二者是同一色带；不由 seismic 冒充，也不悄悄加入选择器。该缺口在
  STAGE-2 和 API 的 `unresolved` 中明确显示（待原始资产/确认）。
- GMT CPT 读取支持 RGB/HSV、`r/g/b` 或三 token 颜色、连续段、重复 z 的不连续
  跳变、B/F/N；保留原始文件 SHA-256 与颜色模型，并拒绝未知语法/非有限颜色/
  无范围。`ColormapSettings.cpt_path` 指向工程内 CPT（可相对路径）；
  `/api/colormaps/import` 可解析文本或路径。当前只支持完整验证的常用语法，
  复杂 GMT 扩展须报错，不以近似色带替代。
- 规范化重复检测和冲突命名是后续增强项；当前 CPT 以工程内路径/名称区分，
  不自动覆盖内置名字。

### D5 — 地理资源、缓存和图层

- 提供 provider 目录、HTTP 下载函数、校验/清单缓存与 reader。**不自动下载**：
  启动、空工程、预览、导出和离线打开都不调用网络；`auto_download` 语义为
  false。`POST /api/geo/download` 是唯一入口，必须由用户/provider 目录的显式
  动作调用。
- 固化 provider：
  - `natural_earth_coastline_{110m,50m,10m}`：带 `versionId` 的 S3 TLS URL，
    完整 ZIP SHA-256 pin、ZIP CRC、成员、.shp/.shx/.dbf、WGS84 `.prj` 检查；
  - `etopo_2022_surface_15s`：NOAA PIFSC ERDDAP 的区域子集，按 0–360° 经度
    构造请求，缺测/单位/范围验证；动态响应 SHA 作为该本地缓存的文件身份，
    不冒充静态 pin；记录实际 bounds 和垂直基准 EGM2008。
  - ETOPO 60″ global 需要完整 SHA 和用户明确大文件同意，本阶段没有下载/没有
    伪造 pin；GEBCO 不是自动 fallback。
- `SEISCANVAS_CACHE_DIR` 可覆盖 platformdirs 缓存根；目录按
  `<provider>/<dataset_version_id>/<region_key>/` 索引。数据先临时文件写入，
  校验通过才 `os.replace` 并写 `manifest.json`；只有 `validated=true` 且文件
  SHA 匹配才算 available。失败/损坏缓存回退为 unavailable，不生成假结果。
- reader：Natural Earth ZIP/SHP、GeoJSON、断裂多段 DAT/GeoJSON/SHP 的折线；
  地形 NetCDF / GeoTIFF（EPSG:4326、北向上、无旋转；像素中心坐标）；台站
  仍是 Stage 1 station loader；地震 CSV/DAT 可映射经度/纬度/可选 depth/magnitude。
  NetCDF/GeoTIFF 数值缺测保持 NaN；地形重采样到显示网格时使用双线性
  `RegularGridInterpolator`，不外推。
- 图层绘制顺序默认：地形(≈0) → 速度场(10) → 海岸线/断裂(20–25) →
  台站/地震(30–31) → 剖面线(40)。每层有自己的 style 字段；不可用资源进
  warnings/`RenderedLayerInfo`，不阻断坐标框和其他层。地形灰度 relief 用
  可选 hillshade 叠加；速度层不受地形 alpha 影响。`basemap.status` 区分
  coordinate_frame_only、terrain、coastline_only、terrain_and_coastline。
- 本地 `source=file` 优先于缓存；`source=auto` 只读取已验证对应缓存，不自动
  启动下载。`/api/uploads` 提供受限 200 MiB、文件名净化、无覆盖重命名的
  浏览器上传落盘（供 Stage 3 向导使用），不写原始数据。

### D6 — 垂直剖面与导出

- `vertical_section` 用 Stage 1 的 WGS84 geodesic 采样；深度轴以 km 向下为正，
  图中 y 轴反向（浅→深）。支持 `depth_range`、`samples`、`section.aspect`
  （数字表示高度/宽度；auto 按真实 depth/total_km 比例，限制在合理范围），
  超模型水平域为 NaN。剖面使用同一变量、表示模式、参考值、色标与显示掩膜。
- 地图可以叠加 geodesic 采样得到的投影剖面线/端点；剖面线不是屏幕直线。
- `POST /api/export` 用同一 figure builder 以目标 DPI 保存 PNG/PDF/SVG；默认
  300 DPI，PNG 上 pcolormesh 栅格化而文字/轴/折线保持矢量（SVG/PDF）。
  生成不覆盖已有文件的唯一名称，并写同名 `.json` 元数据 sidecar（输入模型/
  变量/层级/模式、参考值、范围、投影、warning、软件版本）；响应有 SHA/大小/
  下载 URL。导出期间不修改项目 revision。
- PNG 在相同 DPI 下与预览像素相同（测试）；PDF/SVG 可以合法打开（`%PDF`、
  XML）且无空文件。`export.directory` 相对工程目录；默认 figures。
- 资源引用、模型 SHA 与 reference 记录在画布 metadata 和 sidecar；显式用户
  文件/缓存/`revision` 不被导出覆盖。

### D7 — API、兼容与回归

- Stage 0 的默认空工程、Mercator 预览尺寸/坐标契约和既有 `/api/query` 保持；
  仅当没有模型、没有地理资源和默认投影时仍走原 Stage 0 精确坐标框路径，
  所以 Stage 0 的 1063×1241 等测试不漂移。其它情况走 Stage 2 新引擎。
- `/api/render/preview` 现返回带 `metadata.scientific` 的真实模型图；
  `/api/render/section` + `/api/render/section/{id}` 返回独立剖面；
  `/api/query` 对模型图返回 `ok/unavailable/outside`、`value_source` 与
  `level_interpolated`；默认空工程仍为 `no_model`。返回的 `value` 始终来自
  prep 的同一模型准备（采样/掩膜），不是像素平均。
- Stage 2 添加 `/api/export`、`/api/exports/{filename}`、`/api/colormaps`、
  `/api/colormaps/import`、`/api/geo/providers`、`/api/geo/download`、
  `/api/uploads`。/api/project 增加完整 config、warnings 与真实资源状态
  （含 provider/attribution/license）。没有新增远端服务、数据库或后台任务
  依赖；下载在 threadpool 中执行，事件循环不被阻塞。
- 所有色标/范围读取/资源检查/错误均同步到 OpenAPI/Pydantic 与前端类型（Stage 3
  接线）；版本保持 0.1.0。

## 后果与限制

- ETOPO 60″ 全文件 SHA、GEBCO 区域下载和完整路径仍为 pending；Stage 2 只对
  已验证的 15″ ERDDAP 子集与 Natural Earth 提供下载，且不自动执行。
- `seis` 白名单项未核实，完整 CPT 规范/重复检测未全实现；不伪造缺失色带。
- 没有登录/账号、远端服务或大型全局数据打包；跨平台几何与全套浏览器工作台
  验证属于后续 Stage。
- 无真实用户模型数据；合成样例和一张真实下载的 ETOPO 15″ 子集渲染是 Stage 2
  的证据。真实 TPWT/FFT/MCMC 验收继续 pending。
