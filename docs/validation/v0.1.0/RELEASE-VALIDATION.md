# SeisCanvas v0.1.0 — Release Validation

| 项目 | 内容 |
|---|---|
| 状态 | **v0.1.0 released from fresh single-commit history (2026-12-20) — final acceptance passed** |
| 日期 | 2026-12-20（Asia/Shanghai） |
| 起点 | 新根提交 `Initial release of SeisCanvas v0.1.0`（无父提交）；由已脱敏、验收通过的 v0.1.0 源码快照重建 |
| 版本 / schema | 0.1.0 / v1（未升级） |
| 平台 | macOS arm64（Python 3.12.11、uv、Node 24.24.0、Chrome Playwright）；Windows/Linux 未在本机执行 |
| 最终验收入口 | **本文件**（取代 `FINAL-VALIDATION.md` 的“最终入口”角色；旧报告保留为历史阶段证据） |
| 设计基线 | SHA-256 `90982969ed95ff5f36624f94f2d0c95df25394ab3c4dfc89c54cd1bd643c244b` 未修改 |
| 发布状态 | GitHub Release `v0.1.0` 已在所有者重建的同名空仓库正式发布；main 与 `v0.1.0` tag 指向新根提交；**未上传 PyPI** |

> **Final repository note (2026-12-20):** the owner deleted the earlier public
> repository and recreated the same-named empty repository to eliminate
> server-side cached views. The final source snapshot was re-initialized as a
> fresh single root commit (§10). Run IDs, commit SHAs and phase references in
> §1–§9 are historical notes from the removed repository; they are not part of
> the new Git history and their old URLs are no longer public content.

## 0. 最终判定

**v0.1.0 已按所有者确认正式发布。** 本地最终验收通过；审计未发现未解决缺陷；发现并修复了一个地图点位查询 revision 同步
缺陷（见 §1.2）。没有新增功能范围、科学公式、绘图算法、配置兼容层或依赖。

验收边界必须和结论一起阅读：

- 自动化验证基于仓库内明确标注为 **synthetic** 的 FFT/MCMC/TPWT/control/hole 数据与
  synthetic terrain/fault/CPT；不是实地震学数据的独立科学真值验收。
- 所有者报告已完成私有真实模型试用；这些真实文件、个人路径和试用数据不进入仓库、
  不放进展开发证据、不进入任何发行包，也不被本报告冒充为可复现的自动化输入。
- 本机实际安装/运行只在 macOS arm64 执行；Windows/Linux 未在本机实测。独立的
  GitHub Actions matrix 是远端 CI 检查，不代替本地实测，也不扩大本报告的本地断言范围。
- 本报告初稿形成时尚未发布；获所有者明确确认后按 §8 完成 push、`v0.1.0` tag 与 GitHub Release，并在所有者重建仓库后按 §10 以全新根提交重新发布。版本不变，**未上传 PyPI**。

## 1. 最终代码审计

### 1.1 工作树、临时文件、依赖与不变项

- 审计开始时 HEAD 为 `91ceab0` 且 `git status --short` 为空（干净）。本轮没有生产
  代码变化；后续仅整理 tests/scripts/examples/docs、打包规则与 Playwright 的测试夹具
  准备。前一提交已修复的地图点查询 revision 同步（`frontend/src/App.tsx`、
  `frontend/src/store.ts`）仍由 Chrome 回归覆盖；没有 Python 科学/绘图代码改动。
- 全仓库搜索未发现遗留 `TODO/FIXME/XXX/HACK`、`console.log`、`debugger` 或
  `pdb` 调试语句；未发现 `.tmp`/`*.bak`/`*.log` 临时文件。`.gitignore` 已覆盖
  `.cache`、`.venv`、`node_modules`、`test-results`、`__pycache__` 等；审计收尾清理了
  本地缓存和 `.DS_Store`。用户未公开的真实科研模型输入及其归档只保留在本地，按
  `.gitignore` 保持不在 Git、wheel 或 sdist 中。
- 版本一致：`pyproject.toml` / `src/seiscanvas/__init__.py` / `frontend/package.json`
  / lock 均为 0.1.0（测试断言）；`uv.lock`、`pyproject.toml` 未在本次收尾修改，无新
  依赖、无升级。设计基线哈希见上表并实际复核。
