# SeisCanvas v0.1.0 — Synthetic Data & Examples Organization

- 日期：2026-12-20（Asia/Shanghai）；基线 `91ceab0 Prepare v0.1.0 release candidate validation`。
- 范围：发布前的数据/示例目录整理，不新增功能、不增依赖、不改版本、不改科学/绘图算法。
  本整理阶段结束时发布暂缓；其后所有者明确授权发布，v0.1.0 的最终发布记录见
  [RELEASE-VALIDATION §8](RELEASE-VALIDATION.md)。本阶段没有 push/tag/GitHub Release/PyPI 上传。
- 结论：旧根目录 `SeisCanvas-Synthetic-Validation/` 已取消；综合合成验证的科学真值、
  24 项数据 SHA 清单和回归覆盖保留。小型固定夹具迁入 `tests/fixtures/synthetic/`，
  18 个大型数据由 `scripts/generate_synthetic_fixtures.py` 确定性按需生成；
  `examples/` 只剩三个独立用户示例。

## 0. 结果摘要

| 项目 | 结果 |
|---|---|
| 运行时依赖 | `src/seiscanvas/` 对旧 synthetic suite、`examples/`、`tests/` **0 处引用**；生产代码未改 |
| 小型固定夹具 | `tests/fixtures/synthetic/` 13 个 tracked 文件：truth `expected.json`、SHA 清单、4 套 TOML、6 个小型静态数据、README |
| 大型数据 | 18 个 Git-ignored 生成文件：FFT CSV/NC、MCMC CSV、terrain NC、TPWT combined/wrapped + f010…f120；由同目录外 `scripts/generate_synthetic_fixtures.py` 生成 |
| 生成入口 | pytest session autouse fixture；Playwright `globalSetup`；CI 显式步骤；手动 `uv run python scripts/generate_synthetic_fixtures.py` |
| 科学标准 | `expected.json`、1e-8 tolerance、独立加权和、24 项 SHA 校验与既有 Python 测试均保留；本轮新增示例/目录断言后 345（前轮 341），覆盖没有减少 |
| Examples | 精确三目录：`phase_velocity/`、`velocity_3d/`、`moho_section/`；各自小数据 + 最简 TOML + 双语 README；旧 `synthetic-3d` 重命名，另两个新建 |
| 最小配置/模板 | 非用户示例的 `minimal-configuration` 移至 `docs/ai/minimal-configuration/`，`data-templates` 移至 `docs/user-guide/data-templates/`，链接全部更新 |
| 验证 | Python **345 passed, 2 skipped in 76.47s**；Vitest **23 passed (4 files)**；Chrome E2E **50 passed (3.8m)**；packaging **2 passed (35.83s; 8.39s warm re-run after the final example/sdist assertion update)**；docs links **563 relative Markdown links (2 images) in 61 files, all resolve** |
| 最终发行文件 | wheel **2,466,966 B** / SHA-256 `2bb6808aa2454541907bf89afcd34e97b8b0df6bbab0952f81697f4913edefc8`；sdist **~3.17 MB** / 最终 SHA-256 见 `dist/SHA256SUMS`（报告文本改变 sdist digest，不能把自身 digest 自引用写入包内） |

## 1. 引用审计与迁移

整理前的 `git grep` 共找到旧 suite 路径 **75 处、45 个文件**；逐类判断如下。

