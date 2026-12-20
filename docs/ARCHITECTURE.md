# SeisCanvas architecture (v0.1.0)

This document describes the implementation that exists in this checkout. The
scientific requirements and defaults live in the frozen
[design specification](design/SeisCanvas-v0.1.0-Design.md), whose SHA-256 is
`90982969ed95ff5f36624f94f2d0c95df25394ab3c4dfc89c54cd1bd643c244b`.
When this explanation and a test disagree, the test and the actual code are the
evidence; update this document rather than silently editing the baseline.

## Shape of the system

SeisCanvas is a **local modular monolith**, not a service cluster:

```text
Browser: React + TypeScript + Vite bundle (no CDN, no telemetry)
  │ HTTP JSON + image bytes, same origin 127.0.0.1
FastAPI / Uvicorn (loopback only)
  │ ProjectState: config, loaded scientific data, revision
  │ RenderStore: bounded preview/section PNG records
  ├─ Core: xarray/NumPy/SciPy/pyproj/Shapely
  │    slice · interpolate · mask · reference · section
  ├─ IO: table / NetCDF / station adapters
  ├─ Render: Matplotlib + Cartopy + cmap/CPT → Figure → Agg/PDF/SVG
  └─ Geo: provider definition → validated cache → terrain/coastline readers
Local files: seiscanvas.toml, user model data, figures/, uploads/, platform cache
```

Everything is one Python process on one machine. The frontend never computes
scientific values, draws a map itself, or bundles a second renderer. It sends
a validated `ProjectConfig` and displays the PNGs and metadata returned by the
server.

## Modules

| Area | Main files | Responsibility |
|---|---|---|
| CLI | [`src/seiscanvas/cli.py`](../src/seiscanvas/cli.py), `cli_ui.py` | `--version`, `init`, `validate`, `web`; English Rich status; loopback bind/port errors; browser opening; safe single-key terminal controls |
| Core model | [`core/model.py`](../src/seiscanvas/core/model.py), `coordinates.py`, `units.py` | Unified `SeismicModel`, canonical axes/units, provenance and masks |
| Core science | `core/slicing.py`, `core/interpolation.py`, `core/masking.py`, `core/reference.py`, `core/sections.py`, `core/stations.py` | Slices, non-extrapolating sample methods, masks, reference velocities, geodesic sections |
| IO | [`io/registry.py`](../src/seiscanvas/io/registry.py), `io/tables.py`, `io/netcdf.py`, `io/stations.py`, `io/build.py`, `io/reference_sources.py`, [`io/inspect.py`](../src/seiscanvas/io/inspect.py) | Data loading/builds, schema-to-data validation, external/embedded reference profiles, preview inspection for the wizard |
| Project | [`project/schema.py`](../src/seiscanvas/project/schema.py), `project/config.py`, [`project/minimal.py`](../src/seiscanvas/project/minimal.py), `project/defaults.toml` | Strict Pydantic schema, TOML load, path-first metadata resolution, default project, atomic save, relative-path rebasing |
| Render | [`render/engine.py`](../src/seiscanvas/render/engine.py), `models.py`, `projection.py`, `geometry.py`, `colormaps.py`, `preview.py` | Prepared data, map/section figure builders, projection transforms, color scales/CPT, preview metadata, export bytes |
| Geography | [`geo/providers.py`](../src/seiscanvas/geo/providers.py), `cache.py`, `downloads.py`, `builtin.py`, `readers.py`, `resources.py`, `data/` | Provider catalog, bundled Natural Earth 1:50m, HTTPS/SHA validation, atomic regional cache manifests, background jobs, local readers, resource resolution |
| Server | [`server/app.py`](../src/seiscanvas/server/app.py), `state.py`, `queries.py`, `schemas.py`, `errors.py` | HTTP routes, project revision state and `/api/project/revision` watcher, bounded render store, query evaluation, structured errors |
| Frontend | [`frontend/src/`](../frontend/src) | Zustand workbench state, API client, map/section views, Inspector, import dialogs, CSS themes |
| Built UI | `src/seiscanvas/web/dist/` | Committed production bundle included in the wheel and source distribution |
| Scripts | [`scripts/benchmark_stage4.py`](../scripts/benchmark_stage4.py), `verify_geo_providers.py` | Repeatable local performance record; opt-in provider network smoke check |

