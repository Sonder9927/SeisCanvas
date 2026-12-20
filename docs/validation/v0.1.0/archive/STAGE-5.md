# SeisCanvas v0.1.0 — Stage 5 合成模型综合验收与优化

| 项目 | 内容 |
|---|---|
| 阶段 | Stage 5：Synthetic Validation & Refinement |
| 日期 | 2026-12-18（Asia/Shanghai） |
| 验收状态 | **Stage 5 合成套件验收通过，等待用户审核**；真实数据验收仍 pending；v0.1.0 仍为 development candidate，未发布 |
| 版本 | 0.1.0（未 push、未打 tag、未上传/发布） |
| 规范基线 | [`docs/design/SeisCanvas-v0.1.0-Design.md`](../../../design/SeisCanvas-v0.1.0-Design.md)，SHA-256 `90982969ed95ff5f36624f94f2d0c95df25394ab3c4dfc89c54cd1bd643c244b` |
| 实现决策 | [`ADR-0006`](../../../adr/ADR-0006-stage5-synthetic-validation.md) |
| 输入 | 用户提供的 [`tests/fixtures/synthetic/`](../../../../tests/fixtures/synthetic/README.md)（FFT、MCMC、TPWT、analytic control、hole；全部 synthetic） |
| 前置阶段 | [`STAGE-0.md`](STAGE-0.md) 至 [`STAGE-4.md`](STAGE-4.md) |

> **范围声明（先读）**：本阶段按用户要求**只做合成数据验收**，全部速度、
> 台站、断层、地形、CPT 和 expected 真值都是合成的。没有真实 TPWT/FFT/
> MCMC 数据，也没有下载真实地理资源；本报告不把合成结果写成真实科研数据
> 验收。Stage 4 的真实数据、完整 CPT 资产、Windows/Linux 实测仍为 pending。
> v0.1.0 仍不是“全面验收通过”的发布版本；本阶段完成后停止，等待用户审核。
>
> **2026-12-18 final-review 更正（§3.5）**：下文“9 个深度层全 1809 个值有限”
> 是未经显示掩膜的原生 `vertical_section()` 结果，不是最终绘制数据。实际
> `build_section_figure()` 用 `station_hull` 后为 **1656/1809 finite、153
> masked**（201 列中 184 列允许，端点所在的 17 列被屏蔽）；独立凸包和最终
> QuadMesh 一致。此行为在本次复核前已正确，Stage 5 报告的计数混淆已由
> [`STAGE-5-FINAL.md`](STAGE-5-FINAL.md) 和新增元数据测试纠正。

## 1. 输入、校验和仅有的配置修复

### 1.1 提供的合成套件

`tests/fixtures/synthetic/`（24 个数据资产，`SHA256SUMS.txt` 全部
通过）提供了：

| 项目 / 数据 | 结构 | 说明 |
|---|---|---|
| FFT `data/fft.csv` / `data/fft.nc` | 9×33×33；depth 100–500 km 每 50；vp/vs | 同一物理值的 CSV 与**故意转置为 lon/lat/depth** 的 NetCDF；倾斜高速体 + 浅部低速体 |
| MCMC `data/mcmc.csv` | 8×21×21；depth 0,10,20,40,70,100,150,200；vsv,vsh,vs,anisotropy,uncertainty | anisotropy `100*(vsh-vsv)/vs`（%）；uncertainty 为合成标准差样场，非 posterior |
| TPWT `data/tpwt/f010.dat`…`f120.dat`、`combined.csv`、`wrapped.csv` | 12×21×23；period 10–120 s；lon 169–181，lat −44…−33 | 非均匀 0.5°/0.75° 直角网格；wrapped 以 [−180,180) 表达同数据；台站凸包跨 180° |
| 解析控制 `data/controls/linear.csv` | 3×21×21 | `V=4.5+0.02*(lon−112)+0.001*(depth−100)`；预期 hull 面积均值为 4.45/4.50/4.55 |
| 缺测 `data/controls/hole.csv` | 21×21 2-D | 中心 3×3 共 9 个显式 NaN；`topology="grid"`、`mask.method="full"` |
| 合成地理/CPT | `stations.csv`、`tpwt/stations.csv`、`faults.dat`、`synthetic_terrain.nc`、`synthetic_test.cpt` | 合成台站、断层、地形和独立测试色带；未下载任何真实地理资源 |