- 审计沿用前轮验证的反馈修复：Colorbar 上下文步长/自由精度、地形 startup/区域需求
  调度与缓存去重、显式 reload 不覆盖草稿、q/r/o/h 与失败回退、双色标下方同排、
  Greys 地形/断裂默认以及地理线条层级。完整回归见 §3；历史证据在
  [archive/post-final](archive/post-final/README.md)。
- 发行卫生：wheel 只含 `seiscanvas/` 运行时模块、内置前端与 dist-info；sdist 只含
  source/docs text/tests/scripts/examples 与小型合成夹具，不含历史图片语料、18 个大型
  生成数据、`node_modules`、`.venv`、`.cache`、`test-results`、`__pycache__`、`.pyc`、
  私有研究数据名称、归档或个人路径。
  LICENSE=MIT、Natural Earth 公有领域声明、ETOPO provider 许可/归属在 manifest/界面/文档中保留。

### 1.2 重点修复：地图点位查询的 revision 同步

**发现的缺陷。** 服务端 `/api/query` 要求 `record.revision == state.revision`。Save
成功以及地理缓存到达等普通状态变化会递增 revision，但为了不覆盖未保存设置，前端
watcher（上一轮）已只在显式 `reload_generation` 变化时调用完整 `load()`。因此 Save
之后立即点击地图会使用保存前 render id，得到 `409 stale_render`；地理缓存/外部普通
revision 也会让旧预览的点位查询失效。简单重新 `load()` 又会丢弃配置草稿，不能接受。

**修复（前端，最小范围）。**

- `store.refreshPreview()` 仅重新读取 `GET /api/project` 和当前 preview/section 记录，
  更新 `project/preview/sectionPreview` 与查询选择状态；**不写 config、history 或 dirty**。
  它使用 sequence 守卫，若期间出现新 apply/open/保存则放弃，保留未保存设置。
- `App` watcher 先看 `reload_generation`（显式 CLI/打开：完整 `load()`），否则当服务端
  revision 与当前 `preview.revision` 不同时调用 `refreshPreview()`；Loading 状态也会跳过。
- `save()` 在 `saving=true` 时等待 preview 刷新完成再清除 saving；`queryPixel` 在保存
  进行中直接不发起查询，避免使用旧 render id。`openProject` 也递增 `querySequence`
  以作废在途旧查询；原有“render id 变化则不采纳旧响应”的守卫保留。
- 服务端 `409 stale_render` 规则未放宽；本轮是让客户端在普通 revision 后主动重新
  取回合法 render record，而不是绕过一致性检查。

**回归。** `frontend/e2e/stage3.spec.ts` 新增 “map point query stays
revision-synchronized after save and an ordinary revision”（两个视口）：实际 Ctrl+S
保存后，新 preview revision 等于保存后的 revision，立即点击地图的 `/api/query` 返回
200 且 response revision 与当前一致；随后只用 `PUT /api/project` 制造普通 revision，
2 s watcher 刷新 preview 后再次点击仍返回 200，`source.path` 保留。原有
“stale preview responses cannot overwrite a newer edit”、显式 reload/草稿测试和全量
E2E 都继续通过。测试结果见 §3。

### 1.3 审计结论

- 科学计算、采样、插值、mask/reference、色带算法、坐标投影/导出构造器未变；配置
  schema 与科学默认未变；没有新增依赖或 API 约定；用户交互行为除修正查询报错外
  保持不变。
- 没有发现无主的临时调试脚本或未跟踪工作文件；新增脚本只有最终干净 wheel smoke
  （`scripts/final_release_wheel_smoke.py`）和按需合成数据生成器
  （`scripts/generate_synthetic_fixtures.py`）。

## 2. 文档整理

- `README.md`：从 360 行精简到 181 行，聚焦定位/核心功能/界面截图/安装/最简 TOML 快速
  开始的入口；保留双语 AI 提示词（测试需要的精确文本，折叠展示）、真实限制和链接。
  顶部固定到 release-candidate 状态；截图使用当前 v0.1.0 真实 Chrome 地理样式截图。
- 新增 [`docs/README.md`](../../README.md) 作为统一文档地图；新增简体中文用户指南
  [`docs/user-guide/README.zh-CN.md`](../../user-guide/README.zh-CN.md)，英文用户指南
  保持并补充最终状态、中文入口和 revision 同步语义。