## CLI terminal interaction

- `cli.py` validates the project and binds/creates the Uvicorn server exactly as
  before, then runs the actual server on a worker thread. It waits for
  `server.started` before printing a compact Rich summary: `SeisCanvas 0.1.0`,
  `Config` (path or explicit in-memory mode), `Models`, `URL`, and
  `Status running`. Uvicorn's redundant startup/access lines are disabled;
  warnings/errors still reach the terminal. Every CLI message/help/warning/error
  is English; browser and document localization is unchanged.
- `cli_ui.py` is a tiny presentation layer (Rich colours for `Success`,
  `Warning`, `Error`; no border-heavy panels or full-screen TUI). A spinner is
  shown only during an interactive startup wait. Interactive means both stdin
  and stdout are TTYs and `TERM != dumb`; piped/CI/noninteractive sessions get
  plain status and never start the key reader or spinner.
- In an interactive terminal `TerminalKeyReader` uses POSIX `termios` cbreak +
  `select` or Windows `msvcrt` and restores terminal state in `__exit__`.
  `q` sets `should_exit` for a graceful Uvicorn shutdown, `o` calls the default
  browser (even when automatic `--no-browser` is set), `h` prints the shortcut
  table, and `r` calls `ProjectState.open_project` on the current source path.
  Ctrl+C remains the fallback in both modes. The server thread does not install
  signal handlers; the main thread catches Ctrl+C, sets `should_exit`, and
  joins. No public-host option or server request path changed.
- Reload happens before any state assignment: invalid TOML, invalid data or a
  missing model leaves the loaded config/data/revision untouched. On success
  `open_project` bumps revision and a separate explicit `reload_generation`,
  and clears caches. Idle visible browser tabs poll
  `GET /api/project/revision` every 2 seconds (and on visibility change) and
  call the existing store `load()` only when `reload_generation` differs.
  Ordinary render/resource revision bumps (for example a finished geographic
  download or a successful Save) instead call `refreshPreview()`: it refreshes
  only the server project metadata and preview records, preserves the config
  draft/history exactly, and clears selection/query state. This keeps the
  render id accepted by `/api/query` synchronized with the current revision
  without loading over unsaved edits. Save waits for that refresh before
  clearing `saving`, and the in-flight apply/save guards remain. No WebSocket or
  TUI framework is added.

## From config to preview

1. `ProjectConfig` (`project/schema.py`) is the single serializable PlotSpec.
   It contains map region/projection, view selection, colormap, interpolation,
   mask, style/layout/export settings, layers, models and optional section.
   Unknown fields are rejected and invalid combinations are prevented by
   Pydantic validators.
   `project/minimal.py` resolves omitted initial fields before this model is
   validated. It never adds a second schema: file-stem IDs/names, format, safe
   table layouts, and explicitly declared NetCDF scientific attributes fill
   only proven omissions; an omitted whole `[view]` (but not a present empty
   `[view]`) selects the first loadable model/variable/native median level and
   an omitted region is fitted from the model's continuous longitude branch.
   Metadata-strict rules apply to all model-bearing documents except
   legacy-complete documents (explicit version + view + map.region), which keep
   original schema defaults. This switch never uses model id/name. Missing
   required scientific metadata is retained as a per-model unresolved error;
   CLI validation is strict, Web keeps other loadable models and shows warnings,
   and saving is blocked until it is resolved. See [ADR-0012](adr/ADR-0012-minimal-configuration.md)
   and the [AI configuration guide](ai/CONFIGURATION.md).
