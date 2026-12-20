# SeisCanvas v0.1.0 — Design Specification

- 版本：v0.1.0
- 日期：2026-12-17
- 用途：供 AI 编程代理和开发者实施、测试及验收
- 状态：设计基线；尚未实现或验证
- 项目/仓库/Python 包/CLI：SeisCanvas / `seiscanvas`

本文将已确认的产品决策与建议的实现级默认值整合为一个可实施的基线。已确认需求优先于技术建议；如需变更科学定义、功能边界、默认色标、数据格式或配置语义，先记录理由并取得用户确认。技术选型的细部可以经验证调整，但不得改变用户可见行为。本文中的配置及 API 为目标接口，不表示现已存在。

## 1. 产品目标与范围

SeisCanvas 是本地运行的、面向地震学研究的交互式科研绘图工作台。主要面向 TPWT 多周期相速度、有限频体波层析（FFT）P/S 波速度、MCMC Vs/Vsv/Vsh/各向异性等模型；也允许绘制有地理坐标的其他数值物理量。不做地震预处理、拾取、反演或地质解释。

### 1.1 v0.1.0 必须完成（P0）

- 使用 uv 安装一个 Python 包，一个命令启动本地 Web 应用。
- 无模型也能打开工程，展示默认地图（即使没有可用外部地理数据，也显示坐标框与明确状态）。
- 导入二维空间模型、三维深度模型、多周期面波模型；支持多个模型、多个物理变量、多个文件组合。
- 支持 CSV、空白分隔的 TXT/DAT/XYZ、有/无表头、NetCDF 及 NetCDF 型 GMT GRD；不要求用户预先转换成专有格式。
- 水平切片：选择模型、变量、深度/周期；绝对值及相对值；支持原生二维模型。
- 垂直剖面：在地图选两个点或输入起止坐标；由三维深度模型生成距离–深度图；地图与剖面基础同屏联动。
- 数据读取、插值、参考速度、掩膜均科学可追溯；台站凸包内平均速度。
- 地图投影、色标、图层、基础字体/图件设置；地形与海岸线 Python 下载及用户上传/本地导入。
- 固定视口 Web 工作台，参数调整与观察图件同屏；支持浅色/深色主题。
- 工程 TOML 创建、加载、保存、另存、验证；PNG、PDF、SVG 科研图件导出。
- 完整测试、示例工程、用户指南、跨平台安装验证。

### 1.2 暂缓（明确不属于首版）

三维体渲染/等值面；单点速度–深度曲线和频散曲线；剖面延展、平行剖面批量生成、任意曲线剖面；模型差值、复杂论文多图排版、四分屏等高级对比；动画；插件；独立 GUI；云端多人协作；反演计算。独立批量绘图 CLI `plot`、格式转换 CLI `convert` 可留到后续版本，内部 API 应可独立于 Web 使用。不得为了未来功能先引入沉重依赖或多套绘图引擎。

## 2. 安装、运行及发布

目标用户流程：

```bash
uv add seiscanvas
uv run seiscanvas web
uv run seiscanvas init
uv run seiscanvas web rayleigh.toml
uv run seiscanvas validate
uv run seiscanvas validate rayleigh.toml
uv run seiscanvas --version
```

- `init`：在当前目录创建默认 seiscanvas.toml，已有文件不覆盖；可接受显式路径。
- `web [CONFIG]`：默认查找当前目录 seiscanvas.toml；无默认文件时以未保存空工程启动，不自动写盘；显式路径不存在时提示错误。
- 本地服务默认 127.0.0.1:8765，可配置端口；占用时给出清晰提示或明确选择其他端口；自动打开浏览器（支持 --no-browser）；Ctrl+C 正常退出。
- `validate`：检查配置语法/版本、数据路径、数据模式、必要单位；错误返回非零状态。
- uvx seiscanvas web 可作为 PyPI 发布后的可选入口。
- Python >=3.12 为建议实施基线，与用户现有科研环境对齐；验证依赖在目标平台的可安装性后锁定，避免提前限制上界。
- 使用 pyproject.toml、uv.lock、前端 lockfile，wheel 内包含完整已构建静态前端、默认配置和合法可再分发的小型资源；用户不需要 Node.js、npm、Docker 或自行构建前端。
- 开发环境才使用 Node.js 与 Vite。CI 构建前端、构建 wheel、在干净虚拟环境中安装并从仓库外启动；未通过测试不得宣布发布。
- PyPI 名称可用性、第三方资源许可和平台依赖需在发布前核实；不假定已注册或具有发布权限。

## 3. 技术架构

采用模块化单体本地应用，而非微服务。

```text
Browser (React + TypeScript + Vite)
  |  HTTP JSON / binary image; optional progress polling
FastAPI + Uvicorn (local process)
  |  Application services: project  models  render  tasks  cache
Core: xarray + NumPy + SciPy + pyproj + Shapely
  |  Slice / Reference / Interpolation / Mask
Render: Matplotlib + Cartopy + cmap
  |  Agg preview / PDF / PNG / SVG
Local files: models  geographic resources  seiscanvas.toml
```

