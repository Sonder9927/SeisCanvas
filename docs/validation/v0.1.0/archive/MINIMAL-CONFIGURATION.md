# SeisCanvas v0.1.0 — Minimal Configuration & AI Guidance（MC-0 → MC-4）

| 项目 | 内容 |
|---|---|
| 日期 | 2026-12-18（Asia/Shanghai） |
| 版本 | **0.1.0**（不升版；未 push、未打 tag、未发布） |
| 起点 | `6f47dae Organize v0.1.0 docs, ADRs and validation archive`；新设计文档 `docs/design/SeisCanvas-v0.1.0-Minimal-Configuration-Design.md` 为用户本轮提供 |
| 决策 | [`ADR-0012`](../../../adr/ADR-0012-minimal-configuration.md) |
| 范围 | 只做 MC-0…MC-4；不新增科学算法、不引入 AI 服务/数据库/网络依赖；原设计基线、原合成数据未改 |
| 数据 | 新 `docs/ai/minimal-configuration/` 合成 fixtures；旧 `tests/fixtures/synthetic/` 24 项 SHA 未改；另对用户提供的未公开真实模型做了只读 CLI + 渲染定性试用（不记录参数、数值或图件，见 MC-2.1） |

**结论。** MC-0→MC-4 在本地 macOS + 新合成 fixtures + 原有 271 个 Python 用例/36 个
Chrome E2E 的范围内完成。极简自描述 NetCDF 仅写路径、极简标准 CSV、显式列映射、
多模型/台站、多周期文件均可验证和绘图；Web 可改模型/变量/周期，显式另存后重启图像
字节一致，并可继续导出。缺单位/CRS/深度方向/表示形式/列映射等反例明确失败，不伪成功。
用户提供的未公开真实模型已在只读、合成之外的试用中通过 CLI 验证与地图/剖面渲染
smoke（仅记录定性结论，细节不公开，见 MC-2.1）；其暂定单位/基准仍待用户确认，完整 CPT/`seis`、Windows/Linux
与用户反馈仍 pending。本报告冻结 v0.1.0 功能范围，等待用户审核试用，不发布。

## MC-0 — 审计现有 defaults / schema / loader / CLI / 前端保存流程

**起点状态（2026-12-18，工作树 clean）：** `6f47dae`；继承上轮清理后的独立门：
`ruff` 通过，`pytest` **271 passed, 2 skipped**，frontend **12**，Chrome E2E **36**，
packaging **2**；24/24 synthetic SHA，design baseline SHA
`90982969ed95ff5f36624f94f2d0c95df25394ab3c4dfc89c54cd1bd643c244b` 未改。

**真实阻塞项（改动前直接运行 `uv run seiscanvas validate /tmp/mc-probe/minimal.toml`）：**

```text
错误：配置无效：/tmp/mc-probe/minimal.toml
invalid project configuration:
  - version: Field required
  - models.0.id: Field required
  - models.0.name: Field required
```

代码审计（`project/schema.py`、`project/config.py`、`io/registry.py`、`io/netcdf.py`、
`io/tables.py`、`io/build.py`、`server/state.py`、`cli.py`、`frontend/src/App.tsx`）：

| 阻塞/语义缺口 | 审计结果 | 处理步骤 |
|---|---|---|
| 顶层/模型必填 | `version`、`ModelSettings.id/name`、`layer.id` 均必填；`version` 无默认 | MC-1 |
| 格式/表头/列 | `format` 缺省 silently 是 `table`；header/delimiter 缺省固定；表头别名映射把 `x/y/stlo` 等也自动当坐标 | MC-1 |
| NetCDF 科学元数据 | 加载器已从 `units` 属性取单位，但 `representation` 属性从未被消费；CRS/深度方向/depth datum 用旧默认可能静默 | MC-1 |
| 自动视图 | `view.model` 缺省即空；无第一个可绘制模型、变量、原生中间层逻辑；缺 view 与显式清空不可区分 | MC-1 |
| 地图区域 | `map.region` 永远默认 `[107,117,30,40]`，不来自数据；日界线分支无适配 | MC-1 |
| 默认值来源 | `defaults.toml`/Pydantic 已有唯一默认体系，但字段分散；需生成可审计快照 | MC-1/MC-3 |
| 错误半径 | 一个坏模型阻断所有模型，Web 无法切换其他合法模型；未知表示只 warning 而 CLI 仍成功 | MC-1/MC-2 |
| 清空状态 | 前端清空模型会设 `view.model=null`，保存后字段省略；若只按 `model is None` 自动重选会破坏显式清空 | MC-1 |
| 保存/原文件 | 已有原子 Save/Save As、相对路径 rebasing、CPT 引用；解析必须不自动写回 | MC-1/MC-2 |
| 指南空白 | 没有独立、双语、与真实 schema 同步的 AI 配置指南或自动示例校验 | MC-3 |
| 独立安装 | 是否包含新指南/示例的 sdist/wheel 验收清单需要同步 | MC-4 |

