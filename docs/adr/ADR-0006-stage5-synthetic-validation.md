# ADR-0006：Stage 5 合成模型综合验收与优化

- 状态：Stage 5 合成验收通过，等待用户审核；v0.1.0 尚未发布，真实科研数据/跨平台验收仍 pending
- 日期：2026-12-18
- 范围：仅使用用户提供的 `tests/fixtures/synthetic` 合成套件；不引入真实用户数据，不扩大 v0.1.0 范围。
- 规范基线：[SeisCanvas v0.1.0 Design Specification](../design/SeisCanvas-v0.1.0-Design.md)
- 验证记录：[STAGE-5.md](../validation/v0.1.0/archive/STAGE-5.md)
- 前置决策：[ADR-0001](ADR-0001-stage0-skeleton.md)、[ADR-0002](ADR-0002-stage1-data-engine.md)、[ADR-0003](ADR-0003-stage2-renderer.md)、[ADR-0004](ADR-0004-stage3-workbench.md)、[ADR-0005](ADR-0005-stage4-release.md)

## 背景

用户提供了独立于当前实现的 24 个合成数据资产、`expected.json`、四个
TOML 工程、生成器与 SHA256SUMS。它们覆盖 FFT P/S 深度场（CSV 与转置
NetCDF）、MCMC 多参数、TPWT 12 周期混合网格和跨 180° 经线、解析线性
对照与 3×3 缺测洞。Stage 5 按用户指示逐项执行 `seiscanvas validate`、
独立数值核对、真实浏览器全流程和性能测量，再只修复合成数据能够验证的
缺陷/空缺。

## 决策

### D1 — TOML 只做 schema 兼容修复，不改合成数据或真值

原始文件字节由 `sha256sum -c SHA256SUMS.txt` 验证；24 个数据文件均未改变。
原 TOML 是按设计文档写的，与当前严格 schema 的差异只修正字段：

- `seiscanvas.toml`: fft/mcmc/linear-control 三个 CSV 表模型补
  `delimiter = "comma"`；`[mask]` 补 `stations = "stations"`；本地
  `data/synthetic_terrain.nc` 的 topography 图层补 `source = "file"`。
- MCMC 的 `anisotropy`（%）与 `uncertainty`（km/s）不是速度异常，在
  `[models.variables...]` 中设 `representation = "unknown"`、显式 units/quantity；
  这样直接显示原始值，绝对/相对速度变换对它们关闭，避免把 % 场当速度或
  把不确定度当 Vref。其他 vs/vsv/vsh 仍 absolute km/s。
- `tpwt.toml`: `[mask]` 同样补 `stations = "stations"`；TPWT 的周期模型
  本次不需要地形。
- `fft-netcdf.toml`: mask station id 与 `source = "file"` 修复同主工程。
- `hole.toml`: hole 表补 `delimiter = "comma"`。

`validate` 之后四个工程均 exit 0（MCMC 的两条 unknown 提示是预期）。
没有放宽单位/representation 检查，也没有猜 delimiter 或自动从 path 推断
source。原配置副本仅留在被忽略的 `.cache/stage5-original/` 供本次核对。

### D2 — 独立数值验证用 expected.json 与自写加权和，不复用被测采样器

- `tests/integration/test_stage5_synthetic_validation.py` 从原始文件手工计算
  双线性/三线性权重和、读取镜像数组、对照 `expected.json`、检查节点区间
  凸包、节点/深度的原生层级和混合坐标轴未重采样；不把待测 `sample_points` 的
  结果当成真值。
- `expected.json` 是独立生成器写入的公式/节点真值；FFT/MCMC 的节点与
  CSV 的 10 位小数舍入差最大约 `5e-11`，在 README 允许的 `1e-8` 内。插值
  场对照的是从离散节点独立求的加权和，而不是把它错误地对照连续解析
  公式。
- 附加数据检查：CSV vs NetCDF 数组最大差 `4.9996e-11`；MCMC Voigt 关系
  最大差 `9.3e-11`、anisotropy 关系 `2.85e-9`；TPWT 多文件/combined/wrapped
  数组及参考值完全一致；控制模型参考值精确 4.45/4.50/4.55；剖面的 WGS84
  距离/镜像方向/原生深度层和缺测洞全部由独立测试覆盖。详见 STAGE-5。

### D3 — 对已发现缺陷的最小修复

