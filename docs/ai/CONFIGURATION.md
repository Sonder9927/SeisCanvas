# SeisCanvas v0.1.0 — AI Configuration Guide

This is the practical, **implemented-schema** guide for an AI assistant helping a researcher create a SeisCanvas project. It is self-contained: you do not need the design history or validation reports. SeisCanvas does not contain or call an AI service; the assistant reads data files and writes a local TOML file, then the local CLI validates it.

Current project schema: **v1**. Software version: **0.1.0**. 简体中文版本：[CONFIGURATION.zh-CN.md](CONFIGURATION.zh-CN.md)。 The design baseline is not a substitute for this guide's effective-default rules. Final acceptance evidence is in the [release validation report](../validation/v0.1.0/RELEASE-VALIDATION.md).

## 1. Quick start

1. Read the actual data **read-only**: dimensions, coordinate names, units, CRS, variable names and scientific attributes. For NetCDF, `ds`, each `.attrs` and the dataset `.attrs` are enough; for CSV, inspect the real header and several rows.
2. Write the shortest valid TOML: reliable paths plus only the science the file does not establish. For a fully self-described NetCDF, that is one `[[models]]` and its `path`. Never guess units, CRS, depth sign, datum, period/level, absolute/relative representation or column meaning; **ask the user** when missing.
3. Validate locally, then use the workbench controls. Save (or Save As) when you want the complete reproducible TOML. Only report a command you actually ran. The default map needs no geography TOML: Natural Earth 1:50m is bundled.

```bash
uv run seiscanvas validate path/to/project.toml
uv run seiscanvas web path/to/project.toml --no-browser
```

Installed package: use `seiscanvas validate ...` and `seiscanvas web ...`. Required-science validation is independent of model id/name (see the mode rule in §3).

## 1.1 Terminal behavior

CLI and `--help` text, prompts, logs, warnings and errors
are English-only; the browser UI stays bilingual. Status labels (`Success`,
`Warning`, `Error`) are Rich-coloured where supported (`NO_COLOR` is
respected). Once ready, `web` prints `SeisCanvas 0.1.0`, the config path or
in-memory mode, model count, URL and `Status running`. In an interactive terminal
the single keys are `q` quit, `r` reload the same TOML and model/station data,
`o` open the browser and `h` shortcut help; Ctrl+C still stops. `o` works even
with `--no-browser`. A successful `r` bumps the explicit reload generation and
idle opened workbench tabs refresh through the small reload check; ordinary
resource/revision changes refresh only the preview record and never replace the
config draft or discard unsaved edits. A failed reload keeps the previous loaded
project and data. Non-TTY/redirected execution disables keys
and spinner. No CLI flag, schema field or scientific drawing changed.

## 2. Valid minimal examples

All examples below use tiny **synthetic** files under `docs/ai/minimal-configuration/data/`. A relative model path is resolved from the directory containing the TOML file. The six `pass` examples are checked against the parser by the repository's guide checker; the `fail` examples must fail.

### 2.1 A fully self-described 3-D depth NetCDF — only the path

The file itself must declare geographic longitude/latitude coordinates, a depth coordinate with units, `positive = "down"` or `"up"`, variable units, variable/global absolute-or-relative representation, and a CRS. Here those are in the example data.

<!-- ai-example: path-only-netcdf | pass -->
```toml
[[models]]
path = "data/self-described-vs.nc"
```

The resulting effective config (not written back automatically) selects the model, its first variable `vs`, native depth 100 km (the lower middle of 0/100/200), absolute mode, and an integer-padded map region from the file's longitude/latitude extent.

### 2.2 A self-described period-axis NetCDF

A period axis is selected only from declared `period` semantics and units; no filename or numeric value is guessed. This selects 20 s (the middle native level) and never invents a depth.

<!-- ai-example: path-only-period-netcdf | pass -->
```toml
[[models]]
path = "data/phase-period.nc"
```

### 2.3 A standard CSV — declare the science a table cannot carry

A CSV has no embedded CF units/CRS. With the normal names and confirmed scientific declarations, only these extra fields are needed; header/delimiter/columns are detected automatically.

<!-- ai-example: standard-csv | pass -->
```toml
[[models]]
path = "data/velocity-table.csv"
units = { depth = "km", vs = "km/s" }
representation = "absolute"
crs = "EPSG:4326"
depth_positive = "down"
```

`representation` is required for velocity-like variables (km/s, m/s, %, …). Do not add it by guessing: confirm whether the numbers are an absolute value or an anomaly. `crs` and `depth_positive` are likewise declarations, not defaults you may assume for an unknown file.