**审计判定：** 不另造 minimal schema；保留原 v1 Pydantic 模型，增加一个
`project/minimal.py` 的安全解析前置阶段，由 `project/config.py` 的共享入口调用。
显示/插值/布局继续使用既有 defaults；只对“省略的初始配置”做数据/元数据驱动补全。

## MC-1 — 极简 schema 与解析、自动初始化

### 实现决策（详见 ADR-0012）

- `version` 缺省为 1；显式未知版本仍拒绝。
- 缺 `project.name` → TOML 文件名 stem；缺模型 `id`/`name`/`layer.id` → 确定性路径规则。
  同名异目录的模型得到不同 ID；同名文件、完全重复路径在极简块中诊断；保存后 ID 固定。
- 极简模型缺 `format` → 后缀/NetCDF 文件头/可读分隔文本检测。表头、分隔符按实际行
  检测；标准名称自动映射；`x/y/z/stlo/stla` 必须显式 `columns`，不猜。
- 科学元数据严格解析**不再由模型是否写 `id`/`name` 决定**。含模型文档默认采用严格规则：
  NetCDF 读取 CF `standard_name`/`axis`、单位、`positive`、`representation`、`depth_datum`
  和 CRS 属性；缺必需科学字段写入内部未解决错误，绝不由数值范围/文件名/`z` 推断。
  仅结构上的“旧完整文档（legacy-complete）”（原始文档显式 `version = 1` + `[view]` 表 +
  `map.region`，且有模型）保留旧 schema 默认值以兼容旧完整 TOML。该判定完全不含
  id/name；详下。
- 整个 `[view]` 缺省 → 第一个可载入模型、第一个变量、有效原生中位层（偶数取较低，
  不插值）、已知表示同 mode；否则不自动。**存在空 `[view]` 表也不自动**，保留清空状态。
- 缺 `map.region` → 选定/首个可载入模型的有限连续经纬度分支整数 floor/ceil + 至少 1°
  与 5% span 留白；跨日界线保持连续经度。显式/保存后的 region 不被模型切换覆盖。
- 保存：自动解析结果在内存中生效；原文件只读；用户显式 Save/Save As 才写完整
  `view`、区域、units/representation/crs/ IDs 等。存在未解决模型时拒绝保存。

### 实际最小配置与 CLI 输出

`docs/ai/minimal-configuration/seiscanvas-netcdf.toml` 全文只有两行（一个
`[[models]]` + `path`）。实际输出：

```text
$ uv run seiscanvas validate docs/ai/minimal-configuration/seiscanvas-netcdf.toml
配置有效：...（schema v1，project='seiscanvas-netcdf'，projection=mercator，
region=[109.0, 113.0, 29.0, 33.0]，models=1，view='self-described-vs'/'vs'）
自动默认：auto view: model=self-described-vs, variable=vs, depth=100.0, mode=absolute
自动默认：auto map.region from model self-described-vs: [109.0, 113.0, 29.0, 33.0]
```

真实检查过的反例（均非零退出、错误含模型/字段，不是空成功）：

```text
缺 units  : model 'velocity-table': incomplete scientific metadata: units.depth is required
缺 CRS    : model 'velocity-table': incomplete scientific metadata: crs is not declared
歧义列    : non-standard coordinate columns ['stlo', 'stla', 'z'] are not auto-mapped; ... columns =
表示冲突  : model 'self-described-vs': incomplete scientific metadata: representation 'relative' ... conflicts with NetCDF attribute 'absolute'
缺方向    : depth_positive is not declared
缺表示    : representation is not declared for velocity-like variable 'vs'
未知字段  : invalid project configuration ... formt: Extra inputs are not permitted
缺文件周期: NetCDF files must declare an explicit period/depth ... no depth/period axis ...
```

