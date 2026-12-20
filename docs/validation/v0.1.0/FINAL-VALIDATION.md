# SeisCanvas v0.1.0 — Final Validation（FV-1 → FV-5）

> **历史里程碑 / historical milestone (2026-12-18).** This is the FV-1 → FV-5
> phase report, kept intact for evidence. It is no longer the v0.1.0 acceptance
> entry; read the current [RELEASE-VALIDATION](RELEASE-VALIDATION.md) instead.
> Status statements below describe the date of this report.

| 项目 | 内容 |
|---|---|
| 阶段 | Final Validation：FV-1 科学/缓存一致性 → FV-2 Publication Style → FV-3 长时间稳定性 → FV-4 跨平台矩阵 → FV-5 全量回归/文档/发布资源 |
| 日期 | 2026-12-18（Asia/Shanghai） |
| 起点 | `c19f0c3 Implement vertical section split color scales (DS-1..DS-5)`；功能范围此后冻结 |
| 版本 | **0.1.0**（不升版；未 push、未打 tag、未发布） |
| 依据 | 已读 [`Design`](../../design/SeisCanvas-v0.1.0-Design.md)、[`STAGE-5-FINAL`](archive/STAGE-5-FINAL.md)、[`UI-REFINEMENT`](archive/UI-REFINEMENT.md)、[`RELEASE-CANDIDATE`](archive/RELEASE-CANDIDATE.md)；design baseline SHA-256 `90982969ed95ff5f36624f94f2d0c95df25394ab3c4dfc89c54cd1bd643c244b` 未改 |
| 决策 | [`ADR-0011`](../../adr/ADR-0011-final-validation.md) |
| 数据范围 | 只用现有 `tests/fixtures/synthetic/` 与 DS 合成 Moho fixtures；24 个原始资产未改；未处理缺失 CPT 资产，未引入真实数据 |

**状态。** FV-1、FV-2、FV-3、FV-5 在 macOS arm64 + 合成数据范围内完成并留有实际
证据；FV-4 的 macOS/Windows/Linux GitHub Actions matrix 已提交，**本地只执行
macOS leg**，Windows/Linux/GitHub 托管 runner 未执行，**不标为通过**。真实
TPWT/FFT/MCMC、完整 CPT/`seis` 资产、Windows/Linux 实际安装仍是 pending。
因此本轮只给出“合成验证 + 本地 macOS 验证 + 已建立 CI matrix”的结论，等待
用户审核；不发布、不 push、不打 tag。

本轮仅做验收与必要缺陷修复。没有新增功能/配置字段/依赖，没有改变科学公式、
插值/参考/掩膜原理、版本或设计基线；只修了 3 个被验证发现的真实问题（缓存文件
身份、窄图幅刻度文字碰撞、窄 split 双色标标签裁切）及验证脚本自身一个单位错误。

## 0. 阶段结论

| 阶段 | 状态 | 实际依据 |
|---|---|---|
| FV-1 科学计算与缓存一致性 | **通过（合成）** | 7 个新集成用例通过；fresh ProjectState 独立重算 PNG SHA/metadata/数组全等；发现并修复 stale file cache |
| FV-2 Publication Style 8.5/12/17.5 cm | **通过（macOS，合成）** | 15 case（4 类×3 宽 + split dual×3 宽）× PNG/PDF/SVG；字体/色条/轴/线宽/留白/物理尺寸检查；发现并修复 2 个窄幅排版缺陷 |
| FV-3 500–1000 连续交互 | **通过（单进程、合成 FFT）** | 20 warmup + **600 measured** 次 update+render；revision/ GC/Matplotlib 对象/缓存/当前 RSS/tracemalloc 记录 |
| FV-4 跨平台 GitHub Actions | **已建立；远程执行 pending** | `.github/workflows/final-validation.yml` 三平台矩阵；macOS 本地 smoke 通过，154 个 Python 子集用例通过；Windows/Linux 未运行，不报通过 |
| FV-5 全量回归/文档/资源/wheel+sdist | **通过（本轮本地范围）** | 全量 Python、前端、E2E、ruff、独立 packaging、`uv build`、SHA、链接/文档审查（见 §5） |

---

## FV-1 — 科学计算与缓存一致性

### 1.1 验证设计

从当前 `ProjectState` 缓存路径读取结果，再与**新建的 `ProjectState`（从磁盘/当前
config 重新读取、从不共享缓存）** 的 `render_map()` 比较：

- PNG SHA-256 相等；
- `metadata.model_dump(mode="json")` 完全相等（含 `scientific`、reference、
  mask_method、color scale、font/warnings 等）；
- `preparation.values`、longitude/latitude centers 逐元素 NaN-aware 相等。

