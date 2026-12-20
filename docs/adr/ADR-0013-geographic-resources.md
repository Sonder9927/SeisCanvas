# ADR-0013：内置地理资源、ETOPO 2022 自动获取与地图设置

- 日期：2026-12-18
- 状态：已实现并验证；v0.1.0，范围冻结，未发布
- 版本：0.1.0
- 前置：[ADR-0012](ADR-0012-minimal-configuration.md)；记录：[GEOGRAPHIC-RESOURCES](../validation/v0.1.0/archive/post-final/GEOGRAPHIC-RESOURCES.md)
- 用户指南：[English](../user-guide/README.md)；AI 指南：[English](../ai/CONFIGURATION.md) · [简体中文](../ai/CONFIGURATION.zh-CN.md)

## 1. 背景

此前 wheel 只带 provider 代码：新环境必须先显式下载，默认 `topography` 的 `source=auto`
也没有离线数据。v0.1.0 的地理能力应让研究者无需准备地图即可起步，同时让较重的
ETOPO 地形按当前绘图区域获取，不能默认拉取全球高分辨率数据。旧项目的显式图层
开关、文件路径和数据来源仍需优先；不新增独立页面、新依赖或 GMT 系统依赖。

## 2. Stage A：内置 Natural Earth 1:50m

- wheel 直接携带 6 个原始 Natural Earth S3 ZIP（EPSG:4326 shapefile）：
  coastline、land、ocean、lakes、admin-0 land boundary lines、admin-1 state/province
  boundary lines。前四个是默认基础地图；边界可选且默认隐藏。
- 来源、精确 URL、嵌入的逐主题版本、字节数、SHA-256、许可（Natural Earth Terms of
  Use，公域）与署名写在 `src/seiscanvas/geo/data/builtin_manifest.json` 和
  `src/seiscanvas/geo/data/README.md`。Natural Earth 没有统一的 release 号：版本是
  ZIP 内 `VERSION.txt` 的逐主题值；**缓存/内容身份以完整 ZIP 的 SHA-256 为准**，
  不把页面版本当作版本键。
- 新增图层 `land`、`ocean`、`lake`、`boundary`；`boundary.admin_level` 为
  `country|admin1`。`land/ocean/lake` 支持 `source=auto|builtin|cache|file` 与
  `resolution=50m|10m`；`coastline` 也接受 `builtin|cache`，其默认改为内置 1:50m、
  0.5 pt；`topography` 省略 provider 时默认 60″。所有字段有默认，现有显式字段仍有效。
- 新的默认层顺序为 `ocean, land, lake, coastline, boundary_country, boundary_admin1,
  topography`。前四层可见；两个边界与地形隐藏。任何显式 `[[layers]]` 数组仍**整体
  取代**默认列表，这是旧的最小配置规则，不新增合并规则。`source=auto` 的 50m
  矢量优先取 wheel 内置；`builtin` 不读缓存；`cache` 只读已验证下载；`file` 只读
  显式自定义路径。自定义 GeoJSON/zip shapefile 和本地 GeoTIFF/NetCDF 继续支持。
- 1:10m 不进入 wheel；只在用户选择分辨率并点击下载时联网。新增五个
  `natural_earth_{land,ocean,lake,boundary_country,boundary_admin1}_10m` provider，
  URL 和 SHA-256 在 `geo/providers.py` 冻结；原 110m/50m/10m coastline catalog 保留。

## 3. Stage B：NOAA ETOPO 2022 的已核验子集路径

- 默认 provider 改为 `etopo_2022_surface_60s`（NOAA PIFSC ERDDAP
  `ETOPO_2022_v1_60s`，60 角秒，全球 ice surface），保留
  `etopo_2022_surface_15s` 只作显式选择。二者都是区域 NetCDF 子集，不是完整全球文件。
- 60s 的请求按纬度/经度各 ≤60° 分块；经度按 ERDDAP 0–360° 与日期线切分。ERDDAP
  网格中心与相邻块的边缘有半格重叠，因此 60s 的下一块下界增加一个网格步长
  （1/60° + 1e-6°）的 guard，`xr.combine_by_coords` 后经纬度唯一且单调。15s URL
  的既有精确形状及 180° 上限保持不变。
