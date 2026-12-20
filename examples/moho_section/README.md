# moho_section — Moho partition with crust/mantle color scales

**Synthetic example, not observations.** A 4×4×4-depth `vs` cube and a matching
4×4 undulating synthetic Moho surface (depth in km). The TOML opens directly in
a vertical section using `split_moho`; the upper and lower bands have independent
color maps and labels.

## English

From the repository root:

```bash
uv run seiscanvas validate examples/moho_section/seiscanvas.toml
uv run seiscanvas web examples/moho_section/seiscanvas.toml --no-browser
```

With an installed wheel, use `seiscanvas ...` directly. In the workbench:

1. The section is drawn along A=`[0.25,0.4]` to A′=`[2.75,2.6]`, depth 0–30 km.
2. `Moho 分区` (`section_color_scale.mode="split_moho"`) samples the synthetic
   `moho` model at the section’s geographic points. The upper (`RdBu`) and lower
   (`coolwarm`) bands have their own ranges and colorbars; the dashed boundary is
   the sampled 2-D Moho, not a made-up fixed-depth guess.
3. Try `色标` → `剖面分区色标` to change band palettes, ranges or the boundary line.
   The model datum and variable are explicit (`depth_datum="sea_level"` on both
   depth-bearing models); no value is extrapolated outside the Moho grid.
4. **Save** writes a complete reproducible TOML; the source files remain read-only.

## 简体中文

在仓库根目录运行：

```bash
uv run seiscanvas validate examples/moho_section/seiscanvas.toml
uv run seiscanvas web examples/moho_section/seiscanvas.toml --no-browser
```

界面直接打开垂直剖面（A=`[0.25,0.4]`，A′=`[2.75,2.6]`，深度 0–30 km），使用
`split_moho`（Moho 分区）。`moho` 模型在剖面的实际地理采样点上插值，上区（RdBu）与
下区（coolwarm）有独立范围与色条；虚线是采样得到的二维 Moho 边界，不是猜测的固定
深度。可在 `色标 → 剖面分区色标` 修改各带色带、范围和边界线。两个含深度模型都
显式声明 `depth_datum="sea_level"`；Moho 网格外不外推。**保存**写出完整 TOML；
源数据只读。

Files: `seiscanvas.toml`, `data/velocity.nc`, `data/moho.csv`. Both data files
are small synthetic math; no measured values or network geography are used.