模型文件、reference 文件和 station 文件都用**同路径改写**（保持 config 不动），
以测试缓存签名是否真的包含文件身份；参考权重、mask、interpolation 则改 config
字段。模型/项目切换都用新的 validated state 对照，并对 station hull 另用
Shapely `MultiPoint(...).convex_hull` 与 `intersects_xy` 独立判断网格有限值。
没有把同一条缓存路径调用两次当作“独立”。

### 1.2 发现并修复的 FV-1 缺陷：文件改写后 stale last-render

**复现（修复前）**：开启 FFT/vs 地图并 `render_map()`；直接把 `data/fft.csv` 的
`vs` 全部 +0.2（不改 config）；再次 `render_map()` 仍返回同一个 PNG，统计从
`map_render_hits=1,map_render_misses=1` 变成命中 1 次、miss 不变；只有再发一次
`update_config(state.config)` 才重载并改变输出。根因：

1. `_signature_for` 只含 model 主路径/model.files/station path，未含
   `reference.path`（模型级/变量级）以及 topography/coastline/fault/earthquake
   等图层 path；
2. 数据签名只在 `update_config` 时重新计算；独立 preview / export 请求不会检查
   文件是否已经变化。

**修复**（[`server/state.py`](../../../src/seiscanvas/server/state.py)）：
- `_signature_for` 加入所有模型/变量 reference path、全部图层本地 path，以及每个
  文件的 `size + mtime_ns`；保留 models/stations JSON；
- 新增持锁的 `_refresh_loaded_inputs_if_changed()`，在 `render_map()`、
  `render_section()`、`export_file()` 入口重新计算签名；若改变则先
  `load_project_data` + `validate_project_data`，成功后才换 data/signature、清
  缓存、`revision += 1`。加载/验证失败不替换旧状态，不产生假成功；
- 文件变化现在会被下一次 preview/export 自动识别，无需改配置或重新打开工程。

### 1.3 场景与最终结果

| 场景 | 触发 | 最终实际验证 |
|---|---|---|
| model file update | FFT CSV 同路径 `vs +0.2`，不调用 update_config | revision 1→2；第二次 render miss；PNG 变化且与 fresh 全等；section 也对照 fresh |
| reference speed（config） | FFT `reference.weighting: area_weighted→arithmetic` | reference values 变化；map prep miss 增加；fresh PNG/metadata/数组全等 |
| reference speed（文件） | 外部 `data/fft_reference.csv` 同路径改写 | 新 reference values = 旧 +0.25（rtol 1e-11）；自动 invalidate；fresh 全等 |
| station hull | 原 8 台站改为 3 个非共线台站 CSV | valid_values **17424→8734**；level 300 reference 4.605747→4.602502；独立 Shapely 网格有限值与 metadata 完全一致 |
| mask | `station_hull→full` | map prep miss +1；有效值增大；fresh 全等 |
| interpolation | `linear→nearest` | map prep miss 再 +1；values 发生真实变化；fresh 全等 |
| model switch | fft→mcmc（depth 100）→fft（depth 300） | 两次均等于对应 fresh；切回 fft 的 PNG/metadata 与最初完全一致 |
| project switch | open hole.toml，再 open 主工程 | open 后 `map_prep_entries=0`；hole 和主工程各自 fresh 完全一致 |

实际命令与结果：

```text
uv run pytest -q tests/integration/test_final_validation_science_cache.py
7 passed in 10.88s

# 已知缓存/回归也一起复跑
uv run pytest -q tests/integration/test_release_candidate_performance_cache.py \
  tests/integration/test_dual_color_scale_persistence.py \
  tests/integration/test_stage5_final_review.py
18 passed in 11.37s
```

**FV-1 结论：通过（合成范围）。** 修复后的缓存与全新独立加载结果完全一致；
模型文件、reference 文件、station hull、掩膜、插值、模型切换、工程切换均正确
失效/复用。仍未宣称检测同 size+mtime 的恶意改写或跨进程分布式缓存。

---

## FV-2 — Publication Style 图件验收（8.5 / 12 / 17.5 cm）

### 2.1 方法

脚本 [`scripts/final_validation_publication_widths.py`](../../../scripts/final_validation_publication_widths.py)
从原始合成 suite 的临时副本出发，使用默认 Publication Style（Helvetica → Arial
→ Liberation Sans → DejaVu Sans；9/9/9/10 pt；0.8/0.6/0.45 pt；白底），只改变
`layout.width_cm` 为 **8.5、12、17.5 cm**，渲染 4 类核心图件：

1. 2-D `hole` map；
2. TPWT 周期 40 s 切片；
3. FFT `vs` 深度 300 km 切片；
4. FFT 垂直剖面（A=(109,33)→A′=(115,37)、201 samples、100–500 km）。

