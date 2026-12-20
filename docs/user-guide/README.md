# SeisCanvas user guide (v0.1.0)

[简体中文](README.zh-CN.md) · [documentation hub](../README.md) ·
[final validation report](../validation/v0.1.0/RELEASE-VALIDATION.md)

This guide is for the local SeisCanvas workbench. For the final evidence,
scope and remaining limits read the
[release validation report](../validation/v0.1.0/RELEASE-VALIDATION.md).

## 1. Start the application

Requirements: Python 3.12, `uv`, and a modern desktop browser. Node.js is only
needed if you are rebuilding the frontend from source.

```bash
uv sync
uv run seiscanvas web --no-browser       # http://127.0.0.1:8765
```

If the current folder contains no `seiscanvas.toml`, SeisCanvas starts with an
**unsaved in-memory empty project** and does not write a file. To persist a
default:

```bash
uv run seiscanvas init                    # creates ./seiscanvas.toml; no overwrite
uv run seiscanvas validate                # allows loading to catch data errors now
uv run seiscanvas web
```

To explore a supplied example rather than measured data:

```bash
uv run seiscanvas validate examples/velocity_3d/seiscanvas.toml
uv run seiscanvas web examples/velocity_3d/seiscanvas.toml --no-browser
```

The example is an explicitly synthetic 3-D velocity grid plus synthetic
stations. The default region is 107–117°E, 30–40°N and the default projection is
Mercator (EPSG:3395 + `+over`). Three curated standalone examples cover
[phase_velocity](../../examples/phase_velocity/README.md),
[velocity_3d](../../examples/velocity_3d/README.md) and
[moho_section](../../examples/moho_section/README.md); see the
[examples index](../../examples/README.md). `--port` changes only the loopback
port; the service is not exposed to other machines. Ctrl+C shuts it down.

If the port is occupied or the explicit config/data is invalid, `web` exits
with a non-zero status and explains the error. It does not silently pick
another port.

### Terminal status and shortcuts

All CLI prompts, help, logs, warnings and errors are in English (the browser
workbench remains bilingual). The terminal uses Rich for restrained colour:
green success, yellow warning, red error, with terminal/`NO_COLOR` detection.
When the local service is ready, `web` prints one compact summary containing
`SeisCanvas 0.1.0`, `Config`, `Models`, `URL`, and `Status running`. Uvicorn's
redundant startup/access lines are suppressed; actual warnings/errors remain.

In an attached **interactive** terminal:

| Key | Action |
|---|---|
| `q` | Quit the server gracefully |
| `r` | Re-read the same project TOML and its model/station data |
| `o` | Open the workbench in the default browser (also works with `--no-browser`) |
| `h` | Show the shortcut help |
| `Ctrl+C` | Quit gracefully (the existing fallback is preserved) |

A successful `r` prints `Reloaded project: ...` and bumps the explicit
`reload_generation` (separate from the ordinary render/revision counter).
Idle browser tabs check that generation with a lightweight request, so the UI
refreshes without saving a second copy or manually reloading the page. A
resource-download completion, Save or another ordinary revision change does
**not** replace your config draft or overwrite unsaved settings: the workbench
refreshes only the project metadata and preview records, keeping map point
queries synchronized with the current revision. In-flight browser applies
finish first. A failed reload prints a warning such as
`Reload failed; keeping the previous project: ...` and leaves the previous
config, model data and revision untouched—fix the file and press `r` again.
With no project file (an in-memory empty project), `r` warns that there is
nothing to reload. Pipes, redirected streams and CI are **non-interactive**:
single-key shortcuts and the brief startup spinner are disabled automatically;
plain English status is still printed and `Ctrl+C` remains the stop mechanism.

## 2. Workbench tour

The layout is fixed to the viewport; the left/right panels scroll separately
and the central figure never scrolls away.