`expected.json` 是由提供方独立生成器写出的真值；本实现未运行生成器、
未改写数据，`sha256sum -c SHA256SUMS.txt` 24/24 OK，所有数据字节保持不变。

### 1.2 原始 TOML 与当前严格 schema 的差异（最小修复）

原配置按设计文档编写，未与实际 schema 完全同步。**只修了 TOML 的兼容
字段，没有改数据、公式、单位含义或 expected 真值**：

| 文件 | 原问题（第一次 validate/预览暴露） | 本次字段修复 |
|---|---|---|
| `seiscanvas.toml` | 表模型默认 whitespace，comma CSV 第 2 行解析失败；`mask.method=station_hull` 未绑定 station；topography 有 path 但 source 默认 auto，被当作无缓存资源；MCMC 的 `%` anisotropy 与 model 级 `representation=absolute` 冲突 | fft/mcmc/linear-control 加 `delimiter="comma"`；`[mask]` 加 `stations="stations"`；topography 加 `source="file"`；在 `[models.variables.anisotropy]` / `[models.variables.uncertainty]` 声明 `representation="unknown"`、units/quantity |
| `tpwt.toml` | 原始 validate 通过，但预览时 `station_hull` 无 station set | `[mask]` 加 `stations="stations"` |
| `fft-netcdf.toml` | 同样 `station_hull` 缺 station set；topography path 未被使用 | `[mask]` 加 `stations="stations"`；topography 加 `source="file"` |
| `hole.toml` | 表模型默认 whitespace，comma CSV 解析失败 | model 加 `delimiter="comma"` |

MCMC 的 `anisotropy` 和 `uncertainty` 不是速度异常：设置为未知表示后
`prepare_map_data` 只直接显示其原始值，绝对/相对速度变换被禁用；`vs/vsv/vsh`
仍保持 absolute km/s 并可计算相对参考。这样不把 `%` 场当速度、也不把
不确定度当 Vref。

修复后四个配置逐个执行并全部通过：

```bash
uv run seiscanvas validate tests/fixtures/synthetic/seiscanvas.toml
uv run seiscanvas validate tests/fixtures/synthetic/tpwt.toml
uv run seiscanvas validate tests/fixtures/synthetic/fft-netcdf.toml
uv run seiscanvas validate tests/fixtures/synthetic/hole.toml
```

结果：4/4 exit 0；seiscanvas.toml 的 MCMC 两条“anisotropy/uncertainty has
unknown representation; absolute/relative conversion is disabled”提示是预期
行为，其余 7/9 条校验/配置结果无 warning。没有为通过测试放宽 schema 或
删除物理校验。

## 2. 本阶段实施内容