| 用途 | 代表位置 | 是否可随 wheel | 处理后 |
|---|---|---|---|
| 运行时 | `src/seiscanvas/**`（排除打包 JS） | wheel 必需 | **0 处旧路径/测试路径引用**；运行只读取用户打开的配置与数据 |
| 自动化 Python 测试 | `tests/integration/test_stage5_*.py`、`test_final_validation_*`、`test_release_candidate_*`、`test_dual_color_scale_*`、`test_ui_refinement_*`、`tests/conftest.py` | 否 | 统一指向 `tests/fixtures/synthetic/`；生成缺失时自动补齐 |
| 打包验收 | `tests/packaging/test_wheel_acceptance.py` | 否 | 改为检查小型固定夹具 + generator；明确断言 18 个生成文件不出现在 sdist |
| 浏览器 E2E | 5 个 `frontend/e2e/*.spec.ts`、`playwright.config.ts` | 否 | 路径改为 `tests/fixtures/synthetic`；新增 `e2e/global-setup.ts` 在测试前调用生成器 |
| 维护/复现脚本 | `scripts/benchmark_stage5.py`、`final_validation_*.py`、`generate_dual_color_scale_figures.py`、`generate_geographic_styling_figures.py`、`generate_rc_benchmark_models.py`、`rc_publication_figures.py` 等 9 个脚本 | 否 | 路径改为 `tests/fixtures/synthetic`；报告/文档中旧命令更新；无运行时依赖 |
| CI | `.github/workflows/final-validation.yml` | 否 | 先显式运行 `uv run python scripts/generate_synthetic_fixtures.py`，再 validate |
| 文档/历史证据 | README、用户/AI 指南、ADR、validation reports、证据 JSON | 文档/仓库 | 旧路径替换为迁移后的路径；历史报道原日期/结论保留，只在当前索引/README 说明新布局 |
| 用户示例 | 旧 `examples/synthetic-3d`、`minimal-configuration`、`data-templates` | sdist 保留 docs/examples 文本 | `synthetic-3d` → `examples/velocity_3d` 并精简；另两个移到 docs，不留在三个用户示例中 |

**审计验证命令/结果**（最终树）：

```bash
grep -RIn --exclude='*.js' 'tests/fixtures/synthetic\\|examples/\\|tests/fixtures' src/seiscanvas
# 无输出（退出码 1，0 行）
```

旧目录名曾出现在历史报告与旧提示词中，作为 provenance 可追溯；本轮已把路径链接改到新目录。原 SHA 清单另存档于
[`archive/post-final/SYNTHETIC-SUITE-ORIGINAL-SHA256SUMS.txt`](archive/post-final/SYNTHETIC-SUITE-ORIGINAL-SHA256SUMS.txt)，
满足“保留历史验证证据”，不删除原结论。

## 2. 夹具分层与按需生成

### 2.1 `tests/fixtures/synthetic/`

**保留并提交（13 个 tracked 文件）**：`expected.json`、`SHA256SUMS.txt`、`README.md`、
`seiscanvas.toml`、`tpwt.toml`、`fft-netcdf.toml`、`hole.toml`，
`data/controls/{linear,hole}.csv`、`data/faults.dat`、`data/stations.csv`、
`data/synthetic_test.cpt`、`data/tpwt/stations.csv`。这些是小型固定输入、科学真值和
配置契约；原有公式/坐标/值均在位。

**按需生成（18 个 Git-ignored 文件，`.gitignore` 新增条目）**：
`data/fft.csv`、`data/fft.nc`、`data/mcmc.csv`、`data/synthetic_terrain.nc`、
`data/tpwt/combined.csv`、`data/tpwt/wrapped.csv`、`data/tpwt/f010.dat` … `f120.dat`
（共 12 个分周期 DAT）。全量约 1.7 MB；用现有 numpy/scipy，无新依赖。

```bash
uv run python scripts/generate_synthetic_fixtures.py
(cd tests/fixtures/synthetic && shasum -a 256 -c SHA256SUMS.txt)   # 24/24 OK
```

- `generate_synthetic_fixtures.py` 是原 `generate.py` 迁移/格式化的确定性生成器，
  `--if-missing` 会校验已有文件 SHA 后快速跳过；缺失或损坏则重建。测试会话开始
  （`tests/conftest.py` session autouse fixture）和 Playwright `globalSetup` 自动调用，
  因此 fresh checkout 不要求手工预生成。CI 也显式先运行该命令。
- **确定性细节**：原始 suite 在旧 NumPy/libm 上生成的两个 NetCDF（`fft.nc`、
  `synthetic_terrain.nc`）原字节会随 ULP 变化。本轮在写 NetCDF 数组前统一
  `np.round(..., 10)`（只对生成二进制，误差上限实测 `5.03e-11`，远小于原 1e-8
  验收容差），CSV 与 `expected.json` 字节保持原样；`SHA256SUMS.txt` 更新这两个文件
  的新 digest，其余 22 个 digest 不变，原清单存档供对照。连续两次生成逐字节相同；
  24/24 checksum 通过。未降低任何容差或删测试。
- 现有 `test_stage5_synthetic_validation.py` 仍显式校验 24 个文件的 SHA：这是
  “生成器真的生成了原始科学数据等价物”的回归；`expected.json` 的独立 truth 未改。
