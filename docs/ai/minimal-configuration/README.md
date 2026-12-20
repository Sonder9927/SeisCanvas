# Minimal-configuration examples (synthetic)

These small files are **synthetic** demonstration fixtures; they are not
observations or measured models. They exercise the v0.1.0 path-first TOML
resolver. All actual field/rule documentation lives in the
[English AI configuration guide](../CONFIGURATION.md) and its
[简体中文对应版](../CONFIGURATION.zh-CN.md).

Run from this directory:

```bash
uv run seiscanvas validate seiscanvas-netcdf.toml
uv run seiscanvas validate seiscanvas-period.toml
uv run seiscanvas validate seiscanvas-table.toml
uv run seiscanvas validate seiscanvas-table-mapped.toml
uv run seiscanvas validate seiscanvas-multi.toml
uv run seiscanvas validate seiscanvas-multifile.toml
```

| TOML | What is deliberately omitted / declared |
|---|---|
| `seiscanvas-netcdf.toml` | Only `[[models]] path`; a 3-D self-described depth NetCDF supplies units, CRS, depth sign, representation and metadata. |
| `seiscanvas-period.toml` | Only a path; a self-described period-axis NetCDF supplies its level semantics. |
| `seiscanvas-table.toml` | Standard header; units/representation/CRS/depth sign are declared because a CSV cannot carry them. View and display defaults are omitted. |
| `seiscanvas-table-mapped.toml` | A non-standard header uses the existing explicit `columns` mapping after meanings are confirmed. |
| `seiscanvas-multi.toml` | Two models plus a station layer; model/layer IDs and names, first view and region are derived deterministically. |
| `seiscanvas-multifile.toml` | Two 2-D NetCDF slices with explicit `period` metadata; no period from filenames. |

The data are in `data/`: a 3-D Vs NetCDF, a 3-D period phase-velocity NetCDF,
two 2-D slices, a standard CSV, a non-standard-header CSV and a station CSV.
Opening the models is read-only; the source files are never modified. Use
`seiscanvas web seiscanvas-netcdf.toml` and the workbench **Save** to write a
complete reproducible TOML (save to another name to keep the minimal source).
