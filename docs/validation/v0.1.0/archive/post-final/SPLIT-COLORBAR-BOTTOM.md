# SeisCanvas v0.1.0 — Split colorbar 下方同排

- 日期：2026-12-19（Asia/Shanghai）。
- 范围：垂直剖面 split 双色标（`split_depth` / `split_moho`）的 `colorbar_position`；
  新增下方**同一行**的水平双色条，并让 band 的 position 真正参与布局。
- 版本保持 **0.1.0**；无新依赖、无 schema/默认值字段变更、无科学数值/采样变更、
  未 push/tag/发布。
- 背景：此前 split 分支把位置硬编码为 right；顶层 `colormap.colorbar_position`
  在 split 模式下只属于地图（UI 提示已如此说明），band 的 `colorbar_position`
  虽在 schema 中存在但渲染不读取。

## 1. 改前确认

在 `6ccb776` 上，用合成 `mcmc` 剖面的 `split_depth`（boundary 60 km）复现：

- 正常渲染 3 个 axes：主剖面 + 右侧两个竖条；
- 把顶层 `colormap.colorbar_position` 设为 `bottom`：axes 几何与 right 完全相同；
- 把 `section_color_scale.upper/lower.colorbar_position` 设为 `bottom`：几何仍完全相同。

原因：`build_section_figure` 的 split 布局调用传入固定的 `colorbar_position="right"`；
`_split_section_colorbar_layouts(count, ...)` 只生成右侧并排几何；`style_colorbar` 的
方向与标签侧也固定为 `right`。Inspector 的 band 编辑区没有位置控件。

## 2. 实现

- `render/engine.py`: `_section_layout` 接受可见 band 的 `split_colorbar_positions`，
  按 `right`/`left`/`top`/`bottom` 的实际计数预留对应外边距（含并排多条所需宽度）。
- `_split_section_colorbar_layouts(positions, ...)` 按每个可见 band 的 position 分组：
  `left`/`right` 竖排，沿用原有高度 `colorbar_length_ratio` 与 0.55 in 条间距；
  `top`/`bottom` 水平排成**同一行**，整行居中于剖面 axes，总宽
  `axes_width * colorbar_length_ratio`，两条等宽并在中间留 0.55 in（upper 左、
  lower 右）；只有一条可见时占满整行。
- split 分支以 `band.colorbar_position` 选择 `figure.colorbar(orientation=...)`
  和 `style_colorbar(..., position)`；默认仍是 `right`，旧工程/旧快照不变。
- 垂直色条才计入长旋转标签的最小高度计算；水平色条在窄图幅若两条标签相交，
  仅给绘制的 xlabel 按实际字体宽度插入换行（metadata label 保持原值）。
- `frontend/src/components/Inspector.tsx`: split 卡新增一个 `双色条位置` 选择器，
  同时写入 upper/lower 的 `colorbar_position`（右侧/左侧并排、上方/下方同排）；
  若手工配置上下区不同，则显示禁用项“上下区不同（逐区设置）”，设置任一选项会把
  两区统一。顶层 `色条位置` 在 split 模式下仍只控制地图。
- 文档：README、用户指南、ARCHITECTURE、ADR-0010、双语 AI 配置指南已同步；
  未改历史和旧 validation archive 的原始记录。

## 3. 验证

```text
.venv/bin/python -m pytest -q
# 336 passed, 2 skipped in 144.76s  (基线 327 + 9 个新增用例)

cd frontend && npm run typecheck && npm run build && npm test
# tsc 通过；vite build 通过；Vitest 20 passed (3 files)

cd frontend && npx playwright test e2e/dual-color-scale.spec.ts
# 4 passed (1.3m): 原有 split Inspector 用例 2 + 新下方同排用例 2 (两个视口)
cd frontend && npx playwright test
# 46 passed (5.1m): 全量 Chrome E2E（两个视口；旧 44 + 新用例 2）

.venv/bin/ruff check src tests
.venv/bin/python scripts/check_docs_links.py
.venv/bin/python scripts/check_ai_configuration_guides.py
.venv/bin/python scripts/export_ai_config_schema.py --check
# 均通过；448 relative links / 50 files；AI guides 6 pass, 8 fail, parity OK；schema snapshot --check 0
```