### 2.4 Non-standard columns — an explicit mapping is required

`x/y/z`, `stlo/stla`, and similar headers are **not** auto-mapped by the minimal resolver. The existing `columns` mapping is the only column-mapping syntax. After confirming the meaning, write the source column on the left and canonical role on the right:

<!-- ai-example: nonstandard-csv | pass -->
```toml
[[models]]
path = "data/velocity-table-nonstandard.csv"
columns = { stlo = "longitude", stla = "latitude", z = "depth", phv = "vs" }
units = { depth = "km", vs = "km/s" }
representation = "absolute"
crs = "EPSG:4326"
depth_positive = "down"
```

With a headerless table use an ordered list instead: `columns = ["longitude", "latitude", "depth", "vs"]`; use `"ignore"` to skip a field. A missing mapping or an ambiguous header fails with a diagnostic; it is not silently mapped.

### 2.5 Multiple models and a station layer

Model and layer `id`/`name` may be omitted. IDs use the file stem, with a deterministic path hash when two stems collide. File order selects the first loadable model for auto-view. A supplied `[[layers]]` array replaces the seven default map layers listed in §5.1.

<!-- ai-example: multi-model-layer | pass -->
```toml
[[models]]
path = "data/self-described-vs.nc"

[[models]]
path = "data/phase-period.nc"

[[layers]]
type = "station"
path = "data/stations.csv"
```

A station layer needs at least `type = "station"` and a `path`; its ID is derived deterministically (for example `station-stations`). Other layer types are `topography`, `coastline`, `land`, `ocean`, `lake`, `boundary`, `fault`, and `earthquake`. Any supplied `[[layers]]` array replaces **all seven** default map layers listed in §5.1.

### 2.6 Multiple slice files — period is explicit metadata

Each file in `files` is one level. Declare `period` (or `depth`) explicitly; `f010` is **not** 10 s. Do not mix depth and period entries, and do not duplicate a level. A missing unit for the file-level level also fails.

<!-- ai-example: multi-period-files | pass -->
```toml
[[models]]
files = [
  { path = "data/period-10.nc", period = 10.0 },
  { path = "data/period-20.nc", period = 20.0 },
]
units = { period = "s", vs = "km/s" }
representation = "absolute"
```

## 3. What you may omit

**Metadata-strict vs legacy-complete.** A document containing models follows the metadata-strict rules unless it is **legacy-complete**: it explicitly has `version = 1`, a `[view]` table, and `map.region`. Legacy-complete documents retain the original v1 schema defaults for omitted fields, so old full-form TOMLs stay compatible. This mode decision never looks at model `id` or `name`: adding those to a minimal or partial document cannot disable the units, CRS, depth-sign or representation checks. Omitting any of the three legacy-complete elements keeps metadata-strict validation.