| Area | What it does |
|---|---|
| Top title bar | Project name, dirty state, undo/redo, **应用** (apply now), open, Save As, save, export, theme. Project name is editable. |
| Left column | **模型**: user-named models with their data-derived kind/capability, add model, expandable model details; **图层**: visibility, type/status, order/delete, add layer; **地理资源** category/status/attribution; **工程信息** region/path. |
| Quick bar | Two rows: model, variable, absolute/relative, **地图 / 剖面 / 分屏**, and endpoint picking; then the real **深度/周期** slider, previous/next native layer buttons, precise input and native/interpolated state. |
| Centre | The real server-rendered map and/or section image. A busy badge shows while a new preview is being built; the previous image remains visible. |
| Bottom status bar | Service state, last map-click coordinate, query value/source/unit, render revision and pixel size, **实时预览 / 手动应用** selection, pending state. |
| Inspector | `色标` (colors), `地图` (region/projection, geographic layers, section endpoints), `数据` (interpolation/mask/reference), `样式` (Publication Style + physical width), `导出`. Selecting a layer shows its properties above the tabs. |

The default empty project is a real offline map: Natural Earth 1:50m ocean,
land, lakes and coastline are bundled with the wheel, together with hidden
optional country/admin-1 boundaries and hidden optional topography. It is not
placeholder terrain or an invented velocity field. Clicking the map queries
the exact PNG pixel → projected → WGS84 position; it says `未选择模型` when no
model is selected.

### Theme and panels

The theme button cycles system → light → dark. Theme, panel widths, collapsed
state and the real-time/manual preview choice are local UI preferences; they do
not enter the scientific TOML. The scientific figure background is separate
(`样式 → 图件背景`) and stays white by default.
Drag the narrow separators to resize columns. Each panel header has its own
collapse button (`折叠模型面板` / `折叠属性面板`); a collapsed side leaves a
36 px rail with an explicit expand button (`展开模型面板` / `展开属性面板`).
Restoring keeps the previous width and Inspector tab. The `实时预览` /
`手动应用` control is in the status bar.


### Publication Style

New projects default to the RC Publication Style (a starting point, not a claimed
journal mandate): Helvetica → Arial → Liberation Sans → DejaVu Sans fallback;
base/axis-label/colorbar-label/title sizes **9/9/9/10 pt**; tick/colorbar-
tick/annotation sizes **8 pt**; axis **0.8 pt**, major tick **0.6 pt**, white
figure background. Map/section fonts are sized in **points on the final
physical figure**, independent of preview DPI or UI theme. The Inspector
`实际使用字体` line reports the font actually resolved; changing `字体族` to a
custom family is supported and fallback is explicit when it is unavailable.

`样式` also exposes line widths, tick lengths/pad, grid weight/opacity, minor
ticks (default on), colorbar width/length/gap/outline/label spacing, title
padding and section path/marker sizes. `图件宽度单位` toggles `cm`/`inch`; the
value is stored canonically as `layout.width_cm` and the effective height comes
from the projection/data aspect. The panel reports the resulting physical size.
`子图编号` is not exposed because v0.1.0 has no multi-panel numbering feature.
In `导出`, PDF is the default/recommended vector format; PNG accepts 300 DPI
(default), 600 DPI (high quality) or a custom DPI. PDF uses embedded CID
TrueType fonts (not Type3); SVG keeps editable text with the publication font
fallback, while continuous terrain/model rasters are embedded images and lines,
ticks, labels, coastlines/stations/faults/section paths stay vector.

### Keyboard

- `Ctrl/Cmd+S`: save (or open Save As when the project has no path).
- `Ctrl/Cmd+Z`: undo; `Ctrl/Cmd+Shift+Z` or `Ctrl/Cmd+Y`: redo — when focus is
  not inside a text field.
- `Esc`: cancel a pending “选 A / 选 A′” map pick.
- All controls also have visible labels or accessible names; selected modes use
  `aria-pressed`/tab semantics.