2. `ProjectState` holds the current config, loaded data, revision and a data
   signature. `update_config()` only reloads represented model/station data if
   that signature changes; otherwise it reuses the loaded data, validates and
   bumps `revision`. A failed validation leaves the old state intact. The
   signature includes all model/reference/layer source-file size and `mtime_ns`;
   `render_map`/`render_section`/`export_file` re-check it before cache reuse and
   reload validated data when a file changed, even without a config edit. Map
   preparation LRU and the last-section render cache are process-local, and
   `clear_caches()` drops both. Section-only settings are excluded from the map
   preparation key because they never alter map sampling.
3. `ProjectState.render_map()` dispatches to `render_model_map` (or the Stage 2
   coordinate-map path / the preserved Stage 0 legacy preview for the default
   empty Mercator case). `prepare_map_data()` applies the Stage 1 reference,
   level, interpolation and display-mask path and returns a `MapPreparation`.
   `build_model_map_figure()` renders it with Cartopy projection geometry and
   Matplotlib; `render_model_map()` saves the same figure to PNG bytes.
4. `render_section_view()` samples a geodesic section and calls the same
   display-mask path as a map before pcolormesh (the raw profile can be larger;
   `SectionInfo` exposes requested/used mask and raw/valid/masked sample counts).
   Split view is a frontend layout that displays both independently generated
   responses; the two images share the same config/revision. Map and section
   colorbar positions (`right` default, `left`/`top`/`bottom`) share the same
   layout helper. Split bands use their own `colorbar_position`: left/right
   place the two visible bars vertically side by side, top/bottom place them
   in one horizontal row (centred, upper left then lower right). Horizontal
  split labels that collide at narrow widths wrap only the drawn text.
   In the dedicated section view with a split mode, the Inspector hides the
   map-only top-level colorbar groups (the split view keeps them for the map);
   `双色条位置` stays visible but disabled for the uniform single bar.
  External/embedded explicit reference sources are read through
   `io/reference_sources.py`; units and native levels must match.
   `section_color_scale.mode` can instead mask the same sampled values into
   independent upper/lower bands (fixed depth or sampled 2-D Moho surface).
   `SectionPreviewMetadata.section_color_scale` carries the band ranges, labels,
   boundary depths/counts and warnings; in split mode `metadata.color_scale` is
   null. Uniform mode/color value sets are unchanged. The schema, sampling,
   no-extrapolation, publication layout and cache decisions are recorded in
   [`ADR-0010`](adr/ADR-0010-dual-color-scale.md). Final Validation added
   geometry-based thinning of colliding tick labels at narrow map widths and a
   TextPath-measured minimum height for long split colorbar labels (no data or
   width change); see [`ADR-0011`](adr/ADR-0011-final-validation.md).
5. `RenderStore` keeps a small bounded LRU-like set of preview and section
   records (images + metadata + preparation). `/api/query` only accepts a
   render whose revision matches current state; older render ids return
   `409 stale_render`. Query values use the same prepared slice/mask/model, so
   provenance and value status agree with what was drawn. The frontend previews
   are refreshed on ordinary revision changes (including Save and resource
   arrival) while keeping config drafts intact, so mouse point queries continue
   to use the current render record after those state changes.
6. `render_export_bytes()` invokes the same figure builders at the requested
   DPI/format. Only the resolution differs; it is not a separate plotting path.
   A JSON sidecar stores provenance/version/reference/color metadata and the
   export result returns a SHA-256 + non-overwriting filename.

### Rendering and resources specifics

- Projection definitions are generated as PROJ strings and checked against
  Cartopy transforms; the map axes stay linear in projected metres, preserving
  the pixel → projected → lon/lat contract. Mercator's Stage 0 path remains
  EPSG:3395 + `+over`.
- `render/colormaps.py` derives available built-ins from the installed `cmap`
  registry and checks real swatches. CPT parsing supports RGB/HSV, continuous
  and discontinuous segments, background/foreground/missing colors, and a
  source-byte SHA. A historical whitelist name that cannot be verified (`seis`)
  is returned under `unresolved` and is never replaced by a similar colormap.
