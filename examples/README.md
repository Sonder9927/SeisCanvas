# SeisCanvas v0.1.0 examples

Three small, **synthetic** projects demonstrate the main workflows. None is
measured or published data. Each directory contains a small data set, a
minimal `seiscanvas.toml`, and bilingual usage notes.

| Example | What it demonstrates |
|---|---|
| [phase_velocity](phase_velocity/README.md) | 2-D phase-velocity model with a multi-period axis; switch periods and styles |
| [velocity_3d](velocity_3d/README.md) | 3-D velocity slices, stations and a vertical section |
| [moho_section](moho_section/README.md) | Moho-partitioned section with independent crust/mantle color scales |

From the repository root:

```bash
uv run seiscanvas validate examples/phase_velocity/seiscanvas.toml
uv run seiscanvas web examples/phase_velocity/seiscanvas.toml --no-browser
```

Replace the project path with `velocity_3d` or `moho_section`. An installed
wheel uses `seiscanvas ...` without `uv run`. The examples read only their local
data and the bundled Natural Earth geography; they need no network or external
asset.

The minimal TOML reference examples (six tiny fixtures checked by the AI guide
validator) moved to [`docs/ai/minimal-configuration/`](../docs/ai/minimal-configuration/README.md).
Column templates moved to [`docs/user-guide/data-templates/`](../docs/user-guide/data-templates/README.md).
For the full test fixture layout and synthetic truth, see
[`tests/fixtures/synthetic/README.md`](../tests/fixtures/synthetic/README.md) and
the final organization record
[`docs/validation/v0.1.0/SYNTHETIC-DATA-ORGANIZATION.md`](../docs/validation/v0.1.0/SYNTHETIC-DATA-ORGANIZATION.md).

中文摘要：三个示例均为明确标注的合成数据，不是实测结果。每个目录含小型数据、
最简 `seiscanvas.toml` 与中英使用说明；无需联网。最小配置检验夹具位于
`docs/ai/minimal-configuration/`，列模板位于 `docs/user-guide/data-templates/`。