边界也实测：缺 `depth_datum` 不阻止普通地图（默认记录 `unspecified`，只有依赖 datum
的 `split_moho` 由既有守卫报 `section_moho_depth_datum_required`/mismatch）；缺
`depth_positive`/缺 CRS 则极简模型未解决；显式 `[map] region` 在切换模型后保持；
空 `[view]` 清空选择保存重开后仍为空；64 位浮点/像素由实际 load+render 验证。

新增 `tests/integration/test_minimal_configuration.py`：**23 passed**（含日界线、
同名异目录 ID、显式空选择、缺 metadata、多个模型容错、显式保存→重启字节一致、
单台站 station_hull 绑定、旧完整表缺 delimiter 检测，以及 4 个明确 id/name/version
的元数据绕过回归）。

### MC-1 follow-up — 元数据校验策略复核修正（2026-12-18 用户复核）

用户复核指出原实现把 `minimal_model` 判为“无 version 或无 id 或无 name”，因此一个写
了 `version = 1`、`id`、`name` 的极简/部分文档不会进入严格元数据解析，缺 CRS、
depth_positive 或 representation 会沿旧默认静默通过。**已修正：判定完全不看 id/name。**

- **新判定：** `legacy_complete = had_version and had_view and had_region and models`。
  仅旧完整文档（显式 `version=1`、`[view]` 表、`map.region`）沿用原完整 schema 的
  隐式默认并保持原有输出；其他含模型文档全部做科学元数据严格解析。添加 `version=1`、
  id、name 单个/多个不再能关闭 units、CRS、深度方向、速度类 representation 的校验。
- **回归：** 在 `test_minimal_configuration.py` 新增参数化
  `test_explicit_ids_names_and_version_cannot_bypass_required_science_metadata`：
  在 `version=1` + 显式 `id`/`name` 的表中分别缺 `units`、`crs`、`depth_positive`、
  `representation`，4/4 均失败且各报正确字段。另更新旧完整兼容用例：
  `version=1` + `[view]` + `map.region` 且省略 crs/depth_positive/delimiter 的旧表
  仍按旧默认成功加载（`columns is None`，没有强加 minimal 默认）。
- **验证：** 上述变更后 `pytest` **297 passed, 2 skipped**（旧 271 无删弱 +
  `test_minimal_configuration.py` 23 项 + guide 3 项 = 297）；
  `ruff check src tests scripts` 通过。原报告的 293/19 与 §MC-4 的“新集成 17”
  均为测试数量笔误，已统一更正为 **297/23**。
- **文档同步：** 中英文指南 §3 均新增“metadata-strict vs legacy-complete”规则，明确
  模式判定不读取 id/name、旧完整字段的兼容边界；ADR-0012 §3 记录同一决策及回归。
  该策略是安全收紧：此前依赖旧隐式默认的**部分**旧配置会失败，旧完整表面文档不变。

## MC-2 — CLI/Web 数据确认、默认值、保存复现及资源引用

- **Web 容错**：`load_project_data(..., tolerate_model_errors=True)` 仅在 Web 的
  多模型/极简未解决状态启用；默认严格，CLI `validate` 始终 fail-fast。
  第一个候选缺 CRS 时实际 `/api/project` 返回合法模型 `good` + warning 包含 `bad`；
  初始预览为 `good/vs` 200；同一项目 `seiscanvas validate` 非零。`/api/project/save`
  对未解决状态返回 422，且不生成文件；普通已解决项目仍正常 Save/Save As。
- **真实浏览器**：新增 `frontend/e2e/minimal-configuration.spec.ts`。它复制
  `docs/ai/minimal-configuration`，打开 `seiscanvas-multi.toml`（仅 path 阵列 +
  station 图层），核验自动 view 为 `self-described-vs/vs`、depth 100、region
  [109,113,29,33]、engine metadata、原文件字节不变；在 Web 改模型为 phase-period
  （变量 phase_velocity）并把原生周期从 10 改到 20；用 **另存为** 写入
  `minimal-saved.toml`；核对源文件仍字节相同、已保存 TOML 含 version/view/period/
  ID 且无内部错误字段；页面 reload 后图像 SHA-256 与保存前一致；随后从 Web 的导出
  面板导出 PNG（真实文件头）。测试在 1280×800 与 1440×900 DPR2 两个项目均通过：
  **2 passed**（每个约 4.4s）。
