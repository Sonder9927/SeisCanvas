# SeisCanvas v0.1.0 — Stage 5 Final 预发布复核

| 项目 | 内容 |
|---|---|
| 阶段 | Stage 5-Final：发布前最终复核与小范围修补 |
| 日期 | 2026-12-18（Asia/Shanghai） |
| 复核状态 | **最终复核通过（合成数据范围），等待用户审核**；未发布 |
| 版本 | **0.1.0**（未改版本、未 push、未打 tag、未上传/发布） |
| 规范基线 | [`docs/design/SeisCanvas-v0.1.0-Design.md`](../../../design/SeisCanvas-v0.1.0-Design.md)，SHA-256 `90982969ed95ff5f36624f94f2d0c95df25394ab3c4dfc89c54cd1bd643c244b`（**未修改**） |
| 前置报告 | [`STAGE-5.md`](STAGE-5.md)；其中 §3.5 的“1809 个值有限”已由本报告更正为**原生采样**描述 |
| 本轮决策 | [`ADR-0007`](../../../adr/ADR-0007-stage5-final-review.md) |
| 数据范围 | 只用已提供的 `tests/fixtures/synthetic/`（24 个数据资产）；不下载真实数据，不改变合成数据 |

> **最终验收结论：** 本次要求的合成复核、全量回归、真实浏览器与
> wheel/sdist 验收全部通过；在 v0.1.0 的合成验收范围内可交用户作最终审核。
> 规范设计要求的**真实** TPWT/FFT/MCMC 数据验收、完整 CPT 资产和 Windows/
> Linux 实测仍为 pending，因此不宣称“全面验收完成”，不直接发布。版本保持
> 0.1.0；未 push、未打 tag、未发布。

## 1. 用户指出的剖面掩膜问题：结论

**实际渲染掩膜已正确；Stage 5 报告混淆了原生采样和最终绘制数据。** 本轮没有
发现或修改科学掩膜公式，但新增了独立验证、可机读的剖面掩膜计数和报告更正。

Stage 5 主配置 `[mask] method="station_hull", stations="stations"`，FFT 剖面
`(109E,33N) → (115E,37N)`、201 样本、9 个深度层。

| 层级 | 形状 | 有限/屏蔽 | 含义 |
|---|---|---|---:|
| 原生 `vertical_section()`（未加显示掩膜） | 9×201 | **1809 finite / 0 masked** | 底层原始采样；Stage 5 §3.5 引用的就是这个数 |
| 最终 `build_section_figure()` 的 `QuadMesh` data（`station_hull`） | 9×201 | **1656 finite / 153 masked** | 用户最终看到的数据；201 列中 184 列允许，17 列×9 屏蔽 |
| 同一文件把 display mask 改为 `full` | 9×201 | 1809 finite / 0 masked | 正向对照，证明 153 来自 station_hull 规则 |
| FFT 水平切片的 240×240 目标网格（`station_hull`） | 240×240 | 17,424 finite | 与独立凸包判定的像元逐一对齐 |

独立检查不使用 SeisCanvas 的 mask helper：用台站经纬度的
`shapely.geometry.MultiPoint(...).convex_hull` 和 `intersects_xy` 计算凸包内外，
再与最终 `QuadMesh` 的 masked array 和地图有限像元数组**逐元素**比较，完全一致。
两个剖面端点位于凸包外（首尾各 8/9 列被屏蔽），凸包外的 153 个原生有限值在最终
绘制数组中全部为掩膜值，没有在剖面图上显示。`prepare_map_data()` 与
`build_section_figure()` 共用 `_display_mask()` / `_target_mask()`；本轮测试
明确比较了两者 `method_used == "station_hull"`。

**修复内容（不是掩盖问题）**：

- `SectionInfo` 新增 `mask_method_requested`、`mask_method_used`、`mask_reason`、
  `mask_station_layer`、`raw_valid_samples`、`valid_samples`、`masked_samples`；
  旧字段不变。现在 API/UI 消费者可以区分原始采样和最终有效数据；
- 新增独立测试：先确认 raw 为 1809，再检查最终 QuadMesh 的 153 个 mask 单元、
  两个端点、184 个允许列，以及 map 网格与独立凸包一致；同时做 `full` 正向对照；
- 更正 [`STAGE-5.md`](STAGE-5.md) 的错句并保留原文上下文，不把旧报告当成
  新的计算结果。

## 2. 原设计中尚未完成的三项能力

### 2.1 外部及内嵌参考速度读取（已补齐）

`ReferenceSettings` 增加可选字段，保持 `method="explicit"` 的既有内联标量/
层级数组用法不变：