- 该目录仍是 **测试专用**：其 TOML 是完整验证矩阵，不是用户示例；wheel 不包含
  tests/fixtures，sdist 只带小型夹具与 generator（不含生成大文件）。

### 2.2 生成接入与 clean checkout 验证

- `tests/conftest.py` 的 `_ensure_generated_synthetic_fixtures` 用同一 Python 解释器
  调 `scripts/generate_synthetic_fixtures.py --if-missing`；检查 `returncode`。
- `frontend/e2e/global-setup.ts` 使用 `.venv/bin/python`（可用
  `SEISCANVAS_E2E_PYTHON` 覆盖）并设为 Playwright `globalSetup`；E2E 只从
  `tests/fixtures/synthetic` 复制到临时项目，不改生成源。
- **fresh generation 实际验证**：手动删掉 18 个生成文件后运行
  `pytest -q tests/integration/test_stage5_synthetic_validation.py::test_synthetic_assets_keep_checksums_and_all_repaired_configs_validate`
  → **1 passed**（conftest 自动再生并验证 24 个 SHA）；再次删掉后跑
  `npx playwright test e2e/colorbar-steps.spec.ts` → **2 passed**（globalSetup 自动再生）。
  之后继续做完整回归（§5）。

## 3. Examples：三个独立用户示例

`examples/` 只保留三个独立项目（每目录 README 双语），删除旧 `synthetic-3d` 名称与
非用户示例的 `minimal-configuration`、`data-templates`（已移至 docs；不丢资料）：

| 示例 | 小数据 | TOML 行数 | 覆盖 |
|---|---|---:|---|
| [`phase_velocity`](../../../examples/phase_velocity/README.md) | `data/phase_velocity.nc`：4×4×5（4 经度×4 纬度×5 周期 10–50 s），自描述 CF 元数据 | 4 | 路径-only 最简 TOML；二维多周期相速度、周期切换；无深度轴时不伪造剖面 |
| [`velocity_3d`](../../../examples/velocity_3d/README.md) | `model.csv`（3×3×2，depth 0/10 km，vs）、`stations.csv`（3 台站） | 51 | 三维速度水平切片；既有 A–A′ `[0.2,0.2]→[1.8,1.8]` 垂直剖面；站名标签/内置 50m 海岸线；离线 |
| [`moho_section`](../../../examples/moho_section/README.md) | `data/velocity.nc`（4×4×4，0–30 km）与 `data/moho.csv`（4×4 Moho 面，~14–20 km） | 56 | `view.type=section` + `split_moho`；上区 `RdBu` / 下区 `coolwarm` 独立范围/标签/色条；Moho 边界沿剖面采样；datum 显式 |

- 三例均以 `uv run seiscanvas validate examples/<name>/seiscanvas.toml` 实际通过，并由
  `tests/integration/test_stage4_examples.py`（5 个测试）实际 render/preview（见 §5）。
  `phase_velocity` 的最简 TOML 只有注释和 `[[models]] path=...`（4 行）；
  `velocity_3d`/`moho_section` 的必要科学字段显式声明，不靠文件名猜测。
- `phase_velocity` 的新 NC 是与测试矩阵不同的独立小数据（不复制既有
  `phase-period.nc`）；`velocity_3d` 复用旧 `examples/synthetic-3d/model.csv` 与
  stations（迁移而非复制）；`moho_section` 新建小数据与独立 Moho CSV。没有把旧
  `minimal-configuration`/`data-templates` 的测试用途内容塞进三个用户示例。
- 文档：`examples/README.md` 中英索引、三例 README 各有 English + 简体中文命令/操作
  说明；主 README 与英/中用户指南列出三例。`examples/` 不允许额外子目录（测试锁定）。
- 非用户示例内容迁移后链接检查通过：`docs/ai/minimal-configuration/` 保留原 6 个
  pass/8 fail 检查夹具；`docs/user-guide/data-templates/` 保留列模板；原测试路径/
  指南 checker/打包内容同步更新。`docs/ai/CONFIGURATION*.md` 的 `MINIMAL` 示例路径
  已更新，`check_ai_configuration_guides.py` 仍 6 pass/8 fail parity OK。

## 4. 发行包边界