- 下载仍走 HTTPS allowlist、大小上限、流式计数、超时/重试、格式/范围/单位/CRS/
  垂直基准校验，最后才原子发布带 SHA 的 manifest。缓存键为 provider + dataset
  version + 四舍五入到 4 位小数的请求 bbox；验证缓存会读取并校验数据哈希。
  `SEISCANVAS_CACHE_DIR` 覆盖 platformdirs 用户缓存；同一区域在改色标、周期、
  深度、线宽或样式时复用，不因渲染重新下载。
- `geo/downloads.py` 的线程任务管理器提供 `queued/downloading/validating/done/error`、
  已收字节、总字节（若服务端给出）、错误码、retryable 与 manifest。新 API 为
  `GET/POST /api/geo/downloads` 和 `GET /api/geo/downloads/{id}`；旧同步
  `POST /api/geo/download` 保留给已有调用者，成功后同样递增 revision 使缓存预览失效。
- **Final Polish 修订（2026-12-19）：按可见地形需求与缺失缓存自动获取**。先前只允许
  隐藏→显示触发；启动已有可见地形、重新打开/重载工程、或把 `map.region` 改到未缓存
  区域时不会自动取，造成“已启用但缺缓存”的缺口。现在 `create_app` 启动、`open_project`
  （含 CLI `r`）和 `update_config` 后都会比较“可见、`source=auto`、provider=terrain”
  所需的 provider+region 是否缺有效缓存；对新增需求在后台各排一次。同一区域的
  有效缓存、已有 active job、未变化且曾失败的请求不会因无关编辑重复下载。下载失败、
  超时或格式错误只报告 job 错误，基础地图与已有模型预览保持可用；后端不做渲染期
  网络请求。此修订取代本 ADR 先前的“只在启用地形时触发”描述。
- 1:10m 没有自动触发，只有显式下载按钮/API。

## 4. Stage C：Inspector 与绘图顺序

- `地图` tab 新增紧凑的“地理图层”区，每个图层卡片同时管理显示、数据来源、
  50m/10m 分辨率、颜色、线宽/行政层级、状态、Provider 下载、字节进度、失败提示
  和 retry。没有新页面；原图层列表和选中图层详情仍能编辑路径和全部字段。
- 绘制顺序固定为语义 z-order（默认）：ocean 1 → land 2 → lakes 3 → topography
  4 / hillshade 4.1 → 不透明速度模型 10 → boundary 18 → coastline 20 → station/
  fault/earthquake 30/25/31。默认灰度地形用 `LightSource` 阴影；地形先画，模型
  pcolormesh 不设透明度，掩膜/缺测孔洞可露出地形；海岸线和国界在模型之上。
  用户显式 `zorder` 仍优先；颜色、线宽、admin level、内置/缓存/文件来源都被遵守。
- 预览与 PDF/SVG/PNG 导出继续共享 `build_model_map_figure`/`build_coordinate_map_figure`。
  新增测试断言默认内置地图的 PNG 导出字节与 150 dpi 预览完全相同，且 PDF/SVG 是
  有效文件。旧 E2E 截图资产不重写；新地理 Inspector 证据为
  `docs/validation/v0.1.0/assets/geographic-resources/` 的两张截图。

## 5. Stage D：兼容、文档与打包

- 不新增 schema 版本、不改变正式 design baseline 哈希或合成数据；新字段都有
  Pydantic 默认，旧显式 `layers` 字段仍可解析。旧项目显式 `source/file/path/provider/
  resolution/visible/color/linewidth` 优先；仅 50m coastline 的未指定默认从 110m
  改为 50m（新需求要求内置 1:50m 默认）。显式 `resolution="110m"` 仍走旧 provider。
- 中英 AI 指南新增 §5.1：无需地理 TOML、七默认层、50m 内置、10m 显式下载、
  ETOPO 60s/15s 与自动下载触发语义、缓存、五类来源与字段；Quick Start 仍为 3 步；
  更新用户指南、README、ARCHITECTURE、CHANGELOG 和本节。schema snapshot 重新生成。
- Hatch wheel 已包含 manifest、README 和 6 个 ZIP；clean-venv packaging test 用
  socket connect 阻断的 subprocess 验证默认 project 的 builtin resources、无网预览
  `basemap_and_coastline` 与 coastline available，并在 Node 不在 PATH 的全新环境启动
  服务/读取预览；sdist 也包含 manifest 与 ZIP 且保持 <5 MB。

## 6. 被拒绝或未采用的替代方案

