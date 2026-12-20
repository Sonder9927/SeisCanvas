# SeisCanvas v0.1.0 — AI 配置指南

本指南面向帮助科研用户创建 SeisCanvas 工程的外部 AI，描述**已经实现的 schema**；不需要了解设计历史或验证报告。它可独立使用。SeisCanvas 本身不含也不调用 AI 服务：外部助手只检查和撰写本地 TOML，随后由本地 CLI 验证。英文版本见 [CONFIGURATION.md](CONFIGURATION.md)。

当前工程 schema：**v1**；软件版本：**0.1.0**。最终验收证据见[发布验证报告](../validation/v0.1.0/RELEASE-VALIDATION.md)。

## 1. 快速开始

1. **只读**检查实际数据：维度、坐标名、单位、CRS、变量名和科学属性。NetCDF 看 `ds` 与各级 `.attrs`；CSV 看真实表头和若干行。
2. 写最短的合法 TOML：可靠路径，加上文件没有明确给出的科学声明。元数据完整的 NetCDF 只需一个 `[[models]]` 及其 `path`。单位、CRS、深度方向、基准、周期/层、绝对/相对表示和列含义都不能猜；缺失时**询问用户**。
3. 在本地验证后使用工作台控件。需要完整可复现 TOML 时显式保存或另存。只报告实际运行过的命令。

```bash
uv run seiscanvas validate path/to/project.toml
uv run seiscanvas web path/to/project.toml --no-browser
```

若已安装，直接用 `seiscanvas validate ...` 和 `seiscanvas web ...`。必需科学元数据的验证不取决于模型 id/name（模式规则见第 3 节）。

## 1.1 终端行为

CLI 与 `--help` 文本、提示、日志、警告和错误统一为英文；浏览器界面继续支持中英文。状态标签（`Success`、`Warning`、`Error`）在支持颜色的终端中用 Rich 区分，并遵循 `NO_COLOR`。就绪后 `web` 显示 `SeisCanvas 0.1.0`、配置路径或内存模式、模型数量、URL 与 `Status running`。交互式终端单键：`q` 退出，`r` 重新读取同一 TOML 及模型/台站数据，`o` 打开浏览器，`h` 显示快捷键帮助；仍可用 Ctrl+C 退出。即使使用 `--no-browser`，手动 `o` 仍会打开浏览器。`r` 成功会递增显式的 reload generation，已打开的闲置工作台标签页通过轻量 reload 检查自动刷新；普通资源/revision 变化只刷新预览记录，不替换配置草稿，也不丢弃未保存的设置。重新读取失败则保留之前载入的工程与数据。非 TTY/重定向运行会自动禁用按键和启动 spinner。不改变 CLI 参数、schema 字段或科学绘图。

## 2. 合法极简示例

以下示例使用 `docs/ai/minimal-configuration/data/` 中很小的**合成**文件。相对模型路径从 TOML 文件所在目录解析。六个 `pass` 示例由仓库的指南检查器实际解析和加载验证；`fail` 示例必须失败。

### 2.1 元数据完整的 3-D 深度 NetCDF — 只写路径

文件本身必须声明地理经纬度坐标、带单位的深度坐标、`positive = "down"` 或 `"up"`、变量单位、变量级或全局的 absolute/relative 表示和 CRS；示例数据已包含这些元数据。

<!-- ai-example: path-only-netcdf | pass -->
```toml
[[models]]
path = "data/self-described-vs.nc"
```

自动解析得到的有效配置（不会自动写回原文件）选择该模型及第一个变量 `vs`，中间偏下的原生深度层 100 km（0/100/200 的下中位），绝对模式，并根据文件经纬度范围生成留有整数边距的地图区域。

### 2.2 带周期轴的自描述 NetCDF

周期轴只能来自明确声明的 `period` 语义与单位；不会按文件名或数值猜周期。本示例默认选择 20 s（中间的原生层），绝不会凭空创建深度层。

<!-- ai-example: path-only-period-netcdf | pass -->
```toml
[[models]]
path = "data/phase-period.nc"
```

### 2.3 标准 CSV — 声明表格自身不可能携带的科学信息

CSV 没有内嵌的 CF 单位/CRS。列名规范且用户确认了科学声明时，只需这些额外字段；表头、分隔符和列映射自动检测。

<!-- ai-example: standard-csv | pass -->
```toml
[[models]]
path = "data/velocity-table.csv"
units = { depth = "km", vs = "km/s" }
representation = "absolute"
crs = "EPSG:4326"
depth_positive = "down"
```

速度类变量（km/s、m/s、% 等）必须声明 `representation`。不要凭猜测填它：先确认数值是绝对值还是异常值。`crs` 和 `depth_positive` 同样是声明，不能从未知文件擅自假定。