| Field | Effective rule |
|---|---|
| `version` | If absent, v1 is assumed. An explicit unknown version is rejected. Saves write `version = 1`. |
| `project.name` | Defaults to the TOML filename stem; an unsaved in-memory project is `Untitled`. Explicit names win. |
| `model.id` / `model.name` | A missing ID comes from the file stem. If stems collide, a stable 8-hex path hash is appended. Missing name uses the stem. After a save, IDs are written and remain fixed when a path is later edited. Duplicate identical paths are diagnosed. |
| `layer.id` | Derived from type plus file stem when available, otherwise the type; collisions use a stable path hash. |
| `format` | For minimal blocks: `.nc/.nc4/.cdf`→`netcdf`, `.grd`→`gmt_grd`, `.csv/.tsv/.txt/.dat/.xyz/.asc`→`table`; NetCDF magic or readable delimited text can also establish it. Unknown cases require explicit `format`. |
| `header`, `delimiter` | If omitted, inspected from real rows (whitespace, comma, tab, semicolon), including legacy/full models that omit them. Inconsistent rows require explicit values. |
| `columns` | A header using only the standard names (`longitude/lon/long`, `latitude/lat`, `depth/dep`, `period/per`, plus variable names such as `vs`) is auto-mapped. `x/y/z/stlo/stla` are not accepted as proof; declare the existing `columns` mapping. |
| `view` (entire table absent) | Auto-selects the first **loadable** model in file order, its first variable, and a valid native level (the lower middle for even counts). Mode is the variable's known representation; unknown representation stays raw with a warning. No interpolation is used. |
| `[view]` present, even if empty/cleared | No auto-selection. This is how an explicit “no model selected” state is preserved after save/reopen. |
| `map.region` | If omitted, from the selected/first loadable model's finite coordinate branch: integer floor/ceil plus at least 1° and `ceil(5% of span)` padding; dateline branches use continuous longitudes (for example 177…183). Once explicit/saved it is project state and is not overwritten by switching models. An empty project keeps the old `[107, 117, 30, 40]` default. |
| plotting defaults | All omitted `colormap`, `interpolation`, `smoothing`, `mask`, `style`, `layout`, `export`, and `section_color_scale` settings use the packaged v1 defaults shown below (`RdBu`, linear, Publication Style, PDF/300 dpi, etc.). There is no second defaults system. |
| `representation` | Never guessed. NetCDF variable/global `representation` attributes may establish `absolute` or `relative`. A unit-complete unknown scalar may stay `unknown` and be displayed without conversion. Velocity-like or relative-unit variables need a declaration in minimal mode. |
| `units` for NetCDF | Units come from explicit TOML or file attributes. CF angle units (`degrees_east`/`degrees_north`) are accepted as degree metadata; depth/period/variable units remain explicit facts. Missing units are errors. |
| `crs`, `depth_positive` (minimal NetCDF) | From an explicit TOML value or file metadata: a dataset `crs` (also `CRS`, `coordinate_reference_system`, `crs_wkt`) and a depth coordinate `positive`/`depth_datum`. If absent, the model is unresolved rather than silently given the old defaults. |
| `reference` | Omitted means no reference conversion. If a reference policy exists, its existing auto region order is: station convex hull when a station set is supplied, then native `valid_mask`, then the model domain. The display mask never defines reference speed. |
| `mask.method = "auto"` | Existing order: native `valid_mask`, then a supplied station set/hull, else the full valid model domain. `mask.stations` is a station-layer ID. If `mask.method="station_hull"` and `mask.stations` is omitted while exactly one station layer exists, that layer is bound; with several station layers you must name the layer. |

Explicit valid TOML wins over general plotting defaults. A file metadata statement cannot simply be contradicted by a minimal shorthand: for minimal models, conflicting explicit units, representation, CRS, depth sign and metadata produce an error. Equivalent unit spellings are accepted.

## 4. Scientific information that must not be invented

Your data read must distinguish these; do not infer them from `std` ranges, method names, filenames, or a column called `z`:

- Coordinate meaning and CRS. CF `standard_name`/`axis` on 1-D longitude/latitude/depth/period coordinates, plus units, can establish meanings; otherwise use `axis_map`. A NetCDF CRS must be in the dataset's metadata or explicit TOML. For tables, set `crs`.
- Depth/period/frequency meaning and units, and depth sign (`depth_positive = "down"|"up"`). Depth datum is needed where an operation depends on it, not for an ordinary map.
- Variable units and whether values are `absolute`, `relative`, or genuinely `unknown`. A unit such as `%` is relative-unit, not automatically an absolute percentage; a misfit is not a speed. Unknown-unit scalars remain raw scalar data; do not convert them to an anomaly.
- Level values in multi-file models (`period = 10.0` etc.), valid ranges/missing markers, and any reference model binding. Do not derive 10 s from `f010`.
- For Moho partition, both the velocity/depth model and Moho model must have matching non-placeholder `depth_datum`; the existing `split_moho` operation raises an explicit `section_moho_depth_datum_required` or mismatch error instead of guessing.

If a field is only needed for an optional operation (for example datum for `split_moho`), a normal map can still be valid without it; only the dependent operation is blocked. If a required field is missing, return a specific model/variable/field diagnostic: try the import/fix flow or ask the user, do not silently default it.

## 5. Field reference (actual schema)

