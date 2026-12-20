# SeisCanvas v0.1.0 Stage 0：地理数据提供商核验与契约

- 状态：Stage 0 研究记录；不是下载、缓存或渲染实现。
- 核验日期：2026-12-17（Asia/Shanghai，UTC+08:00）；主要 HTTP 观测窗口为 21:18–21:31，即 2026-12-17T13:18Z–13:31Z。
- 依据：`docs/design/SeisCanvas-v0.1.0-Design.md` §6（地理资源与图层）、§12 Stage 0 与 Stage 2。本文只冻结 provider 契约，不修改设计基线。
- 环境：macOS；`curl 8.7.1`、系统 `unzip`/`shasum`、`python3 3.9.6`。验证脚本只使用 Python 标准库。
- 标记：**实测** 表示本机本次发出 HTTP 请求并观察响应；**官方文档** 表示发布方页面或元数据；**未验证** 表示没有做成或没有做。

本次没有登录、申请凭据、提交 GEBCO 下载队列，也没有在仓库中放置任何地理数据。Natural Earth 三个小 ZIP 和一次 ETOPO 2022 15″ 小区间子集下载到了仓库外的临时目录；ETOPO 60″ 全球文件与 GEBCO 全球文件只做 `HEAD`/短 `Range` 检查，没有下载完整文件。

## 1. Coastline / boundaries：Natural Earth

### 1.1 官方资料与版本

实际抓取（HTTP 200）的官方页面：

- <https://www.naturalearthdata.com/downloads/110m-physical-vectors/110m-coastline/>
- <https://www.naturalearthdata.com/downloads/50m-physical-vectors/50m-coastline/>
- <https://www.naturalearthdata.com/downloads/10m-physical-vectors/10m-coastline/>
- <https://www.naturalearthdata.com/about/terms-of-use/>