### 2.4 非标准列 — 必须显式映射

极简解析器**不会**自动把 `x/y/z`、`stlo/stla` 等表头当作标准坐标列。现有的 `columns` 映射是唯一列映射语法；确认含义后，左侧写源列名，右侧写规范角色：

<!-- ai-example: nonstandard-csv | pass -->
```toml
[[models]]
path = "data/velocity-table-nonstandard.csv"
columns = { stlo = "longitude", stla = "latitude", z = "depth", phv = "vs" }
units = { depth = "km", vs = "km/s" }
representation = "absolute"
crs = "EPSG:4326"
depth_positive = "down"
```

无表头表格使用有序列表，例如 `columns = ["longitude", "latitude", "depth", "vs"]`，用 `"ignore"` 跳过某列。缺少映射或列名有歧义会返回诊断，不会静默映射。

### 2.5 多个模型与台站图层

模型与图层的 `id`/`name` 都可省略。ID 默认取文件 stem；相同 stem 时附加由路径决定的稳定哈希。按文件顺序选择第一个可载入模型作为自动视图。只要提供 `[[layers]]` 数组，就会取代 §5.1 列出的七个默认地图图层。

<!-- ai-example: multi-model-layer | pass -->
```toml
[[models]]
path = "data/self-described-vs.nc"

[[models]]
path = "data/phase-period.nc"

[[layers]]
type = "station"
path = "data/stations.csv"
```

台站层至少需要 `type = "station"` 和 `path`；其 ID 按确定规则生成（如 `station-stations`）。其他图层类型为 `topography`、`coastline`、`land`、`ocean`、`lake`、`boundary`、`fault`、`earthquake`。只要提供 `[[layers]]` 数组，就会取代 §5.1 列出的**全部七个**默认地图图层。

### 2.6 多个切片文件 — 周期来自显式元数据

`files` 中每个文件代表一个层。必须显式写 `period`（或 `depth`）；`f010` **不等于** 10 s。不能混合深度与周期条目，也不能有重复层值；各文件级层值也缺少不了单位。

<!-- ai-example: multi-period-files | pass -->
```toml
[[models]]
files = [
  { path = "data/period-10.nc", period = 10.0 },
  { path = "data/period-20.nc", period = 20.0 },
]
units = { period = "s", vs = "km/s" }
representation = "absolute"
```

## 3. 哪些字段可以省略

**元数据严格 vs 旧完整文档。** 含模型的文档默认采用元数据严格规则，除非它是**旧完整文档（legacy-complete）**：显式包含 `version = 1`、`[view]` 表及 `map.region`。旧完整文档对省略字段沿用原 v1 schema 默认值，以保持旧完整 TOML 的兼容性。此模式判定完全不看模型 `id`/`name`：给极简或部分文档补 id/name 不能关闭单位、CRS、深度方向或表示形式检查。缺少上述三个旧完整要素之一，仍采用元数据严格验证。