- 证据截图（真实浏览器写入）：
  [`minimal-open-1280x800.png`](../assets/minimal-configuration/minimal-open-1280x800.png)、
  [`minimal-open-1440x900-dpr2.png`](../assets/minimal-configuration/minimal-open-1440x900-dpr2.png)、
  [`minimal-saved-period-1280x800.png`](../assets/minimal-configuration/minimal-saved-period-1280x800.png)、
  [`minimal-saved-period-1440x900-dpr2.png`](../assets/minimal-configuration/minimal-saved-period-1440x900-dpr2.png)。
- **保存复现**：集成测试验证自动解析不写原文；显式 save 写完整有效配置；重新
  `load_project_file` 不再需要 auto resolution（`resolution_notes == ()`）；前后 PNG
  字节相等。`project_config_text` 的完整 TOML 与重开配置一致。旧完整 explicit TOML
  的 271 个回归用例继续通过（见 MC-4）。保存后 ID、units、depth positive、depth
  datum、full view/map 与 display defaults 都在文件中；不含 `resolution_errors`。

### MC-2.1 用户私有真实模型的只读试用（2026-12-18）

用户提供了未公开的真实科研模型，仅做只读 CLI 验证与内存渲染 smoke；原文件、归档及任何派生结果均不进入仓库或发行包。**定性结论：这些工程通过 CLI 验证，地图、固定深度双色标剖面与 Moho 分区剖面渲染 smoke 均成功。** 为遵守科研数据保护要求，不记录或归档模型名称、路径、数量、区域、变量、周期/深度取值、速度与统计范围、Moho 采样结果、图像尺寸、摘要或哈希。此试用只验证真实输入下的通用兼容性，不构成独立科学验证；暂定科学 metadata 仍由用户确认。相关通用兼容性问题见 ADR-0012。

## MC-3 — AI 配置指南、示例与入口、schema 同步机制

- 新增独立双语指南：
  [`docs/ai/CONFIGURATION.md`](../../../ai/CONFIGURATION.md)（English）与
  [`docs/ai/CONFIGURATION.zh-CN.md`](../../../ai/CONFIGURATION.zh-CN.md)（简体中文）。
  两份均为完整语言版本，不逐段混排；覆盖命令、路径/CSV/映射/多模型/多周期示例、
  可省略与必须声明字段、实际类型/枚举/默认值、绝对/相对/未知标量、参考/台站凸包/
  Moho datum、CPT/保存迁移、错误反例、向用户提问规则与标准提示词。每份约 590 行，
  含同一生成的 schema 快照。
- `README.md` 与 `docs/user-guide/README.md` 均有英文/简体中文指南入口、示例最小
  TOML 与**对应语言可直接复制的完整标准提示词**（README 与用户指南中的提示词逐字
  与指南相同；新增测试会校验）。
- 一致性机制：`scripts/export_ai_config_schema.py --write/--check` 从实际
  `default_project_config()`、`ModelSettings`、Literal 枚举生成并检查两份指南的
  `BEGIN/END GENERATED SCHEMA SNAPSHOT` 块；`scripts/check_ai_configuration_guides.py`
  从两份文档抽出 `ai-example` 代码块，要求两语言逐块相同、无未标记 TOML、每块都用
  `load_project_file` + `load_project_data` + `validate_project_data` 真实验证：
  **6 pass / 8 fail / parity OK**。反例必须失败且含指定诊断。
- 复核 Quick Start：中英文第 1 节标题统一为 `Quick start` / `快速开始`，由 5 条压为
  3 条短步骤（读只读元数据 → 最短 TOML → validate/web/Save），正文分别约 998/475
  字符，保留两条命令和“不猜科学值/问用户/只报告已运行命令”；同文件测试新增断言
  两种语言均恰好 3 步、少于 1200 字符且包含 validate/web。仍是 **3 passed**。