| 领域 | 选择 |
|---|---|
| Web UI | React、TypeScript、Vite、Tailwind CSS、shadcn/ui、Lucide；Zustand 管理状态 |
| 布局 | CSS Grid/Flexbox；可调整面板库（如 react-resizable-panels），图层排序按需要使用 dnd-kit |
| API/CLI | FastAPI、Uvicorn、Typer、Pydantic |
| 科学计算 | xarray、NumPy、SciPy；pandas 或等价表格读取；NetCDF 读写后端按测试选定 |
| 地图 | Matplotlib、Cartopy、pyproj、Shapely；GeoPandas/Rasterio 等按输入格式需要引入 |
| 配置 | TOML（标准库读取，选可靠 TOML 写入库），Pydantic 校验 |
| 测试 | pytest，前端单元测试及 Playwright 或等价浏览器 E2E |

依赖版本以 lockfile 为准；构建时确认 API 文档及资源许可。基础版本不引入数据库、Redis、任务中间件、WebGL、VTK 或额外服务。

### 3.1 推荐仓库目录

```text
seiscanvas/
├── pyproject.toml
├── uv.lock
├── README.md
├── LICENSE
├── src/seiscanvas/
│   ├── __init__.py
│   ├── cli.py
│   ├── core/
│   │   ├── model.py
│   │   ├── coordinates.py
│   │   ├── slicing.py
│   │   ├── interpolation.py
│   │   ├── reference.py
│   │   └── masking.py
│   ├── io/
│   │   ├── registry.py
│   │   ├── tables.py
│   │   ├── netcdf.py
│   │   └── adapters/
│   ├── render/
│   │   ├── spec.py
│   │   ├── engine.py
│   │   ├── maps.py
│   │   ├── sections.py
│   │   ├── colormaps.py
│   │   ├── layout.py
│   │   ├── export.py
│   │   └── layers/
│   ├── project/
│   │   ├── config.py
│   │   ├── schema.py
│   │   └── defaults.toml
│   ├── geo/
│   │   ├── providers.py
│   │   ├── cache.py
│   │   └── readers.py
│   ├── server/
│   │   ├── app.py
│   │   ├── state.py
│   │   ├── tasks.py
│   │   └── routes/
│   ├── resources/cpts/
│   └── web/dist/              # 构建产物，由 wheel 收录
├── frontend/
│   ├── package.json
│   ├── frontend-lockfile
│   └── src/{components,features,panels,canvas,stores,api}/
├── examples/
├── tests/{unit,integration,fixtures,e2e}/
└── docs/{design,user-guide,validation}/
```

Web、CLI、Python API 共用核心对象和绘图函数。核心模块禁止依赖 FastAPI 或 React。具体文件可按责任合并，不为目录形式制造空壳。

## 4. 数据输入与统一模型

### 4.1 用户必须提供什么

仅绘制模型时需要模型文件及足以解释它的坐标、变量、单位。台站、地震、断裂、地形、参考速度、掩膜等全部可选。默认工程不绑定任何用户模型。资料文件可以任意组织；所有相对路径以工程文件目录为基准。浏览器上传到工程可管理目录时征得用户选择，不修改、移动或覆盖原始数据；本地路径引用与上传是两种输入方式。

### 4.2 数据类别

| 类别 | 维度/坐标 | 支持的视图 |
|---|---|---|
| 2D | longitude, latitude | 地图 |
| 深度模型 | depth, latitude, longitude | 水平切片、垂直剖面 |
| 周期模型 | period, latitude, longitude | 周期地图；不是深度剖面 |
| 多物理量 | 同一空间/深度/周期坐标，共享或独立变量 | 切换变量 |
| 不规则点 | point dimension + longitude/latitude 等辅助坐标 | 按支持的空间拓扑插值 |

绝对速度、相对异常、各向异性、不确定度、misfit 等不仅由变量名称决定，应有物理量、单位、表示形式和可用变换的元数据。多个变量可具有不同单位。未知标量允许直接显示，不擅自实施物理转换。

### 4.3 表格格式

```csv
longitude,latitude,depth,vs,vsv,vsh
112.0,34.0,50,4.12,4.10,4.16
112.5,34.0,50,4.15,4.12,4.20
112.0,34.0,100,4.36,4.35,4.39
112.5,34.0,100,4.41,4.40,4.44
```

以上是列格式示例，并非足够构建二维网格的完整样本。支持逗号、空白、Tab、可配其他分隔符；有表头按名字映射；无表头使用 columns 列表指定顺序，允许忽略列；注释、缺测标记可配置。导入向导显示预览、列映射、坐标与物理单位、表示形式、检查结果。自动检测只是建议，不得猜测 depth/period、相对/绝对、米/千米或频段文件名。用户可以映射 lon/lat、stla/stlo、dep、vel 等原始列名。

