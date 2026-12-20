// Defaults shared by the layer wizard and Inspector fallbacks.  These mirror
// src/seiscanvas/project/schema.py; explicit TOML values always win over them.

export type GeoLineStyle = "solid" | "dashed" | "dotted";

export const GEO_STYLE_DEFAULTS = {
  topography: { colormap: "Greys" },
  land: { color: "#e7e5e4" },
  ocean: { color: "#d7e9f7" },
  lake: { color: "#9ecae1", edgecolor: "#808080", linewidth: 0.3, linestyle: "solid" as GeoLineStyle },
  coastline: { color: "#454545", linewidth: 0.5, linestyle: "solid" as GeoLineStyle },
  boundary: {
    country: { color: "#777777", linewidth: 0.35, linestyle: "dashed" as GeoLineStyle },
    admin1: { color: "#999999", linewidth: 0.25, linestyle: "dashed" as GeoLineStyle },
  },
  fault: { color: "#000000", linewidth: 0.85, linestyle: "solid" as GeoLineStyle, halo: false },
} as const;

export function boundaryStyleDefaults(adminLevel: string | null | undefined) {
  return adminLevel === "admin1"
    ? GEO_STYLE_DEFAULTS.boundary.admin1
    : GEO_STYLE_DEFAULTS.boundary.country;
}

export function layerColorDefault(layer: { type: string; admin_level?: unknown }): string {
  if (layer.type === "coastline") return GEO_STYLE_DEFAULTS.coastline.color;
  if (layer.type === "fault") return GEO_STYLE_DEFAULTS.fault.color;
  if (layer.type === "boundary") {
    return boundaryStyleDefaults(layer.admin_level === "admin1" ? "admin1" : "country").color;
  }
  if (layer.type === "topography") return GEO_STYLE_DEFAULTS.topography.colormap;
  return areaColorDefault(layer.type);
}

export function areaColorDefault(type: string): string {
  if (type === "land") return GEO_STYLE_DEFAULTS.land.color;
  if (type === "ocean") return GEO_STYLE_DEFAULTS.ocean.color;
  return GEO_STYLE_DEFAULTS.lake.color;
}

/** Retarget only style fields still equal to the previous admin-level defaults. */
export function boundaryStyleOnAdminLevelChange(
  layer: { admin_level?: unknown; color?: unknown; linewidth?: unknown; linestyle?: unknown },
  nextLevel: "country" | "admin1",
): { admin_level: "country" | "admin1"; color?: string; linewidth?: number; linestyle?: GeoLineStyle } {
  const before = boundaryStyleDefaults(layer.admin_level === "admin1" ? "admin1" : "country");
  const after = boundaryStyleDefaults(nextLevel);
  const patch: { admin_level: "country" | "admin1"; color?: string; linewidth?: number; linestyle?: GeoLineStyle } = { admin_level: nextLevel };
  if ((layer.color ?? before.color) === before.color) patch.color = after.color;
  if ((layer.linewidth ?? before.linewidth) === before.linewidth) patch.linewidth = after.linewidth;
  if ((layer.linestyle ?? before.linestyle) === before.linestyle) patch.linestyle = after.linestyle;
  return patch;
}