- The map’s floating controls provide fit, zoom in/out and a pan toggle after
  zooming. Zoom/pan only changes the view; scientific values and render
  metadata are unchanged. Changing map region/projection resets the view.
- 剖面/分屏 and “选 A/A′” are disabled with a reason for 2-D or period
  models; switching from a depth model to a period model returns the view to
  Map.
- In `色标`, optional colorbar ticks can be typed as comma-separated strictly
  increasing finite numbers (empty means automatic ticks).

## 3. First workflow

1. **Add a model** with `模型 → ＋ 添加模型`.
   - Upload a file or type a path relative to the project directory (an
     absolute path is accepted for explicitly selected local data).
   - Choose `table`, `netcdf` or `gmt_grd`.
   - Press **检查文件**. For a table the wizard shows detected delimiter/header,
     column names, a preview, and suggested canonical column roles. For NetCDF
     it shows dimensions, coordinate/variable names and shape.
   - Confirm/adjust the column order or `column=source` mappings. Declare the
     units and representation (`absolute`, `relative`, or `unknown`) explicitly.
     For tables with depth/period, choose topology and depth direction.
   - Press **添加模型**. A successful import updates the model list. Model IDs
     and names are arbitrary user choices; the method name is never a type.
     Click the model entry (or use the quick bar) to select it. A model with a
     depth axis gets slices/vertical sections, a period axis gets period maps,
     and a longitude/latitude-only model gets maps only. The wizard does not
     infer units/representation or depth-vs-period from file names; if units
     cannot be inferred, you must provide them. Validation failures are reported
     and the previous valid preview stays visible. A TOML model with an inner
     `period` axis plus any velocity column (e.g. `lon, lat, period, c` mapped to
     `longitude, latitude, period, phase_velocity`) follows the same path as
     any other period model.
   - The left card shows a short data-derived label (depth, period or 2-D).
     Expand `模型详情` for IDs, axes, topology, source and clickable variables.
2. **Choose a variable and level**. The always-visible depth/period control is
   under the quick model/variable row. The slider steps over **native layer
   indices** and shows the real endpoints, current value, unit and native /
   interpolated state; this is important for non-uniform axes. `‑` / `+`
   buttons select the adjacent native layers and arrow keys work while the
   slider is focused. The numeric field accepts any in-domain physical value
   and labels the result `插值层`; out-of-range input is rejected with a
   recoverable message and never extrapolated. For a 2-D model the level
   control is absent. Model/variable changes reselect valid native levels and
   preserve section endpoints.