另追加 DS 的 **split-depth 双色标垂直剖面**（boundary=300 km，RdBu/coolwarm）作为
DS-1→DS-5 后续 publication acceptance。总计 **15 case × 3 格式（PNG/PDF/SVG）
= 45 个导出实物**。输出和 machine-readable audit 在
[`docs/validation/v0.1.0/assets/final-validation/publication-widths/`](assets/final-validation/publication-widths/)：
`figures/*.png|pdf|svg`、`contact-8.5cm.png`、`contact-12cm.png`、
`contact-17.5cm.png`、`evidence.json`；`evidence.json` 记录每个 case 的尺寸、DPI、
font、字号、线宽、轴/色条 bbox、文本 bbox、每格式 SHA-256、PDF 字体与 SVG 文本统计。

### 2.2 发现并修复的 2 个窄幅 Publication Style 缺陷

#### a. 8.5 cm map 经度刻度重叠

修复前：8.5 cm 三个 map 的相邻经度标签各 4 对 bbox 重叠；例如 `108°E`/
`110°E` 水平重叠 19.0 px，`110°E`/`112°E` 17.7 px。12/17.5 cm 无问题。
**修复**：`_thin_crowded_axis_labels()` 在 final draw 后用实际 renderer bbox 从低
到高贪心保留可见标签，若与上一保留标签的相邻间距不足 4 px 就仅是
`label.set_visible(False)`；不删除 tick/grid，不改 locator/数据。8.5 cm 地图的
可见经度为 `108/112/116°E`，周期地图为 `170/175/180.0°E`；12/17.5 cm 保留
5 个完整标签。阈值 4 px 是保底间距，仍用 bbox 重叠/边界检查验证。

#### b. 8.5 cm split 双色标 section 的长竖排标签被画布裁切

修复前：在 8.5 cm 300 DPI split section（boundary 300）两个标签
`Upper (<300 km) · vs (%)` / `Lower (>=300 km) · vs (%)` 的 text bbox 超出 figure，
最大 13.6 px；当时 section 高 486 px，色条高度仅 63 px。
**修复**：split 分支用同字体/字号的 Matplotlib `TextPath` 行向量测量标签宽度，
在 `_section_layout` 里为旋转色条标签计算最低 axes 高度（留 0.10 in 安全余量），
只在需要时增加**物理高度**，不动宽度、字号、数据、标签或坐标轴；8.5 cm split
section 高度 **486→542 px**，min text-edge margin **14.7 px**。12/17.5 cm 高度
与画面不变。修复过程中一度误把 `FontProperties` 局部 import 遮蔽模块级名称，
导致 uniform section `UnboundLocalError`；立即删除局部 import 并重跑（这不是保留
在最终代码里的缺陷）。修复只作用于 `_section_layout` 的 split 分支，不改变
uniform/其它图件。

### 2.3 实际通过项（15 case）

| 检查 | 实际结果 |
|---|---|
| PNG 像素宽 vs `width_cm` | 8.5 cm→1004 px；12→1417；17.5→2067，300 DPI；最大宽误差 **0.002733 cm** |
| PNG 高度（4 核心 / split） | 8.5：827/810/827/609/542；12：1331/1294/1331/843/721；17.5：2123/2055/2123/1212/1090 px |
| PDF/SVG 物理宽度 | PDF `MediaBox` 与 SVG `width` 均匹配请求宽度（PDF 宽误差同 ≤0.002733 cm）；300 DPI |
| font | 全部 requested=Helvetica，macOS resolved=Helvetica，substituted=false；字号 9/9/10/8 等按 style 实际投影通过 |
| 色条 | 1 bar（uniform）或 2 bars（split）；宽 0.430 cm、长比 0.780；都在 figure 内、在主轴右侧、不与主轴重叠 |
| 线宽 | spine 0.8 pt、主刻度 0.6 pt、地图/剖面 guide grid 0.45 pt，均与 style 设置一致 |
| 留白/裁切 | 15 case text outside=0，bbox 重叠(>2px)=0；最小文本到画布边距 **14.71 px**（8.5 split） |
| PDF | 全部 300 DPI，`cid_truetype_all=true`，无 Type3；`pdftotext -layout` 抽出文本（长度 311–962 字符）|
| SVG | 全部有可编辑 `<text>` 14–24 个、`<image>` 2–3 个、含 Helvetica fallback；无字体转轮廓 |
| 视觉 | 实际查看三张 contact sheet 与 8.5 split 原始 PNG；没有标签越过画布或互相覆盖；色条/图题完整 |

### 2.4 复现与新增回归

```text
uv run python scripts/final_validation_publication_widths.py
# 15 case × 3 formats; exit 0
uv run pytest -q tests/integration/test_final_validation_publication_widths.py
7 passed in 1.36s         # map 3 source×8.5 + 12cm + split 3 widths
```