多文件导入：一个文件可对应一个深度或周期，也可包含完整坐标；允许按显式文件清单叠加，冲突坐标须报告。文件名模板批量匹配可作为增强，但必须预览实际映射并确认单位；f010 不自动等价于 10 s。

### 4.4 NetCDF 推荐标准

NetCDF 为推荐交换格式，而非强制格式。按照 CF 风格保存经纬度、深度、单位、变量名、参考模型和缺测信息，不宣称完整 CF 认证。例：

```text
coordinates:
  longitude(longitude): degrees_east
  latitude(latitude): degrees_north
  depth(depth): km, positive=down
variables:
  vs(depth,latitude,longitude): km/s, absolute
  vsv(depth,latitude,longitude): km/s, absolute
  vsh(depth,latitude,longitude): km/s, absolute
  anisotropy(depth,latitude,longitude): %, definition required
  uncertainty(depth,latitude,longitude): units + statistic
  valid_mask(depth,latitude,longitude): boolean
  vs_reference(depth): km/s
attributes: title, source, coordinate reference, provenance
```

支持非标准变量名映射及维度转置。GMT .grd 首期仅保证已验证的 NetCDF 型网格；其他变体明确提示不支持。HDF5 非 NetCDF、NPZ、VTK 等待后续。

### 4.5 内部对象与坐标

```python
@dataclass
class SeismicModel:
    id: str
    name: str
    dataset: xr.Dataset
    topology: GridTopology
    provenance: ModelProvenance
```

内部统一经纬度语义（经度东正、纬度北正，默认地理 CRS EPSG:4326）、depth km 向下为正、elevation m 向上为正、period s、frequency Hz、速度 km/s、相对速度百分数。输入其他 CRS/单位时须声明并进行可靠转换；深度基准（海平面或地表等）须记录，不混用；无法判定时提示用户。周期和频率只有在单位与物理定义明确时互相转换。保留原始模型、维度、变量元数据及源文件标识。

支持等间距规则网格、非等间距直角网格、缺失节点网格、不规则散点。规则网格根据坐标组合而非行序重建，允许排序。TPWT core_ring 0.5°/0.75° 混合直角网格不可被强制重采样。散点使用 point 维度或合理的局部坐标结构，不强制膨胀为巨大笛卡尔积。散点三维插值应限于有明确支撑的样本；不支持的拓扑须提示，不能伪造结果。

经度跨日期变更线必须验证，支持用户已有 NZ 区域 [169,181,-44,-33]。内部在工程/模型的一致经度分支下计算，映射到投影所需坐标，避免简单取模排序导致断裂。经纬度非法、非有限坐标、单位不明、相互矛盾的元数据、重复坐标冲突均需明确诊断；不能自动平均冲突节点。保留 NaN/缺测，不修改原始文件。

## 5. 科学处理和参考速度

### 5.1 参考速度

对有明确绝对速度语义的变量：
`dV = 100 * (V - Vref) / Vref`，逐深度或逐周期计算参考值。输入已是相对异常时直接使用；不得再次计算。只有已知对应参考值时才能进行逆变换。其他物理量不默认提供绝对/相对切换。

参考来源优先级：

1. 用户显式指定的参考模型（文件、一维数组、标量或模型内嵌参考值），深度/周期、单位和变量必须匹配。
2. 用户选择 horizontal_mean + region=auto 时：若有有效台站集合，取台站凸包与有效模型域的交集。
3. 无有效台站集合但有模型有效掩膜，使用掩膜内部。
4. 两者均无且用户采用 auto 时，使用全部有效模型域。

显式 station_hull/polygon/mask 等不可用应报错，不静默降级。auto 回退必须报告实际使用区域和原因；凸包至少三个不共线有效台站，去重；选择与模型对应的台站集合，不纳入与本次反演无关的台站。台站图层隐藏不改变计算。凸包是展示/计算范围约定，不等价于分辨率证明。跨日期变更线应用一致坐标分支或局部合适投影。

支持 arithmetic（节点算术平均）和默认 area_weighted（面积加权）。面积加权采用原始模型定义的空间场与有效域做积分，或使用有说明且验证过的节点代表面积权重，部分边界单元按交集面积处理；球面/椭球面积或合适等面积投影，避免直接将经纬度平方度当面积。规则网格、混合网格、散点的积分方案可不同。散点需有合理三角网/积分方法，不能将等权冒充面积加权。实现时记录积分分辨率、算法、权重定义及误差测试；若无法可靠积分，提示而非静默改用算术平均。非法参考值（NaN、零或物理不合理值）禁止用于变换。

稳定性：Reference region、Display mask、Map region 为三个独立概念。地图缩放、拖动、输出 DPI、色标修改不改变参考速度；只有显式选择 map_region 才随所选科学区域变化。参考值以原始科学模型/明确面积积分方法计算，不以显示 PNG 像素平均。记录每层 Vref、区域来源、台站 ID、加权方法和单位。