| 字段 | 实际生效规则 |
|---|---|
| `version` | 缺省按 v1 处理；显式未知版本仍严格拒绝。保存时写出 `version = 1`。 |
| `project.name` | 默认取 TOML 文件名 stem；未保存的内存工程为 `Untitled`。显式名称优先。 |
| `model.id` / `model.name` | 缺省 ID 来自文件 stem；若 stem 冲突则附加稳定的 8 位路径哈希。名称缺省用 stem。保存后 ID 写入配置，以后改路径也不变。完全相同的重复路径会被诊断。 |
| `layer.id` | 有路径时由类型加文件 stem 生成，否则用类型；同名冲突加稳定路径哈希。 |
| `format` | 极简模型块：`.nc/.nc4/.cdf`→`netcdf`，`.grd`→`gmt_grd`，`.csv/.tsv/.txt/.dat/.xyz/.asc`→`table`；NetCDF 文件头或可读分隔文本也能确定。无法确定时必须写 `format`。 |
| `header`、`delimiter` | 缺省时从实际行检测（空白、逗号、Tab、分号），传统完全写明的模型缺这两项时也一样。行列数不一致时必须显式设置。 |
| `columns` | 只用标准名（`longitude/lon/long`、`latitude/lat`、`depth/dep`、`period/per` 以及 `vs` 等变量名）的表头会自动映射。`x/y/z/stlo/stla` 不足以证明语义，必须写现有 `columns` 映射。 |
| `view`（整个表缺省） | 按文件顺序自动选第一个**可载入**模型、其第一个变量和有效原生层（偶数取较低索引）；模式取变量的已知表示，表示未知时保持原量并给出警告。不会默认插值。 |
| `[view]` 存在，即使是空表或清空选择状态 | 不自动选择。显式“未选择模型”状态靠这一点在保存重开后保持。 |
| `map.region` | 缺省时按所选/首个可载入模型的有限坐标分支：floor/ceil 取整数并至少留 1°、再加 span 的 5% 向上取整。跨日界线使用连续经度（如 177…183）。一旦显式设置或保存，它就成为工程状态，切换模型不会静默覆盖。空工程保留旧的 `[107, 117, 30, 40]`。 |
| 绘图默认值 | 缺省的 `colormap`、`interpolation`、`smoothing`、`mask`、`style`、`layout`、`export`、`section_color_scale` 一律使用下方快照中的 v1 打包默认值（RdBu、线性、Publication Style、PDF/300 dpi 等）；没有第二套默认系统。 |
| `representation` | 从不猜测。NetCDF 变量级或全局 `representation` 属性可证明 `absolute` 或 `relative`。单位完整但语义未知的标量可保持 `unknown` 并原量显示；速度类或相对单位变量在极简模式下必须声明。 |
| NetCDF `units` | 单位来自显式 TOML 或文件属性。CF 角度单位 `degrees_east`/`degrees_north` 可作为角度元数据；深度、周期、变量单位仍须明确。缺单位是错误。 |
| `crs`、`depth_positive`（极简 NetCDF） | 来自显式 TOML 或文件元数据：数据集 `crs`（也接受 `CRS`、`coordinate_reference_system`、`crs_wkt`）及深度坐标的 `positive`/`depth_datum`。缺失时该模型保持未解决，而不是静默采用旧默认值。 |
| `reference` | 省略即不做参考转换。存在参考策略时沿用现有 auto 区域优先级：有台站集合时用台站凸包，然后原生 `valid_mask`，最后模型全域。显示掩膜绝不用作参考域。 |
| `mask.method="auto"` | 现有顺序：原生 `valid_mask`、再是已提供台站集合的凸包、否则完整合法模型域。`mask.stations` 是台站图层 ID。若 `mask.method="station_hull"` 而 `mask.stations` 未写且恰有一个台站图层，则绑定该图层；多个台站图层必须写名称。 |

显式合法 TOML 优先于一般绘图默认值。文件元数据不能和极简简写冲突：在极简模型中，显式单位、representation、CRS、深度方向与文件元数据矛盾会报错；仅数值等价的单位拼写可通过。

## 4. 绝不能凭空编造的科学信息

读取数据时必须分清下列事实，而不能用 `std` 数值范围、方法名、文件名或叫 `z` 的列来猜：

- 坐标含义与 CRS。NetCDF 一维 longitude/latitude/depth/period 的 CF `standard_name`/`axis` 与单位可以证明含义，否则写 `axis_map`。NetCDF 的 CRS 必须来自数据集元数据或显式 TOML；表格必须写 `crs`。
- 深度/周期/频率的含义、单位，以及深度方向（`depth_positive = "down"|"up"`）。深度基准只在依赖它的操作中必需，不是普通地图的前提。
- 变量单位，以及值是 `absolute`、`relative` 还是确实 `unknown`。`%` 是相对单位，不自动等于绝对百分比；misfit 不是速度。未知单位的标量保持原量，不能转换成异常。
- 多文件模型的实际层值（`period = 10.0` 等）、有效范围和缺测标记、参考模型绑定。不得从 `f010` 推导 10 s。
- Moho 分区要求速度模型与 Moho 模型都有匹配且非占位符的 `depth_datum`；现有 `split_moho` 操作会明确报 `section_moho_depth_datum_required` 或不一致错误，不会猜。

若字段仅用于某个可选操作（例如 `split_moho` 的 datum），普通地图仍可在没有它时有效；只阻止依赖该字段的操作。必需字段缺失时应返回具体模型/变量/字段诊断：走导入/修正流程或问用户，不要静默给默认值。

## 5. 字段参考（真实 schema）

