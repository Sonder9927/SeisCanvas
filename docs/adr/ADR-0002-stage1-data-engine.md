# ADR-0002：Stage 1 数据引擎与科学计算的实现决策

- 状态：Accepted（Stage 1 本机验收通过；用户已确认）
- 日期：2026-12-17
- 范围：仅 Stage 1。不改变规范基线中的需求、科学定义或后续阶段范围。
- 规范基线：[SeisCanvas v0.1.0 Design Specification](../design/SeisCanvas-v0.1.0-Design.md)
- 验证记录：[STAGE-1.md](../validation/v0.1.0/archive/STAGE-1.md)
- 前置决策：[ADR-0001](ADR-0001-stage0-skeleton.md)

## 背景

Stage 1 的交付是统一数据模型、输入适配器、工程配置，以及能在没有渲染器时
独立验证的科学计算：单位/坐标、有效域、插值、水平切片、基础垂直剖面、
参考速度及绝对/相对转换。Stage 0 的默认空工程、预览、像素坐标往返、API
边界和 wheel 打包必须保持不变。

Stage 1 **不**绘制模型数值图、不做切片交互控件、不改变投影、不下载地理
资源、不实现 CPT/色标/导出/保存或三栏工作台。因此本阶段没有把这些未实现
能力伪装成 UI 状态。

## 决策

### D1 — 统一对象与保留来源

- [`SeismicModel`](../../src/seiscanvas/core/model.py) 组合 `xarray.Dataset`、
  `GridTopology` 和 `ModelProvenance`。坐标维度按
  `(depth|period, latitude, longitude)` 或散点的 `(point,)` 规范化；变量、单位、
  原始单位、表示形式、物理量、参考规则和转换说明集中在模型对象中。
- 读入的每个源文件记录路径、流式 SHA-256、大小、用途、显式层级和层级数值。
  provenance 保存原始变量/全局属性、配置快照、经度分支、转换步骤和警告。
  输入文件只读，测试核对字节不变。
- `SeismicModel` 不缓存参考值或显示掩膜；它们是调用者显式计算的独立对象。
  显示掩膜、参考区域和地图区域不共享状态。
- 工程仍为 `version = 1`，软件版本保持 `0.1.0`。新增字段都有默认值，Stage 0
  的默认空工程和 `validate` 结果不变（除成功信息增加 `models=0`）。

### D2 — 配置驱动，禁止猜测

[`schema.py`](../../src/seiscanvas/project/schema.py) 增加 `[[models]]`、
模型文件、变量覆盖 `variables`、`reference`、`section` 和 `station` 图层。
规范 §9.2 的模型字段均有对应项；`topology`、`variable_map`、`axis_map` 是为
明确表达导入解释而增加的字段。所有 section 仍是 strict + `extra="forbid"`。

- 模型必须有 `path` 或 `files` 且不能同时给；文件级 `depth` 与 `period`
  不能混用、不能重复；`view.model` 必须存在，`view.depth`/`period` 不能同时给；
  `reference.stations` 必须解析到一个 station 图层；station_hull 区域必须提供台站。
- `units.depth`/`units.period` 与每个变量单位必须显式给出（NetCDF 可采用
  变量/坐标的 `units` 属性）。不从 `f010` 之类的文件名推断周期，不从
  数值大小推断米/千米，不从变量名推断绝对/相对。
- `representation` 默认 `unknown`；只有已知绝对/相对速度语义才能做参考转换。
  `view.mode = relative` 遇到绝对值且没有参考配置，`validate` 给出警告；
  转换函数本身拒绝未知表示、非速度量和非法参考值。
- `interpolation.extrapolate = true` 在 v0.1.0 直接拒绝；`section` 端点必须
  不同、深度范围严格递增；`colormap.range_mode = fixed` 必须给合法范围。
- 模型内部 `depth` 向下为正、单位为 km；基准面以上可为负。`depth_positive = "up"`
  的输入在读入时取负号，并把声明记入 provenance；`depth_datum` 只记录，不跨
  基准换算。

### D3 — 经度分支与单位

- 内部经度为东正、纬度北正，默认地理 CRS EPSG:4326；其他 CRS 通过 pyproj
  显式转换。`unwrap_longitudes` 对一组经度取最小圆弧并移动到最近中心的分支，
  跨 180° 的输入（例如 179/−179）保留为 179/181，不按取模排序撕裂。
  `align_longitude_to_interval` 让查询和台站经度落入模型相同分支；工程/模型
  保留原经度分支（NZ 的 `[169, 181, -44, -33]` 不被折回）。
- `units.py` 采用显式换算表：depth→km，period→s（频率只在单位与物理定义明确
  时按倒数换算），angle→deg，velocity→km/s，relative fraction/percent→%。
  未识别的通用单位保留但不会静默改动；单位类别与表示形式不兼容时报错。
  不支持的无量纲相对量不会被当作速度。