```toml
[models.reference]
method = "explicit"
path = "data/vs_reference.csv"   # 外部表或 1 维 NetCDF
variable = "vs_reference"        # 值列/变量名；省略时按 <var>_reference 等查找
units = "km/s"                   # 表文件必须声明；NetCDF 可读 units 属性
level_units = "km"               # 表文件的 depth/period 层级单位

# 或模型 NetCDF 内部的 1 维参考变量（如 vs_reference(depth)）：
# method = "explicit"
# variable = "vs_reference"
```

实现覆盖：

- **外部表**：带头部的 CSV/TSV/空白表，自动找 `depth`/`period` 层级列和
  `<variable>_reference`/`<variable>`/`reference` 值列；无头部的一列值
  （按模型原生层顺序）或两列（level,value）也支持。源值单位可显式转换
  （例如 m/s → km/s）；层级经 `reference.level_units` 转换后必须与模型原生
  深度/周期层逐一匹配（或数值已与原生层一致）；不猜单位。
- **外部 NetCDF**：1 维参考变量及坐标，优先用变量/坐标的 CF `units` 属性，
  `reference.units`/`level_units` 可覆盖；不接受 2 维以上参考变量。
- **模型内嵌 NetCDF**：从模型的 NetCDF 源文件读取 1 维变量，例如
  `vs_reference(depth)`；当前 NetCDF loader 本来会跳过非空间数据变量，本
  路径按需重读源文件，**不把参考变量变成可选普通模型变量**。源文件的多文件
  情况只在各文件覆盖同一组原生层且值一致时合并，否则明确报错。
- **追溯/安全**：外部文件的来源和 SHA-256 进入 `ReferenceProfile.notes`，
  `integration_algorithm` 区分 `explicit_external_file`、`explicit_external_netcdf`、
  `explicit_embedded_variable`；`Save As` 的 path rebase 包含模型级/变量级
  reference path；错误以 `reference_failed` 返回。
- **既有语义未改**：显式参考仍先于 horizontal mean；相对模型的显式参考按
  绝对 km/s 约定；不是所有变量都能拿参考值（unknown representation 会被拒绝）。
  新字段均为可选，旧 TOML 不迁移。

验证：新增集成测试在 Stage 5 FFT 上使用从现有合成数据逐层平均值生成的临时
外部表（故意倒序、用 m/s）确认值被读取、换算、对齐并使用；验证缺失单位、
错层级、错值单位、缺失路径均被拒绝且错误可读；创建临时 NetCDF 副本加入
`vs_reference(depth)` 验证内嵌读取以及外部 NetCDF 读取；验证 `rebase_project_paths`
同时处理模型级与变量级路径。合成数据本身未写入或改动。

**仍未扩展**：UI 的 `参考速度` 表单还是编辑 inline 规则；外部文件/内嵌
变量来源通过 TOML 配置（本任务优先于新功能，不加新的表单）。表格模型里伪造
一个“内嵌参考列”不支持；多文件 NetCDF 内嵌合并没有用新数据全面覆盖。

### 2.2 色条位置设置（已补齐）

`colormap.colorbar_position = "right" | "left" | "top" | "bottom"`，默认
`right`（默认的几何与旧版一致）。左右竖排、上下横排；地图与剖面共用布局
辅助函数，分别给水平色条增加上/下留白，左色条调整边距，并把标签与刻度放到
正确一侧。四个位置都通过单元/集成测试检查：色条轴不与主图重叠、在画布内，
标签/刻度文字不裁切；`top`/`bottom` 的轴宽大于高（水平），左右为竖排。
浏览器在 FFT Split 视图通过 Inspector 的“色条位置”选择 `top`，真实 PUT →
preview → section 更新成功，图像高度按布局改变并通过无整页滚动检查。新增
截图 [`stage-5-final-colorbar-top-1280x800.png`](../assets/stage-5-final-colorbar-top-1280x800.png)
及 DPR2 版本。默认 `right` 的 Stage 5 主截图与主图构建路径不变。

### 2.3 CPT 重复检测（已补齐）

- 规范化后比较：定义域归一化到 [0,1] 的 stops 位置/颜色、离散标志、B/F/N
  特殊颜色；对内置色标再比较 0…1 的 256 采样和 CPT 的分段点。只在实际
  颜色证据一致时判定重复，**不按文件名、hash 相似或模糊近似去重**；