3. **Style the map** in Inspector:
   - `色标`: pick from real color swatches (including valid imported CPTs),
     reverse if desired, choose `自动 / 有效值范围 / 百分位 / 手动范围`, statistic
     scope, symmetry/center and colorbar visibility/position/label/ticks.
     Range-dependent controls only appear when relevant and hiding the colorbar
     keeps its saved settings. Colorbar position can be right (default), left,
     top or bottom (horizontal). Current range is shown directly; counts and
     clamping details live under `范围与数据详情`. The `最小值`, `最大值` and
     `中心值` number inputs use a context hint for arrow/spinner steps:
     absolute velocity 0.1 km/s (or 100 m/s), relative velocity anomaly 0.1
     percentage points, velocity uncertainty 0.01 km/s (or 10 m/s), and misfit
     10 m/s; other variables get a sensible 1‑2‑5 step from their unit and
     current range. A step is only an increment hint: you can type any valid
     precision and it is committed exactly, never rounded to the step. The
     colorbar range and the comma-separated `色条刻度` list are separate
     settings. The same logic applies to the uniform section and to both
     upper/lower split bands.
   - **剖面分区双色标**: in the dedicated `剖面` view, the top of `色标` has
     `剖面分区色标` with modes `统一色标` / `固定深度分区` / `Moho 分区`.
     (In `分屏`, the card appears when a split mode is already enabled; the
     default uniform split view keeps the previous compact layout, so configure
     split in `剖面` first.)
     `固定深度分区` first puts the boundary at the midpoint of the actual
     section depths; edit `分界深度（km）` to any finite value strictly inside
     that range. Depths `< boundary` are upper, `>= boundary` lower; this is a
     numerical color boundary, not a geological Moho claim. `Moho 分区` needs a
     loaded 2-D `[[models]]` scalar surface (no depth/period axis) whose depth
     column was mapped to a numeric variable such as `moho_depth`. Use
     `添加二维模型（Moho）` to open the same generic model wizard (for example a
     lon/lat/depth table with header, columns `longitude, latitude, moho_depth`,
     units `moho_depth=km`). Choose `Moho 模型` and `Moho 深度变量`, and make
     `Moho 深度基准` explicitly equal to the velocity model's `depth_datum`
     (for the supplied MCMC model: `sea_level`), plus the correct
     `Moho 深度方向`. The wizard initially leaves datum unspecified and the
     server explicitly reports `section_moho_depth_datum_required` until you set
     it; no implicit datum or fixed-depth fallback is used. Moho is linearly
     interpolated at the actual A–A′ longitude/latitude sample points (not a
     nearest value) and converted from its declared depth unit. Outside the
     Moho coverage, missing/NaN values are not extrapolated: the affected
     column is excluded from both bands and finite speeds there are shown grey
     with diagonal hatching and `No Moho partition`, with a warning. These
     unpartitioned speeds are also excluded from both ranges.
     Both bands are independent: choose a palette (including imported CPTs),
     reverse, `范围模式` (`自动`, `有效值范围`, `百分位`, `手动范围`), min/max or
     percentile, colorbar label and ticks, and `上区/下区显示色条`; the card
     shows each band's current range and valid/missing/sample counts. The
     optional boundary line has its own show switch, color, width and
     line-style; fixed-depth uses a horizontal line, Moho uses the sampled
     curve (NaN gaps break it). `双色条位置` is visible in the `剖面分区色标`
     card, disabled while `统一色标` is active (single bar) and enabled after
     choosing `固定深度分区` or `Moho 分区`. It is stored in both bands'
     `colorbar_position`: `右侧并排` (default) and `左侧并排` put two vertical
     bars side by side; `下方同排` and `上方同排` put two horizontal bars in one
     row below or above the section, upper on the left and lower on the
     right. A horizontal row is centred on the axes and uses the same
     `colorbar_length_ratio` as a uniform bar. Hiding one removes only that
     colorbar; a single visible bar uses the full row. In the dedicated `剖面`
     view with a split mode, the map-only top-level `色标方案`/`数值范围`/`色条`
     groups are hidden (the card says so); switch to `地图` or `分屏` to adjust
     the map colorbar. In `统一色标` the top-level groups remain the section's
     single uniform color scale. In `分屏` with split enabled, the top-level
     `色标方案` group still controls the **map**. The
     legacy default is `uniform`, so existing projects keep their old single
     color scale. Split settings, band CPT ids, boundary style and the Moho
     model survive save/reload and Save As. If an input file (model,
     reference, station or layer path) is rewritten while the app is open, the
     next preview/export re-checks its size/mtime signature, reloads validated
     data and clears caches; you do not need a config edit or restart. At
     narrow 8–9 cm map widths, auto Publication Style hides only tick labels
     whose measured text would collide (tick marks/grid remain); a split
     section may become physically taller at the same requested width so its
     long rotated colorbar labels stay inside the canvas. This is a layout
     adaptation, not a change to sampled values or axis limits.
     Horizontal split-bar labels that would collide at a narrow width wrap only
     the drawn text at a word boundary; metadata labels are unchanged.
   - `地图`: west/east/south/north, projection (Mercator, Plate Carrée, Lambert
     Conformal, Orthographic) and projection center/parallels where relevant.
     For sections, edit A/A′ lon/lat, depth range and samples.
   - `数据`: interpolation method (`linear`/`nearest`/`none`), display spacing
     (`auto` or degrees), display mask method/station set, and reference
     velocity rule. `参考速度` may be added/removed. Reference region options
     include auto/model/valid_mask/station_hull/map_region; the preview summary
     shows the used region/weights/reference values.
   - `样式`: the editable Publication Style controls above; use `图件宽度单位` to
     switch between cm and inch entry. Existing projects that explicitly saved
     `[style]` keep those values; delete/change them to adopt the new defaults.