| 类别 | 位置 | 内容 |
|---|---|---|
| 独立数值测试 | [`tests/integration/test_stage5_synthetic_validation.py`](../../../../tests/integration/test_stage5_synthetic_validation.py) | 9 个测试：配置/校验和、FFT CSV↔NC、独立三线性探针、MCMC 关系/元数据、TPWT 混合轴/多文件/wrapped、控制参考/查询/不变性、hole、剖面 WGS84、等价经度查询 |
| 浏览器测试 | [`frontend/e2e/stage5.spec.ts`](../../../../frontend/e2e/stage5.spec.ts) | 4 场景 × 2 Chrome 视口：四工程载入；FFT→MCMC 切换/CPT/图层/剖面点击/保存重启/PNG·PDF·SVG/缩放平移；TPWT 周期/投影/纵横比/等价经度；hole 缺测点击 |
| 采样性能 | [`src/seiscanvas/core/interpolation.py`](../../../../src/seiscanvas/core/interpolation.py) | 按唯一坐标复用 scalar axis helper + 广播 stencil 权重，替代逐点 57,600×3 次 Python 排序检查；语义与旧标量路径逐位相同 |
| 经度性能 | [`src/seiscanvas/core/coordinates.py`](../../../../src/seiscanvas/core/coordinates.py) | `align_longitudes_to_interval` 真正 NumPy 向量化（5 个候选、顺序/并列语义与 scalar 相同） |
| 面积权重性能 | [`src/seiscanvas/core/reference.py`](../../../../src/seiscanvas/core/reference.py) | Shapely 2 批量 `box`/`intersection`，消除每次地图渲染的约 1,089 次 Python Shapely 建盒循环 |
| 等价经度查询修复 | [`src/seiscanvas/server/queries.py`](../../../../src/seiscanvas/server/queries.py) | `_aligned_longitude` 将 ±360° 等价经度映射到当前地图分支；input 回显保留原值，返回值/像元/数值使用分支经度 |
| 非深度剖面门控 | [`frontend/src/App.tsx`](../../../../frontend/src/App.tsx) | 2-D/周期模型禁用 Section/Split/选点并给出 title 原因；切换模型到无 depth 轴时 `view.type` 回 Map、清待选端点 |
| 地图交互补齐 | [`frontend/src/components/MapPreview.tsx`](../../../../frontend/src/components/MapPreview.tsx) | Fit、放大/缩小、平移；变换后仍用 `getBoundingClientRect` 映射 pointer→自然像素；几何键变化重置；保留旧图不闪退 |
| 色标/显示修复 | [`frontend/src/components/Inspector.tsx`](../../../../frontend/src/components/Inspector.tsx)、`App.tsx` | Color Inspector 可编辑色条 ticks（空=自动，校验严格递增）；地形 source=file 显示“本地文件”、仅 available 资源显示 attribution；工作台标签改 `v0.1.0 · 工作台` |
| 性能/数值证据 | [`scripts/benchmark_stage5.py`](../../../../scripts/benchmark_stage5.py)、[`../assets/stage-5-benchmark.json`](../assets/stage-5-benchmark.json)、[`../assets/stage-5-numerics.json`](../assets/stage-5-numerics.json) | 可重复基准；独立数值误差 JSON |
| 文档 | 本报告、ADR-0006、README/CHANGELOG/design index | 记录 synthesis-only 边界、修复、证据和遗留 |

## 3. 独立数值验证与定量结果

以下数字来自第 6 节实际运行；`stage-5-numerics.json` 保存了可机读的值。
测试中的“独立”比较使用从源数组手写的双线性/三线性加权和（不调用
SeisCanvas 采样器）或 `expected.json`/`pyproj.Geod`，不是用同一算法自比。

### 3.1 FFT、插值和格式一致性

- CSV 与 NetCDF 的形状均为 `[9,33,33]`；三个轴逐值相同；`vp`/`vs` 数组
  最大绝对差 **4.9996e-11**（CSV 写 10 位小数；README 容差 1e-8 km/s）。
- `112E,35N,300km` 节点：CSV 节点相对 expected 最大差 **2.449e-11**，
  NetCDF 节点相对 expected 最大差 **0.0**（full-precision）。
- 180 个确定随机内点的 `sample_points("linear")` 对自写三线性加权和最大
  绝对差 **1.78e-15**；每个点对局部 8 个节点的 min/max 过冲 **0.0**。
- 240×240 渲染目标网格抽 24 个有限单元与自写三线性值比较，最大绝对差
  **8.88e-16**。无插值/外推探针（经度/纬度/深度域外）均为 NaN。
- Node/midpoint/深度插值无异常；这正是本轮向量化后仍保持的旧标量语义。

### 3.2 MCMC

- 8×21×21，depth 层为 `[0,10,20,40,70,100,150,200]`；112E/35N/100km 的
  vsv/vsh/vs/anisotropy/uncertainty 节点对 expected 最大差 **2.426e-11**。