**FV-2 结论：通过（macOS + 合成，300 DPI 导出）。** 8.5–9/12/17–18 cm 四类图件
以及附加的双色标 split 均通过字体/色条/坐标轴/线宽/留白/物理尺寸/格式质量检查。
8.5 cm split 的 150 DPI **preview** 仍按既有最小 axes 保护返回
`preview_too_small`（300 DPI 导出可以），这项限制没有改成新功能；不属于本次
要求的三组导出不合格。

---

## FV-3 — 长时间运行稳定性

### 3.1 设计

脚本 [`scripts/final_validation_stability.py`](../../../scripts/final_validation_stability.py)
在一个进程、一个连续 `ProjectState` 上先做 20 次 warmup，再测量 **600 次**
`update_config → render` 操作（共 620 次，在用户要求 500–1000 内）：

- 450 measured map：深度在 9 个 FFT 原生层间循环、cmap 在已验证白名单
  RdBu/coolwarm/RdYlBu/Spectral 间切换、reverse、relative/absolute、
  layout width 8.5/12/17.5/18 cm；
- 150 measured section：split_depth boundary 150–450 km，width 12/17.5/18 cm，
  两个独立 band、带边界线；
- 每次独立 `update_config` 都必须 revision 恰好 +1；revision 从初始 1 到 final 621；
- periodic checkpoints 记录 `libproc.proc_pid_rusage` 当前 RSS、`ru_maxrss` 峰值、
  `tracemalloc.get_traced_memory()`、`gc.get_objects()` 类计数与 cache stats。

### 3.2 实际结果

| 指标 | 实际结果 |
|---|---|
| total / measured | 20 warmup + **600 measured**；最大耗时由 tracemalloc 开启造成，仅作为稳定性运行，不是性能基准 |
| renders | measured: **450 map + 150 section**；600 update，errors=0 |
| measured elapsed | 1419.51 s（23.66 min，平均 2.366 s/iter，**含 tracemalloc 开销**） |
| revision | initial **1** → final **621**，每次都精确 +1；final config 与最后一次应用 config 相等 |
| map prep cache | final/max entries **4** = limit **4**，从未超限；final map_render_misses=465、map_prep_misses=465、section_misses=155 |
| Matplotlib 资源 | 每次 GC checkpoint 的 Figure/FigureCanvasAgg/Axes/QuadMesh/PolyCollection/Colorbar count **全部 0**；直接 weakref Figure 在 GC 后释放；gc.garbage=0；gc objects 163294→163297（±3） |
| 当前 RSS 系列（checkpoint 0→600） | 303.95 → 328.34 → 329.89 → 328.84 → 333.47 → 330.06 → 255.84 → **249.09** MiB |
| RSS 峰值 / 结束 | 峰值 **343.09 MiB**（warm baseline 303.95，+39.14 MiB）；清理后 final current **221.36 MiB**；未随次数单调增长 |
| tracemalloc current | 0.00065 → 2.72（100 次）→ 2.72→2.72→2.72→ 6.38（500 次）→ 6.39→ **6.36 MiB**（最后 100 次持平） |
| tracemalloc peak | 94.16 MiB（瞬时）；top retained growth 1.80 MiB engine/values、3.75 MiB pathlib 单对象（见 evidence 逐行） |
| state stability | final view=map、depth=450 km、cmap=Spectral、width=18 cm、section mode=uniform（与最后配置一致）；无异常 |

### 3.3 发现并修复的 FV-3 验证工具问题

- 首次压力循环用了未经白名单确认的 `viridis`，被 `resolve_colormap` 正确
  拒绝（不是产品缺陷）；改用已验证白名单 `RdBu/coolwarm/RdYlBu/Spectral` 后
  600 次全部成功，说明白名单 gate 仍生效。
- 首轮完成后的报告函数把 macOS `resource.ru_maxrss`（bytes，而非 KiB）又乘
  1024，显示成 351328 MB；修 `peak_rss_bytes()` 为 macOS 不乘、Linux 才乘 1024，
  并把已完成运行证据的峰值单位按 /1024 校正为 **343.09 MiB**。当前 RSS 来自
  `libproc.proc_pid_rusage`，不受该单位错误影响。这个错误只影响峰值字段的展示，
  不改产品、GC 结果或 tracemalloc/缓存数据。最终 evidence 中有
  `peak_rss_unit_correction` 说明。
- 这次压力运行**没有**在浏览器里跑 600 次前置链路，也没有在 Windows/Linux 上
  跑；它是同一 `ProjectState` 的验证式“交互+渲染”连续负载，不宣称长期真实
  大模型、多线程或跨平台泄漏证明。

---

## FV-4 — 跨平台兼容性（GitHub Actions matrix）

### 4.1 已提交的矩阵

[`.github/workflows/final-validation.yml`](../../../.github/workflows/final-validation.yml)
在 `workflow_dispatch`、push main、pull_request 触发，三个 runner：

```yaml
matrix:
  os: [macos-latest, windows-latest, ubuntu-latest]
```

