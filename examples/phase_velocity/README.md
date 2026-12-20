# phase_velocity — 2-D multi-period phase velocity

**Synthetic example, not observations.** A small 4×4 horizontal grid with five
period levels (10–50 s), all science metadata embedded in the NetCDF file.
The 180-byte TOML only gives the model path; ID/name, variable, median period
30 s, projected region and display defaults are resolved automatically.

## English

From the repository root:

```bash
uv run seiscanvas validate examples/phase_velocity/seiscanvas.toml
uv run seiscanvas web examples/phase_velocity/seiscanvas.toml --no-browser
```

With an installed wheel, use `seiscanvas validate ...` / `seiscanvas web ...`
without `uv run`. In the workbench:

1. The default view is a map of `phase_velocity` at period 30 s (absolute, km/s).
2. Drag the period slider or type another period (10, 20, 30, 40 or 50 s) to see
   how the field changes with period; period is a native model axis, not depth.
3. Try a color map/range or **剖面**: this model has a period axis, not a depth
   section, so Section is honestly unavailable.
4. **Save** writes a complete reproducible TOML; the original minimal file is
   never rewritten unless you explicitly save over it.

## 简体中文

在仓库根目录运行：

```bash
uv run seiscanvas validate examples/phase_velocity/seiscanvas.toml
uv run seiscanvas web examples/phase_velocity/seiscanvas.toml --no-browser
```

安装 wheel 后去掉 `uv run`。界面默认显示 30 s 周期的 `phase_velocity` 地图（绝对
速度，km/s）；拖动周期滑条或输入另一个原生周期值（10、20、30、40、50 s）可查看
速度随周期的变化。此模型有周期轴而无深度轴，因此“剖面”不会伪造结果而是明确不可用。
**保存**会写出完整可复现 TOML；若不明确覆盖，原最简文件不会被改写。

Files: `seiscanvas.toml`, `data/phase_velocity.nc`. Data are deterministic
small synthetic math (not measured); no network is used.