- 双语 AI 配置指南（`docs/ai/CONFIGURATION.md` / `CONFIGURATION.zh-CN.md`）与生成
  schema snapshot 保持同步，更新最终验证链接和普通 revision“仅刷新预览、不覆盖草稿”
  的语义；`check_ai_configuration_guides.py` 校验所有示例。
- 新增双语 v0.1.0 Release Notes：
  [`docs/release-notes/v0.1.0.md`](../../release-notes/v0.1.0.md) /
  [`v0.1.0.zh-CN.md`](../../release-notes/v0.1.0.zh-CN.md) /
  [`release-notes/README.md`](../../release-notes/README.md)。
- Validation 归档重组：六份 post-final 阶段报告移至
  [`docs/validation/v0.1.0/archive/post-final/`](archive/post-final/README.md) 并建立
  索引/日期表格；FV 报告保留原路径、加历史横幅，不再作为最终入口；根/版本级
  validation 索引已改为指向本文件。链接已全部重写并验证；原始报告内容、日期和
  历史结论未改写。
- Design/ADR/开发/发布指南链接更新：设计基线不可变；ADR 状态列说明为决定当时的
  历史范围，最终发布判定以本报告为准；ADR-0014 追加最终 release 的仅预览同步补充。
- `CHANGELOG.md` 顶部改为 release-candidate/unreleased，并新增最终收尾项，历史条目
  保留按时间倒序可追溯。

## 3. 最终验证（实际执行）

```bash
UV_CACHE_DIR="$PWD/.cache/uv" uv run ruff check src tests scripts
# All checks passed!

UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest -q
# 348 passed, 2 skipped in 152.97s

cd frontend
npm run typecheck              # exit 0
npm test                       # 4 files / 23 tests passed
npm run build                  # tsc + vite build; 32 modules; index-kV-Afw0m.js
npx playwright test            # 50 passed (5.5m), two Chrome viewports
cd ..

UV_CACHE_DIR="$PWD/.cache/uv" uv run python scripts/check_docs_links.py
# 560 relative Markdown links (2 images) in 61 files, all resolve
UV_CACHE_DIR="$PWD/.cache/uv" uv run python scripts/check_ai_configuration_guides.py
# examples: 6 pass, 8 fail; parity OK (2 guides); 3 pytest contract tests passed
UV_CACHE_DIR="$PWD/.cache/uv" uv run python scripts/export_ai_config_schema.py --check
# exit 0
```

`348 passed` 包含新增的示例/目录整理测试、三个 colorbar 标签测试与 query-sync Chrome 覆盖（E2E 总数 44 → 48 →
今天 50），没有 skip 被冒充为通过；2 个 skip 是按设计需显式 `SEISCANVAS_RUN_PACKAGING=1`
的打包测试，该开关的实际通过结果见 §4。ruff 覆盖 `src tests scripts`；全量 E2E 的
历史截图重写已按既有约定恢复，只保留已验收源码与文案改动。

验证未覆盖：Windows/Linux 实际安装；任意投影/真实私有用例的视觉主观验收；完整用户
CPT/seis 资产原件的再分发。它们不被计作通过或失败，仅作为已知边界。

## 4. 最终 wheel 的干净环境与发行验收

最终 wheel 在仓库外新建 venv 安装，运行时 PATH 指向空目录（无 Node.js），HOME、
Matplotlib、SeisCanvas 缓存为全新临时目录；`scripts/final_release_wheel_smoke.py`
使用已构建 wheel，实际执行：

- `seiscanvas --version` → `seiscanvas 0.1.0`；`--help` 有 `init/validate/web`；
  最小示例 `seiscanvas validate seiscanvas-netcdf.toml` 成功并自动解析
  `self-described-vs` / `vs` / depth 100 / absolute。
- 从最终 wheel 启动 `seiscanvas web seiscanvas-netcdf.toml --no-browser`，真实 HTTP
  `/api/project` 显示 1 个模型、离线内置 geography 可用；`/api/render/preview` 的
  RDBu (`scientific.variable=vs`, unit `km/s`) 1063 px 模型图成功，basemap
  `basemap_and_coastline`；中心像素 `/api/query` revision=1、value_status=ok、in_map=true。
- `/api/export` 对同一最小 NetCDF 模型分别导出 PNG/PDF/SVG (150 dpi, 1063×1054 px)：
  下载字节的 SHA-256 均等于 response `sha256`，bytes 等于 response；签名 PNG/PDF/SVG
  都正确。证据：`docs/validation/v0.1.0/assets/final-release/clean-wheel-smoke.json`。