- `version`: integer, only `1`; default `1`.
- `project.name`: nonempty string, max 200; default file stem/`Untitled`.
- `map.region`: `[west, east, south, north]` degrees, west<east, span≤360, latitude −89.9…89.9. `projection`: `mercator|plate_carree|lambert_conformal|orthographic` (default `mercator`). Optional `central_longitude`, `central_latitude`, `standard_parallels`.
- `view.type`: `map|section|split`; `view.model`/`view.parameter` together; `view.depth` and `view.period` are mutually exclusive (period >0); `view.mode`: `absolute|relative`. Omitting the whole `[view]` table enables auto-init; explicitly supplying it disables it. `view.depth`/`view.period` are numeric in displayed internal km/s; do not put `view.mode="relative"` for an absolute variable without a reference.
- `models`: array of tables, each exactly one of `path` (single file) or `files` (nonempty list of `{path, period?, depth?}`). `files` cannot mix period/depth or repeat levels. `format`: `table|netcdf|gmt_grd` (default `table` when unspecified in a legacy/full model); `header` bool, `delimiter` string (`whitespace`, `comma`, `tab`, or one character), `columns` mapping or ordered list, `comment`, `missing_values`.
-  Model science fields: `crs` (valid CRS string, default `EPSG:4326` in the legacy schema; minimal mode needs evidence), `units` map (e.g. `{depth="km", vs="km/s"}`), `representation`: `absolute|relative|unknown`, `depth_positive`: `down|up`, `depth_datum` string (default `unspecified`), `quantity`, `reference`, `variables` per-variable overrides, `axis_map` (`longitude|latitude|depth|period`→source), `variable_map` (`canonical`→source), `topology`: `auto|grid|scatter`.
- `reference`: `method`: `horizontal_mean|explicit`; `region`: `auto|model|valid_mask|station_hull|map_region`; `weighting`: `area_weighted|arithmetic`; `stations` layer ID. Explicit reference accepts exactly one of `value`, `values`, `path`, or embedded `variable`, with optional `units`/`level_units` where applicable.
- `colormap`: default `name="RdBu"`, `range_mode="auto"`, `scope="current_slice"`, `symmetric="auto"`, `reverse=false`; allowed `range_mode`: `auto|fixed|minmax|percentile`, `scope`: `current_slice|model`, `colorbar_position`: `right|left|top|bottom`, `extend`: `neither|min|max|both`. `range` requires `range_mode="fixed"`; `center`, `percentile`, `ticks`, `show_colorbar`, `colorbar_label`, `cpt_path`/`cpt_id` are optional. Use the workbench CPT import rather than inventing a CPT path.
- `interpolation.method`: `linear|nearest|none` (default `linear`), `spacing`: `auto` or positive degrees, `extrapolate=false` only in v1.
- `mask.method`: `auto|full|station_hull|valid_mask|polygon`; `stations` is a station layer ID. Explicit `station_hull` with omitted `stations` binds the sole station layer; multiple layers require the name. `polygon` is at least three `[longitude, latitude]` vertices. `smoothing.enabled` is false.
- `style`, `layout`, `export`: generated defaults are in the snapshot below. `layout.width_cm` is ge=8..45; `width_unit` `cm|inch`; `export.format` `pdf|png|svg`, `export.dpi` 72..1200 (default 300). `export.directory` defaults to `figures`.
- `layers`: each has `type`: `topography|coastline|land|ocean|lake|boundary|earthquake|fault|station`; `id` auto if omitted in minimal blocks; `visible` default true. A station/fault/earthquake layer needs `path`. The map layers and their offline defaults are specified in §5.1. Station layer header/delimiter/columns are as in the model table.

### 5.1 Geographic layers and offline data (v0.1.0)

**No geography TOML is required.** A new project has seven defaults, all with `source="auto"` and `resolution="50m"` where applicable: `ocean` (id `ocean`), `land` (id `land`), `lake` (id `lake`) and `coastline` (id `coastline`) are visible; `boundary_country` and `boundary_admin1` are hidden and use `type="boundary"` with `admin_level="country"` / `"admin1"`; `topography` is hidden. Your own `[[layers]]` array replaces this default list. To keep the map while adding a station, copy the seven defaults you want rather than assuming they are merged in.

The wheel bundles Natural Earth 1:50m coastline, land, ocean, lakes, country boundary lines and admin-1 boundary lines in EPSG:4326. They work with no network. That data is public domain (`natural_earth_public_domain`), attribution “Made with Natural Earth.”; provenance, per-file Natural Earth version and SHA-256 are in `geo/data/builtin_manifest.json` and in the Providers response `bundled` list. 1:10m is **not** bundled: set a vector layer's `resolution="10m"` and use Inspector → 地图 → 地理图层 → 下载 1:10m. A validated download lives in the shared user cache, not in the project.

