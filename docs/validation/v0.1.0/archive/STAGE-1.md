# SeisCanvas v0.1.0 — Stage 1 验证报告

| 项目 | 内容 |
|---|---|
| 阶段 | Stage 1：数据引擎与科学计算 |
| 日期 | 2026-12-17（Asia/Shanghai） |
| 验收状态 | **本机自测验收通过；用户已确认并进入 Stage 2** |
| 版本 | 0.1.0（Stage 1 验收候选，不是已完成的 v0.1.0 发布） |
| 规范基线 | [`docs/design/SeisCanvas-v0.1.0-Design.md`](../../../design/SeisCanvas-v0.1.0-Design.md)，SHA-256 `90982969ed95ff5f36624f94f2d0c95df25394ab3c4dfc89c54cd1bd643c244b` |
| 实现决策 | [`ADR-0002`](../../../adr/ADR-0002-stage1-data-engine.md) |
| 前置阶段 | [`STAGE-0.md`](STAGE-0.md)（用户已确认） |
| 规范基线完整性 | 未修改；本报告运行前再次核对 SHA-256 与上表一致 |

> 本报告只声称 Stage 1 的验证结果，全部命令结果都来自本次本机实际运行。
> **尚未用任何真实用户数据集验收**；没有 TPWT、FFT 或 MCMC 文件。真实数据
> 项保持 pending，不把合成测试写成实测成果。

## 1. 目标、边界与完成情况

Stage 1 按规范 §4、§5 与 §12 实现：统一数据模型、单位/坐标系和来源记录；
表格/NetCDF 适配器和工程配置；规则、非等间距、缺测节点网格和二维散点的
采样；显示掩膜、水平切片、基础垂直剖面；参考速度及绝对/相对转换；并将
`validate` / `web` 接到真实数据加载上。

本阶段**完成**：

- [x] `SeismicModel` + `GridTopology` + `ModelProvenance`，源文件 SHA-256/大小、
  变量原始/内部单位、表示形式、经度分支、转换说明。
- [x] `[[models]]`、`files`、变量覆盖、`reference`、`section`、station 图层的
  Pydantic strict schema；原 Stage 0 空工程仍有效。
- [x] 表格导入（空白/逗号/Tab/单字符、表头或 columns、注释、缺测、忽略列、
  CRS、深度/周期/速度/相对单位、单文件/多文件、重复冲突）。
- [x] NetCDF（轴/变量映射、转置、CF `units`、`valid_mask`、散点、多文件二维
  层片、NetCDF 型 `.grd`）。
- [x] 2-D/3-D 线性、最近邻、无插值采样；不外推；原生掩膜与洞参与采样。
- [x] 水平切片（原生/插值层状态）；WGS84 大地测量线基础垂直剖面。
- [x] 显示掩膜 auto/full/station_hull/valid_mask/polygon。
- [x] 参考速度：area_weighted/arithmetic、auto 回退、显式区域、逐层 Vref、
  台站凸包、跨日界线、显式标量/层级值、相对变换与逆变换。
- [x] CLI/API/侧栏的最小集成和 Stage 1 状态显示。

本阶段**没有**完成，也不声称完成：模型值地图/切片 UI、非默认投影、地形/
海岸线资源、CPT/色标应用、导出、工程保存/打开、三栏工作台、真实数据验收。
预览仍是 Stage 0 的坐标框。

## 2. 实现清单

| 部分 | 位置 | 内容 |
|---|---|---|
| 数据对象 | [`core/model.py`](../../../../src/seiscanvas/core/model.py) | `SeismicModel`、拓扑、变量 metadata、provenance、valid mask |
| 单位与坐标 | [`core/units.py`](../../../../src/seiscanvas/core/units.py)、[`core/coordinates.py`](../../../../src/seiscanvas/core/coordinates.py) | 显式单位表、经度分支、球面等面积映射 |
| 科学计算 | [`core/interpolation.py`](../../../../src/seiscanvas/core/interpolation.py)、`slicing.py`、`sections.py`、`masking.py`、`reference.py`、`stations.py` | 采样、切片、WGS84 剖面、掩膜、参考值、台站凸包 |
| 读入器 | [`io/tables.py`](../../../../src/seiscanvas/io/tables.py)、`table_model.py`、`netcdf.py`、`stations.py`、`registry.py` | 表格/NetCDF/GMT GRD、映射、去重、provenance、数据加载 |
| 配置 | [`project/schema.py`](../../../../src/seiscanvas/project/schema.py) | Stage 1 的 model/file/variable/reference/section/station schema |
| 服务 | [`server/state.py`](../../../../src/seiscanvas/server/state.py)、`app.py`、`schemas.py` | 数据加载、模型/台站摘要、`GET /api/models/{id}`、查询状态 |
| CLI | [`cli.py`](../../../../src/seiscanvas/cli.py) | `validate` 加载数据；`web` 在启动前验证数据 |
| 前端 | [`frontend/src/App.tsx`](../../../../frontend/src/App.tsx)、`types.ts`、`styles.css` | Stage 1 标签、已加载模型列表、真实空/非空状态；没有数值控件 |
| 测试 | `tests/unit/`、`tests/integration/` 的新 Stage 1 文件 | 见 §4–§6 |
| 文档 | `README.md`、`docs/adr/ADR-0002...md`、本报告 | 阶段边界、算法、限制和证据 |