- 既有 packaging 测试（opt-in）另行验证 socket-blocked 离线地图渲染、无 Node 的干净
  wheel 安装/启动、默认页 UI/query、wheel 只含运行时文件、sdist 内容/禁入项与
  `>=3.12`/版本/必需依赖 metadata。**2 passed in 38.15s**
- 发行包 checksum：`dist/SHA256SUMS`（`shasum -a 256` 生成）与 dist 下英文/中文
  Release Notes 已准备；wheel/sdist 的具体大小和 SHA-256 记录见 §5 和最终交付摘要。

## 5. 最终发行文件

最终 `uv build` 产生：

| 文件 | 大小 | SHA-256 |
|---|---:|---|
| `seiscanvas-0.1.0-py3-none-any.whl` | 2,466,966 B | `2bb6808aa2454541907bf89afcd34e97b8b0df6bbab0952f81697f4913edefc8` |
| `seiscanvas-0.1.0.tar.gz` | 构建后见 `dist/SHA256SUMS` | 见 `dist/SHA256SUMS`（见下） |
| `dist/SHA256SUMS` | — | 两文件的 SHA-256 校验清单（本地 release artifact） |
| `dist/RELEASE_NOTES.md`, `RELEASE_NOTES.zh-CN.md` | — | 按发布会话复制的中英说明 |

sdist 自含文档因此不能内嵌自己的最终摘要；它的 64 位 SHA-256 在构建后写入
`dist/SHA256SUMS`，本报告的最终摘要行与最终回答也会列出。校验命令：
`cd dist && shasum -a 256 -c SHA256SUMS`。

GitHub Release `v0.1.0` 已附 wheel、sdist、`SHA256SUMS` 与中英 Release Notes；
未上传 PyPI。

## 6. 最终门槛检查表

- [x] 工作树无未提交/临时调试文件；私有真实数据 ignored 且不进入包。
- [x] 地图点查询在 Save 与普通 revision 后与当前 render record 同步，显式 reload 不丢草稿。
- [x] 全量 Python / 前端 / Chrome E2E / ruff / docs / guide / schema 全部实际执行。
- [x] 最终 wheel 在干净环境安装并验证 CLI、Web、最小 NetCDF、离线地图、模型点位查询和 PNG/PDF/SVG 导出。
- [x] wheel/sdist 内容、依赖、许可证、Natural Earth/ETOPO 归属与私有数据排除检查。
- [x] README 精简、双语用户/AI/Release Notes、Validation/ADR/历史证据索引与归档。
- [x] 版本仍为 0.1.0；没有新依赖、新科学逻辑；final tick-label 修改仅改标签格式化。
- [x] 所有者确认后完成 push main、`v0.1.0` tag 与 GitHub Release；未上传 PyPI。


## 7. 合成数据与 examples 最后整理（2026-12-20 follow-up）

- 完成并记录于独立统一报告 [SYNTHETIC-DATA-ORGANIZATION.md](SYNTHETIC-DATA-ORGANIZATION.md)。
  旧根目录 `SeisCanvas-Synthetic-Validation/` 已取消；`src/seiscanvas/` 对旧 suite 和
  `examples/`、`tests/` 的引用为 **0**，运行时/wheel 从不读取这些目录。
- 小型固定夹具/科学真值保留在 `tests/fixtures/synthetic/`（13 个 tracked）；18 个大
  数据文件（FFT CSV/NC、MCMC CSV、terrain NC、TPWT combined/wrapped＋12 个 fNNN.dat）
  由 `scripts/generate_synthetic_fixtures.py` 按需生成且被 Git-ignore。pytest session
  fixture、Playwright global setup 和 CI 自动确保生成；已有 SHA 检查仍验证 24/24，
  科学 tolerance 与独立 truth 未变。为字节确定性，生成 NetCDF 数组量化 1e-10，最大
  原值偏差实测 5.03e-11；原 SHA 清单存档、更新其中的两个生成 digest。
