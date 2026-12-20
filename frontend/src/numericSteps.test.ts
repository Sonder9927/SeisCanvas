import { describe, expect, it } from "vitest";
import { colorbarInputStep } from "./numericSteps";

describe("colorbarInputStep", () => {
  it("uses absolute velocity 0.1 km/s and 100 m/s", () => {
    expect(colorbarInputStep({ quantity: "velocity", units: "km/s", representation: "absolute" })).toBe(0.1);
    expect(colorbarInputStep({ quantity: "velocity", units: "m/s", representation: "absolute" })).toBe(100);
  });

  it("uses relative velocity anomaly 0.1 percentage points", () => {
    expect(colorbarInputStep({ quantity: "velocity", units: "%", representation: "relative", mode: "relative" })).toBe(0.1);
    expect(colorbarInputStep({ variable: "vs", units: "%", mode: "relative" })).toBe(0.1);
  });

  it("uses velocity uncertainty 0.01 km/s and 10 m/s", () => {
    expect(colorbarInputStep({ quantity: "uncertainty", units: "km/s", representation: "unknown" })).toBe(0.01);
    expect(colorbarInputStep({ variable: "uncertainty", units: "m/s", representation: "unknown" })).toBe(10);
  });

  it("uses misfit 10 m/s and its km/s equivalent", () => {
    expect(colorbarInputStep({ quantity: "misfit", units: "m/s", representation: "absolute" })).toBe(10);
    expect(colorbarInputStep({ variable: "rms_misfit", units: "km/s", representation: "absolute" })).toBe(0.01);
  });

  it("does not make uncertainties or misfits absolute-velocity steps", () => {
    const uncertain = colorbarInputStep({ quantity: "uncertainty", units: "km/s" });
    const velocity = colorbarInputStep({ quantity: "velocity", units: "km/s" });
    expect(uncertain).toBeLessThan(velocity);
    expect(colorbarInputStep({ quantity: "misfit", units: "km/s" })).toBeLessThan(velocity);
  });

  it("uses the physical quantity/unit for percent-like fields and a nice range step otherwise", () => {
    expect(colorbarInputStep({ quantity: "anisotropy", units: "%", representation: "unknown" })).toBe(0.1);
    expect(colorbarInputStep({ quantity: "density", units: "kg/m3", vmin: 2, vmax: 3 })).toBe(0.01);
    expect(colorbarInputStep({ quantity: "depth", units: "km", vmin: 0, vmax: 100 })).toBe(1);
    expect(colorbarInputStep({ quantity: "temperature", units: "°C", vmin: -10, vmax: 10 })).toBe(0.2);
  });

  it("handles missing or degenerate ranges without NaN/zero steps", () => {
    expect(colorbarInputStep({})).toBe(1);
    expect(colorbarInputStep({ vmin: 2, vmax: 2 })).toBeGreaterThan(0);
    expect(colorbarInputStep({ vmin: null, vmax: null })).toBe(1);
  });

  it("handles common non-canonical velocity unit spellings", () => {
    expect(colorbarInputStep({ quantity: "velocity", units: "km s-1" })).toBe(0.1);
    expect(colorbarInputStep({ quantity: "velocity", units: "m s^-1" })).toBe(100);
  });
});
