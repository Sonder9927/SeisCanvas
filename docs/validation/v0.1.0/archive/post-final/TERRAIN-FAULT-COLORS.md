# SeisCanvas v0.1.0 — 地形灰白 / 断裂黑色默认
> 2026-12-20 later: the Greys/black default colors remain, but the final line hierarchy/widths/halo supersede this earlier stage — see [GEOGRAPHIC-STYLING](GEOGRAPHIC-STYLING.md).


- 日期：2026-12-20（Asia/Shanghai）。
- 触发：用户反馈当前背景 topo 是黑色，希望改为灰白色；断裂使用黑色。
- 范围：只改视觉样式默认值，不改采样、数值映射统计（仍按 terrain 值 min–max 归一化）、图层语义或数据。版本保持 0.1.0。

## 改动

- `TopographyLayer.colormap` 默认值：`gray` → `Greys`（浅灰白底色的灰度色带，仍叠加 `hillshade=true`）。
- `_terrain_rgba` 中未知/无效 colormap 的回退：`gray` → `Greys`。
- `FaultLayer.color` 默认值：`#6b5b95` → `#000000`。
- 前端「添加图层」向导新建 fault 的颜色：`#7c3aed` → `#000000`；新建 topography 的色带：`gray` → `Greys`。
- Inspector 的缺省显示 fallback 同步为 Greys / 黑色；`examples/velocity_3d/seiscanvas.toml` 的显式 `gray` 改为 `Greys`。
- 已重新生成双语 AI 配置指南的 schema snapshot。旧 TOML 中显式写的 `colormap="gray"` 或旧 fault color 不改写（显式值仍优先，不做自动迁移）。

## 实图确认

用 `tests/fixtures/synthetic/seiscanvas.toml`（topography visible，fault visible）渲染 150 dpi map：

- 改前：`gray` 让地形主体呈深灰/近黑（地形值 min −522、median 821、max 2722；`gray` 在 821 处已深），fault 为 `#6b5b95` 紫线。
- 改后：`Greys` 让地形为浅灰白背景，仍可见 relief 明暗；fault 线为纯黑 `#000000`。检查图为本地临时 `/tmp/topo_before.png` / `/tmp/topo_after.png`（不纳入仓库）。

另在本机用户当时打开的未公开私有真实模型项目上做了只读应用确认：新默认生效且未把该
项目的数据或图件写入仓库。为保护科研数据，不记录其路径、标识、revision、预览 ID、尺寸
或截图信息；该确认仅为定性结论。

## 测试

- 新增 `tests/unit/test_project_config.py::test_terrain_defaults_to_light_grey_and_faults_to_black`
- 新增 `tests/unit/test_render_engine.py::test_default_terrain_colormap_and_fault_color_are_light_grey_and_black`（`_terrain_rgba` 得到 Greys、未知回退也是 Greys；默认 fault 图层线色 `#000000`）
- 全量 Python：**338 passed, 2 skipped in 147.78s**（上轮 336 + 2 新测试）
- 前端：typecheck + build 通过；Vitest 20 passed。
- 全量 Chrome E2E: **46 passed (5.2m)**（两个视口）；E2E 重写的历史截图已恢复，不纳入本轮 diff。
- ruff、docs links、AI guide parity、schema snapshot --check 通过。