4. **Observe changes**: in the default `实时预览` mode each valid edit debounces
   for about 0.3 s, then applies; **应用** forces it immediately. Continuous
   slider drags coalesce to one undo step and one final request. If validation
   fails, a banner says why; fix the setting or undo. Old preview responses are
   ignored if a newer edit was queued. Switch the status bar to `手动应用` if
   edits should queue locally (`待应用`) until you press **应用**; save/export
   still apply a dirty draft first as before. `撤销/重做` move through the edit
   history.
5. **Pick a section**: switch to `剖面` or `分屏` (a default section is
   created if missing). Press `选 A`, click the map, then the UI waits for A′;
   click again. The endpoint longitude/latitude come from the same query
   calculation as normal map clicks. The section image is rendered by the
   server with depth increasing downward. You can instead type endpoints in
   `地图 → 剖面端点` or use `选 A′` directly. `分屏` shows map and section side
   by side.
6. **Save**: `保存` uses the current file path. For a new project use `另存为`
   and choose a TOML path. Existing files require an explicit
   **确认覆盖保存** press. Save As rewrites relative data references for the new
   directory. `Ctrl/Cmd+S` uses the same path. Saving is manual; unsaved edits
   show a dot and trigger a browser confirm on reload/close when the browser
   permits it.
7. **Reload**: reloading the browser reads the saved TOML/loaded data and
   renders the saved state. The end-to-end test verifies model, depth, color
   scale, view type, both section endpoints and the section image after a real
   browser reload.
8. **Export**: `导出` in the top bar opens the Inspector export panel. Pick
   `地图` or `剖面`, format (`pdf` default/recommended, `png`, `svg`), DPI
   (300 default, 600 high quality, or custom) and output directory. Press the
   export button. Existing files are not overwritten (a suffix is added). The
   result exposes a file path, sidecar JSON, SHA-256 and a download link. Export
   uses the same server figure builders and Publication Style as preview. The
   `导出` panel also lets you change the project's default export format/DPI.
9. **CPT (optional)**: in `色标 → 自定义色标 → 导入 CPT`, choose a local `.cpt` file.
   The upload copy remains `uploads/<name>.cpt` for compatibility, while the
   accepted CPT is persisted into the project's
   `.seiscanvas/colormaps/<sha256>.cpt` library with a small metadata sidecar.
   `colormap.cpt_id` is the stable content-addressed reference; it survives
   project reloads and restart, and Save As copies the library with the project.
   The preview uses the parsed CPT descriptor and stored colormap name. If the
   file is invalid, the service reports the parser error and the old preview
   remains. Import still checks the normalized palette first: a proven match to
   a built-in is auto-deduplicated to the built-in, matches to prior imports
   (including after restart) reuse the canonical name, and a different palette
   using an existing/built-in name is rejected instead of replacing it. Your
   uploaded file name and import status are shown beside the button; a failure
   is a readable message, not a browser alert. Successfully imported CPTs
   appear in the color picker's `已导入 CPT` group and persist across restarts.
   A legacy project with only `cpt_path` is migrated on open to a stable
   `cpt_id` when the file is readable. If a referenced `cpt_id` is missing or
   corrupt, SeisCanvas reports `cpt_missing` and never silently substitutes a
   same-named built-in or unrelated palette. The unsupported `seis` entry is
   never shown as a valid option; explicitly opening a project that refers to
   it shows a short warning and keeps the configured value until you choose a
   valid color map or import its CPT.