- 全场 Voigt 恒等式 `vs=sqrt((2*vsv²+vsh²)/3)` 最大差 **9.30e-11**；
  anisotropy 定义 `100*(vsh-vsv)/vs` 最大差 **2.85e-9**（%单位下浮点）。
- 元数据：vsv/vsh/vs absolute km/s；anisotropy **unknown %**；
  uncertainty **unknown km/s**。anisotropy 的 absolute 直接显示，参考为
  none；将它设为 relative 时明确抛 `unknown_representation`；vsv 的
  relative 视图有 station_hull area-weighted reference。浏览器侧相对按钮
  对这些未知表示字段实际禁用。

### 3.3 TPWT 混合网格、源一致性和跨日界线

- 形状 `[12,21,23]`；period `10..120` 与 expected 完全相同；lon 与 lat
  数组逐值相同；相邻步长集合均为 **{0.5°,0.75°}**，`topology.kind` 为
  rectilinear_grid、 `level_axis=period`；没有被重采样为均匀网格。
- `175E/38S/40s` 节点相对 expected 差 **2.519e-12 km/s**。
- 多文件 `files`、`combined.csv`、`wrapped.csv` 三条加载路径：
  phase_velocity 数组最大差 **0.0**，branch 均为 `(169.0,181.0)`，坐标轴
  逐值相同；三种加载方式的 station_hull area_weighted reference 数组最大
  差 **0.0**；reference region_used=station_hull、station_ids=7 个。
- 等价经度查询（修复后）：178 和 −182 的像素、值、canonical longitude
  相同；TPWT 的 [169,181] 分支不再将 −182 错判为 outside。查 180.5/−179.5
  在 station hull 外均为 unavailable（掩膜真实生效，不是查询错误）。
- 周期模型调用 `vertical_section` 得到明确的“requires a depth model”错误，
  UI 中 Section/Split/选点按钮 disabled，避免制造无意义剖面。

### 3.4 解析控制、参考值、绝对/相对和不变性

- 三个深度（50/100/150 km）的 station_hull 面积加权参考值为
  **4.45 / 4.50 / 4.55 km/s**，与 expected 的绝对误差 **0.0**（在
  `1e-12` 报告阈值内），不是算术平均近似。
- `114E,35N,100km` 绝对查询 **4.54**；relative 查询
  **0.8888888888888897**，相对 expected `0.8888888888888888` 差约 `8.9e-16`；
  该点原始节点为 `vs` 原始 model 的 node。
- `113.25E,35.25N,125km` 独立三线性加权和 **4.55**，实际
  `sample_points` 与其差 **0.0**（在容差内）；`value_source=interpolated`。
- 仅改地图 region 为 [110,114,32,38]、改 display mask 为 full、两者同改时，
  reference 仍为 [4.45,4.5,4.55]、region_used 仍 station_hull，逐值差
  **0.0**。参考没有随地图范围/显示掩膜/颜色/DPI 变化。

### 3.5 缺测和垂直剖面

- `hole.csv` 含 **9** 个 NaN 节点（形状 21×21，432 finite）；NaN 在 240×240
  目标网格上被保留，渲染准备有 55,296 finite / 2,304 NaN cells。112E/35N
  的精确缺测节点 unavailable；**贴近洞的 cell 中心 112.75/35.25 与
  111.25/34.25 也 unavailable**（保守线性 stencil 触到缺测节点），未用邻居
  填洞；110.75/35.25 则 ok（4.475），经度/纬度域外 unavailable。
- 主 FFT section `[109,33]→[115,37]`、depth_range 100–500 km、samples 201：
  total_km **704.6565973841055**，与独立 `pyproj.Geod(ellps="WGS84")`
  **704.6565973841055 km** 差 **0.0**；距离轴 0 到 total 单调，201 个样本；
  9 个深度层（100…500）；原生 `vertical_section` 的 1809 个值有限，但
  启用 `station_hull` 的最终绘制数据为 **1656 finite / 153 masked**（见
  上方 final-review 更正）。反向 A′→A 的 total 相同，值镜像最大差
  **3.55e-15**；内点值与独立三线性加权和一致，深度轴不反转为向上。