- `version`：整数，只允许 `1`，默认 `1`。
- `project.name`：非空字符串，最长 200；默认文件 stem 或 `Untitled`。
- `map.region`：`[west, east, south, north]`，单位度，west<east、跨度≤360，纬度在 −89.9…89.9。`projection`：`mercator|plate_carree|lambert_conformal|orthographic`（默认 `mercator`）。可选 `central_longitude`、`central_latitude`、`standard_parallels`。
- `view.type`：`map|section|split`；`view.model`/`view.parameter` 必须成对；`view.depth` 与 `view.period` 互斥（period >0）；`view.mode`：`absolute|relative`。整个 `[view]` 表缺省才启用自动初始化，显式提供则关闭。`view.depth`/`view.period` 以内部显示单位 km/s 的数值填写；绝对变量没有参考策略时不能设 `view.mode="relative"`。
- `models`：表数组，每项恰有 `path`（单文件）或 `files`（非空 `{path, period?, depth?}` 列表）之一。`files` 不能混合 period/depth，也不能重复层值。`format`：`table|netcdf|gmt_grd`（传统完整模型中缺省为 `table`）；`header` bool，`delimiter` 字符串（`whitespace`、`comma`、`tab` 或单字符），`columns` 映射或有序列表，`comment`，`missing_values`。
- 模型科学字段：`crs`（合法 CRS 字符串；传统 schema 中缺省 `EPSG:4326`，极简模式要求证据）、`units` 映射（如 `{depth="km", vs="km/s"}`）、`representation`：`absolute|relative|unknown`、`depth_positive`：`down|up`、`depth_datum` 字符串（默认 `unspecified`）、`quantity`、`reference`、逐变量 `variables` 覆盖、`axis_map`（`longitude|latitude|depth|period`→源名）、`variable_map`（`canonical`→源名）、`topology`：`auto|grid|scatter`。
- `reference`：`method`：`horizontal_mean|explicit`；`region`：`auto|model|valid_mask|station_hull|map_region`；`weighting`：`area_weighted|arithmetic`；`stations` 为图层 ID。显式参考只允许 `value`、`values`、`path`、内嵌 `variable` 之一，适用时可带 `units`/`level_units`。
- `colormap`：默认 `name="RdBu"`、`range_mode="auto"`、`scope="current_slice"`、`symmetric="auto"`、`reverse=false`；允许 `range_mode`：`auto|fixed|minmax|percentile`，`scope`：`current_slice|model`，`colorbar_position`：`right|left|top|bottom`，`extend`：`neither|min|max|both`。`range` 只在 `range_mode="fixed"` 时合法；`center`、`percentile`、`ticks`、`show_colorbar`、`colorbar_label`、`cpt_path`/`cpt_id` 可选。请用工作台导入 CPT，不要编造 CPT 路径。
- `interpolation.method`：`linear|nearest|none`（默认 `linear`），`spacing`：`auto` 或正的度数，`extrapolate=false`（v1 仅允许 false）。
- `mask.method`：`auto|full|station_hull|valid_mask|polygon`；`stations` 是台站图层 ID。显式 `station_hull` 未写 `stations` 且只有一个台站图层时绑定该图层；多个图层必须写名称。`polygon` 至少三个 `[longitude, latitude]` 顶点。`smoothing.enabled` 为 false。
- `style`、`layout`、`export`：完整默认值见下方快照。`layout.width_cm` 范围 8–45；`width_unit`：`cm|inch`；`export.format`：`pdf|png|svg`，`export.dpi`：72–1200（默认 300）；`export.directory` 默认 `figures`。
- `layers`：每项 `type`：`topography|coastline|land|ocean|lake|boundary|earthquake|fault|station`；极简块省略时自动生成 `id`；`visible` 默认 true。station/fault/earthquake 需要 `path`。地图图层及离线默认值见 §5.1。station 层的表头/分隔符/列映射与模型表相同。

### 5.1 地理图层与离线数据（v0.1.0）

**无需写任何地理 TOML。** 新工程有七个默认图层，适用的图层均为 `source="auto"`、`resolution="50m"`：`ocean`（id `ocean`）、`land`（id `land`）、`lake`（id `lake`）、`coastline`（id `coastline`）默认显示；`boundary_country` 与 `boundary_admin1` 默认隐藏（`type="boundary"`，`admin_level="country"`/`"admin1"`）；`topography` 默认隐藏。用户自己的 `[[layers]]` 数组会取代这份默认列表。添加台站但仍保留地图时，请显式保留需要的地图默认图层，不要假设它们会自动合并。

wheel 内置 EPSG:4326 的 Natural Earth 1:50m 海岸线、陆地、海洋、湖泊、国界线和一级行政界线，完全离线可用。其许可为公有领域（`natural_earth_public_domain`），建议署名 “Made with Natural Earth.”；来源、逐文件 Natural Earth 版本和 SHA-256 记录在 `geo/data/builtin_manifest.json` 及 Providers 响应的 `bundled` 列表。1:10m **不内置**：把矢量图层的 `resolution` 设为 `"10m"`，再用 Inspector → 地图 → 地理图层 → “下载 1:10m”。校验后的下载保存在跨项目用户缓存中，不写入工程。