Geography layer fields:
- `land|ocean|lake`: `source` (`auto|builtin|cache|file`), `path`, `provider`, `resolution` (`50m|10m`, default `50m`), `color`, `alpha`. `auto` prefers the bundled 50m asset; `builtin` never uses the cache/file; `cache` uses only a validated download; `file` uses your local file (GeoJSON or zipped shapefile supported by the shapefile reader). `lake` also has `edgecolor` (default `#808080`), `linewidth` (default 0.30 pt) and `linestyle` (`solid` by default) for its shoreline; its fill `color` stays `#9ecae1`.
- `coastline`: the same source/resolution values plus `color` (default `#454545`), `linewidth` (default 0.50 pt), `linestyle` (`solid|dashed|dotted`, default `solid`), `alpha`. `boundary` adds `admin_level`, `color`, `linewidth`, `linestyle`; omitted styles are level-aware: country `#777777` / 0.35 pt / dashed, admin1 `#999999` / 0.25 pt / dashed. Boundaries default hidden; they never enable themselves.
- `topography`: `source` (`auto|cache|file`), `path`, `provider`, `colormap` (default light-gray `Greys`), `reverse`, `alpha`, `hillshade=true`. Omitted `provider` selects **NOAA ETOPO 2022 60 arc-second** (`etopo_2022_surface_60s`, recommended). `etopo_2022_surface_15s` remains explicit-only. A visible `topography` layer with `source="auto"` queues a background regional ETOPO 2022 subset when it is enabled, at startup after reload/open, or when `map.region` changes to a region without valid cache; matching cached regions are reused and style edits do not refetch. Failed unchanged requests are retried explicitly via 获取当前区域地形. No global high-resolution file is downloaded by default. The subset is a real NOAA PIFSC ERDDAP `ETOPO_2022_v1_60s`/`15s` NetCDF response, validated and stored under `SEISCANVAS_CACHE_DIR` (or the platform user cache) by provider, dataset version and requested region. Style changes reuse it. On an offline/timeout/invalid response the preview still draws the base map and reports the failure, with a UI retry action.
- `fault`: line data (DAT/GeoJSON/SHP); `color` defaults to black `#000000`, `linewidth` 0.85 pt, `linestyle` solid, `halo=false`, `alpha` 1.0. Setting `halo=true` draws a thin white under-stroke 0.6 pt wider than the fault line (default off); it improves readability over dark anomalies without changing coast/boundary layers. Faults render above the velocity field and above coast/boundary lines (default z-order 25 vs 18/20). All `linewidth` fields are Matplotlib points, independent of DPI; explicit values in old TOML files always win and are never silently migrated. In the UI, changing `admin_level` retargets only untouched style fields.

`map.region` is the requested region. Cache keys use its `[west, east, south, north]` values; a missing valid entry for a newly requested region triggers one auto fetch, while the same region is reused; a request >60° wide is split into ≤60°×60° ERDDAP tiles for the 60s default. All layer style fields above are optional and explicit values win. Do not replace a `source` with `cache`/`builtin`/`file` unintentionally. Custom local GeoTIFF/NetCDF terrain keeps `source="file"` and `path`; custom fault/station/earthquake layers are unchanged.


**Colorbar numeric inputs (UI only).** The min/max/center number fields use an adaptive arrow/spinner step from the displayed variable's quantity, unit, representation and current color range: absolute velocity 0.1 km/s (100 m/s), relative velocity anomaly 0.1 percentage points, velocity uncertainty 0.01 km/s (10 m/s), misfit 10 m/s, and generic 1‑2‑5 suggestions for other variables. The step is a hint, not a quantizer: typed finite values keep their exact precision. Colorbar `range` and `ticks` remain independent; do not infer one from the other. Uniform sections and both upper/lower split color scales share the same rule (a `misfit` expressed in km/s uses 0.01 km/s; in m/s, 10 m/s).
- `section`: `start`/`end` are `[longitude, latitude]` pairs, optional `depth_range=[low, high]`, `samples` default 201 (2..10001), `sampling="geodesic_equidistant"`, `aspect="auto"` or positive. Section/split views require a section table; only depth models can show a section.
- `section_color_scale.mode`: `uniform|split_depth|split_moho`; `split_depth` requires `boundary_depth`, `split_moho` requires a real loaded `moho_model` and `moho_variable`; upper/lower bands are independent `colormap` tables.
- `section_color_scale.upper.colorbar_position` / `.lower.colorbar_position`: split-band colorbar positions. In split sections `right` (default) and `left` put the two visible bars side by side vertically; `top` and `bottom` put them in one horizontal row centred above/below the section (upper left, lower right; a single visible band uses the whole row). The Inspector's `双色条位置` sets both bands; it is visible but disabled under `uniform` until a split mode is chosen. In the dedicated `剖面` view, split mode hides the map-only top-level `色标方案`/`数值范围`/`色条` groups; in split mode the top-level `colormap.colorbar_position` remains the map setting (shown again in `地图`/`分屏`).

## 6. Saving, migration and reproducibility

