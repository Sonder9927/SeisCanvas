# Bundled Natural Earth 1:50m data

These six archives are shipped inside the Python wheel so the default map works
offline, without a cache or a user download.

- Source: Natural Earth, <https://www.naturalearthdata.com/>; object host
  `https://naturalearth.s3.amazonaws.com/` (anonymous public objects).
- Resolution: 1:50m; layers: coastline, land, ocean, lakes, country boundary
  lines, and admin-1 state/province boundary lines.
- Retrieved: 2026-12-18. Each archive's exact retrieval URL is in
  `builtin_manifest.json`.
- Version: Natural Earth uses per-theme version strings, not one release
  version. The exact value embedded in each archive is recorded in
  `builtin_manifest.json`; it is shown for information only. The SHA-256 of the
  whole archive plus its byte size are the immutable cache identity/pin.
- License: Natural Earth Terms of Use (public domain):
  <https://www.naturalearthdata.com/about/terms-of-use/>. Suggested
  attribution: “Made with Natural Earth.” Attribution is not required.
- Format: ESRI shapefile ZIP in EPSG:4326 (WGS84 longitude/latitude), CC-BY
  style DBF metadata is not used for rendering.

The archives are untouched downloads. The manifest is generated and checked by
the Stage A validation. Higher-resolution 1:10m data is **not** bundled; it is
downloaded on demand into the shared user cache through the provider catalog.