地理图层字段：
- `land|ocean|lake`：`source`（`auto|builtin|cache|file`）、`path`、`provider`、`resolution`（`50m|10m`，默认 `50m`）、`color`、`alpha`。`auto` 优先用内置 1:50m；`builtin` 从不读缓存/文件；`cache` 只用已验证的下载；`file` 用本地文件（shapefile 读取器支持 GeoJSON 或 zip shapefile）。
- `coastline`：同样有 source/resolution，另有 `color`、`linewidth`（默认 0.5 pt）、`alpha`。`boundary` 另有 `admin_level`、`linestyle`（`solid|dashed|dotted`），默认线宽 0.45 pt。边界默认隐藏，不会自行启用。
- `topography`：`source`（`auto|cache|file`）、`path`、`provider`、`colormap`（默认浅灰白 `Greys`）、`reverse`、`alpha`、`hillshade=true`。省略 `provider` 时使用 **NOAA ETOPO 2022 60 角秒**（`etopo_2022_surface_60s`，推荐）；`etopo_2022_surface_15s` 仅显式选择时使用。可见的 `source="auto"` 地形层在启用时、启动或重新打开/重载后、以及 `map.region` 改为没有有效缓存的区域时，会在后台排队下载该区域的 ETOPO 2022 子集；有效缓存按区域复用，改样式不重取，未变化但失败的请求由“获取当前区域地形”显式重试。默认不下载全球高分辨率文件。子集来源是实际可用的 NOAA PIFSC ERDDAP `ETOPO_2022_v1_60s`/`15s` NetCDF 响应，验证后按 provider、数据集版本和请求区域存入 `SEISCANVAS_CACHE_DIR`（或平台用户缓存）。只改样式会复用缓存。离线、超时或无效响应时，预览仍会画基础地图并报告失败，界面提供重试。
- `fault`：线数据（DAT/GeoJSON/SHP）；`color` 默认黑色 `#000000`，`linewidth` 0.85 pt，`linestyle` solid，`halo=false`，`alpha` 1.0。`halo=true` 时在断裂线下方加一条比主线宽 0.6 pt 的细白描边（默认关闭），改善深色异常上的辨识度，不影响海岸/边界层。断裂线绘制在速度场及海岸/行政边界之上（默认 z-order 25，高于 18/20）。所有 `linewidth` 使用 Matplotlib 的物理 pt，与 DPI 无关；旧 TOML 中显式样式值始终优先，绝不静默迁移。在界面中切换 `admin_level` 时只重设仍是旧默认值的样式字段。

`map.region` 是请求区域。缓存键使用 `[west, east, south, north]` 数值；新请求区域缺有效缓存时自动取一次，同一区域则复用；60s 默认对超过 60° 宽的区域按 ≤60°×60° 的 ERDDAP 分块。以上样式字段都可省略，显式值优先。不要让 `source` 意外变成 `cache`/`builtin`/`file`。自定义本地 GeoTIFF/NetCDF 地形继续使用 `source="file"` 与 `path`；fault/station/earthquake 图层未改变。


**Colorbar 数值输入（仅界面）。** 最小值/最大值/中心值输入框按当前变量的物理量、单位、表示形式及色标范围给出箭头/微调步长：绝对速度 0.1 km/s（100 m/s）、相对速度异常 0.1 个百分点、速度不确定度 0.01 km/s（10 m/s）、misfit 10 m/s，其他变量按 1‑2‑5 规则给出合理建议。步长只是微调提示，不是量化器：手输有限数值按原精度提交。色标 `range` 与 `ticks` 仍相互独立，不互相推导。统一剖面及上/下两区的双色标共用该规则（misfit 显示为 km/s 时为 0.01 km/s，m/s 时为 10 m/s）。
- `section`：`start`/`end` 为 `[longitude, latitude]`，可选 `depth_range=[low, high]`，`samples` 默认 201（2…10001），`sampling="geodesic_equidistant"`，`aspect="auto"` 或正数。section/split 视图必须有 section 表；只有带深度轴的模型能显示剖面。
- `section_color_scale.mode`：`uniform|split_depth|split_moho`；`split_depth` 需 `boundary_depth`，`split_moho` 需真实载入的 `moho_model` 与 `moho_variable`；upper/lower 是各自独立的 `colormap` 表。
- `section_color_scale.upper.colorbar_position` / `.lower.colorbar_position`：split 剖面双色条的位置。split 剖面中 `right`（默认）与 `left` 在相应侧竖排并列；`top` 与 `bottom` 在剖面上方/下方同一行水平排列（upper 在左、lower 在右；只有一条可见时占满整行）。Inspector 的 `双色条位置` 同时设置上下两区；`统一色标` 时可见但禁用，选择分区模式后启用。专用 `剖面` 视图的 split 模式会隐藏只属于地图的顶层 `色标方案`/`数值范围`/`色条` 组；split 模式下顶层 `colormap.colorbar_position` 仍只属于地图（切回 `地图`/`分屏` 时重新显示）。