官方 [1:110m 物理矢量索引页](https://www.naturalearthdata.com/downloads/110m-physical-vectors/) 写明：版本号是“该主题最后一次更新”的周期号，不是整个数据集的统一版本号。因此不能把三个分辨率当作同一个 release。

但**页面版本与下载文件内的版本也不一致**，这是本次核验发现的实际问题：

| 分辨率 | 官方下载页写的版本 | ZIP 内 `ne_<res>_coastline.VERSION.txt` | 结论 |
|---|---|---|---|
| 1:110m | `4.1.0` | `4.1.0` | 一致 |
| 1:50m | `4.0.0` | `4.1.0` | 不一致 |
| 1:10m | `4.1.0` | `5.0.0-pre9` | 不一致，且为预发布标签 |

同一天读到的上游 [`master/VERSION`](https://github.com/nvkelso/natural-earth-vector/blob/master/VERSION) 是 `5.2.0-pre`，[`CHANGELOG`](https://github.com/nvkelso/natural-earth-vector/blob/master/CHANGELOG) 最新正式条目为 `2022-06-02: 5.2.0`。这些是分支/仓库状态，不是上述 ZIP 的可靠版本标识。**本契约以完整内容的 SHA-256 作为 Natural Earth 的 pin；页面和 ZIP 的版本字符串只作展示，不能用作缓存键或唯一版本依据。** 不把三个文件统一称作 “Natural Earth 5.x”。

海岸线图层范围：官方页面说它是包含 major islands 的 ocean coastline，和 land/water 多边形匹配；50m、10m 页面均说明不包含 minor islands 的 rank 6–8 coastline。它不是行政边界。`ne_*_admin_0_boundary_lines_*` 是其他图层；本次没有核验它们的版本、许可例外或校验和，不能从本文的 coastline pin 外推。若 Stage 2 要加行政边界，须另做一次同等级核验。

### 1.2 官方站点链接当前不可靠，可用的是 S3 路径

Natural Earth 下载页的 “Download coastline” 链接是形如 `.../http//www.naturalearthdata.com/download/...` 的异常路径。实测：

| 请求 | 结果 |
|---|---|
| 页面原始双斜杠 href 的 `HEAD` | HTTP 500（HTML 错误页） |
| 去掉异常前缀后的 `https://www.naturalearthdata.com/download/{110m,50m,10m}/physical/ne_*_coastline.zip` | 三个均 HTTP 404 |
| `https://naturalearth.s3.amazonaws.com/...` 的 `HEAD`/`GET` | 三个均 HTTP 200 |

这不是猜测 S3 地址：Natural Earth 的 [Terms of Use](https://www.naturalearthdata.com/about/terms-of-use/) 写有自 2021 年起 AWS 托管下载；AWS Registry 的 [Natural Earth 条目](https://registry.opendata.aws/naturalearth/) 写 `arn:aws:s3:::naturalearth`、`us-west-2`、无需 AWS 账号。实测匿名 S3 ListObjects（例如 `?list-type=2&prefix=110m_physical/ne_110m_coastline`）返回 `KeyCount=1`，键正是下表的对象。

### 1.3 实际下载证据（全部三个分辨率）

下载到仓库外临时目录 `/tmp/seiscanvas-geo.3OiRMQ/`。以下 `GET` 均为匿名、无 cookie、跟随最终 URL；文件大小与 `Content-Length`、下载字节数和 `shasum -a 256` 一致。

| 分辨率 | HTTP 时间窗（UTC） | HTTP | 字节 | 内容类型 | `Last-Modified` | SHA-256 |
|---|---:|---:|---:|---|---|---|
| 1:110m | 13:19:07–13:19:10 | 200 | 85,352 | `application/zip` | 2021-03-24 06:27:17 | `664449b39070027e882abb295974d182afec18ca21107273d17e9e8bf6f64817` |
| 1:50m | 13:19:10–13:19:12 | 200 | 455,936 | `application/zip` | 2021-03-24 06:26:57 | `640f805509b822f57f4840a2e18d9ff2412cf1cf6976124701c2789436166fde` |
| 1:10m | 13:19:12–13:20:05 | 200 | 3,069,451 | `application/zip` | 2021-12-08 00:47:04 | `bfa04cdbcbef07ef90dfca1dabb48062eca29900a113df0f389303e255484017` |

未加版本参数的对象 URL（下列为同一对象的规范对象键）：

```text
https://naturalearth.s3.amazonaws.com/110m_physical/ne_110m_coastline.zip
https://naturalearth.s3.amazonaws.com/50m_physical/ne_50m_coastline.zip
https://naturalearth.s3.amazonaws.com/10m_physical/ne_10m_coastline.zip
```

`HEAD` 返回的 S3 对象版本和可复现的版本化 GET：

| 分辨率 | `x-amz-version-id` | 版本化 GET |
|---|---|---|
| 110m | `bfe13oET4y5D2LgIT1XQFxya38nMaYlc` | HTTP 200，85,352 B，SHA 相同 |
| 50m | `JGeWjMtk0ugHfGFxdAGHgiLeEltMQ2.D` | HTTP 200，455,936 B，SHA 相同 |
| 10m | `Ejm2Yg2h6.L.NWzjo_620Oh1FTAlvlri` | HTTP 200，3,069,451 B，SHA 相同 |

版本化请求 URL 是 `对象 URL + ?versionId=<上表值>`（`versionId` 区分大小写）。这证明本次取得的三个对象都有 S3 版本 pin，但它是 AWS 行为而不是 Natural Earth 文档承诺的永久不可变 URL，仍应执行 SHA 校验。

### 1.4 ZIP 成员、格式与基础几何检查

三个 ZIP 的 `unzip -t` 均输出 `No errors detected in compressed data`；验证脚本的 `zipfile.testzip()` 也均为 `None`。每个 ZIP 恰好有 7 个成员，名称模式一致，没有额外路径或嵌套：

```text
ne_<res>_coastline.README.html
ne_<res>_coastline.VERSION.txt
ne_<res>_coastline.cpg
ne_<res>_coastline.dbf
ne_<res>_coastline.prj
ne_<res>_coastline.shp
ne_<res>_coastline.shx
```

以 110m 为例，`unzip -l` 的未压缩字节数分别为 22,376 / 7 / 5 / 3,747 / 147 / 89,652 / 1,172，合计 117,106 B（ZIP 本身是 85,352 B）。`.cpg` 是 `UTF-8`；`.prj` 声明 `GCS_WGS_1984`、WGS 1984 椭球、经纬度、Degree（即可视为 EPSG:4326）。`.shp` 头 shape type=3（PolyLine），坐标单位为度（由 `.prj` 声明）；DBF 记录数为 110m=134、50m=1,428、10m=4,133。这些值可用于 Stage 2 的损坏检测和回归夹具。

注意：110m 的原始 SHP 头 bbox 西/南/东/北约为 `(-180, -85.609038, 180.00000044, 83.64513)`，东界有约 4.4e-7° 的数值越界。Stage 2 不得因严格的 `lon <= 180` 断言把合法 Natural Earth 下载判坏；跨日期线与裁剪必须容忍浮点误差。

### 1.5 许可与署名

官方 [Terms of Use](https://www.naturalearthdata.com/about/terms-of-use/) 的原话是 “All versions of Natural Earth raster + vector map data found on this website are in the public domain”；并明确写 “No permission is needed to use Natural Earth. Crediting the authors is unnecessary.” 可商用、可修改、可再分发。

契约字段建议：

- `license_id`: `natural_earth_public_domain`（发布方称 public domain，不是 SPDX 固定标识）
- `attribution_required`: `false`
- 可选推荐文本：`Made with Natural Earth.`；长版 `Made with Natural Earth. Free vector and raster map data @ naturalearthdata.com.`

这是对当前发布方页面的陈述；每次重新分发前仍应复核当时许可，不把 2026-12-17 的网页内容当作永远有效的保证。

## 2. Terrain / bathymetry：ETOPO 2022 与 GEBCO_2026

### 2.1 两个候选的对比与选择

| 项目 | NOAA ETOPO 2022（推荐） | GEBCO_2026 Grid（保留的 fallback） |
|---|---|---|
| 当前发布 | NCEI 产品页写 `Current Version: ETOPO 2022`；文件名带 `v1` | GEBCO 数据页写 `GEBCO_2026 Grid`，2026 年 4 月发布 |
| 版本标识 / DOI | 产品 DOI `10.25921/fd45-gt74` | DOI `10.5285/4f68d5c7-45eb-f999-e063-7086abc036fa` |
| 网格 | 15″ 为 288 个 15°×15° tile（surface/bed 等）；30″、60″ 为单全球文件 | 单全球 15″，43,200 行 × 86,400 列，另有 sub-ice 和 TID 版本 |
| 格式 | GeoTIFF、NetCDF（15″ 有 tile；30″/60″ 单 global） | NetCDF4 / GeoTIFF / Esri ASCII；也提供用户定义区域下载和 OPeNDAP |
| 高程 | 米，相对 EGM2008（EPSG:3855）；水平 WGS84（EPSG:4326） | 米，页称可假定相对 WGS84；浅水区混有非 MSL 的源数据 |
| 许可 | NCEI ISO 元数据明确 CC0-1.0；请引用；not for navigation | 官方称 public domain、可商用和再分发，但必须致谢、不得暗示背书；not for navigation |
| 实测下载路径 | 15″ 区域子集经 NOAA ERDDAP 成功；60″ 全球 GeoTIFF `HEAD`+Range 成功；主产品页的 NCEI THREDDS / Grid Extract 后端当天 503 | 仅对全局 NetCDF 做 `HEAD` 和 64 B Range；官方页面另指向 CEDA/OPeNDAP 和区域下载 app |
| 规模 | 60″ surface GeoTIFF 465,969,062 B（约 444.4 MiB） | global NetCDF 7,466,018,396 B（约 6.95 GiB）；ZIP 4,252,016,343 B |

选择 ETOPO 2022 的理由是：本次有可实际完成的区域内小下载，许可在 NCEI 元数据中写得最清楚（CC0-1.0），且 60″ 全球文件比 GEBCO 小一个数量级。GEBCO_2026 的条款更强调必须致谢，而且数据规模大；作为候选保留，但不在 Stage 2 自动切换。

### 2.2 ETOPO 2022 的官方文档、版本、许可

实际抓取（均为 2026-12-17，HTTP 200）：

- 产品页：<https://www.ncei.noaa.gov/products/etopo-global-relief-model>
- [ISO 元数据（XML 响应）](<https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.ngdc.mgg.dem:etopo_2022;view=xml;responseType=text/xml>)
- [ETOPO 2022 User Guide v1.2（PDF）](https://www.ngdc.noaa.gov/mgg/global/relief/ETOPO2022/docs/1.2%20ETOPO%202022%20User%20Guide.pdf)
- DOI：<https://doi.org/10.25921/fd45-gt74>（实测两次 `HEAD` 均为 HTTP 302，重定向到 NOAA 元数据）

官方页面与 User Guide（Rev 1.2，13 October 2022）确认：

- 当前版本 `ETOPO 2022`；文件名的版本段为 `v1`。User Guide 称 15″ 是 288 个 15°×15° tile；30″ 和 60″ 是由 15″ 降采样得到的 global，surface 与 bed 两套，均不再附 Source ID tile。`surface` 表示冰面（ice surface），`bed` 表示床底，本契约默认地形用 **surface**，不能把 bed 当同一栅格。
- 所有 tile 的水平坐标是 WGS84 经纬度（EPSG:4326），高程为米、相对 EGM2008 大地水准面（EPSG:3855）。User Guide §2.2 给出 `ETOPO Elevation (EGM2008) + GEOID = WGS84 Elevation`。数据没有自动转换到 WGS84 椭球高。
- 官方页面把 15″、30″、60″ 的 GeoTIFF 和 NetCDF 访问都列出。User Guide §2.3：nodata 为 `-99999`，在所发布网格中未出现。
- 官方许可文本在 ISO `otherConstraints` 中：  
  “These data were produced by NOAA and are not subject to copyright protection in the United States. NOAA waives any potential copyright and related rights in these data worldwide through the Creative Commons Zero 1.0 Universal Public Domain Dedication (CC0-1.0).”  
  metadata 另有 `SPDX License: Creative Commons Zero v1.0 Universal (CC0-1.0)`。可自由使用、修改和再分发。
- 官方要求/建议的引用（照录）：  
  `NOAA National Centers for Environmental Information. 2022: ETOPO 2022 15 Arc-Second Global Relief Model. NOAA National Centers for Environmental Information. https://doi.org/10.25921/fd45-gt74. Accessed [date].`
- 使用限制：`Not to be used for navigation.`；免责声明称按原样提供、不保证准确性或适用性。CC0 不要求署名，但 NCEI 明确请求引用，SeisCanvas 应把引用和“不可用于导航”提示放入资源信息/导出元数据。
- **不要用 ERDDAP 的通用 `license` 属性当权威数据许可。** 下载到的 NetCDF 中该属性是 ERDDAP/NOAA 的通用免责声明，而非 NCEI 的 CC0 声明；许可应取 NCEI ISO 元数据页面。

### 2.3 ETOPO 的访问路径与实测结果

以下所有请求均未登录、未发送凭据、未设置 cookie，也未遇到注册或令牌要求。

**A. 60″ global surface GeoTIFF（推荐完整全球文件，只有用户同意才下载）**

规范 URL 实测：

```text
https://www.ngdc.noaa.gov/mgg/global/relief/ETOPO2022/data/60s/60s_surface_elev_gtif/ETOPO_2022_v1_60s_N90W180_surface.tif
```

- `HEAD`：HTTP 200，`Content-Type: image/tiff`，`Content-Length: 465969062`，`Accept-Ranges: bytes`，`Last-Modified: Tue, 04 Oct 2022 21:52:12 GMT`（2026-12-17 13:22:13Z 与脚本 13:30:49Z 两次一致）。
- `GET` + `Range: bytes=0-511`：HTTP 206，512 B，`Content-Range: bytes 0-511/465969062`；这 512 B 的 SHA-256 为 `8d5f421bd1c1d186239d6bdbd3a8b2c312599b02837fb6d9787183ba65f40ab2`；以 `49 49 2a 00`（小端 TIFF）开头。
- 只读 TIFF 头/GeoKey 块解析到：宽 21,600、高 10,800、32-bit float、Deflate、predictor=3；`ModelPixelScale=(1/60, 1/60, 1)`；`ModelTiepoint` 将 raster `(0,0,0)` 对应到 `(-180, 90, 0)`；GeoKey 为 EPSG:4326 与 EPSG:3855；GDAL nodata 标签 `-99999`。它表现为 pixel-is-area，分辨率 1/60°。**没有下载完整 465,969,062 B，因此没有本机全文件 SHA-256；“前 512 B 散列”不是完整文件 pin。**
- 同级 `60s_bed` 的 `HEAD` 也是 200，大小 478,386,633 B；默认不用 bed。`30s` surface GeoTIFF `HEAD` 也是 200，大小 1,585,813,987 B（约 1.48 GiB），也不在 Stage 0 下载。

**B. NCEI 官方推荐的区域 / NetCDF 路径在核验时 503**

产品页给了 Grid Extract 和 THREDDS NetCDF catalog；页面顶端还提示 NCEI 正在迁移到云，部分访问门户/数据目录暂时不可用。实测结果：

| 请求 | 时间（UTC） | 结果 |
|---|---:|---|
| `https://www.ncei.noaa.gov/maps/grid-extract/` | 13:21:33Z 之前 | 页面 HTTP 200；其后端见下 |
| `https://www.ngdc.noaa.gov/thredds/catalog/global/ETOPO2022/30s/30s_bed_elev_netcdf/catalog.html` | 13:20:56Z | HTTP 503，412 B `text/html` |
| `https://www.ngdc.noaa.gov/thredds/dodsC/global/ETOPO2022/30s/30s_bed_elev_netcdf/ETOPO_2022_v1_30s_N90W180_bed.nc.dds` | 13:21:04Z | HTTP 503，412 B `text/html` |
| Grid Extract 的 ArcGIS `.../DEM_mosaics/DEM_all/ImageServer/exportImage`，`ETOPO_2022_v1_60s_surface`，bbox=`107,30,117,40`，size=`601,601` | 13:21:33–13:21:35Z | HTTP 503，412 B `text/html`（不是 TIFF） |

所以 NCEI 页面列出的主路径此刻不能作为已验证下载契约。Grid Extract 的确切请求参数记录在 §4.1；这个 503 是产品迁移期的实测状态，不应当推断永久的 URL 失效。

**C. 实际成功的 ETOPO 2022 区域子集：NOAA PIFSC ERDDAP 15″**

这是 NOAA 主机上的 ERDDAP 数据集（页面标题 `Bathymetry and Topography, NCEI ETOPO 2022, 15 Arc-Second, Global (Ice Surface)`），dataset id `ETOPO_2022_v1_15s`，不是 NCEI 产品页列出的 Grid Extract 入口。它的 [数据访问页](https://oceanwatch.pifsc.noaa.gov/erddap/griddap/ETOPO_2022_v1_15s.html) 与 [`.dds`](https://oceanwatch.pifsc.noaa.gov/erddap/griddap/ETOPO_2022_v1_15s.dds) 均返回 200；`.dds` 显示 `latitude=43200`、`longitude=86400`、`z` 为 Float32。默认 NOAA 主机可用，但这是 **NOAA 镜像/访问服务**，不是 NCEI 主站，属于替代访问路径，必须明确标注来源。

实际下载 URL（未编码形式）：

```text
https://oceanwatch.pifsc.noaa.gov/erddap/griddap/ETOPO_2022_v1_15s.nc?z[(33.0):1:(33.5)][(112.0):1:(112.5)]
```

请求 33.0–33.5°N、112.0–112.5°E；`curl -g` 保留方括号。实测 HTTP 200、`application/x-netcdf`。第一次 13:22:26–13:22:30Z 下载为 **65,512 B**，SHA-256 `d808952c96e647225d47cd441c49fd0a5636da82baffdf5402247d3e5fe10c2c`；随后验证脚本在 13:30:56Z 重跑得到 **65,544 B**、SHA-256 `6f2a776f105aa4fa985211a6c653672f01d49412694c852dcbf9f330d3cf9e57`。两次文件大小和散列不同，是因为响应的 `history` 带有访问时间等元数据；**这个 SHA 是每次响应的证据，不能当静态版本 pin**。数据主体仍是同一数据集。

用 `ncdump -h` 读取第一次响应：

- 合法 NetCDF classic（文件签名 `CDF\x01`），`latitude=121`、`longitude=121`。
- `latitude actual_range=33.0020833333..33.5020833333`；`longitude actual_range=112.0020833333..112.5020833333`。即请求边界附近的格心包含在内，返回坐标略向内偏。
- 全局 ERDDAP 坐标是 `longitude 0.002083..359.997917`（**0–360°**），`latitude -89.997917..89.997917`，步长 1/240°。使用负数经度时必须换算到 0–360；两极附近不覆盖到 ±90，Stage 2 必须显式处理而不能把缺测填成 0。
- 该子集 `z` 为 Float32，121×121，GDAL 3.x `-stats` 得到 min=128.216、max=1655.256、mean=361.227、std=254.101（单位由产品元数据/User Guide 是米）。`z` 变量没有 CF `units` 属性，只有 `long_name=Z`；Stage 2 不能只靠变量属性判断单位。
- `gdalinfo` 按 121×121 推断的 Pixel Size 是 `0.0041322314°`，而坐标变量实际格心间距是 `1/240° = 0.0041666667°`（0.5°/120 个间隔）。这是 GDAL 对缺少 CF bounds 的子集的估计，不可拿它替代坐标变量。裁剪和单位换算必须以 `latitude`/`longitude` 数组为准。

### 2.4 GEBCO_2026：候选核验（没有选作默认、没有完整下载）

官方资料（2026-12-17 抓取，HTTP 200）：

- <https://www.gebco.net/data-products/gridded-bathymetry-data>
- <https://www.gebco.net/data-products-gridded-bathymetry-data/gebco2026-grid>
- <https://www.gebco.net/data-products/gridded-bathymetry/terms-of-use>
- <https://download.gebco.net/>
- DOI 实际 `HEAD` 返回 302，重定向到 BODC 目录。

当前页面明确写 **GEBCO_2026 Grid**、2026 年 4 月发布、15 arc-second、43,200 rows × 86,400 columns（3,732,480,000 points），数据值是格心（pixel-centre）以米为单位的高程；NetCDF4、CF-1.6、2-byte integer、负值为水深。其地理范围页称约 `89°59′52.5″N ... 89°59′52.5″S`、`179°59′52.5″W ... 179°59′52.5″E`。页面说 GEBCO Grid 可假定相对 WGS84；浅水区包含非 mean-sea-level 垂直基准的源数据，需在缓存/导出元数据中保留此限制。它不能用于导航。

GEBCO 的条款值得单列：页面称 “The GEBCO Grid is placed in the public domain and may be used free of charge”，允许 copy/publish/distribute、adapt、commercial exploit；同时 **“Users must” 明确要求致谢**、不得暗示 GEBCO/IHO/IOC 背书、不得误导来源。它与 ETOPO 的 CC0 “无强制署名条件”不同；若后续使用 GEBCO，许可/署名提示不可省。

引用文本（照录页面）：

`GEBCO Bathymetric Compilation Group 2026 (2026). The GEBCO_2026 Grid - a continuous terrain model for oceans and land at 15 arc-second intervals. NERC EDS British Oceanographic Data Centre NOC. doi:10.5285/4f68d5c7-45eb-f999-e063-7086abc036fa`

实测访问（都无需账号/令牌，未下载完整文件）：

| 请求 | 时间（UTC） | 结果 |
|---|---:|---|
| `HEAD https://dap.ceda.ac.uk/bodc/gebco/global/gebco_2026/ice_surface_elevation/netcdf/GEBCO_2026.nc?download=1` | 13:22:53Z，脚本 13:30:59Z | HTTP 200，`application/octet-stream`，`Content-Length: 7466018396`，`Last-Modified` 2026-04-22 14:19:01Z，接受 Range |
| 同一 URL 的 `Range: bytes=0-63` | 13:24:38Z，脚本 13:31:03Z | HTTP 206，64 B，`Content-Range: bytes 0-63/7466018396`；SHA-256 `8540e9ff99aa0a513294421884dd915b53a9707f599cfba865de22a8f3810a44`；HDF5 签名 `89 48 44 46 0d 0a 1a 0a`（因此是 NetCDF4/HDF5） |
| `HEAD .../ice_surface_elevation/netcdf/GEBCO_2026.zip?download=1` | 13:22:52Z | HTTP 200，`application/zip`，`Content-Length: 4252016343`，`Last-Modified` 2026-04-22 14:19:19Z |
| `GET https://download.gebco.net/` 及 `/api/grids`、`/api/formats` | 13:22:59–13:23:37Z | 均 HTTP 200；`/api/grids` 的当前 `gebco_2026_global` 为 EPSG:4326，提供 netcdf/geotiff/ascii 及 png/jpg |

`download.gebco.net` 的官方前端脚本显示邮件是可选的通知方式，没有看到账号登录表单；我没有提交 basket，因此“区域子集生成、异步完成、随后下载”流程**未端到端验证**。官方页还提供 OPeNDAP 入口，但本次只确认页面给了入口，未验证 `.dods`/`.dap` 响应。GEBCO 的 `.nc` 没有计算全文件 SHA，也没有做区域 NetCDF/GeoTIFF 文件结构验证。

## 3. 冻结给后续 Stage 的 provider 契约

### 3.1 稳定 id 与 dataset version id

以下是本文冻结的内部 id。它们是小写字母、数字、下划线和短横线组成的路径安全段；完整 SHA 是版本 pin 的一部分，不得只保存前 12 位。`dataset_version_id` 不是供用户看的品牌名；“官方版本标签”另用字段展示，且 Natural Earth 必须记录标签冲突。

| provider_id | dataset_version_id（本契约） | 官方版本/来源 | pin 状态 |
|---|---|---|---|
| `natural_earth_coastline_110m` | `ne_coastline_110m_sha256_664449b39070027e882abb295974d182afec18ca21107273d17e9e8bf6f64817` | 页面 & ZIP 均为 4.1.0；对象版本见 §1.3 | **完整 SHA 已实测** |
| `natural_earth_coastline_50m` | `ne_coastline_50m_sha256_640f805509b822f57f4840a2e18d9ff2412cf1cf6976124701c2789436166fde` | 页面 4.0.0 / ZIP 4.1.0（冲突） | **完整 SHA 已实测** |
| `natural_earth_coastline_10m` | `ne_coastline_10m_sha256_bfa04cdbcbef07ef90dfca1dabb48062eca29900a113df0f389303e255484017` | 页面 4.1.0 / ZIP 5.0.0-pre9（冲突） | **完整 SHA 已实测** |
| `etopo_2022_surface_60s` | `etopo_2022_v1_60s_surface` | NCEI ETOPO 2022 v1，60″ ice surface GeoTIFF | 文件名、大小、前 512 B SHA 已实测；**全文件 SHA 未做** |
| `etopo_2022_surface_15s` | `etopo_2022_v1_15s`（ERDDAP dataset id） | NCEI ETOPO 2022，15″ ice surface；NOAA PIFSC ERDDAP 子集路径 | 小型子集结构已实测；响应元数据含访问时间，**没有静态全文件 SHA** |
| `gebco_2026_surface_15s` | `gebco_2026_15s`（**仅保留候选 id**） | GEBCO_2026 15″，2026-04 发布 | **不加入 Stage 2 默认可下载清单**；只做 HEAD/Range 核验 |

固定取回地址：

- Natural Earth 的规范对象键是 §1.3 的三个 S3 URL；Stage 2 的 pin 化 GET 可使用 `?versionId=<§1.3 的值>`，当前已对三个版本分别实测 SHA 一致。若未来该参数不可用，必须失败并人工复核，不能默默用无版本 URL 覆盖既有 pin。
- `etopo_2022_surface_60s`：§2.3-A 的 NCEI 60s surface GeoTIFF URL。
- `etopo_2022_surface_15s`：§2.3-C 的 `https://oceanwatch.pifsc.noaa.gov/erddap/griddap/ETOPO_2022_v1_15s.nc`，查询参数按 `z[(south):1:(north)][(west):1:(east)]` 构造；经度须为 0–360。Stage 2 必须把实际请求 URL 保存在 manifest。
- 若 Stage 2 采用 ETOPO 完整 60″ 文件，在首次经用户明确批准完整下载后必须计算并发布本项目的完整 SHA-256；在此之前只能把前 512 B 散列当传输证据，不能把整个对象标成已验证 pin。
- Natural Earth 免费数据在 Stage 2 可以作为“小文件”，但仍由用户明确点击后才下载。ETOPO 60″（约 444 MiB）和 GEBCO（数 GiB）均禁止随着启动或自动预览“顺手”下载。

### 3.2 预期格式、坐标与单位

| id | 格式/容器 | 正式坐标 / 值 |
|---|---|---|
| Natural Earth（三个） | ZIP + ESRI Shapefile；含 README/VERSION/CPG/DBF/PRJ/SHP/SHX | 经纬度 WGS84（WGS 1984 GCS），单位 degree；PolyLine；`.cpg` UTF-8。不是投影坐标，不是米。 |
| `etopo_2022_surface_60s` | GeoTIFF，小端、float32、Deflate（predictor 3），pixel-is-area | WGS84 经纬度 EPSG:4326；1/60°，21,600×10,800；高程米，相对 EGM2008 EPSG:3855。单位不是 WGS84 椭球高；不得自行当作米制投影。 |
| `etopo_2022_surface_15s`（ERDDAP） | NetCDF classic `CDF\x01`（本次返回）；纬度/经度变量，`z` 为 Float32 | 纬度 `degrees_north`、经度 `degrees_east`（0–360），格心坐标；网格分辨率 1/240°；高程米、EGM2008（值变量本身没有 `units` 属性）。 |
| `gebco_2026_surface_15s`（候选） | NetCDF4/HDF5、CF-1.6；或 GeoTIFF/ASCII | 15″ 经纬度；WGS84（可假定）；格心；米，基本 mean sea level 假设/需保留混合基准风险。 |

缓存/manifest 必须保存 `crs`、`vertical_datum`、`resolution`、`units`、`nodata` 和“格心/格边注册（pixel-centre/pixel-is-area）”。ETOPO User Guide 的 `-99999` 是官方 nodata；不能把 0 当缺测。Natural Earth 坐标范围不含 Z/高程。

### 3.3 许可与署名文本（用于 UI/元数据/导出）

```text
# Natural Earth（非强制；建议保留来源）
license_id = natural_earth_public_domain
attribution_required = false
attribution = Made with Natural Earth.
license_url = https://www.naturalearthdata.com/about/terms-of-use/

# ETOPO 2022（CC0-1.0；NCEI 请求引用，not for navigation）
license_id = CC0-1.0
attribution_required = false
attribution = NOAA National Centers for Environmental Information. 2022: ETOPO 2022 15 Arc-Second Global Relief Model. https://doi.org/10.25921/fd45-gt74. Accessed 2026-12-17.
warning = Not to be used for navigation.
license_evidence = https://www.ncei.noaa.gov/access/metadata/landing-page/bin/iso?id=gov.noaa.ngdc.mgg.dem:etopo_2022;view=xml;responseType=text/xml

# GEBCO_2026（若以后作为 fallback 使用；必须致谢）
attribution = GEBCO Bathymetric Compilation Group 2026 (2026). The GEBCO_2026 Grid - a continuous terrain model for oceans and land at 15 arc-second intervals. NERC EDS British Oceanographic Data Centre NOC. doi:10.5285/4f68d5c7-45eb-f999-e063-7086abc036fa
not_for_navigation = true
```

不要只把 `license_id` 存进缓存而不保存当时的许可 URL、抓取日期和 attribution 文本；引用日期用实际访问日期。许可元数据不改变数据数值；ETOPO 的 EGM2008 与 GEBCO 的假定基准也不可静默互换。

### 3.4 下载、失败、离线与缓存的 Stage 2 契约

本节是 **Stage 2 必须实现** 的行为，Stage 0 没有实现。括号中的数值是建议的初始配置，Stage 2 可以经测试/配置调整，但必须保持显式、可记录、可覆盖默认值。

1. **不自动联网**：空工程、启动、无模型、已有工程、渲染、打开缓存都不得隐式启动 provider 下载。`auto_download=false` 是默认值。没有缓存/本地文件时仍然打开地图区域、坐标框和已有层，显示“尚无地形/海岸线数据”，不得伪造占位数据。
2. **用户授权**：下载前显示 provider_id、上游许可、目标分辨率、版本/哈希状态、可见的估算大小或“未知”，以及将写入的是用户缓存还是工程目录。只有用户显式动作后才发请求。首次可用下载前要经过许可提示；超过（建议）8,000,000 B 或大小未知的 GEBCO/ETOPO 60″ 下载必须再次确认，不能点一次“获取地图”就顺带下载全部。对大文件默认单次硬上限建议 512,000,000 B；超过或要下载 GEBCO 必须用户显式提高配置并显示实际大小，且失败不得写终态缓存。此阈值不改变 15″ 子集按用户选择区域大小而变的可能。
3. **网络限制**：只允许 HTTPS 和 provider 清单中的 host；重定向最多 3 次且最终 host 仍在清单内，记录 `final_url`。连接超时建议 10 s；读/空闲超时建议 30–60 s 无字节；大文件允许总时长超过短超时，但必须有可取消进度。临时网络错误/HTTP 408/429/5xx 最多 2 次指数退避重试并尊重 `Retry-After`；404、403、校验收到的格式/哈希错误不重试。取消后停止读取并清理 `.part`。
4. **HTTP/大小/范围**：普通 GET 只接受 200；Range 只接受 206 并检查 `Content-Range` 的起止值和总长。若请求 Range 却收到 200，应在读取正文之前关闭，不能把 7 GB 全球文件读进内存/磁盘。下载前若 `Content-Length` 存在且大于上限，立即拒绝；若无长度，按流式计数，超过预期大小/上限就中止。`Content-Type` 只作初筛，不作格式证明。
5. **校验**：所有落盘都写用户缓存中的 `.part` 临时文件并同步计算 SHA-256。Natural Earth 必须检查完整 SHA、ZIP CRC（`testzip`/等价）、7 个精确成员名、解压后总大小上限和路径穿越（拒绝绝对路径、`..`、多余路径）；读取 `.shp` 头、`.prj`、`VERSION.txt` 作辅助检查。ETOPO 60″ 必须检查 TIFF 魔数、宽高（21,600×10,800）、数据类型、CRS/GeoTIFF GeoKeys（4326、3855）、地理范围、nodata 和完整 SHA（全 SHA 尚待 Stage 2 首次授权下载后补入 manifest）。ETOPO 15″ 子集必须检查 NetCDF 魔数（本路径实测 classic CDF1，也要支持合理的 HDF5/NetCDF4 分支）、维度与正数经纬度坐标、坐标落点在请求区域附近、`z` 维度和有限值；记录实际坐标范围，不能只信文件后缀。检查失败一律拒绝发布缓存。
6. **缓存原子发布与状态**：路径建议  
   `<platformdirs user_cache_dir("seiscanvas")>/geo/<provider_id>/<dataset_version_id>/...`。  
   用户显式引用的文件不自动复制覆盖；缓存写入先 `.part`，所有校验通过后原子重命名，再写/更新 `manifest.json`（`validated=true`, `validated_at`, `sha256`, `bytes`, `source_url`, `final_url`, `retrieved_at`, `http_status`, `content_length`, `format`, `crs`, `vertical_datum`, `resolution`, `license_id`, `attribution_text`, `actual_bounds` 等）。**仅存在文件不等于 available**；没有有效 manifest 或哈希不符就视为不可用。读取时验证 manifest 和文件摘要（至少打开/缓存载入时）。失败的 `.part` 和 manifest 不能显示为可用；记录实际/期望 SHA 的差异和原因。清理 `.part`。  
   对 ERDDAP 15″ 的动态响应 SHA：保存在该缓存对象的 manifest 里作为本地文件身份；不要拿新响应的 SHA 去和上次的静态断言比较。对 NE 全文件/今后补全的 ETOPO 60″全文件：manifest 中预先固定的 SHA 必须严格相等。
7. **离线与 fallback**：严格优先级是 **显式用户文件 > 已验证缓存（同 provider/version）> 用户已授权的下载 > 无数据状态**（与设计 §6 一致）。断网时只用已校验的显式本地文件/缓存，不发起网络；没有资源就保留已有预览并提示，地图仍显示坐标框。任何下载 HTTP/许可/网络失败都不得自动改成低分辨率、旧版本或 GEBCO；如提供备选路径（例如 ETOPO NCEI 503 后使用同一 ETOPO 2022 v1 15″ 的 NOAA ERDDAP 路径），必须是预先列出、用户可见的同数据源备用入口，且记录它的来源。GEBCO 是不同产品，只能由用户明确选择，不能静默替代。用户上传 SHP/GeoJSON/NetCDF/GeoTIFF 的离线导入必须可用；上传错误要具体（缺 `.shx`/`.dbf`、CRS 无法识别、损坏 ZIP、超大小等），不能把错误文件当空图层。
8. **错误反馈**：API/UI 错误至少区分 `provider.offline`、`provider.timeout`、`provider.http_<status>`、`provider.too_large`、`provider.cancelled`、`provider.checksum_mismatch`、`provider.invalid_format`、`provider.unsupported_crs`、`provider.permission_or_license`，附简短可操作说明和是否可重试；堆栈只写日志。保留旧图，不得用不可用/部分结果覆盖当前预览。下载任务不得阻塞 API 事件循环。
9. **不打包大数据**：Stage 1/2 不把高分辨率全球网格打进 wheel；不向仓库提交本 Stage 的 ZIP、tif、nc 或临时文件。自然地球小海岸线可作为“明确允许的小型资源”另行评估，但本 Stage 0 没有决定打包它，也没有数据文件入库。

### 3.5 Stage 2 还必须完成的工作

- 选择并实现 `platformdirs` 等用户缓存根、目录命名、manifest schema、清理/损坏修复、离线读取；本文只给了契约，未写缓存代码。
- 为 ETOPO 60″ 全文件补充 SHA-256（需要用户明确同意的一次完整下载），之后把该 SHA 变成严格 pin；对 GEBCO 若启用也同样处理。不要把这次的前 512 B sha 误标成全文件校验。
- 实现区域裁切/子集：对 ERDDAP 15″ 检查经度 0–360 和边界取整；对全 60″ GeoTIFF 做真实坐标裁剪，按坐标数组选格，明确实际 bounds 与 nodata；不能只按像素索引猜。保留请求 bounds 与实际 bounds。
- 实现并测试 Natural Earth 解压/Shapefile 读取/CRS 检查/跨日期线处理；检查 110m bbox 的轻微超界，不要把浮点溢出当攻击或损坏。
- 实现 UI 的许可展示、来源/访问日期/哈希/许可元数据导出；实现“用户同意才下载”和不可用状态；与真实数据渲染验收结合，不用占位地形或随机数值。
- 写自动化测试：无网启动、404/500/503、超时、取消、`Content-Length` 超上限、截断 ZIP、CRC 错、成员缺失/多余、Zip Slip、SHA 错、ETOPO CRS/单位错、边界取整、0–360 经度、poles、缓存失败不发布、旧图保留、离线已有缓存可用、用户本地文件优先、不得静默换 source/version。把 Stage 0 的脚本作为 opt-in 网络 smoke test，而不是单元测试的联网依赖。

### 3.6 未解决的风险与不要假装已解决的事项

- **URL 和版本可变性**：Natural Earth S3 对象可被覆盖（我们所见的对象是 2021 年写入），`versionId` 是实测的强 pin 但非文档性不可变保证；页面版本/ZIP 版本还冲突。ETOPO 文件名含 `v1` 但没有本次完整 SHA；NCEI 有迁移/503 的历史。任何缓存都需要 SHA+manifest，并在取回失败时 fail closed。
- **NOAA 主路径当天 503**：NCEI 推荐的 THREDDS/NetCDF 与 Grid Extract 后端不可用，PIFSC ERDDAP 可用。ERDDAP 是同一个 ETOPO 产品值的 NOAA 服务路径，但不是 NCEI 主站；其服务、数据集 id、可用期和元数据可能变化，且区域子集 SHA 因时间戳不稳定。不能把它描述成“NCEI 官网直接下成功”。
- **全文件 SHA 空缺**：ETOPO 60″ 只有 512 B 前缀散列、大小、时间戳；GEBCO 只有 HEAD/64 B 签名。没有完整文件 SHA 的不能冒充 fully pinned；Stage 2 的首次真实下载校验是后续门槛。
- **许可细节**：Natural Earth 的 “public domain” 是发布方声明，未声称 SPDX；GEBCO 的 public-domain 条款额外强制致谢并禁止背书。ETOPO 的 CC0 在 ISO 元数据可查，但主产品页不直接显示。发布前应重新读当时的许可；不把本文件当法律意见。
- **坐标/注册语义陷阱**：ETOPO 15″ ERDDAP 用 0–360 经度、格心，`z` 无 `units`；60″ GeoTIFF 的 tiepoint/pixel scale 和 15″ NetCDF 的数组表示不同；`gdalinfo` 对缺 CF bounds 的子集报的 pixel size 与坐标间距不一致。Stage 2 必须基于坐标变量/原始 GeoTIFF 标签验证，不能直接信任自动推断。
- **Natural Earth 范围**：coastline 不包含全部 minor islands，也不是行政边界/断裂数据；50m/10m 的版本文档冲突见 §1.1。行政边界、断裂、台站/地震数据在本文没有完整 provider 验证；本地导入是它们的当下路径。
- **未做的验证**：没有完整下载 ETOPO/GEBCO、没有验证 GEBCO 区域下载队列/OPeNDAP、没有验证 NCEI THREDDS 在服务恢复后是否给出同样文件、没有在 Windows/Linux 测试、没有测试代理/企业防火墙/离线，也没有实现 Stage 2 的缓存/裁切/渲染。

## 4. 复现命令与脚本

### 4.1 手工 curl 检查（repo 外临时目录）

以下均为本次实际使用过的命令形状（URL 用表内完整值；输出摘要见 §1、§2）：

```bash
cd "$REPO_ROOT"   # any SeisCanvas checkout
TMPDIR_GEO=$(mktemp -d /tmp/seiscanvas-geo.XXXXXX)

# Natural Earth：HEAD 最后修改/大小，再 GET 到临时目录
curl -sSIL --max-time 45 --connect-timeout 15 \
  -A 'SeisCanvas-Stage0/0.1 (+provider-verification)' \
  'https://naturalearth.s3.amazonaws.com/110m_physical/ne_110m_coastline.zip'
curl -sS -L --max-time 120 --connect-timeout 15 \
  -A 'SeisCanvas-Stage0/0.1 (+provider-verification)' \
  -D "$TMPDIR_GEO/headers.txt" -o "$TMPDIR_GEO/ne_110m_coastline.zip" \
  -w 'http_code=%{http_code} content_type=%{content_type} size_download=%{size_download} time_total=%{time_total}\n' \
  'https://naturalearth.s3.amazonaws.com/110m_physical/ne_110m_coastline.zip'
unzip -t "$TMPDIR_GEO/ne_110m_coastline.zip"
unzip -l "$TMPDIR_GEO/ne_110m_coastline.zip"
unzip -p "$TMPDIR_GEO/ne_110m_coastline.zip" ne_110m_coastline.VERSION.txt
unzip -p "$TMPDIR_GEO/ne_110m_coastline.zip" ne_110m_coastline.prj
shasum -a 256 "$TMPDIR_GEO/ne_110m_coastline.zip"

# 实际还下载了 50m、10m ZIP；版本化 URL 的验证方式：
curl -sS -G --max-time 100 \
  --data-urlencode 'versionId=bfe13oET4y5D2LgIT1XQFxya38nMaYlc' \
  'https://naturalearth.s3.amazonaws.com/110m_physical/ne_110m_coastline.zip' \
  -o "$TMPDIR_GEO/ne_110m_version_probe.zip"
shasum -a 256 "$TMPDIR_GEO/ne_110m_version_probe.zip"

# ETOPO 2022 60s global surface：只看 HEAD + 前 512 B
curl -sSIL --max-time 45 --connect-timeout 15 \
  'https://www.ngdc.noaa.gov/mgg/global/relief/ETOPO2022/data/60s/60s_surface_elev_gtif/ETOPO_2022_v1_60s_N90W180_surface.tif'
curl -sS -L --max-time 45 --connect-timeout 15 -r 0-511 \
  -o "$TMPDIR_GEO/etopo_first512.bin" \
  'https://www.ngdc.noaa.gov/mgg/global/relief/ETOPO2022/data/60s/60s_surface_elev_gtif/ETOPO_2022_v1_60s_N90W180_surface.tif'
shasum -a 256 "$TMPDIR_GEO/etopo_first512.bin"

# ETOPO 2022 15s 区域子集（成功；-g 使 [] 不参与 curl glob）
curl -sS -g -L --max-time 120 --connect-timeout 20 \
  -o "$TMPDIR_GEO/etopo_2022_v1_15s_subset.nc" \
  'https://oceanwatch.pifsc.noaa.gov/erddap/griddap/ETOPO_2022_v1_15s.nc?z[(33.0):1:(33.5)][(112.0):1:(112.5)]'
ncdump -h "$TMPDIR_GEO/etopo_2022_v1_15s_subset.nc"

# GEBCO_2026 global NetCDF：HEAD + 前 64 B（不是完整下载）
curl -sSIL --max-time 60 --connect-timeout 15 \
  'https://dap.ceda.ac.uk/bodc/gebco/global/gebco_2026/ice_surface_elevation/netcdf/GEBCO_2026.nc?download=1'
curl -sS -L --max-time 45 --connect-timeout 15 -r 0-63 \
  -o "$TMPDIR_GEO/gebco_first64.bin" \
  'https://dap.ceda.ac.uk/bodc/gebco/global/gebco_2026/ice_surface_elevation/netcdf/GEBCO_2026.nc?download=1'
```

实测 Grid Extract ArcGIS 503 的查询参数（`curl -G --data-urlencode`）：`bbox=107,30,117,40`、`bboxSR=4326`、`size=601,601`、`imageSR=4326`、`format=tiff`、`pixelType=F32`、`interpolation=RSP_NearestNeighbor`、`compression=LZ77`、`renderingRule={"rasterFunction":"none"}`、`mosaicRule={"where":"Name='ETOPO_2022_v1_60s_surface'"}`、`f=image`；endpoint 是 `https://gis.ngdc.noaa.gov/arcgis/rest/services/DEM_mosaics/DEM_all/ImageServer/exportImage`。返回的是 503 HTML，不是有效 GeoTIFF。产品页的 `Grid Extract` HTML、THREDDS catalogs 均按官方页面给出的链接请求。

### 4.2 `scripts/verify_geo_providers.py` 的实际运行

脚本是 opt-in 开发验证，不进入安装包；只导入标准库，通过 `tempfile.TemporaryDirectory` 在系统临时目录写入并退出时删除。它不会向仓库写入数据、不会发起完整全球文件下载。运行：

```bash
python3 scripts/verify_geo_providers.py
```

2026-12-17 的这次完整运行（输出在 repo 外日志，退出码 `0`）：

```text
utc_start=2026-12-17T13:29:17Z
utc_end=2026-12-17T13:31:03Z
RESULT=PASS

Natural Earth: three versionId GETs all HTTP 200; SHA-256 and exact 7 ZIP members pass.
ETOPO 60s: HEAD 200, Content-Length 465969062; Range 206, 512 B,
  sha256 8d5f421bd1c1d186239d6bdbd3a8b2c312599b02837fb6d9787183ba65f40ab2.
ETOPO 15s ERDDAP subset: HTTP 200, 65544 B, CDF classic, dims [121, 121];
  per-response sha256 6f2a776f105aa4fa985211a6c653672f01d49412694c852dcbf9f330d3cf9e57.
GEBCO 2026: HEAD 200, Content-Length 7466018396; Range 206, 64 B, HDF5;
  first64 sha256 8540e9ff99aa0a513294421884dd915b53a9707f599cfba865de22a8f3810a44.
```

脚本的 `--help` 只打印说明，不联网。它只是时点 smoke test，不代替 Stage 2 的离线/失败注入单元测试；其硬编码 pin 若上游更新应报告失败/需要人工复核，不可静默放宽断言。运行后临时目录已被 `TemporaryDirectory` 清理（本次日志中的 `.../T/seiscanvas-geo-verify-kgmd8tm4` 已不存在）。

### 4.3 同日后续复核（实际失败，不隐藏）

同日 13:38:09Z–13:39:29Z 再次运行脚本得到 `RESULT=FAIL (1 checks)`：Natural Earth 三个
版本化 GET、ETOPO 15″ ERDDAP 子集（HTTP 200，65,544 B，CDF classic，121×121）和
GEBCO `HEAD`/Range 仍通过；仅 ETOPO 60″ 的 Range 请求报
`<urlopen error EOF occurred in violation of protocol>`。13:39:33Z–13:41:13Z 再跑得到
`RESULT=FAIL (2 checks)`：ETOPO 60″ 的 `HEAD` 与 Range 都报同一 TLS EOF；其余检查
仍通过（脚本退出码因此为 1）。随后约 13:42Z 用 `curl -sSIL` 直接访问 ETOPO
60″ 同样以 `LibreSSL SSL_connect: SSL_ERROR_SYSCALL` 失败。

这证明“当时已验证”不是永久可用性保证，也不否定 13:29 首次运行的真实成功结果；
它恰好说明 Stage 2 必须实现本文件 §3.4 的失败、重试和离线已有缓存契约，不能把
单次成功的下载当作永久可用服务。该次复核没有改变 Natural Earth、ERDDAP 子集
或 GEBCO 的既有观测；没有在仓库写入任何下载数据。

## Stage 0 结论

**已验证**：Natural Earth 1:110m、1:50m、1:10m coastline ZIP 均从官方 AWS `naturalearth` 桶匿名完整取回（HTTP 200），大小分别为 85,352 / 455,936 / 3,069,451 B，完整 SHA-256 已记录；均通过 ZIP CRC、恰好 7 个 shapefile 配件、WGS84 `.prj`、UTF-8 `.cpg` 检查。S3 `versionId` 取回的三个哈希一致；但官方网页的下载链接当前 404/500，且 50m/10m 的网页版本号与 ZIP 内 `VERSION.txt` 冲突，故必须用内容哈希而非版本标签 pin。

**已验证**：NOAA ETOPO 2022 是当前 NCEI 版本，ISO 元数据明确 **CC0-1.0**、请引用、不可用于导航；60″ global surface GeoTIFF 的 HEAD 200、`Content-Length=465,969,062`，Range 206 且前 512 B 是合法小端 TIFF（哈希记录在档）。NCEI 主站当天给出的 THREDDS/Grid Extract 后端返回 503；通过 NOAA PIFSC ERDDAP 的 **ETOPO 2022 15″ ice-surface** 小区间实际下载到 65,512 B/65,544 B 的合法 NetCDF classic（121×121，WGS84 经纬度、0–360 经度、格心、高程米），HTTP 200，且用 `ncdump` 检查了范围。这个 NOAA ERDDAP 是已验证的替代访问路径，不是 NCEI 主站；其响应带访问时间，SHA 不稳定，不能做静态 pin。ETOPO 60″ 完整文件 SHA 尚未计算；GEBCO_2026 只 `HEAD`+64 B Range 验证（NetCDF4/HDF5，7,466,018,396 B），没有完整下载或区域子集端到端验证。

**下一步（Stage 2）**：保留本文件的 provider IDs/许可/引用文本和失败契约；先实现（1）显式用户同意与不自动下载、（2）源/格式/坐标/哈希验证和原子缓存发布、（3）默认区域的地形子集与离线已有缓存路径。优先使用 ETOPO 2022 15″ NOAA ERDDAP 小区域子集；ETOPO 60″ 全球文件只在用户明确同意后作为全球/离线缓存候选使用；在任何完整 ETOPO 下载后补齐全文件 SHA。不要把 GEBCO 设为自动 fallback，也不要让 NCEI 503 变成静默换源。Stage 2 完成前，所有缓存、裁切、渲染功能均仍是待实现项。