## 4. Layers and geographic data

Open `图层 → ＋ 添加图层` and pick:

- **station**: CSV-like table with longitude/latitude (canonical aliases such
  as `lon`, `lat`, `stla`, `stlo` are recognised; see data templates). It can
  be used for a display mask station hull and as a reference station set.
- **fault**: line data in DAT/GeoJSON/SHP; style color/linewidth.
- **earthquake**: table with longitude/latitude and optional depth/magnitude;
  style color/size.
- **land / ocean / lake / coastline / boundary / topography**: the default map
  layers can be re-added or replaced with a local file. Built-in vector data
  is used with no path; `topography` with an empty path does not download until
  you enable it. A user-supplied `[[layers]]` array replaces the complete
  default layer list, so keep the geographic rows you want.

A new project has **seven** geographic layers:

| Layer (id) | Default visibility | Default data |
|---|---:|---|
| ocean | on | bundled Natural Earth 1:50m |
| land | on | bundled Natural Earth 1:50m |
| lake | on | bundled Natural Earth 1:50m |
| coastline | on | bundled Natural Earth 1:50m |
| boundary_country | off | bundled Natural Earth 1:50m |
| boundary_admin1 | off | bundled Natural Earth 1:50m |
| topography | off | hidden; ETOPO 2022 60″ when enabled |

Default line hierarchy (all widths are **pt**, independent of export DPI):

| Line | Default colour | Width | Style |
|---|---:|---:|---|
| coastline | `#454545` | 0.50 pt | solid |
| fault | `#000000` | 0.85 pt | solid |
| country boundary | `#777777` | 0.35 pt | dashed |
| admin-1 boundary | `#999999` | 0.25 pt | dashed |
| lake shoreline | `#808080` | 0.30 pt | solid |

The three textural/regional line layers stay below the opaque velocity field;
coastlines sit above it, and faults are the top line layer (default draw order
18 boundaries, 20 coastline, 25 faults). Faults have an optional `halo` white
under-stroke, **off by default**: ticking `白色细描边` on the fault layer adds a
0.6 pt wider thin white stroke on both sides to separate black faults from dark
blue/red anomalies. Lake fill, terrain Greys/hillshade and all explicit colours,
widths and line styles remain editable. Old TOML values that were explicitly
set are kept; omitted fields adopt these new defaults, and changing a boundary's
admin level in the UI retargets only fields still equal to the old default.

Open **Inspector → 地图 → 地理图层**. Each compact card combines display,
source (`auto/builtin/cache/file`), resolution (50m bundled / 10m
on-demand), colour, coastline/boundary line width and style, lake shoreline
colour/width/style, boundary admin level and the download status for that
layer. `auto` prefers the bundled 50m Natural Earth; changing only a colour,
line width or other style never downloads again. The optional 1:10m layers are
explicit downloads. For topography, the default provider is NOAA ETOPO 2022 60
arc-seconds; 15″ is also selectable. The default terrain colormap is the
light-grey `Greys` with hillshade on; fault lines default to black
(`#000000`, 0.85 pt solid, optional white halo off). Both remain editable as
`地形色带`/`颜色` in the layer editor. A visible `source="auto"` topography layer queues a background
regional subset when it is needed: at startup, after a reload/open, when it is
enabled, or when `map.region` changes to an uncached region. Existing valid
cache entries are reused. The button **获取当前区域地形** retries or fetches
when a cached subset is missing or after a failure.
The status card shows progress and model-independent failure text; the base
map stays usable on an offline, timeout or invalid response.