- 剖面/CSV/NC 的“同一科学配置”由 Python 测试和浏览器 preview reload 交叉
  检查；不是只查按钮存在。

## 4. 真实浏览器验收（Chrome 160、两个视口）

`stage5.spec.ts` 4 场景 × 2 个真实 Chrome 项目（1280×800 DPR1、1440×900
DPR2）全部通过；每个工程都从临时复制件打开（不写仓库/原始文件）。全部在
CSP + `X-SeisCanvas-Request` + Host/Origin 安全中间件下运行。

| 工程/场景 | 浏览器实际做什么 | 关键断言 |
|---|---|---|
| 四工程载入 | 逐一 open temp copy + reload；浅色截图；主工程 zoom/pan/fit；布局尺寸 | FFT/NC: fft/vs/300、basemap terrain、layers available；TPWT: rayleigh/phase_velocity/40、bounds 169–181、7 stations、轴比例 |ratio−1|<1e-5；hole: value/no depth/full mask；均无整页滚动 |
| FFT 全流程 | 切 mcmc→vsv→anisotropy→depth100→uncertainty→fft vs→relative→depth300；上传 `synthetic_test.cpt`、reverse、ticks；隐藏/恢复 topo；Split；真实地图点选 A/A′；Ctrl+S；reload；PNG/PDF/SVG 导出；dark | anisotropy/uncertainty relative 按钮禁用；CPT 颜色/反向后 metadata 与 reload 一致；A/A′ 写入来自 `/api/query` 的真实 lon/lat；reload 后 level/color/split/端点仍正确；三个导出真实存在/下载/hash/sidecar；换主题布局和画布仍可用 |
| TPWT | 选 period 40→60；验证 Section/Split/选 A 禁用；切 plate_carree；检查比例；等价经度 API 查询 | 混合轴 12 周期，原生层；projection name 与真实比例；178 与 −182 同像素/同值；UI 不制作假剖面 |
| hole | 打开；检查 2-D 禁用剖面；在真实地图点击 112E/35N 处 | 查询 `in_map=true,value_status=unavailable,value=null`，状态栏显示“无有效值”，鼠标标记在洞中；相邻 112.75/35.25 unavailable、110.75/35.25 ok 4.475 |

UI 结果：

- 修复了旧标签 `Stage 3 · 工作台` → `v0.1.0 · 工作台`；顶部三栏在两种
  viewport 下始终可见，无整页滚动；截图见下。
- 地图 zoom/pan/fit 是实际可操作控件（放大两次 `data-zoom=1.5625`、实际
  鼠标拖动改变 transform、Fit 重置到 1）；对 pointer→scientific pixel 的
  映射没有破坏，split 的 map click 仍在缩放前默认 fit 下准确。
- 非深度模型 Section/Split 是 disabled 并带说明（title），model 切换时
  清除 stale section view/pick；2-D hole 和 TPWT 都实际验证。
- Color Inspector 的色条 ticks 接受 "-4,-2,0,2,4" 并在预览色条上使用；
  空值/非法值有客户端校验，服务端仍独立验证严格递增。
- 当地形是本地文件时显示“本地文件”，不误称“已缓存”；只有 available
  资源的 attribution 才展示。CPT `seis` 仍 unresolved；本次用 supplied
  synthetic_test.cpt，不使用真实/历史 CPT 冒充。

### 4.1 真实截图（Chrome 实际窗口）

- [`stage-5-fft-main-1280x800.png`](../assets/stage-5-fft-main-1280x800.png)、
  [`stage-5-fft-main-1440x900-dpr2.png`](../assets/stage-5-fft-main-1440x900-dpr2.png)
  — FFT 相对深度图 + 合成地形/断层/台站 + station hull。
- [`stage-5-fft-netcdf-1280x800.png`](../assets/stage-5-fft-netcdf-1280x800.png)
  — 转置 NetCDF 同值渲染。