- Opening or validating a minimal TOML **never rewrites it**. Auto-resolution is an in-memory effective configuration.
- The workbench's explicit Save or Save As writes the current effective configuration atomically: resolved `version`, `project.name`, `view` (model, variable, native depth/period, mode), effective `map.region`, explicit science fields such as units/representation/crs/IDs, and full display settings. It is a reproducible complete TOML, not a pointer to “auto”. No large data arrays or pure browser panel preferences are embedded.
- Omitted `units`/`representation`/`crs`/`depth_positive` are resolved from trusted file metadata or explicit declarations before the save. Saving is refused while an unresolved model error exists, so a missing scientific declaration cannot be silently converted to an old default.
- Saving to another directory rebases relative model/layer/reference/CPT paths; stable model/layer IDs and content-addressed CPT references survive Save As. Keep custom CPT files with the project, or use the workbench import to copy them into the project store.
- After Save, reopening the complete TOML follows explicit settings and produces the same effective view and scientific drawing; it does not run auto-init again. The tests compare image bytes after explicit save/reopen.

## 7. Error patterns to expect (and what to fix)

The following blocks are intentionally invalid; they are the guide checker's negative examples. The final text in each marker is the diagnostic fragment to look for.

A table with a missing scientific declaration:

<!-- ai-example: missing-units | fail | units.depth is required -->
```toml
[[models]]
path = "data/velocity-table.csv"
representation = "absolute"
crs = "EPSG:4326"
depth_positive = "down"
```

A table without a confirmed CRS (do not assume one from the header):

<!-- ai-example: missing-crs | fail | crs is not declared -->
```toml
[[models]]
path = "data/velocity-table.csv"
units = { depth = "km", vs = "km/s" }
representation = "absolute"
depth_positive = "down"
```

Non-standard coordinate headers without an explicit mapping:

<!-- ai-example: ambiguous-columns | fail | non-standard coordinate columns -->
```toml
[[models]]
path = "data/velocity-table-nonstandard.csv"
units = { depth = "km", vs = "km/s" }
representation = "absolute"
crs = "EPSG:4326"
depth_positive = "down"
```

An explicit representation that contradicts the file's metadata:

<!-- ai-example: representation-conflict | fail | conflicts with NetCDF attribute -->
```toml
[[models]]
path = "data/self-described-vs.nc"
representation = "relative"
```

A depth table without a confirmed sign:

<!-- ai-example: missing-depth-positive | fail | depth_positive is not declared -->
```toml
[[models]]
path = "data/velocity-table.csv"
units = { depth = "km", vs = "km/s" }
representation = "absolute"
crs = "EPSG:4326"
```

A velocity-like variable without absolute/relative representation:

<!-- ai-example: missing-representation | fail | representation is not declared -->
```toml
[[models]]
path = "data/velocity-table.csv"
units = { depth = "km", vs = "km/s" }
crs = "EPSG:4326"
depth_positive = "down"
```

A misspelled/unknown field (minimal shorthand never disables strict keys):

<!-- ai-example: unknown-field | fail | formt -->
```toml
[[models]]
path = "data/self-described-vs.nc"
formt = "netcdf"
```

A multi-file model whose file-level period is not declared:

<!-- ai-example: undeclared-file-period | fail | no depth/period axis and no file-level level metadata -->
```toml
[[models]]
files = [{ path = "data/period-10.nc" }]
units = { period = "s", vs = "km/s" }
representation = "absolute"
```


- `crs is not declared` or `depth_positive is not declared`: add the confirmed declaration, or put trusted metadata in the file. Do not guess from `lon/lat` names or `z`.
- `units.<name> is required` / `NetCDF variable ... has no units`: add a units attribute for that variable/axis, or a TOML `units` entry.
- `non-standard coordinate columns [...] are not auto-mapped`: the header contains `x/y/z/stlo/stla`-style names. Add an existing `columns = { source = "longitude", ... }` mapping after confirmation.
- `representation ... conflicts ...` / `... is not declared for velocity-like variable`: confirm absolute versus relative; match file and TOML; do not choose relative merely because the UI offers it.
- `split_moho requires ... matching depth_datum`: declare a non-placeholder matching datum on both depth-bearing models; an ordinary depth map is still allowed without one.
- `duplicate model path`: the same file is listed twice; remove the duplicate or give distinct roles/paths. Same-basename files in different folders already get distinct deterministic IDs, not this error.
- Unknown TOML keys remain errors. Illegal enum values, malformed CRS, missing files, corrupted data, both `depth` and `period`, duplicate periods and `interpolation.extrapolate=true` remain validation errors.