- 运行时由 Cartopy 自动下载 Natural Earth 到 `~/.local/share/cartopy`：首次离线
  不可用、缓存不在 SeisCanvas 统一管理中，拒绝。
- wheel 内置 1:10m 或 ETOPO 全球高分辨率 NetCDF/GeoTIFF：体积和默认下载量不符合
  要求，拒绝；1:10m 仅按需，60s 按区域分块。
- 用内存随机数据、简化矩形或占位地图兜底：会伪造地理内容，拒绝。
- 把下载放进渲染线程/请求同步等待/启动时预热：会阻塞或产生意外网络请求，拒绝；
  采用后台任务 + 显式状态与失败降级。
- 以模型透明度混合地形：会改变科学色标读法，拒绝；采取不透明模型、地形在下、
  掩膜透明露出与线要素在上的顺序。

## 7. 已知边界与未验证项

Windows/Linux clean install、所有 4 个其余 1:10m 图层各自的真实下载/绘制、完整
全球 60s 子集、NOAA 服务长时离线故障/限流、所有投影下的行政边界观感未逐一真实验证。
这些不改变本地 macOS + clean wheel + offline socket-blocked 证据的范围。`1:10m`
land 的 provider 实际下载、文件/声明验证、缓存与读取（6,837 个 polygon）已执行；其余
1:10m ZIP 仅实际下载并计算过 SHA、未逐一走应用代码路径。完整数据见
[GEOGRAPHIC-RESOURCES](../validation/v0.1.0/archive/post-final/GEOGRAPHIC-RESOURCES.md)。

## 8. 2026-12-20 默认视觉调整（用户反馈）

- `TopographyLayer.colormap` 默认从 `gray` 改为 `Greys`（浅灰白底色的灰度色带；
  仍叠加 `hillshade`）。原 `gray` 在低海拔/大面积值域上观感过黑。`_terrain_rgba`
  的未知 colormap 回退和前端添加图层向导也同步为 `Greys`；旧 TOML 显式写下的
  `colormap="gray"` 仍尊重显式值，不强制迁移。
- `FaultLayer.color` 默认从 `#6b5b95` 改为 `#000000`；前端新建 fault 向导的
  默认从 `#7c3aed` 同步为 `#000000`。显式 `color` 仍优先。
- 只改视觉样式默认值，不改采样、绘图数据、颜色映射的数值统计或图层语义。

## 9. 2026-12-20 地理线层级与可选断裂描边

- 统一默认：coastline `#454545` / 0.50 pt / solid；fault `#000000` / 0.85 pt /
  solid；country boundary `#777777` / 0.35 pt / dashed；admin1 `#999999` /
  0.25 pt / dashed；lake shoreline `#808080` / 0.30 pt / solid。湖面 `color`
  `#9ecae1` 不变，地形继续 `Greys` + hillshade，速度色带/数值映射未改。
- 线宽字段直接是 Matplotlib 的物理 pt，和 DPI 无关。绘制次序沿用并明确为
  boundary z18、coastline z20、fault z25；fault 在速度 pcolormesh（z10）及一般
  地理边界之上，避免被压住。
- `BoundaryLayer` 的默认样式由 `admin_level` 决定；在 Pydantic before-validator
  中只补缺失字段，因此旧 TOML 里写过的 value 永远优先。`LakeLayer` 增加
  `edgecolor`/`linewidth`/`linestyle`；coastline/fault 增加 `linestyle`；fault
  增加 `halo: bool = false`。这是很小的合成字段，不是新图件系统：`halo=true` 在
  主黑线前用同样的 path 画一条白色 `linewidth + 0.6 pt` 底线（zorder−0.01），
  默认关闭，不开启时不增加 line artist，也不改一般边界。实现见
  `render/engine.py` 和 `frontend/src/geoStyles.ts`（zorder/line width tests）。
- 前端向导与 Inspector fallback 使用一份 `GEO_STYLE_DEFAULTS`；切换边界
  `admin_level` 只重设仍等于旧层默认的字段，显式自定义颜色/宽度/线型保留。
  后端默认值、打包 `defaults.toml`、`examples/velocity_3d` 示例与双语文档同步。
- 未改投影、采样、值域统计、色带或导出路径；PNG/PDF/SVG 都走
  `render_export_bytes` 的同一 figure builder。实际样例与检查见
  [GEOGRAPHIC-STYLING](../validation/v0.1.0/archive/post-final/GEOGRAPHIC-STYLING.md)。
