# SeisCanvas development guide

This is the maintainer path for the released v0.1.0. The frozen
requirement baseline is
[`design/SeisCanvas-v0.1.0-Design.md`](design/SeisCanvas-v0.1.0-Design.md);
never edit its scientific/default definitions without explicit user approval.
Its SHA-256 is `90982969ed95ff5f36624f94f2d0c95df25394ab3c4dfc89c54cd1bd643c244b`.

## Environment

- Python 3.12 via [`uv`](https://docs.astral.sh/uv/) (`.python-version` is 3.12).
- Node 24 + npm for rebuilding/testing the frontend. Node is **not** needed to
  run the committed bundle or an installed wheel.
- System Google Chrome for the E2E default; set
  `SEISCANVAS_E2E_CHANNEL=chromium` after installing Playwright Chromium if
  Chrome is not present.

```bash
uv sync
cd frontend && npm ci && cd ..
```

`uv.lock` and `frontend/package-lock.json` are the locked dependency inputs.
Do not hand-edit generated `src/seiscanvas/web/dist/`; rebuild it from
`frontend/` with `npm run build`.

### Synthetic fixtures and examples

The comprehensive synthetic validation truth lives in
[`tests/fixtures/synthetic/`](../tests/fixtures/synthetic/README.md). Small
commit-stable inputs (`expected.json`, `SHA256SUMS.txt`, configs, static small
data) are versioned; the 18 large data files are deliberately Git-ignored and
reproduced with:

```bash
uv run python scripts/generate_synthetic_fixtures.py   # --if-missing is automatic
(cd tests/fixtures/synthetic && shasum -a 256 -c SHA256SUMS.txt)  # 24/24 OK
```

The pytest session fixture and Playwright global setup call the generator on a
fresh checkout. Run this command before invoking standalone scripts or
`seiscanvas validate tests/fixtures/synthetic/seiscanvas.toml` manually.
Generated CSV/truth bytes and all 24 checksums must stay identical; the two
NetCDF array writers quantize at 1e-10 (well inside the 1e-8 scientific
tolerance) for byte reproducibility across numpy/libm ULP changes.

Curated standalone user projects are exactly
[`examples/phase_velocity/`](../examples/phase_velocity/README.md),
[`examples/velocity_3d/`](../examples/velocity_3d/README.md) and
[`examples/moho_section/`](../examples/moho_section/README.md); their data are
small independent synthetic fixtures, not copies of the validation matrix.
The minimal-TOML contract fixtures moved to
[`docs/ai/minimal-configuration/`](ai/minimal-configuration/README.md), and
column templates moved to [`docs/user-guide/data-templates/`](user-guide/data-templates/README.md).
Core runtime code and the installed wheel never read tests/examples/fixtures.

## Main commands

```bash
# Python lint and full tests (unit + integration + opt-in-skips packaging)
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv run ruff check src tests
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest -q
UV_CACHE_DIR="$PWD/.cache/uv" uv run python scripts/check_docs_links.py
UV_CACHE_DIR="$PWD/.cache/uv" uv run python scripts/check_ai_configuration_guides.py
UV_CACHE_DIR="$PWD/.cache/uv" uv run python scripts/export_ai_config_schema.py --check

# Frontend
cd frontend
npm_config_cache="$PWD/../.cache/npm" npm run typecheck       # includes e2e TS
npm_config_cache="$PWD/../.cache/npm" npm test               # pure format/geometry
npm_config_cache="$PWD/../.cache/npm" npm run build           # writes committed dist
MPLCONFIGDIR="$PWD/../.cache/mpl" npm_config_cache="$PWD/../.cache/npm" npm run e2e

# Opt-in wheel/sdist clean-environment acceptance
cd ..
SEISCANVAS_RUN_PACKAGING=1 UV_CACHE_DIR="$PWD/.cache/uv" \
  MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest tests/packaging -q

# Stage 4/5 performance records (repeats default 20)
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" \
  uv run python scripts/benchmark_stage4.py --repeats 20 \
  --output docs/validation/v0.1.0/assets/stage-4-benchmark.json
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" \
  uv run python scripts/benchmark_stage5.py --repeats 20 \
  --output docs/validation/v0.1.0/assets/stage-5-benchmark.json

# RC-4 large 2D/depth/period benchmark (ignored .cache synthetic data, 61 depths, etc.)
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" \
  uv run python scripts/generate_rc_benchmark_models.py
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" \
  uv run python scripts/benchmark_rc.py --repeats 20 \
  --output docs/validation/v0.1.0/assets/release-candidate/performance/after.json
# Representative Publication Style outputs (use the ADR/RC report for the before commit)
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" \
  uv run python scripts/rc_publication_figures.py \
  --output docs/validation/v0.1.0/assets/release-candidate/publication/after

# Dual color-scale comparison figures + evidence (regenerate in place)
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" \
  uv run python scripts/generate_dual_color_scale_figures.py

# Final Validation FV-2/FV-3 validation evidence (macOS; CPU-heavy FV-3)
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" \
  uv run python scripts/final_validation_publication_widths.py
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" \
  uv run python scripts/final_validation_stability.py --iterations 600 --warmup 20
# FV-4 local leg; actual Windows/Linux legs run only in GitHub Actions
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" \
  uv run python scripts/final_validation_platform_smoke.py

# Optional live provider smoke (network; writes only a temp dir/cache)
python3 scripts/verify_geo_providers.py
```

The E2E starts `seiscanvas web` on `127.0.0.1:8791`; override with
`SEISCANVAS_E2E_PORT`. It creates temp project TOMLs, so it does not mutate the
repository. If you add a security header to `frontend/src/api.ts`, rebuild the
bundle before running E2E; the server requires `X-SeisCanvas-Request: 1` for
browser-context mutations.

## Test layout

| Location | Scope |
|---|---|
| `tests/unit/` | Pydantic schema/config, core coordinate/unit/section/interpolation/mask/reference math, tables/NetCDF, render engine, colormaps, geo providers/cache/readers |
| `tests/integration/` | Stage 0–3 HTTP API, project data/validation, Stage 3 project save/open/inspect API, Stage 4 security/allowlist/upload boundary |
| `frontend/src/*.test.ts` | Pure pixel/format geometry under Vitest |
| `frontend/e2e/stage3.spec.ts` | Real Chrome, two viewports, full Stage 3 workflow and security-header-compatible UI path |
| `tests/integration/test_stage5_synthetic_validation.py` | Supplied synthetic FFT/MCMC/TPWT/control/hole suite vs `expected.json` and independent maths |
| `frontend/e2e/stage5.spec.ts` | Real Chrome Stage 5 synthetic project matrix, model switch, section, CPT, exports, zoom/pan |
| `tests/integration/test_stage5_final_review.py` | Final review: station-hull section mask counts, external/embedded references, colorbar positions, CPT duplicate API |
| `tests/integration/test_ui_refinement_generic_models.py` | Arbitrary ANT-style period, depth and 2-D model names/columns through the generic coordinate-capability pipeline |
| `frontend/e2e/ui-refinement.spec.ts` | UI-Refinement real Chrome: generic model import, sidebar collapse/restore, level sliders, manual apply, Inspector/CPT copy and layout |
| `tests/integration/test_release_candidate_cpt_persistence.py` | Project-local CPT store: restart recovery, dedupe, Save As copy, legacy path migration, missing cpt_id fail-closed |
| `tests/integration/test_release_candidate_publication_style.py` | Publication-style defaults, font fallback order, drawn point sizes/tick weights, PNG DPI and PDF/SVG export typography |
| `tests/integration/test_release_candidate_performance_cache.py` | Prepared/render cache correctness: identical hit, colour/style reuse, depth miss, fresh-render equivalence, LRU/data invalidation |
| `tests/integration/test_dual_color_scale_section.py` | DS-1/DS-2 fixed-depth and Moho partitions: masks, independent ranges, interpolated path accuracy, units/datum, no extrapolation and hatched missing samples |
| `tests/integration/test_dual_color_scale_persistence.py` | DS-3 save/reload, Save As rebasing, default uniform, revision/file cache invalidation and map independence |
| `tests/integration/test_dual_color_scale_exports.py` | DS-4 preview/export consistency, 300/600 DPI, PDF CID TrueType/SVG labels and independent colorbar visibility |
| `frontend/e2e/dual-color-scale.spec.ts` | DS-3 two-viewport real Chrome: dynamic forms, both bands, Moho wizard import, datum gate/fix, save/reload and screenshots |
| `tests/integration/test_final_validation_science_cache.py` | FV-1 file-change auto-refresh, reference/hull/mask/interpolation/model/project invalidation vs fresh independent state |
| `tests/integration/test_final_validation_publication_widths.py` | FV-2 narrow map tick-label thinning and split-section colorbar-label height |
| `scripts/final_validation_publication_widths.py` | FV-2 8.5/12/17.5 cm × four figure types (+ split section) PNG/PDF/SVG audit, contacts and evidence |
| `scripts/final_validation_stability.py` | FV-3 600 measured mixed interactions: RSS/GC/Matplotlib object/cache/revision checks |
| `scripts/final_validation_platform_smoke.py` | FV-4 platform smoke for install/start/draw/font fallback/export; workflow in `.github/workflows/final-validation.yml` |
| `frontend/e2e/release-candidate.spec.ts` | RC layout/System theme, publication Inspector, cm/inch width conversion, custom font and 300/600 DPI UI |
| `scripts/benchmark_rc.py` | RC-4 large-model measured harness; `scripts/generate_rc_benchmark_models.py` creates ignored deterministic NetCDF inputs |
| `tests/packaging/test_wheel_acceptance.py` | Opt-in: wheel build/install/launch without Node; sdist contents and forbidden dev artifacts |

The Stage 1 browser spec was replaced by the Stage 3 spec when the old minimal
page was removed; the file remains in git history. Older backend/scientific
regressions remain in pytest. When changing the workbench, update/keep the E2E
and the visual evidence in `docs/validation/v0.1.0/assets/`.

## Invariants and review points

1. **One config, one renderer.** `ProjectConfig` is the only serializable
   scientific spec. The server's figure builders are the only map/section
   drawing path; preview and export share them. Do not implement a frontend
   fallback drawing path or fake placeholder data.
2. **Server authority.** All edits go through Pydantic validation and data
   reload checks. A failed update must not mutate the previous valid state.
   Add tests that invalid input leaves state intact when touching state code.
3. **No invented science.** Missing units/representation are unknown until
   explicit configuration; `seis` is unresolved; geodata downloads are explicit.
   Synthetic examples must say “synthetic” and must not be labelled measured.
4. **Stale responses.** Frontend `applySequence` guards PUT → preview → section
   results; backend query rejects stale revisions. Ordinary revisions (Save,
   resource arrival) use `store.refreshPreview()` to update project metadata and
   preview records only, keeping point queries revision-synchronized without
   replacing config drafts. Keep both guards if touching concurrency.
5. **File safety.** Atomic save, explicit overwrite confirmation, sanitized
   non-overwriting uploads, path/rebasing tests, export allowlist kept in
   `ProjectState.resolve_exported_file`, host/origin/custom-header middleware.
6. **Version.** v0.1.0 lives in `pyproject.toml`, `src/seiscanvas/__init__.py`,
   `frontend/package.json` and its lock; keep them aligned. Do not tag, push or
   publish without explicit instruction.
7. **Offline UI.** No CDN/remote fonts; CSS/JS is bundled under
   `src/seiscanvas/web/dist/`. `npm run build` regenerates hashed asset names and
   the manifest—commit both deletions and additions.
8. **Validation & decisions.** Current v0.1.0 acceptance starts at
   [`docs/validation/v0.1.0/RELEASE-VALIDATION.md`](validation/v0.1.0/RELEASE-VALIDATION.md);
   the FV report and post-final reports are dated history under
   `docs/validation/v0.1.0/archive/` (FV remains at its original path with a
   supersession banner). Put decisions only in [`docs/adr/`](adr/README.md) and
   add them to its index. Keep docs links resolvable
   (`scripts/check_docs_links.py`) and update any architecture/user docs that
   would otherwise be false. Schema/default or minimal-config changes must
   update both `docs/ai/CONFIGURATION*.md` guides; run
   `scripts/export_ai_config_schema.py --write` then the checker above, which
   validates every guide example. State only what was actually verified;
   Windows/Linux and private real-model-trial data retain their documented
   verification boundaries.

## Adding a dependency or format

- Add Python deps through `uv add` (or update `pyproject.toml` deliberately),
  refresh `uv.lock`, and keep heavy imports lazy where startup/preview tests
  can feel them. Packaging uses a fresh clean venv, so new deps must install
  there without Node.
- Add frontend deps via `npm install` in `frontend/`; commit the lock update.
  Rebuild `dist` after source changes.
- A new adapter should follow `io/` build/validation patterns, return
  `DataValidationError` with actionable messages, never mutate source data, and
  include a test proving invalid/missing data fails cleanly.
- A new security boundary needs both an allow/deny test and an explicit note in
  `docs/ARCHITECTURE.md` + Stage 4 validation, not just code.

## Before a checkpoint

```bash
git status --short
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv run ruff check src tests
UV_CACHE_DIR="$PWD/.cache/uv" MPLCONFIGDIR="$PWD/.cache/mpl" uv run pytest -q
# frontend typecheck/test/build/e2e (see above)
git diff --check
shasum -a 256 docs/design/SeisCanvas-v0.1.0-Design.md   # must match baseline
```

Do not include `.cache/`, `frontend/test-results/`, `.venv/`, or generated
build dirs that are git-ignored. `dist/` is ignored; tests build their own.
A release commit should describe exactly the validated slice; leave platform and
data-scope limits explicit.