What the program actually does when a valid self-described object is left to defaults: it selects the first variable in file order (for example `vs`), not a scientifically “preferred” velocity; it chooses the lower median native level; a map is `view.type="map"`; display and export values come from the same renderer path. You can switch model/variable/level and inspect the resulting preview before saving.

For an AI without a SeisCanvas installation: read headers/NetCDF attributes/dimensions and check TOML syntax locally; you may point out missing declarations and ask the user, but say clearly that actual CLI validation was not executed.

## 8. Copyable standard prompt

```text
Read SeisCanvas's docs/ai/CONFIGURATION.md and inspect the actual scientific data files I provide. Generate the shortest directly validatable TOML project configuration you can. Prefer model/layer paths only and use embedded file metadata and program defaults; add column mappings, units, depth datum, physical meaning, or display settings only when necessary. Do not copy irrelevant default parameters, modify raw data, or invent scientific information, fields or file paths. If a declaration affecting scientific correctness is missing, ask me first. When finished, run seiscanvas validate if the environment is available and provide the TOML, validation result, and startup command; explicitly state any validation you did not run.
```

## 9. Generated schema snapshot (do not edit by hand)

<!-- BEGIN GENERATED SCHEMA SNAPSHOT -->
```json
{
  "default_project": {
    "colormap": {
      "colorbar_position": "right",
      "extend": "neither",
      "name": "RdBu",
      "percentile": [
        2.0,
        98.0
      ],
      "range_mode": "auto",
      "reverse": false,
      "scope": "current_slice",
      "show_colorbar": true,
      "symmetric": "auto"
    },
    "export": {
      "directory": "figures",
      "dpi": 300,
      "format": "pdf"
    },
    "interpolation": {
      "extrapolate": false,
      "method": "linear",
      "spacing": "auto"
    },
    "layers": [
      {
        "alpha": 1.0,
        "color": "#d7e9f7",
        "id": "ocean",
        "resolution": "50m",
        "source": "auto",
        "type": "ocean",
        "visible": true
      },
      {
        "alpha": 1.0,
        "color": "#e7e5e4",
        "id": "land",
        "resolution": "50m",
        "source": "auto",
        "type": "land",
        "visible": true
      },
      {
        "alpha": 1.0,
        "color": "#9ecae1",
        "edgecolor": "#808080",
        "id": "lake",
        "linestyle": "solid",
        "linewidth": 0.3,
        "resolution": "50m",
        "source": "auto",
        "type": "lake",
        "visible": true
      },
      {
        "alpha": 1.0,
        "color": "#454545",
        "id": "coastline",
        "linestyle": "solid",
        "linewidth": 0.5,
        "resolution": "50m",
        "source": "auto",
        "type": "coastline",
        "visible": true
      },
      {
        "admin_level": "country",
        "alpha": 1.0,
        "color": "#777777",
        "id": "boundary_country",
        "linestyle": "dashed",
        "linewidth": 0.35,
        "name": "国界",
        "resolution": "50m",
        "source": "auto",
        "type": "boundary",
        "visible": false
      },
      {
        "admin_level": "admin1",
        "alpha": 1.0,
        "color": "#999999",
        "id": "boundary_admin1",
        "linestyle": "dashed",
        "linewidth": 0.25,
        "name": "行政区划",
        "resolution": "50m",
        "source": "auto",
        "type": "boundary",
        "visible": false
      },
      {
        "alpha": 1.0,
        "colormap": "Greys",
        "hillshade": true,
        "id": "topography",
        "reverse": false,
        "source": "auto",
        "type": "topography",
        "visible": false
      }
    ],
    "layout": {
      "aspect": "auto",
      "width_cm": 18.0,
      "width_unit": "cm"
    },
    "map": {
      "projection": "mercator",
      "region": [
        107.0,
        117.0,
        30.0,
        40.0
      ]
    },
    "mask": {
      "method": "auto"
    },
    "models": [],
    "project": {
      "name": "Untitled"
    },
    "section_color_scale": {
      "boundary_color": "#111827",
      "boundary_linestyle": "dashed",
      "boundary_linewidth": 0.8,
      "boundary_visible": true,
      "lower": {
        "colorbar_position": "right",
        "extend": "neither",
        "name": "RdBu",
        "percentile": [
          2.0,
          98.0
        ],
        "range_mode": "auto",
        "reverse": false,
        "scope": "current_slice",
        "show_colorbar": true,
        "symmetric": "auto"
      },
      "mode": "uniform",
      "upper": {
        "colorbar_position": "right",
        "extend": "neither",
        "name": "RdBu",
        "percentile": [
          2.0,
          98.0
        ],
        "range_mode": "auto",
        "reverse": false,
        "scope": "current_slice",
        "show_colorbar": true,
        "symmetric": "auto"
      }
    },
    "smoothing": {
      "enabled": false
    },
    "style": {
      "annotation_size": 8.0,
      "axis_label_pad": 5.0,
      "axis_label_size": 9.0,
      "axis_line_width": 0.8,
      "background": "white",
      "colorbar_gap_cm": 0.5,
      "colorbar_label_pad": 5.0,
      "colorbar_label_size": 9.0,
      "colorbar_length_ratio": 0.78,
      "colorbar_outline_width": 0.5,
      "colorbar_tick_size": 8.0,
      "colorbar_width_cm": 0.43,
      "font_family": "Helvetica",
      "font_size": 9.0,
      "grid_alpha": 0.62,
      "grid_line_width": 0.45,
      "major_tick_length": 3.0,
      "major_tick_width": 0.6,
      "minor_tick_length": 1.6,
      "minor_tick_width": 0.35,
      "section_line_width": 1.0,
      "section_marker_size": 15.0,
      "show_minor_ticks": true,
      "tick_label_pad": 3.0,
      "tick_label_size": 8.0,
      "tick_target": 5,
      "title_pad": 5.0,
      "title_size": 10.0
    },
    "version": 1,
    "view": {
      "type": "map"
    }
  },
  "literal_choices": {
    "colormap.colorbar_position": [
      "right",
      "left",
      "top",
      "bottom"
    ],
    "colormap.extend": [
      "neither",
      "min",
      "max",
      "both"
    ],
    "colormap.range_mode": [
      "auto",
      "fixed",
      "minmax",
      "percentile"
    ],
    "colormap.scope": [
      "current_slice",
      "model"
    ],
    "export.format": [
      "pdf",
      "png",
      "svg"
    ],
    "interpolation.method": [
      "linear",
      "nearest",
      "none"
    ],
    "layer.type": [
      "coastline",
      "earthquake",
      "fault",
      "station",
      "topography"
    ],
    "layout.width_unit": [
      "cm",
      "inch"
    ],
    "map.projection": [
      "mercator",
      "plate_carree",
      "lambert_conformal",
      "orthographic"
    ],
    "mask.method": [
      "auto",
      "full",
      "station_hull",
      "valid_mask",
      "polygon"
    ],
    "model.depth_positive": [
      "down",
      "up"
    ],
    "model.format": [
      "table",
      "netcdf",
      "gmt_grd"
    ],
    "model.representation": [
      "absolute",
      "relative",
      "unknown"
    ],
    "model.topology": [
      "auto",
      "grid",
      "scatter"
    ],
    "reference.method": [
      "horizontal_mean",
      "explicit"
    ],
    "reference.region": [
      "auto",
      "model",
      "valid_mask",
      "station_hull",
      "map_region"
    ],
    "reference.weighting": [
      "area_weighted",
      "arithmetic"
    ],
    "section.sampling": [
      "geodesic_equidistant"
    ],
    "section_color_scale.mode": [
      "uniform",
      "split_depth",
      "split_moho"
    ],
    "view.mode": [
      "absolute",
      "relative"
    ],
    "view.type": [
      "map",
      "section",
      "split"
    ]
  },
  "model_defaults_after_required_path_id_name": {
    "axis_map": {},
    "columns": null,
    "comment": "#",
    "crs": "EPSG:4326",
    "delimiter": "whitespace",
    "depth_datum": "unspecified",
    "depth_positive": "down",
    "format": "table",
    "header": false,
    "missing_values": [
      "",
      "nan",
      "NaN",
      "NA",
      "N/A",
      "null"
    ],
    "quantity": null,
    "reference": null,
    "representation": "unknown",
    "topology": "auto",
    "units": {},
    "variable_map": {},
    "variables": {}
  },
  "model_file_defaults": {
    "depth": null,
    "path": "data/slice.nc",
    "period": null
  },
  "note": "Generated from the installed v1 Pydantic schema and default project. Do not edit by hand.",
  "reference_defaults": {
    "method": "horizontal_mean",
    "region": "auto",
    "weighting": "area_weighted"
  },
  "schema_version": 1,
  "section_defaults_example_endpoints": {
    "aspect": "auto",
    "depth_range": null,
    "end": [
      1.0,
      0.0
    ],
    "samples": 201,
    "sampling": "geodesic_equidistant",
    "start": [
      0.0,
      0.0
    ]
  }
}
```
<!-- END GENERATED SCHEMA SNAPSHOT -->