- **等价经度查询**：`server/queries.py` 新增 `_aligned_longitude`，把
  ±360° 等价经度映射到当前 map 的地图经度分支（如 TPWT 的 [169,181]）。
  `-182` 与 `178` 同像素同值，`input` 保留用户提交值；不再把合法等价经度
  报成 outside。和现有的投影/像素转换使用同一分支，不做盲目取模排序。
- **非深度模型的剖面门控**：前端对 2-D/周期模型禁用 Section、Split、
  选 A/A′，title 给出原因；切换模型时若新模型没有 depth 轴则 view.type
  回 Map、清掉待选端点。后端仍独立校验（`vertical_section` 对 period
  模型抛出明确 `SectionError`），UI 限制不是安全/科学校验的替代。
- **插值/热路径向量化**：此前 `sample_points` 对 240×240 目标网格逐点
  调 `_axis_weights`，每点 3 次排序检查；现按轴对唯一坐标使用同一 scalar
  helper，广播求同一个 index/weight 然后向量化合并 2^ndim 个 stencil。
  保持零权重跳过、原生缺测节点使整个 stencil NaN、native/nearest/none
  语义与边界容差。随机探测与旧标量路径**bit-for-bit** 相同
  （`tests/unit/test_units_and_coordinates.py` 另加等价经度随机校验）。
  同样把经度 interval 对齐、Shapely 参考单元批量相交向量化；无新依赖。
- **UI 补齐（合成数据可验证）**：地图画布增加 Fit/放大/缩小/平移（视图
  缩放不重绘科学数据，转换后 pointer→natural pixel 仍按 getBoundingClientRect），
  Color Inspector 增加已验证的色条 ticks 输入（空=自动，必须严格递增）；
  本地地形显示“本地文件”而非“已缓存”，仅有 available 资源显示
  attribution；去除陈旧的 `Stage 3` 标签改为 `v0.1.0 · 工作台`。
- 不添加新的人造数据或替代色带。`seis` 仍未解决；本轮 CPT 使用用户给的
  `synthetic_test.cpt`，内置色表来自真实 registry。

### D4 — Stage 5 性能证据定义

`scripts/benchmark_stage5.py` 只读 supplied seiscanvas.toml，以
`ProjectState` 预热 2 次，默认 20 次样本、显式记录 n/median/p95；包括
`terrain_on`、仅隐藏合成地形层的 `terrain_off`、native slice、300/350 km
深度切换 + map、coolwarm/RdBu 改色 + map、201-sample section 与 TestClient
HTTP spot-check（请求/响应路径）。时间来自实际运行，JSON 存
`docs/validation/v0.1.0/assets/stage-5-benchmark.json`。当前 macOS arm64/Apple M4：
地形 on warm map median 0.301 s / p95 0.359 s；off 0.193/0.244 s；
深度切换 0.305/0.328 s；section 0.125/0.180 s；改色 median 0.2996 s
但 p95 0.319 s（HTTP 中位 0.321 s）。因此 ≤1 s 地图、≤0.5 s 切片语义、
≤1 s 剖面在本机达到；≤300 ms 的宽泛“改色+整图”只有中位数贴线通过，
p95 不通过，准确记录而非据此声称全面性能达标。

### D5 — 测试/验证边界

- 新 Python 测试 `test_stage5_synthetic_validation.py`（9 个）使用 supplied
  data；Stage 5 E2E `frontend/e2e/stage5.spec.ts` 4 个场景 × 2 个真实 Chrome
  视口：所有四个工程载入/元数据/布局；FFT 模型切换、MCMC 非速度字段
  门控、CPT、图层显隐、地图点击选 A/A′、Ctrl+S、reload、PNG/PDF/SVG 实际
  下载/哈希、缩放平移；TPWT 周期/投影/纵横比/等价经度；hole 缺测点击。
- Stage 3 的两个旧 spec 的 stage 标签断言随 UI 文案更新为 `v0.1.0 · 工作台`；
  其余 Stage 3 契约保持。`tests/packaging` 增加 Stage 5 文件在 sdist 的内容检查。
- 本阶段**没有**真实 TPWT/FFT/MCMC 数据，也不做真实数据验收或真实地理资源
  下载。Windows/Linux 仍未实测，完整用户 CPT 资产仍没有；未 push、未发布。
  用户给定的合成数据结果不能写成真实科研实测结果。