- 表格、NetCDF 的单位转换都由同一组函数完成；`VariableMetadata` 保留原始单位、
  原始表示和转换说明。测试覆盖米/千米、m/s→km/s、ms→s、fraction→%、向上深度。

### D4 — 三套拓扑及缺失节点

- **规则网格**和**非等间距直角网格**根据坐标组合重建，行序无关；保留原坐标
  节点，不强制等间距重采样。**非完整直角网格**必须显式 `topology = "grid"`，
  缺少的组合成为 NaN；`auto` 只有在行数恰好等于经度唯一值×纬度唯一值（及
  层数）时才判为 grid，否则判为 scatter（带层轴的 scatter 会直接提示）。
- **散点**保留 `point` 维度，不膨胀为经纬度笛卡尔积。插值先映射到球形
  等面积平面（R = 6 371 008.8 m；x = R·Δλ，y = R·sin φ），再做 Delaunay
  线性三角插值/最近邻/精确节点匹配。
- **三维散点**没有可靠支撑的四面体实现，读取和采样均明确报错，不把 2-D
  三角结果冒充 3-D。NetCDF/表格的 scatter 也只接受二维（无 depth/period 轴）。
- **缺口**：网格线性插值要求参与模板的全部节点有效，否则返回 NaN；`nearest`
  不做跨洞填补。散点三角化保留全部节点（包括被 mask 的节点），只有三个顶点
  都有效的三角形才参与采样或积分，因此不会因为过滤无效节点后重新三角化而
  跨越内部缺口。精确有效节点仍返回其值；精确无效节点不从邻近节点填补。
- 最小外接域是矩形坐标范围（网格）或全部散点凸包（散点）。两者都不外推；
  域外、层范围外返回 NaN。散点凸包不等价于物理有效域，`valid_mask` 和
  调用者的显示/区域掩膜仍分别生效。
- 散点的算法边界写入后续限制；`pixel` 渲染用的显示插值网格（Stage 2）不是
  这些科学采样的替代品。

### D5 — 显示掩膜

`compute_display_mask` 的 `auto` 次序按规范：原生 `valid_mask` →
已绑定的 station hull → 全有效模型域。无论哪一种，最后都与原生有效性相交。
显式 `station_hull`/`valid_mask`/`polygon` 缺少来源时抛 `MaskError`，不静默
退回 full。station hull 至少需要三个去重、非共线的有限坐标点。参考区域和
显示掩膜分别计算；改变显示掩膜不改变 Vref。测试覆盖 3-D 水平掩膜的广播。

### D6 — 参考速度

`compute_reference` 实现 `horizontal_mean` 和 `explicit`（标量或每个原生
层级一个值，层级必须完整匹配）。`horizontal_mean` 支持 `auto`、`model`、
`valid_mask`、`station_hull`、`map_region`、`area_weighted`/`arithmetic`：

- `auto` 次序：有效 station hull → 原生 valid_mask → 全有效模型域；报告
  `region_used`、`region_reason` 和 notes。显式区域无效必须报错。
- 只在显式选择 `map_region` 时使用传入地图框；地图缩放、显示掩膜、色标、
  DPI 和预览像素不参与参考值。`auto` 的其他区域不随 `map_region` 变化。
- **规则/非等间距网格 area_weighted**：用相邻节点坐标中点构造节点代表单元
  （Voronoi 型的可分离矩形单元），其球面面积为
  `R²·Δλ·(sin φ_hi − sin φ_lo)`；只对有效节点求和，边界用 Shapely 与 station
  hull/map 框求交，部分单元按交集面积参与。权重定义、面积和分母在
  `ReferenceProfile.areas_m2` 及算法名中可见。
- **散点 area_weighted**：在等面积平面构造 Delaunay 三角网，对有效三角形按
  线性场做重心积分，并可被 station hull/map 区域裁切。积分面积是平面等面积
  面积；不把节点算术平均称为面积平均。若无有效面积或无法可靠积分，返回/报出
  明确失败，不静默改用算术平均。
- 台站集合仅来自调用时指定的那个 station layer；隐藏图层不改变计算。台站先
  按模型经度分支对齐，再计算凸包，因此跨 180° 的台站不会断开。
- 每个 depth/period 层级有自己的 Vref。`ReferenceProfile` 保存模型/变量、单位、
  方法、请求/实际区域、原因、层级、值、面积、台站 ID 和积分算法。
- 变换公式为 `100·(V−Vref)/Vref`，逆变换为 `Vref·(1+dV/100)`。已为相对
  表示时再次请求相对变换是无操作（不会重复计算）；已有绝对表示时再次请求
  逆变换也是无操作。参考值必须有限、严格为正；NaN、零、负值禁止用于变换。
  只有速度量且表示形式已知时才允许转换；转换记录在变量 metadata 和
  provenance 中。
- 本阶段显式参考只支持 TOML 中的标量或完整层级数值；外部参考文件/NetCDF
  内嵌 `*_reference` 变量的自动绑定留待后续，见限制。

### D7 — 切片与基础垂直剖面

