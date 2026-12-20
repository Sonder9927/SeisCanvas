# SeisCanvas

SeisCanvas is a local, research-oriented scientific plotting workbench for
seismological models. It turns well-described table, NetCDF and GMT NetCDF
files into publication-ready maps and sections with real Matplotlib + Cartopy
geometry, explicit units/references and a bundled offline Web interface.

**Status: v0.1.0 released (2026-12-20) from a fresh, single-commit repository history after a privacy cleanup.** Download from the
[GitHub Release v0.1.0](https://github.com/Sonder9927/SeisCanvas/releases/tag/v0.1.0) (`seiscanvas-0.1.0-py3-none-any.whl`,
`seiscanvas-0.1.0.tar.gz`, `SHA256SUMS` and bilingual release notes). No PyPI
upload has been made. The reissue removes unpublished real-research-model-derived
validation evidence from the repository history; see the [release notes](docs/release-notes/v0.1.0.md) and
the [final validation report](docs/validation/v0.1.0/RELEASE-VALIDATION.md).

![SeisCanvas v0.1.0 workbench](docs/validation/v0.1.0/assets/geographic-resources/geo-styling-inspector-1280x800.png)

## What it does

- **One local workbench** with model/layer list, map or section canvas, and a
  tabbed Inspector (`色标`, `地图`, `数据`, `样式`, `导出`); light/dark themes,
  resizable side panels, keyboard undo/redo and Save.
- **Models and sections** from delimited tables, CF-style NetCDF and GMT
  NetCDF-style grids: depth or period axes, native/interpolated levels,
  interpolation, masks, reference velocities, actual color maps or CPTs, and
  explicit absolute/relative semantics. CSV metadata that cannot be inferred is
  declared explicitly, never guessed.
- **Publication Style** with physical cm/inch layout widths, typography, ticks,
  colorbar controls, 300/600 DPI, and PNG/PDF/SVG export from the same server
  figure builder as the preview. Exports have JSON provenance and SHA-256.
- **Sections and dual color scales** with A/A′ picks by real map clicks,
  depth/Moho split bands, independent ranges/colorbars, and no invented data
  outside the model or Moho coverage.
- **Bundled geography** (Natural Earth 1:50m coastlines, land, ocean, lakes and
  optional boundaries) with a restrained default line hierarchy and an offline
  coordinate map before data is loaded. Regional ETOPO 2022 terrain is optional;
  visible auto terrain downloads use a validated, regional-keyed shared cache.
  All line widths are physical points; explicit TOML styles are preserved.
- **Local-first project safety**: atomic, non-overwriting save; Save As with
  relative-path rebasing; upload limit; loopback-only server with same-origin
  and custom-header checks. Real research data stays outside the repository.

The default map is an offline 107–117°E, 30–40°N Mercator coordinate frame.
The application never substitutes invented data when a model, parameter,
geography or CPT resource is absent.

## Install

Requires **Python 3.12** and a modern desktop browser. Node.js is needed only
to rebuild the frontend from source; the published wheel already includes the
compiled UI.