- 先比较已注册白名单，再比较当前本机服务会话已接受的 CPT；
  `/api/colormaps/import` 成功响应含 `deduplicated` 与 `duplicate_of`
  （`kind: builtin|imported`）。找到重复时不新增注册项并返回规范 descriptor；
- 名称冲突：自定义 CPT 名为 `RdBu` 但色带不同 → HTTP 422
  `colormap_name_conflict`，不替换内置（响应前后的 `RdBu` descriptor 完全相同）；
  与已导入名字相同但色带不同同样拒绝；相同名字且签名相同按重复处理；
- 前端 CPT 上传现在会调用 import 端点：与内置完全相同的 CPT 自动去重到内置
  （清空 `cpt_path`）；与先前已导入 CPT 重复时使用规范名称但仍保留本次上传
  的本地 path，避免跨临时工程指向旧路径；
- 测试覆盖：仅 z 范围不同但归一化色带相同 → 重复；端点微改 → 不重复；
  从内置 `RdBu` 的 256 色采样构造的 CPT → 证明是内置 `RdBu` 重复；API 重复
  导入/跨文件不同名重复不新增；内置名冲突不覆盖；API 响应与注册列表。

**限制**：已导入 CPT 注册表在当前服务进程的内存中，不写配置/数据；服务重启
后仅重新与内置比较（已导入 CPT 之间的跨会话去重不保证）。这是保守、无持久
配置迁移的小范围实现。

## 3. 地图缩放/平移后的鼠标查询和剖面选点

没有发现映射算法缺陷，**未改代码，只补了真实浏览器断言**：`getBoundingClientRect`
包含 CSS `translate/scale`，pointer 坐标仍正确映射到自然像素。新 E2E 在
1280×800 与 1440×900 DPR2 两个 Chrome 项目上执行：

1. 缩放 1.5625×并拖动平移，再对同一自然像元点击查询；返回的经纬度与该
   像元在缩放前的查询一致（断言差 **< 0.02°**，像素差 **< 1 natural px**），
   `in_map=true`，selection marker 仍可见；切换 Split 后再次缩放/平移；
2. Split 中经缩放/平移后的“选 A / 选 A′”真实地图点击返回的 query 结果，
   与 `section.start/end` 经度/纬度逐项一致（`toBeCloseTo(..., 8)`）；
3. 此时 `section.mask_method_used == "station_hull"` 且
   `section.valid_samples == 1656`；选择 `colorbar_position=top` 后真实
   preview/section 更新成功、图像高度改变、选择值保留、无整页滚动。

## 4. 实际改动清单

| 文件 | 改动 |
|---|---|
| `src/seiscanvas/render/models.py`, `render/engine.py` | `SectionInfo` 原始/最终掩膜计数与来源；两类图共用 colorbar 位置布局、刻度侧与边界检查；剖面 `base_dir` 传入 reference loader |
| `src/seiscanvas/project/schema.py`, `defaults.toml` | `ReferenceSettings.path/variable/units/level_units`（可选）；`colorbar_position`（默认 right） |
| `src/seiscanvas/io/reference_sources.py`（新） | 外部表/NetCDF、模型内嵌参考变量读取；层级/单位校验；来源 notes |
| `src/seiscanvas/render/engine.py`, `io/reference_sources.py` | 新增来源错误统一为 `reference_failed`；`Save As` reference path rebase（`project/config.py`） |
| `src/seiscanvas/render/colormaps.py` | 规范化 palette 比较、内置/已导入重复查找、名称冲突辅助函数 |
| `src/seiscanvas/server/state.py`, `server/app.py` | 会话 CPT 注册表；import 重复/冲突响应；GET colormaps 的 imported 列表 |
| `frontend/src/types.ts`, `api.ts`, `Inspector.tsx` | 新 ReferenceConfig 字段、colorbar_position 选择器、CPT import 端点与自动去重反馈 |
| `tests/integration/test_stage5_final_review.py`（新） | 11 个独立复核测试（掩膜、参考来源、rebase、色条位置、CPT API 去重/冲突） |
| `tests/unit/test_colormaps.py` | 2 个规范化重复/内置证明测试 |
| `frontend/e2e/stage5.spec.ts` | 新增第 5 个真实浏览器场景（2 个视口）：缩放/平移查询与选点、颜色条位置 UI |
| `docs/adr/ADR-0007…md`, `docs/validation/v0.1.0/archive/STAGE-5-FINAL.md` | 本轮 ADR/报告；`STAGE-5.md` §3.5 更正 |

没有改科学数据、原公开设计基线、算法结果或版本号；没有引入依赖。

## 5. 实际测试结果

