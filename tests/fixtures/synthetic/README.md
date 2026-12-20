# Synthetic validation fixtures (v0.1.0)

All velocities, station coordinates/names, faults, relief and CPT here are
**synthetic**. They are mathematical fixtures, not observations, published
geophysical results or realistic geological interpretations. No real user data
or network access is required. The former root directory name was retired in
the 2026-12-20 data-organization pass; reports retain that historical name but
their links/paths point here.

## Layout: fixed truth vs generated data

**Committed, small, fixed:** `expected.json` (independent numeric truth),
`SHA256SUMS.txt` (24 data-asset hashes), the four fixture TOMLs
(`seiscanvas.toml`, `tpwt.toml`, `fft-netcdf.toml`, `hole.toml`), static
controls/stations/faults/CPT, and this README. The independent truth and the
shape/formula descriptions below are not reduced by the organization pass.

**Generated on demand (18 files, Git-ignored):**

- `data/fft.csv`, `data/fft.nc` — 33×33×9, depths 100–500 km every 50 km; the
  NetCDF intentionally stores variables in lon/lat/depth order so transpose
  handling is tested.
- `data/mcmc.csv` — 21×21×8, depths 0,10,20,40,70,100,150,200; `vsv`, `vsh`,
  `vs` (synthetic Voigt-style `sqrt((2*vsv²+vsh²)/3)`), `anisotropy` and
  `uncertainty` (defined only for this fixture; not a posterior).
- `data/synthetic_terrain.nc` — 201×201 artificial relief, not actual
  topography.
- `data/tpwt/combined.csv`, `wrapped.csv` and `f010.dat`…`f120.dat` — 12
  periods 10–120 s, non-uniform horizontal axes (0.5° core, two 0.75° outer
  intervals per side), 169–181 branch plus [-180,180) equivalent, and station
  hull crossing 180°.

Semantics and acceptance targets are unchanged: analytic control is
`V=4.5+0.02*(lon-112)+0.001*(z-100)` with area-weighted reference exactly
4.45/4.50/4.55 km/s at 50/100/150 km; the 2-D missing fixture has a 3×3
explicit NaN hole and nothing may fill it; FFT/MCMC interpolation checks use
the independent trilinear/bilinear weighted sum, never the code under test;
TPWT mixed axes must not be resampled to uniform; CSV vs transposed NetCDF and
combined vs wrapped must match numerically. The browser tests use the same
first-contact cases (period/depth sliders, Masks, references, CPT, section
save/reload, image/query, stale-preview guards).

## Generate and verify

From the repository root (uses existing numpy/scipy; no SeisCanvas algorithm):

```bash
uv run python scripts/generate_synthetic_fixtures.py
cd tests/fixtures/synthetic && shasum -a 256 -c SHA256SUMS.txt   # 24/24 OK
cd ../../..
uv run seiscanvas validate tests/fixtures/synthetic/seiscanvas.toml
uv run seiscanvas web tests/fixtures/synthetic/seiscanvas.toml --no-browser
```

`--if-missing` skips work when all 24 manifest files already exist. Python
pytest's session fixture and Playwright's global setup invoke it automatically,
so a fresh clone needs no manual preparation before either full suite. Generated
bytes are deterministic on this stack; the two NetCDF array writers quantize
to 1e-10 (far below the 1e-8 scientific tolerance) so ULP changes in
NumPy/libm cannot change bytes. CSV outputs and `expected.json` are unchanged
from the original suite. Historical original manifest:
[`docs/validation/v0.1.0/archive/post-final/SYNTHETIC-SUITE-ORIGINAL-SHA256SUMS.txt`](../../../docs/validation/v0.1.0/archive/post-final/SYNTHETIC-SUITE-ORIGINAL-SHA256SUMS.txt);
current `SHA256SUMS.txt` records the regenerated deterministic NetCDF hashes.

For NZ/date-line, NetCDF and missing-data cases substitute `tpwt.toml`,
`fft-netcdf.toml` and `hole.toml`; each TOML was written for the actual current
schema and is validated by the tests. All fixture data is covered by the SHA
manifest; original semantics were preserved, only generated binary ULP
quantization and directory placement changed.

## Relationship to examples

Curated user examples are in [`examples/`](../../../examples/README.md) and are
small standalone data sets, not copies of this full validation matrix. The
minimal TOML reference fixtures are in
[`docs/ai/minimal-configuration/`](../../../docs/ai/minimal-configuration/README.md).
Runtime source and the installed wheel never read this directory, `examples/`
or `tests/`; they render only files the user opens. The organization audit and
full validation are in
[`docs/validation/v0.1.0/SYNTHETIC-DATA-ORGANIZATION.md`](../../../docs/validation/v0.1.0/SYNTHETIC-DATA-ORGANIZATION.md).
