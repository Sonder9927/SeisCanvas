# SeisCanvas data templates (synthetic)

These files are tiny, **explicitly synthetic** examples of accepted inputs.
Values are invented for format demonstration, not measured velocity,
earthquake, station or fault data. They are not connected to `examples/velocity_3d`.

- `model-2d.csv`: header `lon,lat,vs`; use units `{ vs = "km/s" }`, representation `absolute`.
- `model-3d.csv`: header `lon,lat,depth,vs`; use units `{ depth = "km", vs = "km/s" }`,
  `representation = "absolute"`, depth in km, positive down. The table loader
  needs all rows to follow the same column mapping; a regular 3x3 grid is shown.
- `stations.csv`: header `net,sta,lon,lat,elev`; can be a `station` layer.
- `earthquakes.csv`: header `lon,lat,depth,magnitude`; can be an `earthquake` layer.
- `fault.dat`: `>`-separated longitude/latitude polylines; can be a `fault` layer.

Headerless tables need an explicit ordered `columns` list, for example
`columns = ["lon", "lat", "depth", "vs"]` or with `ignore` for extra columns.
Extra numeric fields become model variables; unit and representation semantics
still must be declared in the project. See
[the data-template guide](../DATA-TEMPLATES.md).