- [`stage-5-tpwt-1280x800.png`](../assets/stage-5-tpwt-1280x800.png)
  — TPWT 跨 180°、12 周期、plate_carree、0.5/0.75 混合轴。
- [`stage-5-hole-1280x800.png`](../assets/stage-5-hole-1280x800.png)、
  [`stage-5-hole-selected-1280x800.png`](../assets/stage-5-hole-selected-1280x800.png)
  — 3×3 缺测洞与点击后的 unavailable 读数。
- [`stage-5-export-1280x800.png`](../assets/stage-5-export-1280x800.png)
  — FFT reload 后保存态、CPT/ticks、Split 剖面、SVG section export 结果。
- [`stage-5-fft-dark-1280x800.png`](../assets/stage-5-fft-dark-1280x800.png)
  — 深色合成 FFT/split 状态（另有 1440 DPR2 版本）。

## 5. 性能：实际测量和解释

`scripts/benchmark_stage5.py` 在 supplied `seiscanvas.toml`（FFT + synthetic
terrain/stations/faults）上，预热 2 次，20 次样本（HTTP spot-check 10 次）。
环境：macOS 27.2.1 arm64、Apple M4、16 GB RAM、Python 3.12.11；仅合成地形，
没有真实地理资源。JSON：[`../assets/stage-5-benchmark.json`](../assets/stage-5-benchmark.json)。

| 操作（定义） | n | median | p95 | 目标/结论 |
|---|---:|---:|---:|---|
| warm map, terrain on：`ProjectState.render_map()` | 20 | **0.3011 s** | 0.3592 s | ≤1 s 通过（含 PNG、地形、断层/台站） |
| warm map, terrain off（只隐藏 synthetic topography） | 20 | **0.1934 s** | 0.2443 s | 地形开关增加约 0.108 s |
| native slice `horizontal_slice(...,300)` | 20 | 0.00192 s | 0.00238 s | ≤0.5 s 通过 |
| depth change 350/300 + full map | 20 | **0.3051 s** | 0.3278 s | ≤0.5 s 的切片语义通过 |
| colour change coolwarm/RdBu + full map | 20 | **0.2996 s** | **0.3189 s** | ≤0.3 s：中位数刚好通过，p95 未通过 |
| 201-sample section | 20 | **0.1246 s** | 0.1805 s | ≤1 s 通过 |
| HTTP `POST /api/render/preview` warm | 10 | 0.3022 s | 0.3603 s | 与直测相近 |
| HTTP colour PUT+preview | 10 | 0.3212 s | 0.3854 s | 中位超过 0.3 s |
| HTTP section | 10 | 0.1428 s | 0.2167 s | 与直测相近 |
| cold load (同一进程内 config+data) | 1 | 0.0797 s | — | `create_app` 前数据加载；不含进程启动/首次重依赖 import |
| cold first preview | 1 | 0.4268 s | — | 包含首次 lazy scientific/render imports |
| peak RSS（本进程含 TestClient/多次模型副本） | — | 383.4 MiB | — | 记录值，未估计泄漏 |

**优化前后**：优化前同一 Stage 5 主配置 3 次探索性直测（terrain on）约
**2.009 s**、terrain off 1.842 s、colour change 2.002 s、section 0.157 s；
向量化后同一任务的 20 次正式结果如上（warm map 约 **6.7×** 提速）。旧标量
`_sample_grid_point` 与向量化结果在 4 模型/三种方法/随机内点的对比逐位相等；
没有以降低科学精度换速度。Shapely reference-cell 向量化也保持 reference
单元测试通过（reference 值未变）。