## 3. 关键行为

完整决策见 [ADR-0002](../../../adr/ADR-0002-stage1-data-engine.md)。摘要：

1. 内部经度保持一致分支（`[179, 181]`，而不是排序后折回）；projected CRS
   经 pyproj 转入 EPSG:4326。depth 向下为正、km；period 为 s；速度 km/s；
   相对速度为 %。没有声明单位、depth/period 语义或相对/绝对表示时不能猜。
2. 网格用原始非等间距坐标；不强制重采样。缺失节点必须用
   `topology = "grid"` 显式声明。插值只在完整有效模板上线性，最近邻不跨洞。
3. 散点用 equal-area 平面的 Delaunay 线性三角；三角网保留无效点，只有三个
   顶点都有效的三角形参与，从结构上避免洞被重新三角化桥接。三维散点明确
   不支持。
4. 面积权重是节点代表单元（球面面积 `R² Δλ Δsin φ`）与区域的交集，不是
   经纬度平方度；散点用等面积平面三角形积分，不把等权称面积加权。auto
   回退报告实际区域与原因；显式无效区域直接报错。
5. 参考值按层级区分、不随地图缩放/显示掩膜/色标变化；只有显式 `map_region`
   才用传入范围。相对变换不会二次转换，零/NaN/负参考值禁止变换。
6. 显示掩膜与参考区域独立；`auto` 优先原生 valid_mask，其次 station hull，
   最后有效模型域，并始终与原生有效性相交。
7. `horizontal_slice` 标注原生/插值层；`vertical_section` 用 WGS84 大地测量线，
   以累计距离为横轴，支持深度范围，超水平域为 NaN，方向由端点顺序决定。

## 4. 独立数值与几何验证

这些基准不是用同一实现自比。自动化测试中的断言与本次额外量测如下。

| 验证项 | 独立基准 | 本次结果 |
|---|---|---|
| 2-D 双线性 | 解析线性场 `1+2x+3y` | 节点/中点/边界；10,000 个随机内点最大绝对误差 `3.55e-15`（测试断言 `<1e-12`） |
| 3-D 三线性 | 非等间距 `depth=[0,2,9,20]` 的解析线性场 | 原生层与非原生中点；10,000 个随机内点最大绝对误差 `3.55e-15` |
| 缺失节点与原生掩膜 | 任意参与线性模板的节点无效即 NaN | 洞、相邻单元、精确有效节点分别验证；不从邻居填补 |
| 无外推 | 坐标域外/深度域外 | 三种采样方法都在域边界外 NaN，边界内包含 |
| 高斯峰场 | `exp(-(...))` 解析峰场 | 步长 0.5°：最大误差 0.16864、平均 0.02092；步长 0.25°：最大 0.04754、平均 0.00542；值均在局部节点凸包内，无过冲 |
| 散点线性 | 等面积平面解析线性场 | 线性值精确重现；凸包外 NaN；无效内部点存在时相邻三角形被排除 |
| 等面积几何 | 球面解析 Δλ(sinφ₂−sinφ₁) 与高精度数值积分 | 10°×10° 矩形和 10° 三角分别匹配解析线积分；三角面积误差约 1e-6 相对（细化到 0.002° 后更小） |
| 面积权重常数场 | 解析球面矩形面积 | 3°×3° 盒 111,228,273,448.395 m²；常值 7.25 的面积均值精确为 7.25；面积权重见 `areas_m2` |
| 部分边界单元 | 独立的解析裁剪权重（3°×3° 节点、station hull `[0.25,2.25]²`） | 面积和加权均值均匹配独立公式；`rel <= 1e-12`（面积另测 `1e-9`） |
| 跨日界线 | 连续经度分支 178–182 | 插值在 180.5 与 `-179.5` 等价；台站 hull 跨 180 对齐后面积匹配解析矩形 |
| 台站凸包排除 | 凸包外节点放极端值 | 结果与未污染模型一致（只允许与 hull 相交的边界代表单元按交集面积参与） |
| 散点 area 参考 | 独立 Delaunay 三角形面积×线性均值之和 | 面积与积分均值匹配独立计算；station hull 裁剪面积也匹配独立 Shapely 等面积多边形 |
| WGS84 子午线 | 独立的 `scipy.integrate.quad` 积分子午圈曲率半径 | 0–1° 实测 110.57438855779878 km，测试容差 1e-6 km |
| 参考值/相对变换 | 公式 `100(V−Vref)/Vref` 与逆公式 | 逐层 Vref 匹配；再次相对变换为无操作；逆变换恢复原绝对场；零/负/NaN Vref 被拒绝 |
| 单位与坐标 | SI 定义：m→km、m/s→km/s、ms→s、fraction→% | 全部通过；未知单位保留；不兼容表示（相对+km/s）报错 |