**From the GitHub Release** ([all v0.1.0 assets](https://github.com/Sonder9927/SeisCanvas/releases/tag/v0.1.0)):

```bash
curl -LO https://github.com/Sonder9927/SeisCanvas/releases/download/v0.1.0/seiscanvas-0.1.0-py3-none-any.whl
curl -LO https://github.com/Sonder9927/SeisCanvas/releases/download/v0.1.0/seiscanvas-0.1.0.tar.gz
curl -LO https://github.com/Sonder9927/SeisCanvas/releases/download/v0.1.0/SHA256SUMS
shasum -a 256 -c SHA256SUMS
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install seiscanvas-0.1.0-py3-none-any.whl
seiscanvas --version
```

**From a checkout**:

```bash
uv sync
uv run seiscanvas --version
```

## Quick start

Start the empty, offline-capable default map (an unsaved in-memory project):

```bash
seiscanvas web --no-browser          # http://127.0.0.1:8765
```

Create a persistent default TOML, then edit it or open the supplied synthetic
example:

```bash
seiscanvas init                      # ./seiscanvas.toml; refuses to overwrite
seiscanvas validate
seiscanvas web
```

```bash
uv run seiscanvas validate examples/velocity_3d/seiscanvas.toml
uv run seiscanvas web examples/velocity_3d/seiscanvas.toml --no-browser
```

The checked-in examples are explicitly **synthetic**, not measured data.
There are three curated standalone projects, each with a minimal TOML, small
data and bilingual usage notes: [`phase_velocity`](examples/phase_velocity/README.md)
(2-D multi-period), [`velocity_3d`](examples/velocity_3d/README.md) (3-D slices and
section) and [`moho_section`](examples/moho_section/README.md) (Moho crust/mantle
dual color scale). See the [examples index](examples/README.md).
`web` accepts `--port N` and `--no-browser`; in an interactive terminal `q`
quits, `r` reloads, `o` opens the browser and `h` lists shortcuts.

### Shortest useful TOML

A fully self-described NetCDF only needs its path:

```toml
[[models]]
path = "data/self-described-vs.nc"
```

Units, coordinate meaning, depth sign, CRS and representation must come from
the file or be declared explicitly; CSV files also need those declarations.
Omitted view, IDs, region and display settings use the documented safe
defaults. **Save** in the workbench writes the complete reproducible TOML.

- Try the [minimal configuration examples](docs/ai/minimal-configuration/README.md).
- Read the **English** [AI configuration guide](docs/ai/CONFIGURATION.md) or
  **简体中文** [AI 配置指南](docs/ai/CONFIGURATION.zh-CN.md) for every field rule,
  validated examples and AI guardrails.
- Interactive instructions: [user guide](docs/user-guide/README.md) ·
  [中文用户指南](docs/user-guide/README.zh-CN.md) ·
  [data templates](docs/user-guide/DATA-TEMPLATES.md).

<details>
<summary>Copyable AI configuration prompt (English / 中文)</summary>

**English**

```text
Read SeisCanvas's docs/ai/CONFIGURATION.md and inspect the actual scientific data files I provide. Generate the shortest directly validatable TOML project configuration you can. Prefer model/layer paths only and use embedded file metadata and program defaults; add column mappings, units, depth datum, physical meaning, or display settings only when necessary. Do not copy irrelevant default parameters, modify raw data, or invent scientific information, fields or file paths. If a declaration affecting scientific correctness is missing, ask me first. When finished, run seiscanvas validate if the environment is available and provide the TOML, validation result, and startup command; explicitly state any validation you did not run.
```

**简体中文**

```text
请阅读 SeisCanvas 的 docs/ai/CONFIGURATION.md，并检查我提供的实际科研数据文件，为我生成尽可能简洁、可直接验证的 TOML 工程配置。优先只填写模型/图层路径，利用文件自带元数据及程序默认值；只有必要时才增加列映射、单位、深度基准、物理量及显示方式。不要复制无关默认参数，不改写原始数据，不编造科学信息、字段或文件路径。缺少影响科学正确性的声明时先向我询问。完成后执行 seiscanvas validate（如果环境可用），提供 TOML、验证结果及启动命令；未执行的验证明确注明。
```

</details>

## CLI

| Command | Purpose |
|---|---|
| `seiscanvas --version` | Print `seiscanvas 0.1.0`. |
| `seiscanvas init [PATH]` | Create the default TOML; never overwrite. |
| `seiscanvas validate [CONFIG]` | Validate the config and load model/station data with data-level checks. |
| `seiscanvas web [CONFIG] [--port N] [--no-browser]` | Serve the bundled UI on `127.0.0.1` (default port 8765). |

An invalid explicit config or occupied port exits non-zero with an actionable
message. The server is loopback-only; there is no public-host option.

## Supported inputs and outputs

- Delimited tables with explicit column/unit/representation declarations,
  CF-style NetCDF and GMT NetCDF-style `.grd`, multi-file period/depth sets.
- Station tables, fault files (DAT/GeoJSON/SHP), earthquake tables, local
  terrain NetCDF/GeoTIFF and vector coastline/land/ocean/lake/boundary files.
- Native or interpolated depth/period levels, masks, station-hull/polygon
  regions, horizontal-mean or explicit reference velocities, built-in `cmap`
  palettes and CPT files.
- PNG, PDF and SVG exports through the same figure builder as the preview.
- Natural Earth 1:50m geography is bundled and offline; on-demand 1:10m and
  regional NOAA ETOPO 2022 terrain use a validated shared cache and never run
  during rendering.

## Documentation and validation

- [Documentation hub](docs/README.md) — user, AI, architecture, release and
  archive entry points.
- [Final validation report](docs/validation/v0.1.0/RELEASE-VALIDATION.md) —
  current v0.1.0 acceptance entry: audit, tests, clean-wheel install, packaging
  content and limitations.
- [v0.1.0 validation index and archive](docs/validation/v0.1.0/README.md) —
  all stage reports, ADRs and historical evidence.
- [Architecture](docs/ARCHITECTURE.md) · [frozen design baseline](docs/design/SeisCanvas-v0.1.0-Design.md) ·
  [ADR index](docs/adr/README.md) · [CHANGELOG](CHANGELOG.md) ·
  [release notes](docs/release-notes/README.md).
- [Development guide](docs/DEVELOPMENT.md) · [release guide](docs/RELEASE.md).

Validation is reproducible on macOS arm64 with Python 3.12 and Chrome. Windows
and Linux were not run on this host and remain explicitly unverified; the
GitHub Actions matrix is configured but its remote result is not claimed.
Real-model trials were performed by the user on their own data; those private
files are intentionally not part of this repository or the distribution.

## License

MIT — see [LICENSE](LICENSE). Bundled Natural Earth data is public domain
(“Made with Natural Earth.”); provider licence/provenance and cache details are
recorded in the app and in [GEOGRAPHIC-RESOURCES](docs/validation/v0.1.0/archive/post-final/GEOGRAPHIC-RESOURCES.md).