**判定**：设计建议的 warm map ≤1 s、native/depth slice ≤0.5 s、section ≤1 s
在本机合成 workload 达到；**“改变颜色+整图重绘 ≤0.300 s” 只在 median
刚好达到（0.2996 s），p95 0.3189 s 未达到，HTTP 中位 0.3212 s 也未达到**，
不能写成性能全部达标。Stage 4 的 0.944 s 是不同 33×33×15 基准、不同
工作负载，不能与本表直接相减；当前无 general prepared-data cache，仍是
“update config → 科学 preparation → Figure → PNG”的完整路径。未测 Windows/
Linux/真实地形/并发压力。若要继续优化，优先考虑只改色不重做科学取样的
prepared cache；本轮没有为此引入缓存失效的复杂度。

## 6. 命令和真实结果

环境：macOS 27.2.1 arm64（Apple M4、16 GB）、Python 3.12.11（uv）、Node
24.24.0、系统 Chrome 160、Playwright 1.66.0。`UV_CACHE_DIR` / `MPLCONFIGDIR`
仅为本机沙箱缓存设置。

### 6.1 配置校验与数据完整性

```bash
cd tests/fixtures/synthetic && shasum -a 256 -c SHA256SUMS.txt
for c in seiscanvas.toml tpwt.toml fft-netcdf.toml hole.toml; do
  uv run seiscanvas validate "$c"; done
```

实际：`SHA256SUMS` 24 行全部 OK；4/4 validate exit 0（MCMC 两条 intended
unknown-representation 提示）。初始失败和字段修复见 §1.2。

### 6.2 全量 Python + 数值测试

```bash
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv run ruff check src tests
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest -q
```

实际：

```text
All checks passed!
215 passed, 2 skipped in 81.85s (0:01:21)
```

2 skip 为 opt-in packaging（另跑见 §6.4）。215 包含 Stage 0–4 全部回归、
6 个 Stage 4 安全测试、9 个 Stage 5 synthetic 测试，以及新增的经度向量化
等价性单元测试。单独 Stage 5 文件：`tests/integration/test_stage5_synthetic_validation.py`
**9 passed**；针对性参考/masking/采样测试亦通过。

### 6.3 前端类型、构建、单元和真实浏览器

```bash
cd frontend
npm run typecheck
npm run build
npm test
MPLCONFIGDIR="$PWD/../.cache/mpl" npm run e2e
```

实际（本阶段最终 frontend 状态）：

```text
tsc --noEmit：通过
vite build：27 modules transformed；JS 291.97 kB (gzip 88.51 kB)；CSS 15.31 kB
Test Files 2 passed (2) / Tests 12 passed (12)
18 passed (1.7m)
```

18 passed = Stage 3 的 5 场景 × 2 视口 + Stage 5 的 4 场景 × 2 视口；两个
spec 在同一 build 上一起跑，Stage3 旧回归仍通过（其标签断言同步为
`v0.1.0 · 工作台`）。浏览器完整流程、截图和断言见 §4。`npm run e2e` 的
webServer 是本机 `seiscanvas web`；没有外网/真实地理下载。
`npm test` 的 12 个纯函数测试不变。

### 6.4 独立 wheel/sdist 验收

```bash
SEISCANVAS_RUN_PACKAGING=1 UV_CACHE_DIR="$PWD/.cache/uv" \
  MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest tests/packaging -q
```

实际：**2 passed in 53.66s**（独立 wheel 构建+全新 venv 安装+无 Node 启动+默认
UI/API/preview/query；以及 sdist 内容/禁止开发产物检查）。Stage 5 新增的
synthetic suite、STAGE-5、benchmark、Stage5 E2E/test 也加入 sdist 必需清单。
没有上传/发布 wheel；`uv build` 仅本地 `dist/`（ignored）。

### 6.5 性能/数值向量证据

```bash
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" \
  uv run python scripts/benchmark_stage5.py --repeats 20 \
  --output docs/validation/v0.1.0/assets/stage-5-benchmark.json
```

实际 JSON 为 `2026-12-18T03:02:24Z` 的测量，数字见 §5。数值误差 JSON
（独立加权和/expected）是 `../assets/stage-5-numerics.json`，不是由同算法自比。
复现截图：`cd frontend && npm run e2e -- e2e/stage5.spec.ts` 会重写
`docs/validation/v0.1.0/assets/stage-5-*.png`。