- 用户示例精确为 `examples/phase_velocity/`、`examples/velocity_3d/`、
  `examples/moho_section/`；各有小数据、最简 TOML 与双语 README。三例实际 validate、
  API preview/render 与导出通过；`tests/integration/test_stage4_examples.py` 为 5 passed。
  原 `examples/minimal-configuration/` → `docs/ai/minimal-configuration/`，
  `examples/data-templates/` → `docs/user-guide/data-templates/`；所有 docs/test/script/
  packaging 引用更新，旧目录不存在。
- 本轮最终验证：**348 passed / 2 skipped**（152.97s），typecheck/Vitest 23/build 成功，
  Chrome E2E **50 passed**，packaging 2 passed，ruff/560 links/AI guide/schema checks
  通过；最终 wheel/sdist 重新生成并重跑 clean-venv wheel smoke。全部验收结果以本报告
  §3–§5、本节和 §8 更新后的数字为准；正式发布已按 §8 完成。

## 8. Final colorbar tick labels and v0.1.0 publication (2026-12-20)

### 8.1 Shared label rule

- `render/engine.py` gained shared label-only helpers `_format_colorbar_tick_value`,
  `_format_colorbar_tick_values` and `_apply_colorbar_tick_label_format`.
  `_apply_colorbar_tick_label_format` installs a `FuncFormatter` on the colorbar's
  long axis after colorbar creation. It is called from both colorbar construction
  paths: maps/horizontal depth-or-period slices and sections, including both
  upper/lower split bands. Preview and PNG/PDF/SVG export call the same builders.
- For a tick value, formatting starts at **two decimal places** (`f"{value:.2f}"`),
  strips trailing fractional zeros and a trailing decimal point, and turns any
  formatted negative zero into `0`. If any two adjacent labels would be equal at
  that precision, the whole colorbar's precision increases one decimal at a time
  until adjacent labels are distinct (pathological fallback: `.15g`). Only labels
  change: no tick locator, tick location, mappable norm, color range, data value,
  metadata value or export DPI is changed; no config/UI field/dependency added.
- Examples verified through the actual builders: `[1.0, 1.25, 1.5]` → `1, 1.25, 1.5`;
  ticks `[0, 0.004, 0.008]` would collide at two decimals → `0, 0.004, 0.008`;
  `[-0.001, 0, 0.001]` → `-0.001, 0, 0.001`; `-0.004` at two decimals becomes `0`.
  Map, uniform section and both split bands retain the exact configured tick
  positions/ranges; SVG export contains the parsed labels.

### 8.2 Regression result

Added three tests in `tests/unit/test_render_engine.py`:
`test_colorbar_tick_label_formatting_precision_and_negative_zero`,
`test_colorbar_label_formatting_applies_to_map_and_section_without_moving_ticks`,
`test_colorbar_label_formatting_applies_to_both_split_bands`.

```bash
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest -q
# 348 passed, 2 skipped in 152.97s
cd frontend && npm run typecheck && npm test && npm run build
# typecheck 0; 4 files / 23 tests passed; 32 modules built; index-kV-Afw0m.js
npx playwright test
# 50 passed (5.5m), two viewports
```

Other checks after this code change: `ruff check src tests scripts` clean; docs
links (560 relative Markdown links (2 images) in 61 files, all resolve), AI guide parity/schema check clean. No new validation or ADR
file was created for this final detail per the requested record: it lives here
and in the existing colorbar/export tests.

### 8.2.1 远端 GitHub Actions（Windows 兼容性发现与修复）

首次将最终代码推送到 main 后，`Final Validation matrix`（旧仓库 run `50609500775`）中
Ubuntu 与 macOS job 成功，Windows job 在既有的跨平台 unit/API 步骤失败。发布因此
暂停、未创建 tag/Release。经专用 GitHub Actions 注解取得 Windows traceback，确认是
三处平台假设而非色条/数值/导出功能回归：

1. `test_posix_key_reader_sets_cbreak_reads_one_key_and_restores_terminal` 在 Windows
   上仍走 `os.name == "nt"` 的 msvcrt 分支；测试现在 monkeypatch `os.name="posix"`，
   继续在三平台执行 POSIX 分支的 unit 测试。
2. Windows 对目录调用 `read_bytes()` 抛 `PermissionError` 而非 `IsADirectoryError`，
   使“目录”错误消息不匹配既有断言；`load_project_file` 现在先显式识别目录，三平台
   统一为 `project path is a directory`。这是本地错误分类兼容性小修，无新功能/新配置。