环境仍为 macOS 27.2.1 arm64 / Apple M4 / Python 3.12.11 / Node 24.24.0 /
Chrome 160 / Playwright 1.66.0。命令使用本机沙箱缓存：
`UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl"`。

### 5.1 Python 全量与 lint

```bash
uv run ruff check src tests
uv run pytest -q
```

实际：`All checks passed!`；**228 passed, 2 skipped in 82.49s**。2 skipped 是
未设置 `SEISCANVAS_RUN_PACKAGING=1` 的 packaging 验收（见 §5.3）。
相比 Stage 5 的 215，新增 11 个 final-review 集成测试 + 2 个 CPT 单元测试。
新测试还验证了 4 个配置可验证、24 个 SHA256 资产未变。

### 5.2 前端、构建、完整 E2E

```bash
cd frontend
npm run typecheck
npm run build
npm test
MPLCONFIGDIR="$PWD/../.cache/mpl" npm run e2e
```

实际：typecheck 通过；build 27 modules、JS 292.70 kB（gzip 88.70 kB）、CSS
15.31 kB；单元测试 **12 passed**；真实 Chrome E2E **20 passed (2.0m)** =
Stage 3 的 5 个场景×2 视口 + Stage 5 的 5 个场景×2 视口。20 个含原有全流程
（四项目、模型切换、MCMC gate、CPT、图层、分区选点、保存重载、PNG/PDF/SVG
导出、TPWT dateline、hole）以及本轮新增缩放/平移精度与色条位置 UI 场景。
E2E 使用临时 project copy，不写原始合成数据目录。

### 5.3 wheel / sdist 验收

```bash
SEISCANVAS_RUN_PACKAGING=1 UV_CACHE_DIR="$PWD/.cache/uv" \
  MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest tests/packaging -q
```

实际：**2 passed in 75.15s**。独立 wheel 在全新 venv 安装、
无 Node 启动；sdist 内容/禁止开发产物仍通过（必需清单已加入本轮报告、测试）。

### 5.4 数据完整性与哈希

`shasum -a 256 -c tests/fixtures/synthetic/SHA256SUMS.txt`：24/24 OK；
设计基线哈希与上表相同。未运行合成数据生成器、未修改 expected/suite 文件。

## 6. 剩余限制（必须随结论一起阅读）

1. **真实科学数据仍未验收**：本轮按用户要求只用合成数据；没有真实 TPWT/
   FFT/MCMC 输入。Stage 4 的真实数据验收、完整 CPT 资产（含 `seis`）与
   Windows/Linux 安装仍 pending。不要把本报告当作真实科研数据验证。
2. **外部/内嵌参考来源是 TOML 配置能力，不是新 UI 表单**；表格模型内嵌
   参考列、多文件 NetCDF 参考的完整数据验证不在本轮范围。外部参考每次
   地图/剖面准备都会读取来源文件，新的 I/O 性能未做基准。
3. **CPT 去重注册表仅本机当前服务会话内存**，重启后跨已导入 CPT 的去重
   不持久；内置名字/颜色冲突检测仍在每次 import 时进行。
4. **真实跨平台/长期负载未测**：本轮只在 macOS arm64；未重做全套性能基准
   （本轮不追求微优化，默认 right 路径的 Stage 5 指标不变）。Stage 5 已有
   colour-change p95 0.319 s 仍略高于建议 300 ms；Stage 4 的真实数据、完整
   资产和跨平台项仍在。
5. 非深度模型的 Section/Split 仍禁用，这是设计语义，不是未完成项。综合
   验收仍受设计 Definition of Done 的真实数据 pending 约束：v0.1.0 仍是
   development candidate，不据此宣称全面发布就绪。

## 7. 最终判定

**本轮（Stage 5-Final）合成复核通过，可停止并等待用户审核。** 三项指定能力
（外部/内嵌参考速度、色条位置、CPT 重复检测）已按原设计补齐；剖面/地图
掩膜经独立验证一致并更正报告；缩放/平移后的坐标查询与剖面选点经真实 Chrome
双视口通过；全量 Python 228 passed/2 opt-in skipped、前端 12 passed、真实 E2E
20 passed、wheel/sdist 2 passed。**未 push、未发布、版本保持 0.1.0。**

**发布验收结论：当前不直接发布。** 本轮解决了用户指定的合成最终复核缺口，
但 v0.1.0 规范定义的真实数据、完整 CPT 资产、Windows/Linux 交叉平台等
验收仍 pending；请在看到本报告后决定是否将其作为带明确限制的开发候选版，
还是补齐这些发布前条件。用户明确同意并完成相应验收前，不发布。