每个 runner 执行：

1. `actions/checkout@v4`、Python 3.12、`astral-sh/setup-uv@v5`、Node 24；
2. `uv sync --locked`（锁定的 Python 环境安装）；
3. `uv run seiscanvas --version`（实为 0.1.0）与对合成 suite 的 `validate`；
4. `scripts/final_validation_platform_smoke.py`：FastAPI `TestClient` 启动/健康
   检查、project API、preview API、FFT map 与 section 绘图、缺失字体 fallback、
   PNG/PDF/SVG 导出与像素/字体检查；
5. 跨平台 Python 子集：`tests/unit` + `tests/integration/test_api.py` +
   `test_final_validation_science_cache.py`；
6. `npm ci` + `npm run typecheck` + `npm test` + `npm run build`；
7. 上传 `seiscanvas-{runner.os}-smoke.json` artifact。

### 4.2 实际执行与未执行

- **macOS 本地 leg（非真正的 Actions runner）已通过**：
  ```text
  uv run python scripts/final_validation_platform_smoke.py --output /tmp/fv4-local-macos.json
  → status "passed"；health/project/preview/map/section/fallback/PNG/PDF/SVG 全通过
  uv run pytest -q tests/unit tests/integration/test_api.py \
    tests/integration/test_final_validation_science_cache.py
  → 154 passed in 8.33s
  uv run seiscanvas --version → seiscanvas 0.1.0
  uv run seiscanvas validate tests/fixtures/synthetic/seiscanvas.toml → 配置有效
  ```
  本地 macOS smoke 实际 font requested=Helvetica，resolved=Helvetica，
  substituted=false；缺失字体 fallback 检查 `substituted=true`。
- **Windows / Linux 未执行。** 本轮不 push、不发布；GitHub Actions 只有在
  push/手动触发后才能在这些 runner 上真正执行。`fv4-matrix-status.json` 明确写
  `not_executed_runner_os: ["windows-latest","ubuntu-latest"]`、状态为 pending。
  这些平台不标为通过；这是原始 DoD 的跨平台 pending 项。macOS 的 Actions
  runner 也尚未远程执行（本地是同一台 macOS 运行代码，不是 GitHub runner
  evidence）。
- 矩阵 YAML 用 Ruby Psych parse 验证过键含 `name/on/jobs`、matrix 三 OS 及
  `platform-smoke`；没有把语法 parse 当作远程执行。
- 字体的关键设计是“requested Helvetica → Arial → Liberation Sans → DejaVu
  Sans”；在 Linux runner 可能 resolved 为 Liberation Sans/DejaVu Sans，故
  smoke 只要求 resolved ∈ chain 并记录 substituted，不假定 Helvetica 到处存在。

**FV-4 结论：matrix 已建立，macOS 本地 smoke/subset 通过；Windows/Linux 实际
执行 pending，不通过。** 等待用户审核/远程触发后，再补对应 runner 记录。

---

## FV-5 — 全量回归、文档审查、发布资源与独立安装

### 5.1 最终门禁（本轮实际运行）

| 检查 | 最终实际结果 |
|---|---|
| `uv run ruff check src tests scripts/final_validation_*.py` | **All checks passed!** |
| `uv run pytest -q` | **271 passed, 2 skipped in 60.38s**（2 skipped = opt-in packaging；新增 11 个 FV integration 测试；总计 257→271） |
| `cd frontend && npm run typecheck` | 通过（含 e2e TS） |
| `cd frontend && npm test` | **12 passed in 74ms**（2 files） |
| `cd frontend && npm run build` | 通过；`index-BxCI3wpv.js` 323.87 kB (gzip 97.10)，`index-BOc_7zR5.css` 33.50 kB (gzip 7.15) |
| `cd frontend && npm run e2e` | **36 passed (2.5m)**：stage3/stage5/ui-refinement/release-candidate/dual-color-scale ×2 视口；修复后重新跑全量 |
| `SEISCANVAS_RUN_PACKAGING=1 … uv run pytest tests/packaging -q` | **2 passed in 54.79s**（干净 venv 安装 + sdist 清单含 Final Validation；见 §5.3） |
| `uv build` | `Successfully built dist/seiscanvas-0.1.0.tar.gz` 与 `…-py3-none-any.whl` |
| `cd tests/fixtures/synthetic && shasum -a 256 -c SHA256SUMS.txt` | **24/24 OK** |
| design baseline SHA-256 | `90982969ed95ff5f36624f94f2d0c95df25394ab3c4dfc89c54cd1bd643c244b` 未变 |
| `git diff --check` / 版本 | diff check rc=0；`pyproject.toml` version=0.1.0；未 push/tag/publish |
| 文档链接 | ADR-0011 + FINAL-VALIDATION 的内部相对链接全部存在；README/设计索引已加链接 |