3. `test_project_state_and_preview_do_not_need_network_access` 全量替换 socket.connect
   时也阻断了 Windows asyncio ProactorEventLoop 自用的 localhost socketpair。测试现在
   只放行该回环 socketpair，`create_connection` 及任何非回环 connect 仍被阻断；产品
   的网络独立性断言保持。

CI 的失败摘要/注解现在把 pytest 末段输出写入 job summary 并输出 annotation，便于
公开仓库无 token 读取；第一次诊断版自身的 heredoc 缩进错误也已在后续提交修正。修复
Windows 兼容性后旧仓库 run `50611299321`（代码/测试提交 `da5cc04`）三个平台 job
全部成功。最终只包含本报告文字修订的文档
提交在合并前另行触发并核对同一 matrix；Ubuntu/macOS/Windows 的远端通过不替代上述
macOS 本地验收，也不宣称运行过 Windows/Linux GUI 全量 E2E。

### 8.2.2 私有资料与临时文件最终检查

最终构建前工作区出现了一个未跟踪的私有科研数据备份。当时的 ignore/exclude 只覆盖
特定名称而未命中该备份，构建检查发现它会进入 sdist，立即暂停打包并把规则泛化为根
级私有/研究数据目录、压缩包与备份文件模式（例如 `/private*`、`/research*`、`/*.zip`、
`/*.zip.*`、`/*.bak`，以及包含项目标识的根级目录）。重新构建后 sdist 不再含该备份或
相关私有名称；用户原文件保留本地且未提交。打包验收的禁止片段检查再次覆盖私有目录/
归档变体、缓存、`test-results` 与生成数据。此打包导航问题不属于功能失败，但在发布前
已实际修正并复验。

### 8.3 Publication disposition

