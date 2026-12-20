# velocity_3d — 3-D velocity slices and a vertical section

**Synthetic example, not observations.** A tiny 3×3 horizontal grid at two
native depths (0 and 10 km) with `vs` in km/s, three synthetic station labels,
and a short section line. It runs offline with the bundled 1:50m coastline.

## English

From the repository root:

```bash
uv run seiscanvas validate examples/velocity_3d/seiscanvas.toml
uv run seiscanvas web examples/velocity_3d/seiscanvas.toml --no-browser
```

With an installed wheel, use `seiscanvas ...` directly. In the workbench:

1. The default map shows `velocity_3d` / `vs` at depth 10 km. Change the depth
   control (0 or 10 km) or edit the color map to inspect the slices.
2. Switch to **剖面** to draw the configured A–A′ section (sample `[0.2,0.2]` to
   `[1.8,1.8]`, depth 0–10 km). The station layer labels are visible by default.
3. **Save** writes a complete TOML; Save As also rebases relative paths.

## 简体中文

在仓库根目录运行：

```bash
uv run seiscanvas validate examples/velocity_3d/seiscanvas.toml
uv run seiscanvas web examples/velocity_3d/seiscanvas.toml --no-browser
```

界面默认显示深度 10 km 的 `velocity_3d` / `vs` 地图；可通过深度控件切换 0/10 km
或修改色带查看不同的水平切片。切换到 **剖面** 即可显示配置好的 A–A′ 剖面
（`[0.2,0.2]` 到 `[1.8,1.8]`，深度 0–10 km）；台站层标签默认显示。**保存**会写出
完整 TOML，另存为会同步重定位相对路径。

Files: `seiscanvas.toml`, `model.csv`, `stations.csv`. All values, station names
and geometry are synthetic; the station layer is the only layer override beyond
the bundled coastline.