The requested bounds are part of the shared cache key. Changing depth, period,
colormap or plotting style doesn't change it or trigger another fetch; changing
the map region does queue one fetch only for the new missing region. A failed
unchanged request is not auto-retried on unrelated edits; use the explicit
retry button. The
default 60″ path splits large requests into ≤60°×60° NOAA PIFSC ERDDAP tiles
instead of downloading one global high-resolution file. Downloads and their
manifests live under the platform user cache (`SEISCANVAS_CACHE_DIR`
overrides it) and are reused by other projects. The provider/version/SHA
metadata and expected data are recorded there; source attribution and licence
are shown in `地理资源` and the Inspector's **资源来源与许可** details.
The 1:50m Natural Earth archives are public domain; their per-file versions,
source URLs and SHA-256 are in `geo/data/builtin_manifest.json`. The local
GeoTIFF/NetCDF terrain reader and local vector/coastline files remain
available with `source="file"`; explicit source, visibility, path, provider
and style values in an old TOML are never overwritten.

Select a layer row to edit its detailed properties and path. Use the arrows to
reorder and the checkbox/× to hide/delete. The displayed status and warnings
are real: SeisCanvas does not draw invented coastlines, terrain or
earthquakes. A missing/corrupt optional layer reports the reason and leaves the
built-in base map and all scientific model drawing unaffected.

## 5. Data formats and help

Minimal table/NetCDF templates, canonical column aliases, multi-file and
station/earthquake/fault notes are in
[`DATA-TEMPLATES.md`](DATA-TEMPLATES.md). If a file does not load, try
`../validation/STAGE-1.md` and the error message; the wizard's **检查文件**
preview reveals header/column issues before adding. The CLI
`seiscanvas validate` is the same schema/data validation without starting the
server.

### Reference files and embedded reference values

The `数据 → 参考速度` form edits the built-in horizontal-mean controls and
inline explicit values. External and model-embedded reference values are
available via the saved TOML (all fields optional/backward compatible):

```toml
[models.reference]
method = "explicit"
path = "data/vs_reference.csv"   # CSV/TSV/whitespace table or 1-D NetCDF
variable = "vs_reference"        # value column / NetCDF variable (optional name search)
units = "km/s"                   # required for tables; NetCDF units attribute may supply it
level_units = "km"               # depth/period units for table levels
```

A NetCDF model source may instead contain an embedded 1-D variable such as
`vs_reference(depth)`; then set `method = "explicit"` and `variable =
"vs_reference"` without `path`. A table must provide the `depth` (or `period`)
levels plus the value column; a headerless one-column file is read in native
level order, and a headerless two-column file is (level, value). Units and
levels are validated/converted, never guessed. Reference profiles must match
every native model level; unknown-representation variables cannot use the
conversion. Save As rebases these reference paths like other project data paths.

## 6. Saving, file safety and privacy

- Only `127.0.0.1` is bound. Default no network access is required to start,
  render models, save or export.
- The browser UI adds a required `X-SeisCanvas-Request` header to mutation
  requests. Cross-site pages and non-local `Host` headers are rejected; CSP is
  set restrictive. This guards the local API against a malicious web page; it
  is not user authentication.
- Uploads are limited to 200 MiB by the default service (configurable in code
  for tests) and confined to `<project>/uploads/`; traversal names are
  sanitized, existing names get a counter suffix and upload-directory symlinks
  outside the project are refused. The UI never executes uploaded content.
- Exports are written atomically with a non-overwriting name; only files this
  process exported are available from `/api/exports/<filename>`.
- No telemetry, cloud calls, remote fonts/CDN or scientific data uploads. The
  geographic providers are the only network actions. The bundled 1:50m map is
  fully offline; on-demand 1:10m downloads are user initiated, and enabling a
  hidden auto topography layer starts a background regional ETOPO subset.
  All other provider requests are explicit; failures never block base-map
  drawing.
- Real model files are never modified. Outputs and project files are separate.

## 7. Limits and troubleshooting