- Geography is read from validated wheel resources, local files or the
  validated shared cache during render. `geo/resources.py` classifies each
  resource as Built-in, Downloaded or Custom. Natural Earth 1:50m coastline,
  land, ocean, lakes and optional boundary lines are bundled and checksum/
  manifest checked; 1:10m providers are explicit downloads. The ETOPO default
  is the verified NOAA PIFSC ERDDAP 60 arc-second dataset, fetched in regional
  ≤60°×60° tiles for 60s and with the older 15″ limit preserved. `geo/downloads.py`
  runs provider work in daemon threads with progress, error/retryable state and
  shared provider/version/region cache reuse. Visible `source=auto` topography
  queues a missing provider/region fetch at startup, after open/reload, when
  enabled, or when `map.region` changes; demand is diffed by missing valid-cache
  keys so the same region, an active job, or a previously failed unchanged
  request is not re-submitted on unrelated edits. Rendering itself never starts
  a network request. Completion invalidates the state-derived preview cache once.
- Layer readers accept built-in/downloaded/local zipped shapefile or GeoJSON
  vector features, local NetCDF/GeoTIFF terrain, fault DAT/GeoJSON/SHP and
  station/earthquake tables. Polygon area layers keep holes and are placed
  below the opaque scientific pcolormesh; boundaries/coastlines sit above it,
  and masked/missing model cells leave terrain visible. Geographic line width
  values are Matplotlib points (DPI-independent). The default hierarchy is:
  lake shoreline `#808080` 0.30 pt solid; country `#777777` 0.35 pt dashed;
  admin1 `#999999` 0.25 pt dashed (both zorder 18); coastline `#454545` 0.50 pt
  solid (zorder 20); fault `#000000` 0.85 pt solid (zorder 25, above the speed
  field and all normal geographic lines). A fault may set `halo=true` for an
  optional white under-stroke 0.6 pt wider (default false). Omitted styles get
  these defaults; explicit TOML values and old custom styles are preserved,
  and changing a boundary's admin level in the UI retargets only untouched
  defaults. Terrain stays `Greys` + hillshade. Lake outline fields are
  `edgecolor`, `linewidth`, `linestyle`; coastline/fault gained editable
  `linestyle`. Their status and warnings become
  `PreviewMetadata.layers/warnings`; an unavailable optional resource yields a
  partial/base-map result rather than invented data.

## Frontend state and race handling

- [`frontend/src/store.ts`](../frontend/src/store.ts) holds the server
  `ProjectResponse`, editable config draft, preview/section metadata, selection,
  query result, history and UI-only state. `mutateConfig` clones the draft and
  pushes a history step; undo/redo replace the draft and apply it through the
  same pipeline. Save does not happen automatically.
- Every draft edit schedules an apply after 320 ms. The apply sequence is
  monotonic: `PUT /api/project` → `POST /api/render/preview` → optional
  `POST /api/render/section`. Every asynchronous result is checked against the
  sequence at each stage; a delayed old response is ignored instead of
  overwriting newer preview/section state. The E2E suite exercises this with a
  deliberately delayed first preview. The explicit “应用” button and save/export
  force the same apply path; export refuses to run if the draft cannot be
  validated.
- While an apply is in flight the previous preview stays visible with an
  update badge. A 422/other error keeps the draft and previous preview and shows
  the service error with a retry/undo path. Numeric/text inputs commit on blur or
  Enter so intermediate strings cannot be sent as scientific values.
- Components: `App.tsx` owns shell/quick bar/lists/dialogs/status; `Inspector.tsx`
  owns color/map/data/style/export panels and layer properties; `MapPreview.tsx`
  displays previews and converts browser points to natural image pixels using
  the same geometry helpers tested since Stage 0; `SectionView.tsx` displays the
  section image. `styles.css` provides light/dark CSS variables and layout.
- UI-only state (theme, panel widths) is kept in localStorage and never enters
  the scientific config. Theme change does not trigger a render.