### 5.2 插值、掩膜和平滑

- 默认 linear；允许 nearest 和无插值显示。高级平滑不是默认，可暂缓，初版只需明确不平滑。
- 规则/非等间距直角网格：采用适合可分离坐标的 SciPy 插值；散点使用线性三角/四面体插值或明确的逐层插值（记录方法；不同拓扑不能互换而不验证）。
- 禁止外推为默认且首版建议不提供危险的隐式外推。超范围位置返回 NaN/不可用。
- 原始有效掩膜参与插值，不能跨缺口或覆盖边界无依据连片。散点凸包不可替代可靠物理覆盖；存在多边形/分辨率掩膜时仍须尊重内部缺口。
- 显示掩膜可选 auto/full/station_hull/valid_mask/polygon。auto 建议优先原生有效掩膜，再用户已绑定的台站凸包，最后模型有效域；始终与原生有效域相交，且状态可见。显示掩膜和参考范围分别配置。
- 速度图层默认完全不透明；无有效模型值的地方显示背景地形，不使用默认半透明混合。切片采样间距、显示插值网格、DPI 三者独立。
- 用解析场、缺洞、边界、非等距及已知峰值场检查插值误差与十字芒状伪影；线性默认不等于无需测试。禁止以视觉平滑替代科学准确性。

### 5.3 水平切片与垂直剖面

深度/周期轴默认选择原生有效层级，滑块按实际坐标而非等距假设运行；支持手动输入有效范围内值，按已选线性方案采样并提示是否为插值层。二维模型隐藏层级控件。

垂直剖面只支持深度模型，选 A、A' 两个不同有效地理位置，或精确输入经纬度。沿 WGS84 大地测量线离散采样，以累计距离 km 为横轴、depth km 向下为纵轴；剖面使用同一模型、变量、参考值与有效域。可设置深度范围和基本纵横比，超域部分为缺测。地图画出与实际采样路径一致的投影曲线，不把任意投影上的屏幕直线当物理路径；用户选择的顺序决定方向。端点、采样规则和深度范围写入工程。首版仅基础两点剖面，不实现延伸、平行剖面或单点曲线。

## 6. 地理资源与图层

所有用户资源可选；用户无须先下载地图数据才能启动。提供本地引用、浏览器上传、Python 按需下载三种入口。地理源优先级：显式用户文件 > 对应缓存 > 经用户允许的下载 > 无资源时显示坐标框/已有图层。默认区域名称及范围不因下载失败改变。

| 图层 | 输入支持 | 推荐管理 |
|---|---|---|
| 地形 | NetCDF、GeoTIFF；NetCDF GMT GRD | Python provider 下载、区域裁切缓存或用户文件 |
| 海岸线、行政边界 | 内置/缓存矢量、GeoJSON/SHP，必要时 GMT 线段 | Natural Earth 为首选候选数据源，验证许可与分辨率 |
| 断裂/构造 | GMT 多段 DAT、GeoJSON、SHP | 用户上传/引用（如 China_tectonic.dat） |
| 台站 | CSV/DAT，可映射字段 | 必须 lon/lat；net、sta、elevation 等可选，负高程合法 |
| 地震 | CSV/DAT，可映射字段 | lon/lat；depth/time/magnitude 可选 |
| 掩膜 | 规则栅格或地理多边形 | 用户指定，或台站凸包生成 |
| 自定义色标 | GMT CPT | 用户上传或引用 |

地形候选下载源可评估 ETOPO/GEBCO 等公开数据，优先无需专有凭据、可按区域获取、清晰授权的可维护 Python 接口。本文不冻结外部 URL、数据版本和服务许可；开发 Stage 0 核实当前文档、许可、可下载性，固定 provider id、版本及失败处理，禁止伪造数据或未经许可打包高分辨率全球资源。若供应源变动，提供替代或本地导入路径。缓存采用 platformdirs 或同类系统用户目录，按 provider、dataset version、分辨率、区域/文件哈希索引；记录下载时间、校验和、坐标系、许可和高程基准。支持缓存复用、清理、离线运行已有工程；网络失败时保留现有预览、报告原因。首次可附带许可明确的小型低分海岸线/地形示例（可选）；不得把联网作为模型绘图必需条件。

绘制顺序默认由底至顶：地形→速度→海岸线/断裂→台站/地震→剖面线/标注。每层有 id、type、name、visible、zorder、source、style；独立控制可见性、颜色、符号、线宽等。台站选择用于参考速度时和图层是否显示解耦。默认地形支持灰度 relief 风格，图例/色标独立于速度场。

## 7. 绘图引擎

后端 Matplotlib + Cartopy 为唯一二维正式绘图实现。切片、处理后的网格、掩膜、绘图规格和布局共用，前端不重复进行科研插值或独立绘制另一套论文图。

```text
Project -> PlotSpec (data selection, view, projection, layers, color, style, layout)
        -> Core prepared data -> Renderer(Figure)
        -> RenderOptions (preview or export format/DPI)
        -> PNG preview + geometry metadata | PDF/PNG/SVG file
```