高斯峰场不是 Stage 0 的“视觉平滑”；它只用于确认线性插值没有超调并随网格
细化收敛。`nearest` 和不插值仅用于明确允许的显示选择，不替代默认科学采样。

## 5. 真实命令与结果

环境：Apple Silicon macOS arm64，Python 3.12.11（`uv`），Node.js 24.24.0，
系统 Google Chrome 160，Playwright 1.66.0；`uv` 本地缓存和 Matplotlib 缓存
放在仓库内 `.cache/`（已忽略），只是本机沙箱要求。

### 5.1 Python 测试、lint

```bash
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv run ruff check src tests
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest -q
```

本次结果：

```text
All checks passed!
162 passed, 1 skipped in 37.04s
```

唯一的 skip 是 opt-in 的 wheel 打包验收（§5.4 单独运行并通过）。原有的
Stage 0 测试仍在集合内并通过；新增 Stage 1 测试覆盖上表的独立基准及适配器/
API/CLI 路径。测试文件：`tests/unit/test_units_and_coordinates.py`、
`test_interpolation.py`、`test_reference.py`、`test_sections.py`、
`test_masking_stations.py`、`test_stage1_schema.py`，
`tests/integration/test_table_adapters.py`、`test_netcdf_adapters.py`、
`test_project_data_and_validation.py`、`test_stage1_api.py`。

### 5.2 前端类型、单元测试、构建

```bash
cd frontend
npm run typecheck
npm test
npm run build
```

本次结果：TypeScript 通过；Vitest **12 passed**；Vite 构建成功并写了
`src/seiscanvas/web/dist/` 的
`index.html`、`../assets/index-*.js`、`../assets/index-*.css`。构建后的真实浏览器
回归测试仍使用 Stage 0 的默认空工程；新增的 Stage 1 侧栏测试拦截
`/api/project` 响应并注入模型摘要，确认非空模型状态可显示，不声称地图上已
渲染模型值。

### 5.3 真实浏览器 E2E

```bash
cd frontend
MPLCONFIGDIR="$PWD/../.cache/mpl" npm run e2e
```

本次结果：**10 passed，10.4s**（两个视口：1280×800 DPR 1 与 1440×900 DPR 2；新增
的 Stage 1 侧栏状态测试各运行一次）。覆盖默认空工程、坐标往返、重新检测
资源、首次请求失败重试，以及 Stage 1 已加载模型摘要的侧栏状态。截图来自
实际 Playwright 运行：

- [默认空工程（Stage 1 标签）](../assets/stage-1-default-map-1280x800.png)
- [选择 112°E / 35°N 后的读数](../assets/stage-1-selection-112E-35N-1280x800.png)

Stage 0 的截图仍保留在上一阶段报告中，未覆盖。

### 5.4 干净环境 wheel

```bash
SEISCANVAS_RUN_PACKAGING=1 uv run pytest tests/packaging -v
```

本次结果：**1 passed，34.16s**。该测试构建 wheel 并在仓库外新 venv 中安装、
验证控制台脚本/UI/预览/查询，且子进程 `PATH` 去掉 Node.js；它只在显式设置
`SEISCANVAS_RUN_PACKAGING=1` 时运行，默认测试集跳过。

## 6. 规范 §12 Stage 1 验收项对照