The owner explicitly confirmed final publication. v0.1.0 was published as the
GitHub Release [v0.1.0](https://github.com/Sonder9927/SeisCanvas/releases/tag/v0.1.0) (tag `v0.1.0`) with wheel, sdist, SHA256SUMS, bilingual
release notes and this validation report; main was pushed and the GitHub Actions
result was checked before release creation. **No PyPI upload was made.** The
release URL, final artifact hashes and downloaded-asset verification are in the
final delivery summary; they intentionally are not embedded in the sdist
(which would change its own digest). The release workflow is
`.github/workflows/publish-release.yml`.

## 9. Research-data privacy cleanup and v0.1.0 reissue (2026-12-20)

After the first public v0.1.0 release, the owner identified unpublished real-research-model-derived validation evidence remaining in the public repository. The release was reissued in place after the following cleanup; the owner then deleted and recreated the repository, and the final release comes from the fresh single root commit described in §10. The incident is recorded here qualitatively; the removed numeric/statistical values and private model identifiers are not repeated in this report, commits or logs.

### 9.1 Current-tree scrub and retained evidence

- Deleted the private real-model smoke JSON from the live tree. The old report section containing model-specific render statistics, speed ranges, sampling results, image hashes/sizes and private filenames was replaced by one qualitative paragraph: only the fact that the user-provided private model trial passed read-only CLI validation and map/section render smoke is retained.
- Removed private project/file references from the ADR, design/planning note, CHANGELOG, release guide, validation/organization reports and old terrain-default note. Replaced those records with generic wording ("user-provided private real model") and qualitative conclusions.
- Redacted personal absolute paths from the evidence JSON files and frontend baseline log; the reproduction guide now uses a generic `$REPO_ROOT`. Evidence values other than those paths are unchanged. The two affected JSON files were parsed after editing to confirm validity.
- Removed only the private-derived evidence. All synthetic fixtures, deterministic generators, expected truth, hashes, synthetic screenshots/figures, tests, scripts and source code are retained. This cleanup did not change version 0.1.0, scientific logic, configuration or dependencies.
- Updated `.gitignore` and `pyproject.toml` sdist excludes from exact-name guards to generic root-level private/research directory, `*SeisCanvas*` directory and archive/backup patterns (`*.zip`, `*.zip.*`, `*.7z`, `*.rar`, `*.tar`, `*.tar.*`, `*.bak`); tracked geographic zip assets under `src/` are unaffected. Packaging acceptance checks corresponding generic private fragments. The user's local original research files and backups were not deleted or modified.

### 9.2 Git history rewrite

- Before any rewrite, a private local backup was created outside the Git worktree with owner-only permissions: a full `.git` copy, an all-ref bundle and a working-tree archive (dependency/cache directories excluded). The backup was integrity-checked with `git bundle verify`, `git fsck` and SHA-256 and was not pushed or included in any artifact.
- All refs were rewritten with `git-filter-repo --sensitive-data-removal --no-fetch`: the private evidence file was removed from every revision/tag, and a blob callback applied the same qualitative text/path sanitizer to every historical blob. A message callback removed the private identifier from the one commit message that contained it. The helper files used during filtering are local-only and were removed after verification.
- All 28 commits in the available history were rewritten across its single branch and annotated `v0.1.0` tag. Author names/emails/dates, committer data and durable commit subjects were compared before/after and retained (one message body was sanitized); the rewritten hashes are the new canonical history. Old unreachable objects were pruned by filter-repo; `git fsck --full --unreachable` reports none and a byte-level scan of every current object found no deleted identifiers, private file paths, high-precision leaked values, derived counts, or personal home paths. Remote-reference checks, the safe force-push and release replacement are described in the final delivery audit.
- Remote preconditions were checked before rewriting/pushing: only `main` plus the single `v0.1.0` tag existed (no extra branches, PR refs, releases or other refs), no forks, and no intervening remote commits. The rewritten history is force-pushed with `--force-with-lease` against the reviewed old tip; the old tag is replaced and the rewritten tag points at the new final commit.

### 9.3 Revalidation and packaging after rewrite

- Re-ran the complete release gates on the rewritten tree: `pytest` **348 passed, 2 skipped**; typecheck and Vitest **23 passed**; Chrome E2E **50 passed**; packaging **2 passed**; ruff, docs links, AI-guide parity and generated-schema check passed. No test was removed or weakened; synthetic validation remains intact.
- Rebuilt the wheel and sdist after the privacy changes, regenerated `SHA256SUMS` and repeated the clean-venv wheel install/run smoke (CLI version/validate, Web, offline map, query, PNG/PDF/SVG). The new sdist excludes the deleted private evidence and all private paths; no sensitive research values are present in either distribution.
- The replacement GitHub Release v0.1.0 uses the cleaned final commit/tag and newly uploaded assets: wheel, sdist, `SHA256SUMS`, bilingual release notes and this cleaned validation report. No PyPI upload was made. Remote status and any residual limitation are reported in the final delivery summary.

## 10. Fresh repository initialization and final v0.1.0 publication (2026-12-20)

After the privacy cleanup and reissue, the owner deleted the old GitHub repository and recreated the same-named **empty** repository `https://github.com/Sonder9927/SeisCanvas`. The owner-alone deletion/recreation is recorded here; this task did not delete or recreate any remote repository.

- Before initialization, `git ls-remote` against the recreated repository returned no refs and its GitHub page reported **This repository is empty**. The previously identified private evidence URL no longer returned file content.
- The existing local Git metadata was **not inherited**: the Git-managed files were extracted from the already-cleaned final commit as a source snapshot, the old `.git` directory was removed, and a new repository was initialized with `git init -b main`. No old commit, tag, ref, reflog entry, object or pack was copied. No private research data, caches, temporary files or old distributions were included in the snapshot.
- The one and only initial commit has message **`Initial release of SeisCanvas v0.1.0`**, no parent, and root tree identical to the accepted cleaned snapshot. The repository has one `main` branch; no pre-existing branch, tag or Git history exists. The new `v0.1.0` annotated tag is created on that root commit only after the new repository's cross-platform CI succeeds.
- The new branch is pushed normally (no force, no mirror) to the empty `origin`, configured as `https://github.com/Sonder9927/SeisCanvas`. The tag-triggered publication workflow builds and uploads the fresh wheel, sdist, `SHA256SUMS`, bilingual release notes and this final validation report; it never uploads PyPI. The user's private complete pre-rewrite backup remains outside the repository and is neither modified nor pushed.
- Final validation on the fresh snapshot repeats the complete local gates: **348 Python passed / 2 skipped**, Vitest **23 passed**, Chrome E2E **50 passed**, packaging **2 passed**, 560 relative documentation links resolving, and ruff/AI-guide parity/schema checks clean. The fresh repository's GitHub Actions matrix (macOS, Ubuntu, Windows) and tag publication workflow must both complete successfully before the final release is considered published; their run IDs are in the delivery summary.