预览使用非交互式 Agg 后端，正式导出使用相同 Figure 构建路径和物理尺寸/纵横比；可提高 DPI 或采用矢量输出，不改变科学采样或参考值。连续模型栅格可在 PDF/SVG 中高质量栅格化，文字、坐标轴、构造线仍尽量保持矢量。字体缺失时显示具体替代字体并记录。使用面向对象 Figure；不共享可变 pyplot 全局状态。绘图请求在专用队列串行执行，或经验证隔离进程；科学计算和下载不得阻塞 API 事件循环。

默认地图 [107,117,30,40]，GMT 顺序 west/east/south/north；中心 112°E,35°N，10°×10°，不等于图像必须正方形。Mercator 默认，支持 Plate Carrée、Lambert Conformal、Orthographic（球面/全球地图）；若投影区域无效应诊断。保留投影真实纵横比，不拉伸地图。

前端 Canvas/SVG 覆盖层只负责鼠标、框选、端点、临时拖动交互；正式图层由后端生成。渲染响应提供 render_id/revision、图像原始像素宽高、axes bbox、投影定义、投影坐标范围、有效地图边界等。像素→axes→投影→地理坐标，反向一致；浏览器缩放、留白、不同 DPR、y 方向需正确处理。坐标查询可以批量/节流调用后端，鼠标十字线无需网络每帧更新。鼠标读数应区分原节点与插值值，超出有效域显示 unavailable。

### 7.1 色标

**默认 cmap 为 RdBu（不是 RdBu_r）**。使用真实 cmap 色带，保持该色标原始方向；用户可 Reverse。速度异常默认以 0 为中心；绝对速度不强制中心 0。用户改变方向、颜色范围、刻度、标签、位置后同一规格用于预览/导出。

统一用 cmap 库的 registry/命名空间管理内置色标，仅在选择器展示精选白名单，不展示所有库的海量条目。此前可恢复的确认名单：RdBu、RdYlBu、coolwarm、vik、roma、CET_D1、CMasher fusion、curl、delta、balance、Spectral、jet、turbo、seis；还需保留已有符合要求的 CPT。需要用实际安装的 cmap 注册表核验 canonical IDs；seis 与 seismic 若非同一色带，不得偷换。明确删除：vs_lhl、rainbow、broc、cork/crok、CET_D2、diff、CET_D7、vs_dif（涵盖历史简称 cetd2/cetd7）。此前移除的重复 CPT：balance.cpt、cbcRdYlBu.cpt、cbcSpectral.cpt、submachine_c005.cpt、pv-redBlue.cpt；应按实际颜色数据去重而非仅按文件名，尤其 C-005 (CPT) 与 submachine_c005.cpt 若色带不同，不能自动合并。BlueWhiteOrangeRed.cpt 必须支持导入，原方向为低值蓝、高值橙红；若取得用户原始 CPT 可加入资源，不得凭近似色带伪造。历史完整白名单及本地 CPT 文件未全部取得，以上为可确认部分，需从用户已有资源或仓库补齐并核对后才算白名单完整验收。

CPT 导入应处理常见 GMT RGB/HSV、分段连续/离散、B/F/N 与缺测颜色，不能支持的语法需清晰报错；保留实际颜色、间断与原始文件哈希。比较规范化后的色带（采样、端点、分段等信息）进行重复检测，只有证实相同时才自动去重。CPT 用户色带与内置命名冲突时不静默覆盖。UI 展示实际色带预览、搜索、分类、快速反转、用户上传及最近/收藏（有余力）。

其他指标：不确定度如需专属默认可建议 magma_r（高误差深色），地形单独选色标；这不改变用户已确定的速度默认 RdBu。

### 7.2 数值范围策略（实现级建议）

将范围计算统计域与对称方式分开：
- range_mode: auto / fixed / minmax / percentile
- scope: current_slice / model；锁定范围时保持 across slices
- symmetric: auto/true/false；relative 默认 true、center=0；绝对值默认 false
- auto 建议用有效域有限值 min/max；相对值按 max(abs(min),abs(max)) 对称，避免隐式截断；百分位裁剪明确指定（可选 2/98）并标注超限。
- fixed 用户明确给定；锁定仅保存数值或选全模型统计，不随缩放波动；全模型范围需明确计算域及参考值。常数场产生非零显示宽度但保留真实值，空数据给出无有效样本提示。颜色范围不得作为缺测判断依据。

## 8. 前端工作台与交互

桌面浏览器优先，支持 macOS/Windows/Linux 的常见现代浏览器。不要采用需要频繁滚动整页的仪表盘。