## 6. 保存、迁移与可复现性

- 打开或验证极简 TOML **从不重写原文件**。自动解析只是内存中的有效配置。
- 工作台的显式保存或另存原子地写出当前有效配置：已解析的 `version`、`project.name`、`view`（模型、变量、原生 depth/period、mode）、有效 `map.region`、完整显式科学字段（units/representation/crs/ID 等）及全部显示设置。它是可复现的完整 TOML，不是“自动”的指针，也不嵌入大数组或纯浏览器布局偏好。
- 缺省的单位/表示/CRS/深度方向在保存前由可信文件元数据或显式声明解析。若仍有未解决模型错误则拒绝保存，避免把缺失的科学声明静默转成旧默认值。
- 另存到其他目录时会重写相对模型/图层/参考/CPT 路径；稳定的模型/图层 ID 和按内容寻址的 CPT 引用保持不变。自定义 CPT 应随工程保存，或通过工作台导入到工程存储中。
- 保存后的完整 TOML 重新打开时按显式设置工作，不再自动初始化。测试在显式保存并重开后比较图像字节。

## 7. 典型错误与修正

以下代码块是故意写错的，也是指南检查器的反例。每个标记最后一部分是应出现的诊断文本片段。

缺少科学声明的表：

<!-- ai-example: missing-units | fail | units.depth is required -->
```toml
[[models]]
path = "data/velocity-table.csv"
representation = "absolute"
crs = "EPSG:4326"
depth_positive = "down"
```

未确认 CRS 的表（不能因列名而自行假定 CRS）：

<!-- ai-example: missing-crs | fail | crs is not declared -->
```toml
[[models]]
path = "data/velocity-table.csv"
units = { depth = "km", vs = "km/s" }
representation = "absolute"
depth_positive = "down"
```

有非标准坐标表头却没有显式映射：

<!-- ai-example: ambiguous-columns | fail | non-standard coordinate columns -->
```toml
[[models]]
path = "data/velocity-table-nonstandard.csv"
units = { depth = "km", vs = "km/s" }
representation = "absolute"
crs = "EPSG:4326"
depth_positive = "down"
```

显式表示的声明和文件元数据矛盾：

<!-- ai-example: representation-conflict | fail | conflicts with NetCDF attribute -->
```toml
[[models]]
path = "data/self-described-vs.nc"
representation = "relative"
```

深度表未确认方向：

<!-- ai-example: missing-depth-positive | fail | depth_positive is not declared -->
```toml
[[models]]
path = "data/velocity-table.csv"
units = { depth = "km", vs = "km/s" }
representation = "absolute"
crs = "EPSG:4326"
```

速度类变量缺少 absolute/relative 表示形式：

<!-- ai-example: missing-representation | fail | representation is not declared -->
```toml
[[models]]
path = "data/velocity-table.csv"
units = { depth = "km", vs = "km/s" }
crs = "EPSG:4326"
depth_positive = "down"
```

拼错或未知字段（极简简写不会放松严格字段检查）：

<!-- ai-example: unknown-field | fail | formt -->
```toml
[[models]]
path = "data/self-described-vs.nc"
formt = "netcdf"
```

多文件模型没有声明文件级周期：

<!-- ai-example: undeclared-file-period | fail | no depth/period axis and no file-level level metadata -->
```toml
[[models]]
files = [{ path = "data/period-10.nc" }]
units = { period = "s", vs = "km/s" }
representation = "absolute"
```


- `crs is not declared` 或 `depth_positive is not declared`：补充已确认的声明，或在文件中提供可信元数据。不要根据 lon/lat 名称或 `z` 猜。
- `units.<name> is required` / `NetCDF variable ... has no units`：为该变量/坐标补单位属性，或在 TOML 的 `units` 中声明。
- `non-standard coordinate columns [...] are not auto-mapped`：表头含 `x/y/z/stlo/stla` 一类名字。确认后写现有 `columns = { source = "longitude", ... }` 映射。
- `representation ... conflicts ...` / `... is not declared for velocity-like variable`：确认 absolute/relative；让文件与 TOML 一致；不要因为界面能选 relative 就选择它。
- `split_moho requires ... matching depth_datum`：为两个带深度的模型声明一致的非占位符 datum；普通深度地图仍可不声明 datum。
- `duplicate model path`：同一路径被列两次；删除重复项或让它们有不同角色/路径。不同目录下的同名文件已经会得到稳定且不同的 ID，不会触发此错。
- 未知 TOML 字段仍是错误。非法枚举、坏 CRS、缺文件、损坏数据、同时有 depth 与 period、重复层值及 `interpolation.extrapolate=true` 也仍是验证错误。