## 7. 发现并修复的问题（本轮新增/确认）

1. **配置与 schema 字段不一致**（4 个 TOML）：见 §1.2；只改字段，不改数据
   或真值。原始数据 SHA 24/24 未变。
2. **等价 ±360°经度查询把合法点判 outside**：TPWT map branch [169,181] 下
   −182 与 178 不等价；新增 branch-aligned query 并加 Python/浏览器测试。
3. **非深度模型仍提供 Section/Split/选点**：会提示错误或创建无用 section；
   前端按 depth 轴禁用并说明，模型切换时回 Map/清 pick；后端继续用
   `SectionError` 独立拒绝。
4. **warm map 性能回退（实测约 2 s）**：`sample_points` 在 240×240 网格逐点
   做 axis sort/check。向量化 axis/stencil、经度 interval 对齐和 reference
   cell 相交后 warm terrain-on median 0.301 s，旧标量等价性随机测试通过。
5. **缺少地图 fit/zoom/pan 与色条 ticks**（设计要求的交互/刻度控制此前未
   实现）：补齐并 E2E 覆盖；色条 ticks 经客户端/服务端双重严格校验。
6. **资源状态/归属/旧阶段标签**：本地地形不误称已缓存；unavailable 资源不
   显示 attribution；`Stage 3 · 工作台` 改成 `v0.1.0 · 工作台`。
7. 未发现新的数值错误：独立 expected、TVS/MCMC/TPWT 对照、WGS84 剖面与
   缺测洞的量化结果均在允许容差内；Stage4 的 `station.show_labels` 修复
   保留，示例与标注回归仍通过。

## 8. 遗留问题、未取得的输入、未验证平台

- **真实 TPWT/FFT/MCMC 科研数据：仍 pending**。本阶段按用户明确要求只用
  合成套件；未做真实数据验收，不能将合成测试写成实测成果。
- **CPT 资产**：只用 supplied synthetic_test.cpt 与真实 registry；完整
  用户精选 CPT、`seis` 原始资产仍 unavailable，`seis` 仍 unresolved。
- **平台**：仅 macOS 27.2.1 arm64 实测；Windows/Linux 未运行，不声称跨平台
  通过。无真实地理 provider 下载（本阶段不下载）。
- **性能**：colour-change+full map p95 0.319 s（HTTP 中位 0.321 s）仍略高于
  建议 300 ms；无 general prepared-data/render cache、无并发/长时间/真实
  地形负载；warm ≤1 s 达成余量小时需按机器解释。Stage 4 仍无完整 WCAG
  contrast 审计/多用户 etc. （与本阶段合成验收无冲突）。
- **设计缺口尚未全部实现**：色条位置（position）没有对应 schema/UI 字段；
  “色条位置”及任意 box 的 hover crosshair 未实现/未验证。Smoothing 配置
  仍非默认、不实现高级平滑（设计许可）。未引入 v0.1.0 范围外功能。
- 未 push、未创建 tag、未上传 PyPI/远端 Release；等待用户审核本报告。

## 9. 最终判定

**Stage 5 合成验收通过：** supplied seiscanvas/TPWT/FFT-NetCDF/hole 四个工程
在修复仅为 schema 字段后 validate/load 成功；expected、独立加权和、MCMC
关系、TPWT 混合网格与 dateline、area-weighted reference、absolute/relative、
缺测、剖面距离/值均达到报告容差；真实 Chrome 两视口 8 个 Stage5 场景和
18 个 e2e 通过；PNG/PDF/SVG 实际导出、保存重载、CPT/图层/剖面/主题/缩放
平移可用；全量 Python 215 passed/2 opt-in skipped，packaging 2 passed。
**仍不将合成验收升级为真实科研数据验收**：真实数据、完整 CPT、Windows/
Linux/平台和 performance p95 300 ms 项为待审/遗留；v0.1.0 仍为 development
candidate，等待用户审核，不 push、不发布。