**新增 Python 覆盖：** FV-1 7 个（`test_final_validation_science_cache.py`）+
FV-2 7 个参数化断言（`test_final_validation_publication_widths.py`）=11，均为独立
integration 用例；旧测试未删/未弱化。说明：FV-2 脚本的 15-case evidence 是
验收实物，pytest 只覆盖关键几何修复回归。全量 E2E 36 个既包含原先 34 个，也
包含 DS 2 个。

### 5.2 文档审查

已按要求阅读 4 份指定文档。核对结果：

- 设计基线 hash 未变；原始 `tests/fixtures/synthetic/` 的 24 个资产未改，
  `Stage 5-Final`/UI-Refinement/RC 的既有证据均保留（E2E 覆盖旧截图后已将
  被覆盖的旧跟踪文件恢复；新证据在 `final-validation/` 与既有 DS 目录）。
- 新链接已加入 `README.md`、`docs/design/README.md`；`docs/ARCHITECTURE.md`、
  `docs/DEVELOPMENT.md`、`docs/user-guide/README.md` 同步说明 FV-1 文件指纹刷新、
  FV-2 窄幅排版与 Final Validation 脚本。
- 新增 [`ADR-0011`](../../adr/ADR-0011-final-validation.md) 记录三个产品缺陷修复
  及范围限制；未新增 ADR 不改写原 Design baseline。
- 本轮没有引入新功能/新依赖/新配置字段；版本与既有 CPT 语义保持。CPT 缺失
  资产仍明确 pending，没有假装补齐。
- README/指南的语言：保留原有中英文混排风格；所有新资产路径在文档中可解析。

### 5.3 独立 wheel / sdist 安装验证与发布资源

`tests/packaging/test_wheel_acceptance.py` 的 sdist 必需清单已加入本轮
FINAL-VALIDATION/ADR-0011、API workflow、3 个 FV scripts、2 个 FV integration
tests、FV-2 evidence/contact/split png、FV-3 evidence、FV-4 local smoke/matrix
status。验证命令：

```bash
SEISCANVAS_RUN_PACKAGING=1 UV_CACHE_DIR="$PWD/.cache/uv" \
  MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest tests/packaging -q
```

实际：**2 passed in 54.79s**。它构建 wheel 与 sdist，在干净 venv 中安装 wheel 并
从仓库外启动（无 Node 运行时）；对 sdist 的必需文件做检查并禁止 `.git/`、
`.cache/`、`node_modules/`、test-results、`.venv/` 等开发产物。最终 `uv build`
产出本地 `dist/seiscanvas-0.1.0-py3-none-any.whl` 与
`dist/seiscanvas-0.1.0.tar.gz`。

### 5.4 本轮改动与发布资源审查

产品代码只改 2 个文件：

- `src/seiscanvas/server/state.py`：文件指纹扩展（reference/图层 path）+
  render/export 前自动 reload/clear/revision 的修复；
- `src/seiscanvas/render/engine.py`：窄幅刻度 label thinning + split section
  最低标签高度自适应。

新增：`.github/workflows/final-validation.yml`、3 个 FV validation scripts、2 个
FV integration tests、`ADR-0011`、本报告、`docs/validation/v0.1.0/assets/final-validation/`
真实图件/JSON（4.2 MiB 左右，含 45 个 300 DPI 图件和 contact sheets）；
更新 README、design index、ARCHITECTURE、DEVELOPMENT、user-guide、CHANGELOG 与
packaging 必需清单。没有改 pyproject 版本、没有改依赖/lockfile、没有改原始
synthetic suite、设计基线或既有报告。

## 6. 残差与未宣称事项

1. **FV-4 Windows/Linux 未执行。** 三平台 workflow 已提交，但只有本地 macOS
   smoke；不能宣称跨平台通过。需要用户审核后触发/推送到 GitHub 才能取得三个
   runner 的真实结果。GitHub Actions 依赖的 runner 字体/安装行为仍未实测。
2. **真实数据仍 pending。** 本轮只用合成 FFT/MCMC/TPWT/hole 与合成 Moho；
   没有把合成验收当真实科研数据验证。完整 CPT（含 `seis`）资源按要求暂不处理。
3. **FV-3 是服务层单进程负载。** 600 measured 连续更新/渲染证明了本进程中
   revision/缓存上限/Matplotlib 对象 GC 稳定；不等于浏览器 600 次、真实大模型、
   多进程长期运行或跨平台内存证明。tracemalloc 开启时耗时大幅增加，只用于观测。
4. **FV-2 8.5 cm split preview**在 150 DPI 仍触发既有 `preview_too_small`；
   300 DPI 导出通过并已修复标签裁切。没有新做移动/超窄响应式或水平双色条。
5. 未用真实 `FFT/MCMC/TPWT` 数据；没有修改原始数据、CPT 资源或 scientific
   formulas。没有 push/tag/publish；版本仍 0.1.0。