| 验收项 | 自动化证据（均在上述测试文件中） |
|---|---|
| 线性场精确节点/中点、非等间距 | `test_bilinear_linear_function...`、`test_trilinear...`、`test_nonuniform_rectilinear...` |
| 无外推 | `test_no_extrapolation_and_boundaries_are_inclusive`、`test_scatter_nearest_and_none...` |
| 缺测洞不填补 | `test_missing_node_hole...`、`test_native_valid_mask...`、`test_scatter_validity_hole...` |
| 乱序行与转置一致 | `test_shuffled_rows...`、`test_transposed_reversed_netcdf...`、`test_multi_file_periods...` |
| 混合网格边界 | 非等间距 rectilinear 坐标保持与三线性解析场；`test_*nonuniform*` |
| 常数场面积均值/独立部分单元基准 | `test_constant_field_area_mean...`、`test_partial_cell...`、`test_scatter_reference...` |
| 不同深度/周期参考值 | `test_reference_values_differ_by_depth_and_period`、`test_depth_dependent_conversion...` |
| 台站凸包与覆盖外节点 | `test_partial_cell...`、`test_station_hull_excludes_outside_nodes...`、`test_dateline_station_hull...` |
| auto 回退 / 显式无效 | `test_auto_priorities_and_reported_fallbacks`、`test_display_mask_explicit...` |
| 缩放不改变参考 | `test_reference_is_invariant_to_unrelated_map_region...`、`test_explicit_map_region...` |
| 相对值不重复计算 | `test_absolute_relative_conversion_and_no_double_conversion`、`test_relative_conversion_refuses...` |
| 跨 180° 经线 | `test_unwrap_longitudes...`、`test_dateline_longitude_branch...`、`test_dateline_table_rows...`、`test_dateline_station_hull...` |
| 重复数据冲突与单位错误 | `test_duplicate_identical_rows...`、`test_stage1_table_requires...units...`、`test_netcdf_detects_duplicate...missing_units`、`test_per_variable_units...` |
| 独立解析/高精度积分基准 | 见 §4；子午线用独立 `quad`，面积用解析球面公式与 Shapely 等面积几何；高斯峰场仅误差/不超调 |
| 记录散点算法限制 | ADR D4、本报告 §7 与代码 docstring；三维散点/凸包限制有明确测试或错误路径 |

## 7. 限制与仍为 pending 的项目

1. **真实数据 pending**。没有用户文件；未验证 TPWT core_ring 0.5°/0.75° 混合
   网格、12 周期或 NZ 跨日界线真实文件、FFT P/S 深度切片、MCMC Vs/Vsv/Vsh/
   各向异性、误差/不确定度。所有数值证据来自合成解析场和单元/集成测试。
2. **渲染在 Stage 2**。默认预览仍是坐标框；模型值没有写入 PNG，也没有地图
   投影路径/剖面绘制、切片控件、色标或结果导出。`/api/query` 的
   `value_status=not_rendered` 是诚实状态，不是计算值。
3. **三维散点不支持**（模型读取和采样给出明确错误）；三维网格要求完整
   可分离的 depth×latitude×longitude 支撑。**缺少节点的网格**要在配置里显式
   `topology="grid"`：`auto` 只对完整笛卡尔积判为网格；非完整且带层轴的数据
   会提示，不填补。
4. 显式参考只接受配置内标量或完整层级值；外部参考文件/NetCDF 内嵌
   `*_reference` 变量尚未绑定。参考区域支持 auto/model/valid_mask/station_hull/
   map_region 以及 arithmetic/area_weighted；任意多边形 reference 区域和
   交互式 map region 留给后续 UI。显示掩膜支持 polygon。
5. 多文件 NetCDF 每个文件必须只有一个层级、同一层轴、显式文件级
   period/depth 元数据，且各文件水平坐标/变量/单位一致；含多个层级的文件请用
   单 `path`。GMT `.grd` 只保证已验证的 NetCDF 型；其他变体、HDF5 非 NetCDF、
   NPZ、VTK 不支持。
6. 深度基准只记录 `depth_datum`，不做海平面/地表等跨基准换算；台站
   `elevation_m` 按输入数值保存，不从文件或字段名猜单位。未知 CRS/单位/表示
   形式须用户声明。
7. 无性能基准结论（属 Stage 4）；未运行 Windows/Linux 平台、没有做操作系统级
   断网模拟；沿用 Stage 0 的本机 macOS 限制。`smoothing` 等设置仍只是
   Stage 0 的保留配置，Stage 1 默认线性/no smoothing 不实现高级平滑。

## 8. 源文件与可复现性

- 规范基线保持原样，SHA-256:
  `90982969ed95ff5f36624f94f2d0c95df25394ab3c4dfc89c54cd1bd643c244b`。
- 版本仍为 `0.1.0`；Stage 1 没有 push、没有发布。
- 读入器不改写输入文件；测试核对读取前后字节一致。源文件路径、SHA-256、
  字节数和层数值存于 `ModelProvenance.sources`。
- 复现命令见 §5；所有测试都在上述本机环境实际运行。无需地理 provider，
  不需要真实用户数据即可复现合成验证。