- Colorbar numeric min/max/center inputs use [`numericSteps.ts`](../frontend/src/numericSteps.ts)
  for an input-only spinner hint derived from quantity/unit/representation and
  current displayed range. Absolute velocity uses 0.1 km/s (100 m/s), relative
  anomaly 0.1 pp, velocity uncertainty 0.01 km/s (10 m/s), misfit 10 m/s, and
  others a 1‑2‑5 range suggestion. The same helper feeds map/uniform section and
  both split-band editors. `NumberField` commits the exact parsed finite value;
  step never rounds range, center or comma-separated ticks.

## Local security boundary

The service is intentionally loopback-only: `cli.web` hard-codes
`127.0.0.1` and there is no public host option. Since any web page can still try
to reach localhost from a browser, `server/app.py` adds a middleware guard:

- the `Host` header must name an allowed local host (`127.0.0.1`, `localhost`,
  `[::1]`; test hosts are available to the test client). DNS-rebinding-style
  hosts are rejected with 400;
- unsafe methods (`POST/PUT/PATCH/DELETE`) with browser context must have a
  same-origin `Origin` (where present), must not be `Sec-Fetch-Site: cross-site`,
  and must carry `X-SeisCanvas-Request: 1`. The bundled `api.ts` sets that header
  on every mutation. Plain local scripts without browser context remain
  usable and no permissive CORS header is returned;
- all responses receive CSP (`default-src 'self'` plus inline styles needed by
  the React UI), `nosniff`, `no-referrer`, frame denial and permissions policy.

This is a CSRF/DNS-rebinding guard for a single-user local tool, not an
authentication or multiuser authorization system. Local processes running as
the same user can read the user's files directly; do not expose this process to
untrusted network users.

File safety:

- uploads are renamed to a basename, sanitized, never overwrite an existing
  upload (counter suffix), written to a temp file inside `uploads/` and
  atomically renamed; the streaming limit default is 200 MiB and is
  configurable for tests (`create_app(max_upload_bytes=...)`). Symlinked upload
  directories and resolved escapes outside the project directory are rejected;
- project save writes temp + fsync + atomic replace and refuses overwrite unless
  the API caller explicitly confirms; relative-path rebasing happens on Save As;
- export names are generated and non-overwriting; `/api/exports/{filename}`
  serves only a file registered by this process's export operation (an
  in-memory allowlist). Setting an absolute export directory in a config does
  not turn that directory into a generic download endpoint;
- error responses use structured {code, message, field/details} and do not
  expose tracebacks. Uploaded scientific content is parsed as data, never
  executed. The UI loads no remote fonts/CDN and the server does not upload
  user data anywhere by itself.

Security tests are in
[`tests/integration/test_stage4_security.py`](../tests/integration/test_stage4_security.py).
They cover host/Origin/custom-header rejection, absence of permissive CORS,
security headers, symlinked upload directory rejection, upload byte limit
cleanup and the export allowlist.

## Known architectural limits

- There is no general purpose render-result cache keyed by PlotSpec yet:
  changing a color re-runs the map preparation/figure path using already loaded
  data. The loaded model data and small preview record store are the caching
  layer. Stage 5 vectorised grid sampling, longitude alignment and reference
  cell intersections: the synthetic FFT warm map is ~0.30 s median with the
  supplied terrain (~0.19 s terrain-off). See STAGE-5 for the measured limits
  (color-change p95 is still slightly above the suggested 300 ms).
- There is no task queue; GPU path; WebGL/VTK; database; cloud service; or
  multiuser auth. Geography downloads use a worker thread for the explicit
  request and no bulk job scheduler.
- Final automated acceptance uses the labelled synthetic suite. The owner’s
  private real-model trial feedback is acknowledged but its data and paths are
  not part of the repo or distro. Windows/Linux were not executed on this host;
  do not infer platform support from synthetic tests or the configured CI matrix.
- A complete user-selected CPT asset pack and the `seis` origin are not bundled;
  only verifiable registry/CPT data is shown and unresolved names are reported.
  See [RELEASE-VALIDATION](validation/v0.1.0/RELEASE-VALIDATION.md) for the
  final scope and limitations.