| Symptom | What to do |
|---|---|
| “未选择模型”, coordinate frame only | Add a model and select a model/variable in the left model list or quick bar. For a 2-D model no depth/period axis exists. |
| `更新被拒绝：…` | Read the server validation message. Fix the value or press undo; retry applies the current draft again. The previous valid preview stays visible. |
| 剖面 unavailable | A section needs a depth-axis model; check model selection, depth levels and the A/A′ endpoints/depth range. Save needs a valid section config. |
| Geography shows `unavailable` / a download error | Check the layer's source/resolution and status. The bundled 1:50m map needs no network; 1:10m needs **下载 1:10m**, and topography needs **获取当前区域地形**. Offline failure leaves the base map usable; retry when connected. Custom `source="file"` paths must exist. |
| CPT not accepted | Ensure it is a supported RGB/HSV continuous/discontinuous CPT with valid special colors; the parser error or name-conflict message is shown. A different palette cannot reuse a built-in/imported name. `seis` remains unresolved until its original asset is supplied. |
| A changed value did not appear | Wait for the busy badge to disappear or press **应用**; a 422 leaves the draft editable for correction. Saving/exporting first applies the draft. |
| Port in use | Stop the other process or run `seiscanvas web --port N`; no automatic port hopping. |
| I want a clean UI state | Clear the site's local storage (theme/panel widths) or use a new browser profile; scientific config is in the TOML, not local storage. |

Do not infer support beyond the documented scope: automated acceptance uses the
labelled synthetic TPWT/FFT/MCMC/control/hole suite; the owner’s private
real-model trial data and paths are intentionally not in the repository.
Windows/Linux operation, phone/narrow-screen layouts and publication benchmarks
for other datasets are not claimed. External/embedded reference sources remain
TOML-level configuration. The CPT duplicate registry persists per project store;
duplicate checks use normalized palettes. See the
[final release validation](../validation/v0.1.0/RELEASE-VALIDATION.md) and the
dated [Stage 5 final review](../validation/v0.1.0/archive/STAGE-5-FINAL.md) /
[Stage 4 report](../validation/v0.1.0/archive/STAGE-4.md).

## 8. Minimal configuration and AI guidance

Start with the fewest fields that preserve the science. A fully self-described
NetCDF needs only a path; a CSV also needs its units, representation, CRS and
depth sign declared. Omitted view/model IDs and plotting settings use the
documented safe defaults, then the workbench **Save** writes a complete
reproducible TOML. Scientific metadata that cannot be established is reported,
never guessed. See the checked, **synthetic** examples under
[`docs/ai/minimal-configuration/`](../../docs/ai/minimal-configuration/README.md).

- **English:** [AI configuration guide](../ai/CONFIGURATION.md)
- **简体中文：** [AI 配置指南（简体中文）](../ai/CONFIGURATION.zh-CN.md)

Both guides contain the full field rules and the same validated examples. Copy
the prompt for an AI assistant:

**English prompt**

```text
Read SeisCanvas's docs/ai/CONFIGURATION.md and inspect the actual scientific data files I provide. Generate the shortest directly validatable TOML project configuration you can. Prefer model/layer paths only and use embedded file metadata and program defaults; add column mappings, units, depth datum, physical meaning, or display settings only when necessary. Do not copy irrelevant default parameters, modify raw data, or invent scientific information, fields or file paths. If a declaration affecting scientific correctness is missing, ask me first. When finished, run seiscanvas validate if the environment is available and provide the TOML, validation result, and startup command; explicitly state any validation you did not run.
```

**简体中文提示词**

```text
请阅读 SeisCanvas 的 docs/ai/CONFIGURATION.md，并检查我提供的实际科研数据文件，为我生成尽可能简洁、可直接验证的 TOML 工程配置。优先只填写模型/图层路径，利用文件自带元数据及程序默认值；只有必要时才增加列映射、单位、深度基准、物理量及显示方式。不要复制无关默认参数，不改写原始数据，不编造科学信息、字段或文件路径。缺少影响科学正确性的声明时先向我询问。完成后执行 seiscanvas validate（如果环境可用），提供 TOML、验证结果及启动命令；未执行的验证明确注明。
```