```text
┌───────── TitleBar: project | open/save/undo | theme | export ──────────┐
├────────────── Workspace controls: Map / Section / Split ─────────────┤
│ Models / Layers │ Quick: variable | depth/period | Abs/Rel │ Properties │
│ (resizable)     │                                  │ Color/Map/Data  │
│ model selector  │           Figure canvas          │ Style/Layout    │
│ layer tree      │                                  │ contextual      │
│                 │ optional linked section pane     │ controls        │
├────────────── Status: coordinates | value | rendering | errors ──────┤
```

- Root 固定 100dvh、页面 overflow hidden；工作区中央占剩余空间；左右栏分别约 240–280px/280–320px（建议起点），可拖宽、折叠、恢复；仅面板自身可滚动，不使画布移出屏幕。
- 顶栏紧凑；工作区 Map、Section、Split（上下或左右）；第一版不展示无法使用的 3D/Compare 按钮。图像fit contain，保持投影比例。
- 左栏 Models / Layers 可折叠树：导入、选择、删除模型；图层显隐、顺序、选择。右栏 context-aware Inspector：Color（色标、范围、色条）、Map（区域、投影、坐标刻度）、Data（插值、参考、掩膜）、Style（字体、线宽、背景）、Layout（物理图件大小）。选择断裂、地形、台站等图层则显示对应配置；不堆叠所有控件。
- 高频模型/变量、当前层、Abs/Rel、前后切片固定画布上方；Period 随模型切换；不允许的显示模式隐藏或解释原因。画布工具：平移、缩放、适合区域、剖面选点；坐标和值在状态栏。
- 地图端点选择→剖面生成→同屏观察；保存与重开复现端点。暂无单点曲线、延伸或平行剖面。
- 默认 Live Preview；Manual Apply 可合并复杂修改。输入数字完成或短防抖再请求；拖动即时覆盖层反馈、结束提交；新图到达前保留旧图并显示加载状态；过期响应不能覆盖最新状态；失败时显示可恢复错误。
- Cmd/Ctrl+S 保存，撤销/重做参数修改建议在同一项目状态历史中实现；输入控件编辑时尊重原生键盘。未保存修改醒目提示，切换工程/关闭时确认。不要未经用户确认覆盖文件。
- Light/Dark/System 完整适配；主题与科研图件背景独立，默认图件白底。中性、紧凑、专业视觉；色标下拉直接显示颜色而不是仅名称。
- 设定 1280×800 CSS px 和 1440×900 等桌面视口验收；小屏默认可折叠侧栏，不要求移动端完整能力。

## 9. 工程配置规范

seiscanvas.toml 为工程文件而非仅启动配置，version=1 为 schema 版本，不是软件版本。相对路径基于配置文件目录；空工程无 models 项，导入后追加。全局界面偏好（主题、面板宽度、最近色标、临时分屏）另存本地 settings 或前端持久状态，不污染绘图工程；正式视图及图件布局、渲染和科学数据设置必须持久化。

### 9.1 默认工程示例（无需任何用户数据）

```toml
version = 1

[project]
name = "Untitled"

[map]
region = [107, 117, 30, 40]
projection = "mercator"

[view]
type = "map"

[colormap]
name = "RdBu"
reverse = false
range_mode = "auto"
scope = "current_slice"
symmetric = "auto"

[interpolation]
method = "linear"
spacing = "auto"
extrapolate = false

[smoothing]
enabled = false

[mask]
method = "auto"

[style]
font_family = "Arial"
font_size = 10
background = "white"

[layout]
width_cm = 18.0
aspect = "auto"

[export]
directory = "figures"
format = "pdf"
dpi = 300

[[layers]]
id = "topography"
type = "topography"
source = "auto"
visible = true

[[layers]]
id = "coastline"
type = "coastline"
source = "auto"
visible = true
```

source=auto 指可用合法缓存/明确允许的下载资源，不要求已安装数据；无资源时报状态。建议默认文件不自动发起大体积下载，用户确认资源选择后进行。

### 9.2 非空工程示例

以下片段替换/补充相应表，而非重复追加同名 TOML 表。具体字段 Pydantic 模型应与文档同步。

```toml
[[models]]
id = "mcmc-vs"
name = "Shear-wave velocity"
path = "data/vs.dat"
format = "table"
header = false
delimiter = "whitespace"
columns = ["longitude", "latitude", "depth", "vs"]
crs = "EPSG:4326"
units = { depth = "km", vs = "km/s" }
depth_positive = "down"
depth_datum = "sea_level"
representation = "absolute"

[models.reference]
method = "horizontal_mean"
region = "auto"
weighting = "area_weighted"
stations = "stations"

[[models]]
id = "rayleigh"
name = "Rayleigh phase velocity"
format = "table"
header = false
columns = ["longitude", "latitude", "phase_velocity"]
units = { period = "s", phase_velocity = "km/s" }
representation = "absolute"

[[models.files]]
path = "data/rayleigh/f010.dat"
period = 10

[[models.files]]
path = "data/rayleigh/f020.dat"
period = 20

[[models]]
id = "vp"
name = "P-wave velocity"
path = "data/vp.nc"
format = "netcdf"

[[layers]]
id = "stations"
type = "station"
path = "data/stations.csv"
visible = false

[[layers]]
id = "faults"
type = "fault"
path = "data/China_tectonic.dat"
visible = true

[view]
type = "map"
model = "mcmc-vs"
parameter = "vs"
depth = 100
mode = "relative"

[section]
start = [110.0, 33.0]
end = [115.0, 36.0]
depth_range = [0, 200]

[colormap]
name = "RdBu"
reverse = false
range_mode = "fixed"
range = [-5.0, 5.0]
center = 0.0
symmetric = true
scope = "current_slice"
```