## 7. 复现命令

```bash
# FV-1
uv run pytest -q tests/integration/test_final_validation_science_cache.py
# FV-2
uv run python scripts/final_validation_publication_widths.py
uv run pytest -q tests/integration/test_final_validation_publication_widths.py
# FV-3 (≈24 min with tracemalloc; use the supplied flags)
uv run python scripts/final_validation_stability.py --iterations 600 --warmup 20
# FV-4 local leg / matrix (remote only after user-approved push/manual trigger)
uv run python scripts/final_validation_platform_smoke.py
# FV-5 final gates (see §5.1)
uv run ruff check src tests scripts/final_validation_*.py
uv run pytest -q
cd frontend && npm run typecheck && npm test && npm run build && npm run e2e && cd ..
SEISCANVAS_RUN_PACKAGING=1 uv run pytest tests/packaging -q
uv build
cd tests/fixtures/synthetic && shasum -a 256 -c SHA256SUMS.txt
```

**最终判定：** 在冻结功能范围、合成数据和本地 macOS 范围内，FV-1/FV-2/FV-3/FV-5
通过且缺陷有证据、有修复、有回归；FV-4 已建立并验证本地 leg，但 Windows/Linux
及托管 Actions 未执行，明确 pending。等待用户审核，未 push、未打 tag、未发布；
不把未执行项写成通过。

## 8. 发布前文档及仓库整理（2026-12-18，不新增开发阶段）

本节记录 FV-5 之后的发布前整理。只移动/索引文档、删重复过程资产、改打包规则和
链接；**未改科学计算、产品逻辑、版本或原始合成数据**（设计基线 SHA-256 与
合成 24 项 SHA-256 均再次确认）。

### 8.1 决策与验证归档

- ADR：`docs/design/ADR-0001…0011` 全部原样移入 [`docs/adr/`](../../adr/README.md)，
  新增决策总索引（主题/状态/链接）；`docs/design/README.md` 精简为规范基线 +
  指向 ADR/Validation/Prompt 索引的入口。11 个 ADR 一个未删，无改写原规范
  基线（design SHA 未变）。
- Validation：最终验收入口留在
  [`docs/validation/v0.1.0/FINAL-VALIDATION.md`](FINAL-VALIDATION.md)；其余 10 份
  历轮报告（Stage 0–5、Stage 5-Final、UI-Refinement、Release Candidate、
  Dual Color Scale）全文移入 [`archive/`](archive/)。新增
  [`docs/validation/README.md`](../README.md) 与 [`v0.1.0/README.md`](README.md)
  两级索引，FINAL 入口置于最前；原 `docs/validation/assets/` 整树移入
  `docs/validation/v0.1.0/assets/`。
- Prompt：`docs/design/SeisCanvas-v0.1.0-UI-Refinement-Prompt.md` 与原先位于
  `tests/fixtures/synthetic/STAGE-5-Prompt.md` 的历史任务 prompt 移入
  [`docs/archive/prompts/`](../../archive/prompts/README.md)（附归档说明，明确
  它们是历史输入而非现行规范；后者从未在 24 个 checksummed 数据文件清单中）。
- 所有 Markdown 相对链接、代码/报告中旧路径、E2E 截图写入路径、复现脚本默认
  output 路径均已改到新位置；原合成数据与测试 fixture 未动。

### 8.2 精简重复/过程资产

整理前 `docs/validation/assets` 共 **211 个文件 / 45,486,294 bytes**，整理后为
**175 / 32,839,774 bytes**（少 **36 文件 / 12,646,520 bytes**；保留文件的 SHA-256
重复组为 **0**）：

- 删除 `release-candidate/baseline/` 的 22 个文件 / 7,555,887 bytes：它们与
  `ui-refinement/final/` 同场景截图逐字节相同；保留 `ui-refinement/final/` 为
  唯一 canonical 版本，并在 RC 报告中说明该去重，对比数值/结论未改。
- 删除 `ui-refinement/step*.png` 13 个中间过程截图及重复的
  `probe-1024x768-fft-main.png`，共 14 文件 / 5,090,752 bytes；最终
  `ui-refinement/final/`、`baseline/` 及 UI 报告的文字记录保留。
- 保留：stage 0–5/最终验收的核心截图、UI refinement 最终图、RC after/
  publication/performance、DS three-way comparison/evidence、FV-1..5 的 JSON
  证据、FV-2 的 15 case×PNG/PDF/SVG 与 contact sheet，以及所有 scripts。
- 删除未跟踪的 `docs/.DS_Store`、`docs/validation/.DS_Store`；最终清掉
  `.pytest_cache`、`.ruff_cache`、`.cache`、`frontend/test-results` 与 `__pycache__`
  （见 §8.4）；`.venv`/`node_modules` 作为开发环境不属打包文件、保持未跟踪；
  `dist/` 由 `uv build` 重新生成并保留最终发行包供审核。原始
  `tests/fixtures/synthetic/` 24 个被校验资产的 SHA-256 仍 24/24 OK。