合法的自描述对象交给默认值时，程序实际行为是：按文件顺序选第一个变量（例如 `vs`），不是科学上“最好”的速度；选择较低中位的原生层；地图为 `view.type="map"`；预览与导出共用同一条渲染路径。保存前可切换模型/变量/层并检查预览。

没有 SeisCanvas 环境的 AI：可读取表头/NetCDF 属性与维度，并在本地检查 TOML 语法；可指出缺失声明并询问用户，但必须明确说明未实际执行 CLI 验证。

## 8. 可直接复制的标准提示词

```text
请阅读 SeisCanvas 的 docs/ai/CONFIGURATION.md，并检查我提供的实际科研数据文件，为我生成尽可能简洁、可直接验证的 TOML 工程配置。优先只填写模型/图层路径，利用文件自带元数据及程序默认值；只有必要时才增加列映射、单位、深度基准、物理量及显示方式。不要复制无关默认参数，不改写原始数据，不编造科学信息、字段或文件路径。缺少影响科学正确性的声明时先向我询问。完成后执行 seiscanvas validate（如果环境可用），提供 TOML、验证结果及启动命令；未执行的验证明确注明。
```

## 9. 自动生成的 schema 快照（不要手改）

<!-- BEGIN GENERATED SCHEMA SNAPSHOT -->
```json
{
  "default_project": {
    "colormap": {
      "colorbar_position": "right",
      "extend": "neither",
      "name": "RdBu",
      "percentile": [
        2.0,
        98.0
      ],
      "range_mode": "auto",
      "reverse": false,
      "scope": "current_slice",
      "show_colorbar": true,
      "symmetric": "auto"
    },
    "export": {
      "directory": "figures",
      "dpi": 300,
      "format": "pdf"
    },
    "interpolation": {
      "extrapolate": false,
      "method": "linear",
      "spacing": "auto"
    },
    "layers": [
      {
        "alpha": 1.0,
        "color": "#d7e9f7",
        "id": "ocean",
        "resolution": "50m",
        "source": "auto",
        "type": "ocean",
        "visible": true
      },
      {
        "alpha": 1.0,
        "color": "#e7e5e4",
        "id": "land",
        "resolution": "50m",
        "source": "auto",
        "type": "land",
        "visible": true
      },
      {
        "alpha": 1.0,
        "color": "#9ecae1",
        "edgecolor": "#808080",
        "id": "lake",
        "linestyle": "solid",
        "linewidth": 0.3,
        "resolution": "50m",
        "source": "auto",
        "type": "lake",
        "visible": true
      },
      {
        "alpha": 1.0,
        "color": "#454545",
        "id": "coastline",
        "linestyle": "solid",
        "linewidth": 0.5,
        "resolution": "50m",
        "source": "auto",
        "type": "coastline",
        "visible": true
      },
      {
        "admin_level": "country",
        "alpha": 1.0,
        "color": "#777777",
        "id": "boundary_country",
        "linestyle": "dashed",
        "linewidth": 0.35,
        "name": "国界",
        "resolution": "50m",
        "source": "auto",
        "type": "boundary",
        "visible": false
      },
      {
        "admin_level": "admin1",
        "alpha": 1.0,
        "color": "#999999",
        "id": "boundary_admin1",
        "linestyle": "dashed",
        "linewidth": 0.25,
        "name": "行政区划",
        "resolution": "50m",
        "source": "auto",
        "type": "boundary",
        "visible": false
      },
      {
        "alpha": 1.0,
        "colormap": "Greys",
        "hillshade": true,
        "id": "topography",
        "reverse": false,
        "source": "auto",
        "type": "topography",
        "visible": false
      }
    ],
    "layout": {
      "aspect": "auto",
      "width_cm": 18.0,
      "width_unit": "cm"
    },
    "map": {
      "projection": "mercator",
      "region": [
        107.0,
        117.0,
        30.0,
        40.0
      ]
    },
    "mask": {
      "method": "auto"
    },
    "models": [],
    "project": {
      "name": "Untitled"
    },
    "section_color_scale": {
      "boundary_color": "#111827",
      "boundary_linestyle": "dashed",
      "boundary_linewidth": 0.8,
      "boundary_visible": true,
      "lower": {
        "colorbar_position": "right",
        "extend": "neither",
        "name": "RdBu",
        "percentile": [
          2.0,
          98.0
        ],
        "range_mode": "auto",
        "reverse": false,
        "scope": "current_slice",
        "show_colorbar": true,
        "symmetric": "auto"
      },
      "mode": "uniform",
      "upper": {
        "colorbar_position": "right",
        "extend": "neither",
        "name": "RdBu",
        "percentile": [
          2.0,
          98.0
        ],
        "range_mode": "auto",
        "reverse": false,
        "scope": "current_slice",
        "show_colorbar": true,
        "symmetric": "auto"
      }
    },
    "smoothing": {
      "enabled": false
    },
    "style": {
      "annotation_size": 8.0,
      "axis_label_pad": 5.0,
      "axis_label_size": 9.0,
      "axis_line_width": 0.8,
      "background": "white",
      "colorbar_gap_cm": 0.5,
      "colorbar_label_pad": 5.0,
      "colorbar_label_size": 9.0,
      "colorbar_length_ratio": 0.78,
      "colorbar_outline_width": 0.5,
      "colorbar_tick_size": 8.0,
      "colorbar_width_cm": 0.43,
      "font_family": "Helvetica",
      "font_size": 9.0,
      "grid_alpha": 0.62,
      "grid_line_width": 0.45,
      "major_tick_length": 3.0,
      "major_tick_width": 0.6,
      "minor_tick_length": 1.6,
      "minor_tick_width": 0.35,
      "section_line_width": 1.0,
      "section_marker_size": 15.0,
      "show_minor_ticks": true,
      "tick_label_pad": 3.0,
      "tick_label_size": 8.0,
      "tick_target": 5,
      "title_pad": 5.0,
      "title_size": 10.0
    },
    "version": 1,
    "view": {
      "type": "map"
    }
  },
  "literal_choices": {
    "colormap.colorbar_position": [
      "right",
      "left",
      "top",
      "bottom"
    ],
    "colormap.extend": [
      "neither",
      "min",
      "max",
      "both"
    ],
    "colormap.range_mode": [
      "auto",
      "fixed",
      "minmax",
      "percentile"
    ],
    "colormap.scope": [
      "current_slice",
      "model"
    ],
    "export.format": [
      "pdf",
      "png",
      "svg"
    ],
    "interpolation.method": [
      "linear",
      "nearest",
      "none"
    ],
    "layer.type": [
      "coastline",
      "earthquake",
      "fault",
      "station",
      "topography"
    ],
    "layout.width_unit": [
      "cm",
      "inch"
    ],
    "map.projection": [
      "mercator",
      "plate_carree",
      "lambert_conformal",
      "orthographic"
    ],
    "mask.method": [
      "auto",
      "full",
      "station_hull",
      "valid_mask",
      "polygon"
    ],
    "model.depth_positive": [
      "down",
      "up"
    ],
    "model.format": [
      "table",
      "netcdf",
      "gmt_grd"
    ],
    "model.representation": [
      "absolute",
      "relative",
      "unknown"
    ],
    "model.topology": [
      "auto",
      "grid",
      "scatter"
    ],
    "reference.method": [
      "horizontal_mean",
      "explicit"
    ],
    "reference.region": [
      "auto",
      "model",
      "valid_mask",
      "station_hull",
      "map_region"
    ],
    "reference.weighting": [
      "area_weighted",
      "arithmetic"
    ],
    "section.sampling": [
      "geodesic_equidistant"
    ],
    "section_color_scale.mode": [
      "uniform",
      "split_depth",
      "split_moho"
    ],
    "view.mode": [
      "absolute",
      "relative"
    ],
    "view.type": [
      "map",
      "section",
      "split"
    ]
  },
  "model_defaults_after_required_path_id_name": {
    "axis_map": {},
    "columns": null,
    "comment": "#",
    "crs": "EPSG:4326",
    "delimiter": "whitespace",
    "depth_datum": "unspecified",
    "depth_positive": "down",
    "format": "table",
    "header": false,
    "missing_values": [
      "",
      "nan",
      "NaN",
      "NA",
      "N/A",
      "null"
    ],
    "quantity": null,
    "reference": null,
    "representation": "unknown",
    "topology": "auto",
    "units": {},
    "variable_map": {},
    "variables": {}
  },
  "model_file_defaults": {
    "depth": null,
    "path": "data/slice.nc",
    "period": null
  },
  "note": "Generated from the installed v1 Pydantic schema and default project. Do not edit by hand.",
  "reference_defaults": {
    "method": "horizontal_mean",
    "region": "auto",
    "weighting": "area_weighted"
  },
  "schema_version": 1,
  "section_defaults_example_endpoints": {
    "aspect": "auto",
    "depth_range": null,
    "end": [
      1.0,
      0.0
    ],
    "samples": 201,
    "sampling": "geodesic_equidistant",
    "start": [
      0.0,
      0.0
    ]
  }
}
```
<!-- END GENERATED SCHEMA SNAPSHOT -->