每模型使用 path 或 files，不能同时使用；多变量可增加每变量 metadata 覆盖模型级默认值（units、representation、quantity、reference）。models、layers id 稳定且唯一；stations/polygon 等引用通过 ID 解析；view 缺失 model 表示空工程。二维/深度/周期 view 条件验证；缺少单位不可推断时须在导入确认。TOML 不支持 null，缺失值用省略字段表示。所有字段有默认、类型、约束及提示；未知 schema 版本拒绝破坏性写回，未知字段不可无声丢弃。保存使用临时文件及原子替换，保存前告知目标；另存时转换相对路径以保持数据引用。

## 10. API、状态、任务与安全

建议先定义最小稳定 API（路径可在实现验证后调整，并同步 OpenAPI、TS 类型与文档）：

| 方法/路径 | 作用 |
|---|---|
| GET /api/health | 服务就绪 |
| GET /api/project | 工程状态、版本与 revision |
| POST /api/project/open | 打开授权范围内的工程 |
| POST /api/project/save | 显式保存/另存 |
| POST /api/models/inspect | 预览、格式/坐标建议、警告 |
| POST /api/models/import | 校验映射并注册模型 |
| GET /api/models/{id} | 可用变量、轴、元数据 |
| POST /api/layers/import | 地理图层注册 |
| GET /api/colormaps | 精选色标及真实预览 |
| POST /api/colormaps/import | CPT 解析/注册 |
| POST /api/geo/download | 启动已知 provider 下载任务 |
| POST /api/render/preview | 输入 PlotSpec 快照；返回 render_id/任务及 revision |
| GET /api/render/{id}/image | PNG 与/或独立 metadata |
| POST /api/query | 地图坐标转换/物理值查询 |
| POST /api/export | 由同一 PlotSpec 导出文件 |
| GET /api/tasks/{id} | 异步任务、状态、错误 |

工程修改通过校验过的服务或 patch API；前端状态含当前编辑参数、revision、未保存标记；后端不以旧渲染结果覆盖新配置。请求错误结构包含 code、message、field/details；内部堆栈只写日志。大文件及下载采用限量流式处理，取消任务可停止未开始请求，正在运行任务至少丢弃过期结果。

缓存层：model(文件身份+修改信息/哈希)、slice(变量+轴+参考域等)、grid(拓扑+插值+掩膜)、render(PlotSpec+资源版本+输出规格)。涉及文件/数据变更时使对应缓存失效；限内存、可清理。只改色标不重读模型、不重做科学插值。无分布式系统。

本地文件安全：默认 loopback，不公开监听；验证 Origin/Host、会话与敏感写操作，避免任意网页访问本地 API；明确授权工程根与用户选择的外部数据路径，不为任意路径提供通用下载接口；上传防路径穿越、恶意文件和资源耗尽，不执行上传内容；下载限制已验证 provider/URL，不自动上传用户科研数据；路径、文件名、错误信息安全编码。绝不未经确认覆盖源数据或输出文件。测试跨目录、符号链接、大小限制和上传错误。无需云服务；静态 UI 资源离线可用。

## 11. 输出、复现及性能

- PDF、PNG、SVG；PDF 为默认导出，300 DPI，18 cm 宽、高度按真实比例；字体 Arial 10pt（无则明确替代），白底。以上为初始建议参数，可在 UI/TOML 修改。
- 输出目录默认 figures；文件名建议 model-variable-depth/period-mode；遇到重名需要确认或生成不同名称。
- 可同时保存独立绘图 TOML/元数据：输入文件和版本/哈希、原始与内部单位、变量、参考值与范围、掩膜、插值、色标方向、视图、软件版本和资源版本。保持导出配置能重新读取对应工程，记录缓存资源标识而非只写模糊 auto。数据切片 NetCDF/CSV 导出是可选增强，不阻塞 P0。
- 预览/导出同一 PlotSpec，在相同科学配置下拥有同样的数值、色标范围、主轴与图层；分辨率差异不意味着逐像素完全相同。
- 性能建议目标（不是已实测）：定义硬件、系统、浏览器、负载、冷热缓存；基准模型约 33×33×15 或 12 周期，区域 10°×10°、已缓存低分地形。热缓存地图 ≤1s、切片约 ≤500ms、简单色标约 ≤300ms、基础剖面约 ≤1s；鼠标覆盖层连续交互无明显卡顿。记录 median/p95，达不到需分析并告知，不伪造数据、不为了速度降低科学正确性。