全量 E2E 会重写历史截图字节；按既有约定已恢复 tracked screenshots，仅保留源码、
测试与文档改动（本轮新用例截图写到 test-results，不纳入仓库）。

新增的 Python 用例（`tests/integration/test_dual_color_scale_section.py`）：

- 参数化四种位置：两区均选择该位置时，两条色标在指定侧/行且上下区顺序为
  upper→lower；水平同排两者 y0/y1 相同；
- `bottom` 两区：都在主剖面下方同一行、宽度相等、upper 在左并与 lower 不重叠，
  整行居中并按 `colorbar_length_ratio` 计算总宽；
- 仅一条 bottom 可见：只有 1 个色标 axes，占满行的 `colorbar_length_ratio`；
- 8.5 cm 窄幅 bottom：两条水平标签的 bbox 不重叠且都在画布内，metadata 标签不变；
- split 模式仍忽略顶层 `colormap.colorbar_position`（它属于地图；band 字段才是
  split 的输入）。

`tests/integration/test_dual_color_scale_exports.py` 还新增了 bottom 双色条走同一
图件 builder 的 PNG/SVG 导出回归：确认导出图中的两个底置色条仍在主剖面下方同一行，
PNG 尺寸与 metadata 一致，SVG 中保留 upper/lower 标签。

浏览器新用例：打开合成剖面 → `剖面色标模式 = split_depth` → `双色条位置 = bottom`，
确认两次成功响应、保存的 config 中 upper/lower colorbar_position 均为 bottom，
并且固定三栏视口无页面滚动。原 DS Inspector 大流程用例（分区/持久化/Moho）继续通过。

## 4. 边界

- 只为上下两个 band 设计，不做任意 N 段色标；左右/上方的并排复用同一实现，
  本次验收重点是下方同排。
- UI 的共享选择器写两区相同的 position；手写 TOML 可以让两区不同，布局会各自
  按所在边占位。
- 窄幅水平标签换行只改变绘制文字，不改 `metadata.section_color_scale.*.label`。
- 内容未改速度值、mask、reference、分区边界或统计范围；无真实 Moho 数据新增验收。

## 5. 2026-12-19 询问跟进：可发现性与专用剖面侧栏

用户反馈看不到 `双色条位置`，且在 `剖面` 视图时右侧还有地图/水平切片色标内容。

- `双色条位置` 原来只在 `split_depth`/`split_moho` 分支里渲染，默认 `统一色标`
  时整项不存在。现在它在 `剖面分区色标` 卡片中始终可见：`统一色标` 时
  `disabled`（显示“切换分区模式后可设置”，hint 说明需先选分区模式），选中
  split 后启用。
- `ColorPanel` 增加 `isDedicatedSectionSplit = view.type === 'section' && mode !== 'uniform'`：
  此状态隐藏地图专用的顶层 `色标方案`、`数值范围`、`色条`、`范围与数据详情`
  （以及顶层 palette 缺失警告）；保留 `SectionColorScaleControls` 与 `自定义色标`
  CPT 导入（上下区色标下拉要用已导入 CPT）。`地图`/`分屏` 视图仍显示顶层组；
  专用剖面 + `统一色标` 也保留，并明确它控制该剖面的单色条（legacy 共享行为）。
- E2E 断言已扩展：进剖面时 `双色条位置` 可见且 disabled；切 `split_depth` 后
  启用、值为 right，同时 `色标方案` heading / `选择色标` / `色标范围模式` / 顶层
  `色条位置` 均消失；切到 `分屏` 后地图色标组重新出现。

验证：typecheck 0；`npm run build` 成功；Vitest 20 passed；更新后的
`dual-color-scale.spec.ts` 两个视口均通过；全量 Chrome E2E 结果见下（本轮后续）。

- `npx playwright test` → **46 passed (5.2m)**；随后按最终提示文案重建 dist，
  定向 `npx playwright test e2e/dual-color-scale.spec.ts --grep 'below the section'`
  → **2 passed (37.8s)**。全量运行重写的历史截图字节已按约定恢复（不纳入本轮 diff）。
- 前端检查：`npm run typecheck`、`npm run build`、`npm test`（20 passed）通过；
  ruff / docs links（448 links, 50 files）/ AI guide parity / schema snapshot --check 通过。
