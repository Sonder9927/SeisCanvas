import { describe, expect, it } from "vitest";
import { areaColorDefault, boundaryStyleDefaults, boundaryStyleOnAdminLevelChange, GEO_STYLE_DEFAULTS } from "./geoStyles";

describe("geographic style defaults", () => {
  it("uses the restrained SCI line hierarchy in pt", () => {
    expect(GEO_STYLE_DEFAULTS.coastline).toEqual({ color: "#454545", linewidth: 0.5, linestyle: "solid" });
    expect(GEO_STYLE_DEFAULTS.fault).toMatchObject({ color: "#000000", linewidth: 0.85, linestyle: "solid", halo: false });
    expect(GEO_STYLE_DEFAULTS.boundary).toEqual({
      country: { color: "#777777", linewidth: 0.35, linestyle: "dashed" },
      admin1: { color: "#999999", linewidth: 0.25, linestyle: "dashed" },
    });
    expect(GEO_STYLE_DEFAULTS.lake).toMatchObject({ edgecolor: "#808080", linewidth: 0.3, linestyle: "solid" });
  });

  it("selects country/admin-1 defaults explicitly and keeps area fills", () => {
    expect(boundaryStyleDefaults("country")).toEqual(GEO_STYLE_DEFAULTS.boundary.country);
    expect(boundaryStyleDefaults("admin1")).toEqual(GEO_STYLE_DEFAULTS.boundary.admin1);
    expect(boundaryStyleDefaults(undefined)).toEqual(GEO_STYLE_DEFAULTS.boundary.country);
    expect(areaColorDefault("land")).toBe("#e7e5e4");
    expect(areaColorDefault("ocean")).toBe("#d7e9f7");
    expect(areaColorDefault("lake")).toBe("#9ecae1");
    expect(GEO_STYLE_DEFAULTS.topography.colormap).toBe("Greys");
  });
});


describe("boundary admin-level switch", () => {
  it("retargets untouched defaults but preserves an explicit style", () => {
    expect(boundaryStyleOnAdminLevelChange({}, "admin1")).toEqual({
      admin_level: "admin1", color: "#999999", linewidth: 0.25, linestyle: "dashed",
    });
    expect(boundaryStyleOnAdminLevelChange({ admin_level: "country", color: "#123456" }, "admin1")).toEqual({
      admin_level: "admin1", linewidth: 0.25, linestyle: "dashed",
    });
    expect(boundaryStyleOnAdminLevelChange({ admin_level: "country", color: "#123456", linewidth: 1.1, linestyle: "solid" }, "admin1")).toEqual({
      admin_level: "admin1",
    });
  });
});