## 12. 分阶段开发及验收

完成一个 Stage 后先运行测试、记录证据并形成 checkpoint，不得将未验证内容标成完成。每阶段保持可运行工程，后续改动须重跑前序回归测试。

### Stage 0 — 骨架和关键链路验证

交付：uv Python 包、CLI、FastAPI、React/Vite 构建；默认空工程、基础地图 [107,117,30,40]、单张 Matplotlib 预览、前端选点坐标往返；从 wheel 安装运行；地理 provider 文档/许可与最小下载验证。无数据/无网也能启动且状态准确。

验收：仓库外干净环境安装 wheel、无 Node.js 运行、CLI help/version/init/web/validate、前端静态资源正常，默认区域准确，像素与经纬度转换边界/中心对照，端口冲突/退出、未找到资源可恢复。不得在后续才发现 wheel 缺前端。

### Stage 1 — 数据引擎与科学计算

交付：统一 SeismicModel、表格/NetCDF 适配器、单文件/多文件，验证、坐标和单位转换、切片/掩膜、参考速度、二维与三维采样。

验收（自动化）：解析线性函数中点插值和精确节点；无外推；缺测洞不填补；乱序行与转置一致；混合网格边界；已知常数场的面积均值及独立几何基准的部分单元加权；不同深度/周期参考值；台站凸包及覆盖外节点不参与均值；auto 回退/显式无效范围；缩放不改变参考；相对值不重复计算；跨 180° 经线；重复数据冲突与单位错误。使用独立解析/高精度积分基准，不能把同算法结果当真值。记录散点算法限制。

### Stage 2 — 二维绘图引擎及资源

交付：PlotSpec/RenderOptions、地图和剖面、默认 RdBu 及白名单、CPT、地形/海岸线下载上传/缓存、台站断裂等图层、PNG/PDF/SVG。采用实际数据预览，不使用占位地形或随机速度冒充结果。

验收：真数据/合成示例渲染正确，比例正确、投影坐标准确、深度轴正向、已知地理距离剖面；默认色标方向、相对色标以 0 为中心、范围锁定、CPT 颜色与源文件对照；断裂/台站叠加正确，缺测透明、速度图层不透明；资源下载与离线缓存行为；PDF/SVG/PNG 可打开，文字/轴/图层无裁切，预览与导出相同科学配置。检查多图、跨经线、不同 DPI 与无资源状态。记录图像快照/容差依赖。

### Stage 3 — 完整 Web 工作台

交付：固定视口三栏、分类 Inspector、高频控件、模型/图层导入向导、基础剖面选点与同屏联动、地理资源及 CPT 管理、主题、工程保存/恢复、实时预览/手动应用、错误与加载状态。

验收：浏览器端从空工程导入模型→配置色标、区域、插值→选两点→观察剖面→保存重启→导出文件，完整 E2E；1280×800/1440×900 图像始终可见且无整页滚动；浅色/深色可读；面板折叠/拖动、键盘操作、快速更改时旧结果不覆盖、无模型/无网/错误文件可恢复；剖面端点保存/恢复准确。不能仅凭组件单元测试证明界面可用，提供实际浏览器截图/操作记录。

### Stage 4 — 真实模型验收与发布准备

使用 TPWT（含 12 周期、混合网格、NZ 跨日界线）、FFT（P/S 深度切片）、MCMC（Vs/Vsv/Vsh/各向异性、不确定度）真实数据。没有用户文件时只能完成合成测试与代表性模拟数据，真实验收标记 pending，不制造实测成果。记录输入来源、参数、对照结论、失败模式。核对用户精选色标白名单和原始 CPT 资源；缺失标记待提供。性能基准；跨平台 wheel 安装（macOS、Windows、Linux，记录未实际覆盖平台）；安全与离线检查。README/用户指南、示例配置、数据模板、架构文档、开发和 release 指南、变更日志。构建并验证 sdist/wheel，检查包内容；已确认名称和授权后才实际上传 PyPI 或创建远端 Release。

### Definition of Done

P0 全部通过功能/数值/前端/打包测试，失败或未运行测试明确列出；真实数据、完整 CPT 资源或平台未取得时只能标记“开发候选版/验收待完成”，不得宣称已全面验收。v0.1.0 版本号贯穿包元数据、CLI 和 UI。任何 P0 变动或后移都须记录并由用户确认。严禁以更多功能代替现有验收。

## 13. 实施记录要求

每 Stage 保存 docs/validation/STAGE-N.md：目标、实现清单、关键决策、测试命令及真实输出摘要、定量误差/性能、存在问题、未取得的输入/平台、复现步骤、下一阶段前置条件。更新 docs/design 与真实代码/配置一致；新增实现级决策记入 ADR。不预先声称测试完成，不修改用户原始科学数据，不擅自 push 或发布。完整设计基线优先，细节合理化，但有冲突先报告。