- **wheel** 仍只含 `seiscanvas/` 运行时、bundled frontend `web/dist/`、内置地理数据与
  dist-info。没有 tests、examples、docs、scripts、fixtures 或 generator。`
  `tests/packaging/test_wheel_acceptance.py` 断言所有条目以 `seiscanvas/` 或
  dist-info 开头，并安装到仓库外的 clean venv 验证 CLI/Web/query。
- **sdist** 保留源码、docs 文案（含更新后的 validation/Release Notes）、scripts、
  examples（3 个）、小型 truth/config/static fixtures 和 generator；明确排除
  18 个大型生成文件（`pyproject.toml` 的 sdist exclude），以及历史 validation
  image corpus、私有科研数据目录及其归档。打包测试断言生成文件不在 sdist，旧 suite
  路径不在包中，sdist < 5MB。
- 私有用例数据、个人路径、缓存不在 git/包；生成器只在 tmp 或测试夹具目录操作，
  没有真实数据/网络依赖。

## 5. 验证结果（实际执行）

```bash
UV_CACHE_DIR="$PWD/.cache/uv" uv run ruff check src tests scripts
# All checks passed!
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest -q
# 345 passed, 2 skipped in 76.47s
cd frontend
npm run typecheck      # exit 0
npm test               # 23 passed (4 files)
npm run build          # tsc + vite build (32 modules; index-kV-Afw0m.js)
npx playwright test    # 50 passed (3.8m)（two viewports, includes generated-fixture setup）
cd ..
SEISCANVAS_RUN_PACKAGING=1 UV_CACHE_DIR="$PWD/.cache/uv" \
  MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest tests/packaging -q
# 2 passed (35.83s; 8.39s warm re-run after the final example/sdist assertion update)
UV_CACHE_DIR="$PWD/.cache/uv" uv run python scripts/check_docs_links.py
# 563 relative Markdown links (2 images) in 61 files, all resolve
UV_CACHE_DIR="$PWD/.cache/uv" uv run python scripts/check_ai_configuration_guides.py
# examples: 6 pass, 8 fail; parity OK (2 guides)
UV_CACHE_DIR="$PWD/.cache/uv" uv run python scripts/export_ai_config_schema.py --check
```

- 三个示例的 validate + TestClient/ProjectState 渲染：`tests/integration/test_stage4_examples.py`
  **5 passed**；其中 phase 验证 period=30/level_axis=period/map，velocity_3d 验证
  map depth10、stations/section、raw samples，moho 验证 split_moho 两带都 162 valid
  samples、Crust/Mantle label、边界深度在 0–30 km、datum sea_level、SVG export。
- 生成一致性：24/24 SHA；生成两次逐字节相同；原 manifest 存档；JSON truth/CSV 未变；
  quantization 最大 5.03e-11。
- `uv build` 最终 wheel/sdist：见主 [RELEASE-VALIDATION](RELEASE-VALIDATION.md) §5/§7，
  最终 SHA 在 `dist/SHA256SUMS`。最终 wheel 用同一干净 venv smoke（`clean-wheel-smoke.json`）
  重新验证 CLI/Web/最小 NetCDF/离线地图/模型图/query/PNG/PDF/SVG；当前证据文件应在本轮
  重建后更新。
- 没有降低覆盖：前轮 341 个 Python 加本轮 4 个示例/目录断言 = **345**；50 个 Chrome E2E、23 个 Vitest 与
  packaging 2 项全部实际通过。无新依赖、无生产源码更改。

## 6. 限制与后续

- Windows/Linux 仍没有本机执行；CI matrix 只是配置，不声称远程通过。
- 历史报告中的旧 suite 名称/24 项 hash 叙述为当时事实；它们不回溯改写，原清单已存档；
  current truth 与校验以本报告与 `tests/fixtures/synthetic/SHA256SUMS.txt` 为准。
- 用户私有的真实模型试用反馈仍不进入仓库/发行包；自动验收仍是标注为 synthetic 的数据。
- 本整理阶段结束时仍是 **v0.1.0 release candidate**；随后所有者授权正式发布；
  v0.1.0 的 tag、GitHub Release 与最终状态见
  [RELEASE-VALIDATION.md](RELEASE-VALIDATION.md) §8。最终入口仍为该报告。
