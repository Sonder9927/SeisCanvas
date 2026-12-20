# SeisCanvas v0.1.0 — Post-final validation archive

These reports were produced after the FV-1 → FV-5 phase and before the final
release-candidate audit. They are preserved as dated evidence; the current
acceptance entry is
[`../../../RELEASE-VALIDATION.md`](../../RELEASE-VALIDATION.md). For the
current effective defaults and release disposition, use that report and the
[current user/AI documentation](../../../../user-guide/README.md), not the
original “pending” wording of older reports.

| Order | Report | Scope |
|---:|---|---|
| 1 | [GEOGRAPHIC-RESOURCES.md](GEOGRAPHIC-RESOURCES.md) — Stages A–D | Bundled Natural Earth, regional ETOPO 2022 demand/cache, geographic Inspector and offline packaging |
| 2 | [CLI-UX.md](CLI-UX.md) | English Rich terminal output, startup summary, q/r/o/h and reload behavior |
| 3 | [FINAL-POLISH.md](FINAL-POLISH.md) | Context-aware colorbar input steps/free precision, terrain startup/region demand, explicit reload generation |
| 4 | [SPLIT-COLORBAR-BOTTOM.md](SPLIT-COLORBAR-BOTTOM.md) | Split-section colorbars at left/right/top/bottom and Inspector discoverability |
| 5 | [TERRAIN-FAULT-COLORS.md](TERRAIN-FAULT-COLORS.md) | Greys terrain default and black fault color |
| 6 | [GEOGRAPHIC-STYLING.md](GEOGRAPHIC-STYLING.md) | Final default line hierarchy, pt widths, lake outlines, optional fault halo and real PNG/PDF/SVG samples |

Supersession notes are kept in the report bodies:
GEOGRAPHIC-RESOURCES is still the real-download/cache evidence, while
GEOGRAPHIC-STYLING supersedes its original line defaults; TERRAIN-FAULT-COLORS
remains valid for Greys/black and is extended by the full line hierarchy.
CLI-UX’s original revision-watch description is superseded by the explicit
`reload_generation` design in FINAL-POLISH; the final release audit adds a
preview-only refresh for ordinary revisions (without changing the config draft).

Evidence assets touched by these reports remain under
[`../../assets/`](../../assets/). Reports are not rewritten to erase their
original scope; only these explicit pointers mark later changes.