- 去掉两处 pre-existing dead code lint（`generate_dual_color_scale_figures.py`
  的 unused numpy import / unused loaded_path variable），不改绘图行为。

### 8.3 打包规则与发行包体积

- Wheel：`packages = ["src/seiscanvas"]`；packaging test 现在断言 wheel 的成员
  **只**是 `seiscanvas/` 运行时模块/内置前端和 `seiscanvas-0.1.0.dist-info/`，
  不含 docs/tests/scripts/frontend/examples。
- Sdist：`pyproject.toml` 新增
  `[tool.hatch.build.targets.sdist] exclude = ["/docs/validation/v0.1.0/assets", "/docs/validation/v0.1.0/assets/**"]`；
  sdist 仍保留全部源码、`frontend` 构建源与锁文件、测试、fixtures、原始合成
  suite、脚本、docs 文本、ADR 与 `.github` workflow；**不保留**完整历史验收
  图件。packaging test 删去了那些历史图件的 required 项，并断言 sdist 中没有
  `docs/validation/v0.1.0/assets/`、且 sdist <5 MiB。干净 venv wheel/sdist
  安装/启动验收仍通过。
- 体积（同一工作树整理前→后，最终 `uv build`）：

| 产物 | 整理前 | 整理后 | 变化 |
|---|---:|---:|---:|
| wheel | 261,773 bytes (255.6 KiB) | **261,760 bytes (255.6 KiB)** | **−13 bytes (−0.005%)** |
| sdist | 44,288,839 bytes (42.24 MiB) | **约 1.562 MB / 1.49 MiB** | **约 −42.73 MB (−96.474%)** |
| sdist 成员数 | 430 | **224** | −206 |
| docs 总量 | 46,007,516 bytes / 244 files | **约 33.37 MB / 212 files** | **约 −12.63 MB (−27.46%) / −32 files** |
| validation assets | 45,486,294 bytes / 211 files | 32,839,774 bytes / 175 files | −12,646,520 bytes / −36 files |

sdist 大幅减少的原因是历史图件不再进入源包（约 32.8 MB 的 docs/validation
assets 被排除）；wheel 仍只有运行时资源。sdist 是 gzip 压缩文本文件，报告自身
也被收入其中，所以插入最终测量数后的大小可能有几十字节浮动；表中给的是最终
`uv build` 的实测值/约数。发布阶段不会 push/tag。

### 8.4 整理后的必需验证（实际）

- `uv run python scripts/check_docs_links.py` — **363 relative links in 38 Markdown files; all resolve**。
- `uv run ruff check src tests scripts/final_validation_*.py scripts/generate_dual_color_scale_figures.py` — All checks passed!
- `uv run pytest -q` — **271 passed, 2 skipped in 63.97s**（整理后，2 skipped 为 opt-in packaging）。
- `cd frontend && npm run typecheck && npm test && npm run build && npm run e2e` — 通过；
  tests **12 passed**，E2E **36 passed (2.5m)**，bundle 与打包检查一致（`index-BxCI3wpv.js`，`index-BOc_7zR5.css`）。
- `SEISCANVAS_RUN_PACKAGING=1 … uv run pytest tests/packaging -q` — **2 passed in 40.61s**。
- `uv build` — `Successfully built dist/seiscanvas-0.1.0.tar.gz` 与 wheel；
  synthetic SHA-256 **24/24 OK**；design baseline SHA-256 未变；version 仍 **0.1.0**；
  未 push、未打 tag、未发布。

**整理后结论：** 原始设计基线、全部 ADR、历轮验证记录、科学验证数据、测试代码与
原始合成数据都保留（只按规定归档/索引，去除了重复及中间过程截图）。最终验收
入口仍为 [FINAL-VALIDATION.md](FINAL-VALIDATION.md)；Windows/Linux 跨平台运行、
真实数据验收和完整 CPT 资产仍为 pending，未在本次整理中声称通过。等待用户
审核；无新功能、无新阶段、无发布。

## 9. Post-final Minimal Configuration addendum

After this FV record, the user requested the separate v0.1.0 Minimal Configuration & AI Guidance
special (MC-0→MC-4). It is recorded in
[MINIMAL-CONFIGURATION.md](archive/MINIMAL-CONFIGURATION.md) with
[ADR-0012](../../adr/ADR-0012-minimal-configuration.md); it adds path-first defaults,
explicit save/reopen reproducibility, Web per-model warnings and bilingual AI guides.
It does not alter the FV results or their pending Windows/Linux and real-data limits.
For the current v0.1.0 scope read this FV record together with that post-final report.