- `horizontal_slice` 对原生层直接返回坐标 DataArray，对非原生层按 `linear`
  采样并设 `attrs.interpolated_level`；层级按实际坐标比较，不假定等距。
  2-D 模型不接受层级；散点需要显式一维目标坐标；超出原生层范围全为 NaN。
- `native_levels` 返回有至少一个有效节点的层，层数可为任意非均匀间隔。
- `vertical_section` 只支持有 depth 轴的模型；沿 WGS84 大地测量线（pyproj
  `Geod`）按累计距离等间隔采样，输出 `(depth, distance_km)`，坐标带每个采样
  点的经纬度、距离、起终点和方位。端点顺序决定方向；采样数 2–10001。
  只取 `depth_range` 内的原生深度层，不外推层级；模型水平域外的点是 NaN。
  几何距离的独立真值来自 WGS84 子午圈曲率半径的高精度数值积分，不使用 API
  自身验证自身。地图上投影路径的绘制属于 Stage 2。

### D8 — 适配器的解释规则

- 表格：有/无表头、逗号/空白/Tab/单字符分隔符、注释、可配置缺测标记、列名
  映射或位置映射、忽略列、多文件显式 depth/period；文件级 level 元数据必须与
  文件内层级一致。相同坐标且数值相同的重复行合并；同坐标不同值报冲突，不平均。
  字符串台站身份列可以读取；坐标/层级/掩膜列必须仍为数值。
- NetCDF：CF 风格单位属性可以作为设置单位的来源；`axis_map` 支持非标准
  轴名，`variable_map` 支持非标准变量名；维度转置后按规范顺序重建，坐标和
  数据一起排序；全局/变量属性保留；`valid_mask` 可以是二维、随深度广播。
  仅支持 NetCDF 型 `.grd`；其他网格变体明确不支持。多个文件时每个文件只允许
  一个层级，并且需要显式的 `period`/`depth` 元数据；坐标、变量和单位必须一致，
  层级重复则拒绝合并。
- 时间、深度基准、相对/绝对语义、模型物理量语义和未知 CRS 都不能从数据
  任意推断；没有足够信息时让用户声明。
- 读入器不修改输入文件；失败信息包含模型 id、文件/坐标/字段位置。数据路径
  相对工程文件目录解析，不依赖当前工作目录。

### D9 — CLI、API 与 UI 的最小集成

- `seiscanvas validate` 在 schema 解析后加载全部模型和 station 图层、运行
  配置/变量/层级检查；错误非零退出并指出模型或台站 id。没有模型的默认工程
  保持原有成功输出并增加 `models=0`。
- `seiscanvas web` 在服务启动前加载数据；失败直接报“工程数据无效”，不会
  开一个表面成功但不可用的服务。
- `/api/project` 返回 `models: [...]` 与 `station_layers: [...]`，内容是真实
  加载的摘要（拓扑、维度、层级、变量、来源 SHA、经度分支）；新增
  `GET /api/models/{id}`（未知 id 为结构化 404）。
- `/api/query` 仍只做坐标查询，`value` 仍为 null。有模型数据时状态为
  `not_rendered`，没有模型时为 `no_model`；不声称已算出像素值。
- 前端只是显示已加载模型名称/变量和 Stage 1 状态，加 Stage 1 标签；**不**
  添加未实现的数值渲染、切片、色标或导出控件。预览仍是 Stage 0 的坐标框。

### D10 — 验证方法

- 以解析线性场验证 2-D 双线性/3-D 三线性、非等间距网格和三角插值；以高斯
  峰场检验不超调和网格细化误差下降；用数值积分与球面解析面积验证面积权重、
  部分单元和跨日界线；用独立的 `scipy.integrate.quad` 数值积分子午圈曲率半径
  核对大地测量距离。
- 所有面积、台站凸包、线性场均值等都有独立几何/解析基准，而不是拿同一个
  实现算两次。测试覆盖乱序、转置、缺洞、NaN、边界、不可用参考区域和错误单位。
- 逐项验收证据、真实命令结果和限制见 [STAGE-1.md](../validation/v0.1.0/archive/STAGE-1.md)。

## 后果与限制

- Stage 2 需要在此数据对象/采样接口上实现模型图层、色标、切片 UI 和地图
  投影曲线；本阶段已有的 API/预览坐标契约保持兼容。
- 三维散点、散点多面体/四面体插值明确缺失；三维网格需要完整可分离的
  `(depth, latitude, longitude)` 支撑。缺失节点网格必须显式声明，不会被
  悄悄补全。
- 参考值的显式文件/NetCDF 变量绑定、更多参考区域、时间/深度基准的跨基准
  换算、外部数据提供方、非 mercator 投影、真实用户数据/TPWT/FFT/MCMC 的
  验收都不在 Stage 1 的已实现声明内。
- 尚未在本机用真实用户数据集验收；没有用户文件，所以真实数据项保持 pending，
  不生成实测结论。
- 跨平台 wheel 与浏览器覆盖仍受 Stage 0 的本机限制；Stage 1 未扩大该保证。
