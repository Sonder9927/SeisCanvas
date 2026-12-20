# SeisCanvas data templates and import notes

All examples below are **synthetic templates** for format demonstration. They
are not measured models. Tiny copyable files live in
[`docs/user-guide/data-templates/`](../../docs/user-guide/data-templates/) and a complete
validated synthetic project lives in
[`examples/velocity_3d/`](../../examples/velocity_3d/seiscanvas.toml).

SeisCanvas never guesses units, `absolute` vs `relative`, or whether a level
axis is depth or period from a filename. The model wizard asks for those
semantics; TOML fields do the same for scripted uses.

## 1. Delimited model tables

### 2-D field

```csv
lon,lat,vs
0.0,0.0,2.2
1.0,0.0,2.55
2.0,0.0,2.9
0.0,1.0,2.45
# ... regular grid or scatter rows ...
```

TOML: `format = "table"`, `header = true`, `delimiter = "comma"`,
`units = { vs = "km/s" }`, `representation = "absolute"`.

### 3-D field with depth

```csv
lon,lat,depth,vs
0.0,0.0,0.0,2.2
1.0,0.0,0.0,2.55
# ... same columns for each depth ...
0.0,0.0,10.0,2.35
1.0,0.0,10.0,2.70
```

TOML: `units = { depth = "km", vs = "km/s" }`,
`representation = "absolute"`, `depth_positive = "down"`.

- Longitude is east-positive, latitude north-positive, depth in km (positive
  down by default), period in seconds and velocity in km/s internally. Use
  `depth_positive = "up"` only when the input depth increases upward; the loader
  records the conversion.
- A regular table may contain missing nodes; grids with irregular holes are
  accepted when the coordinate topology can be built. Scattered depth/period
  models currently do not support horizontal slicing (a Stage 1 limit).
- Header names are case-insensitive and recognised aliases include
  `longitude/lon/long/x/stlo`, `latitude/lat/y/stla`, `depth/dep`,
  `period/per`. Other header names become variables (e.g. `vs`, `vp`).
- With a custom header, use columns mapping in the UI or TOML, for example
  `columns = { stlo = "longitude", stla = "latitude", dep = "depth", vel = "vs" }`.
  `ignore` skips a column.
- Headerless tables require an explicit list in file order:
  `columns = ["longitude", "latitude", "depth", "vs"]` (use `"ignore"` for
  unused fields). A list also works with a header when you want positional
  semantics.

### Multi-file level models (TOML)

A model must use exactly one of `path` or `files`. For one file per level,
list each file with its separate depth or period (do not mix depth and period
in one model; duplicate level values are rejected):

```toml
[[models]]
id = "mcmc"
name = "MCMC levels"
format = "netcdf"
files = [
  { path = "vs-005.nc", depth = 5.0 },
  { path = "vs-010.nc", depth = 10.0 },
]
units = { vs = "km/s" }
representation = "relative"
```

The wizard's single-file add path does not expose multi-file lists; edit the
project TOML for this case, then validate/open it. The relative paths are
resolved from the project file directory. `variable_map` / `axis_map` can map
canonical roles to source names.

## 2. NetCDF / GMT NetCDF-style grid models

Use `format = "netcdf"` (or `format = "gmt_grd"` for a NetCDF-style `.grd`).
The inspector shows dimensions, coordinates and variables. Explicitly set
`variable_map = { vs = "source_variable" }` and, if needed,
`axis_map = { longitude = "lon", latitude = "lat", depth = "depth" }`.
A CF-compliant file may already provide names/units such as `lon`, `lat`,
`depth` and `vs`; still declare `representation` (`absolute`/`relative` or
`unknown`) and check units. Examples of expected data shapes:

```text
dimensions:  depth=15, latitude=33, longitude=33
coordinates: longitude(lon), latitude(lat), depth(depth)
variables:   vs(depth, latitude, longitude) units "km/s"
```

`valid_mask` (boolean) can mark valid nodes; missing/NaN nodes are preserved,
never filled. A transposed dimension order is supported, and non-standard
variable/axis names are remapped via the maps above. Local NetCDF reading is
used; no internet download happens for a model.

## 3. Station and earthquake tables

Stations (can be used for station-hull masks/reference regions and as a layer):

```csv
net,sta,lon,lat,elev
SYN,EX1,0.2,0.2,100
SYN,EX2,1.8,1.8,60
```

TOML layer:

```toml
[[layers]]
id = "stations"
type = "station"
path = "stations.csv"
visible = true
```

Earthquakes:

```csv
lon,lat,depth,magnitude
1.10,1.20,8.0,2.8
1.45,1.55,12.5,3.1
```

TOML layer: `type = "earthquake"`, `path = "earthquakes.csv"`. Longitude and
latitude are required; depth/magnitude are optional. Station elevation is
optional but must be numeric when present. Use the UI's `column=source`/order
mapping when your headers are not recognised aliases.

## 4. Fault line files and local geography

A DAT fault file is one or more longitude/latitude polylines separated by a
`>` name line; `#` comments and blank lines are allowed:

```text
> EXAMPLE-A
0.2 0.4
0.8 1.0
1.4 1.3
> EXAMPLE-B
1.5 0.3
1.2 0.8
```

GeoJSON line features and shapefile/zip input are also accepted by the fault
reader (`.geojson`, `.json`, `.shp`, `.zip`). A `fault` layer uses
`path`/`format = "auto"`.

For local terrain, use a non-rotated EPSG:4326 NetCDF/GeoTIFF with a regular
longitude/latitude grid. A topography or coastline layer can point to a local
path (`source = "file"`) or use `source = "auto"`/`cache` to resolve a
validated provider cache. Coastline archives may be Natural Earth ZIP/SHP,
GeoJSON or GMT-style DAT lines. Set the layer's `provider`, `colormap`,
`hillshade`, `resolution` and other style fields in the Inspector. When no
usable local resource exists, the layer remains `unavailable` and the map
shows a coordinate frame; that is intentional, not a rendering failure.

## 5. Sections, masks and reference settings (TOML examples)

```toml
[section]
start = [0.2, 0.2]
end = [1.8, 1.8]
depth_range = [0.0, 10.0]
samples = 101
aspect = "auto"

[models.reference]
method = "horizontal_mean"
region = "model"
weighting = "area_weighted"
stations = "stations"   # only needed for a station_hull region
```

Reference options include `horizontal_mean` and explicit scalar/per-level
values. Region options: `auto`, `model`, `valid_mask`, `station_hull`,
`map_region`; weighting: `area_weighted`, `arithmetic`. Display mask options
(`mask.method`) are independent: `auto`, `full`, `valid_mask`, `station_hull`,
`polygon`. The preview metadata reports which mask/reference region was actually
used and why. `reference` does not follow color range/scale changes.

## 6. Quick validation before the UI

```bash
uv run seiscanvas validate path/to/seiscanvas.toml
```

This validates the TOML schema, loads referenced models/stations, and reports
unit/coordinate/data problems without starting a server. The UI wizard's
**检查文件** preview is lighter: it shows headers/rows or NetCDF shape and
suggested columns, but adding the model is what runs full data validation.