- 新增 `tests/integration/test_ai_configuration_guides.py`：**3 passed**。
- 新增 `docs/ai/minimal-configuration/`：7 个小型合成数据文件 + 6 个 TOML + README，
  全部是合成（非观测）且按文档逐块验证。没有改写原 `tests/fixtures/synthetic`
  或 expected。

## MC-4 — 完整回归与独立安装验收

**最终实际门（按此顺序运行，结果写入本节）：**

- `uv run ruff check src tests scripts` — All checks passed!
- `uv run pytest -q` — **297 passed, 2 skipped in 124.95s**
- `uv run python scripts/check_docs_links.py` — **398 relative links in 43 files; all resolve**
- `uv run python scripts/check_ai_configuration_guides.py` — **6 pass, 8 fail; parity OK (2 guides)**
- `uv run python scripts/export_ai_config_schema.py --check` — `--check` 通过（exit 0）
- `cd frontend && npm run typecheck && npm test && npm run build && npm run e2e` —
  typecheck/build 通过，Vitest **12 passed**，Chrome E2E **38 passed in 3.6m**
  （旧 36 + 新 2，两 viewport）。
- `SEISCANVAS_RUN_PACKAGING=1 … uv run pytest tests/packaging -q` — **2 passed in 149.36s**；
  新 sdist required 清单包含双语指南、新 ADR、最小示例、脚本、集成/E2E 测试；
  wheel 仍断言只含 `seiscanvas/` + `dist-info`，无 Node 运行/启动验收。
- `uv build` — 成功；wheel **273,242 bytes** / sdist **约 1.628 MB**（复核后最终 `uv build` 实测约 1,628,3xx bytes；报告文本本身被收入，gzip 可有数十字节浮动）；工作树 `git status` clean 后
  仍保留最终 `dist/`（被 gitignore）。
- `shasum -a 256`：design baseline `90982969…c244b` 未变；synthetic `24/24 OK`；
  `pyproject.toml`/模块版本仍 **0.1.0**；不 push/tag/release。
- 新代码路径与旧功能：新集成 23 + 旧 271 全通过（加上指南 3 个 = 297），无删弱旧断言。
  追加真实浏览器新 spec 不替换旧 E2E。除用户提供的未公开真实模型之外的真实数据和 Windows/Linux
  平台仍标 pending；私有真实模型的暂定科学字段须用户确认。

## 剩余限制 / 未宣称事项

1. **合成 + 用户私有真实模型 smoke**：新增合成 fixtures 仍用于可重复回归；另对未公开的
   用户真实模型做了只读验证与渲染 smoke（只保留定性结论）。未独立核实其真实科研真值，
   其 README 标记的暂定 units/misfit/std/datum 需用户确认；真实科研验收仍待用户反馈。
2. **极简 NetCDF 元数据契约是有限的**：支持标准坐标 `standard_name`/`axis` + 单位、
   显式 `axis_map`、顶层 `crs`/`crs_wkt`/`spatial_ref` 等有限属性（详见指南 §3–4）。
   不解析任意 CF `grid_mapping` 的所有变体，不做投影猜测；不能确定时要求
   `axis_map`/`crs`/`units`。表格本身没有可信的嵌入元数据时仍必须明确声明。
3. **未执行 FV-4 远程矩阵**：Windows/Linux、额外 Python/Node 环境、真实大型模型
   内存/延迟仍未由本轮验证；未运行平台不标通过。
4. **容错范围**：Web 对未解决模型保留其他合法模型并可切换/警告，但不是自动修复；
   它拒绝保存含未解决模型的项目，需先补齐（TOML 或导入流程）。非模型（例如台站）
   资源错误继续走原有严格加载错误，不是新设计的任意坏资源容错。
5. **性能**：极简自动初始化为了选原生层/区域读取一次模型，之后 Web 创建状态再按
   现有加载流程读取；没有新增缓存/后台任务，也没有把大数组嵌入配置。真实人数据
   启动耗时/内存需在真实试点中量测。
6. **功能冻结**：除 MC-0…MC-4 和必要测试/文档/验证图外无新功能；不内置 AI，
   不加数据库/网络服务/AI API/额外格式依赖。完成本报告后再次冻结功能范围，等待用户
   对未公开真实模型试用与整体结果的反馈；没有 push/tag/release。
