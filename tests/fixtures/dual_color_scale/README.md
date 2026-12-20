# Synthetic Moho fixtures for the vertical-section dual color-scale work

These five files are **deterministic synthetic test fixtures**, not observations
and not part of `tests/fixtures/synthetic/` (whose original 24 files are
unchanged). They are used by the DS-1..DS-5 tests and by
`scripts/generate_dual_color_scale_figures.py`.

The depth surface is the analytic function

```
moho_depth(lon, lat) = 42
                      + 22 * sin(2π * (lon - 107) / 10)
                      + 4  * cos((lat - 30) / 10 * π)       [km]
```

on the region 107–117°E, 30–40°N. The field deliberately crosses several
native depth levels of the supplied synthetic MCMC model (0, 10, 20, 40, 70,
100, 150, 200 km) along the A=(109,33) → A′=(115,37) section, so a dynamic
Moho partition cannot silently equal a fixed-depth partition.

| file | content / purpose |
|---|---|
| `moho_grid.csv` | 11 × 11 regular grid, header `longitude,latitude,depth`, depth rounded to 0.0001 km; mapped to `moho_depth` with `header=true` in tests |
| `moho_grid.nc` | same regular grid and variable `moho_depth` with CF-ish coordinates `longitude`/`latitude`; values retain full double precision |
| `moho_scatter.csv` | 70 deterministic jittered points (seed 20261218), same analytic depth, for scatter/triangulation interpolation |
| `moho_scatter_west_only.csv` | scatter subset with longitude ≤ 112°E only; the eastern part of the section must remain missing (no extrapolation) |
| `moho_grid_with_gap.csv` | 11 × 11 grid with a 3 × 3 block of explicit empty depth fields near 35–37°N / 112–114°E to exercise NaN-aware sampling |

All values are positive downward depths in km with `depth_datum="sea_level"`;
`depth_positive="down"` except where a test explicitly converts a metre or
up-positive copy in a temporary directory. The files carry no scientific claim
about Central China or any real Moho.
