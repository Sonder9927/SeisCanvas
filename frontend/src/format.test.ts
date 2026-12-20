import { describe, expect, it } from "vitest";
import {
  formatCoordinates,
  formatLatitude,
  formatLongitude,
  formatRegion,
} from "./format";

describe("coordinate formatting", () => {
  it("formats east/north and west/south with the configured precision", () => {
    expect(formatLongitude(112)).toBe("112.0000°E");
    expect(formatLongitude(-73.5)).toBe("73.5000°W");
    expect(formatLatitude(35.15476639379122)).toBe("35.1548°N");
    expect(formatLatitude(-33.25, 2)).toBe("33.25°S");
    expect(formatCoordinates(112, 35)).toBe("112.0000°E, 35.0000°N");
  });

  it("keeps zero neutral and formats unavailable numbers explicitly", () => {
    expect(formatLongitude(0)).toBe("0.0000°");
    expect(formatLatitude(-0)).toBe("0.0000°");
    expect(formatLongitude(Number.NaN)).toBe("—");
  });

  it("formats the default map region exactly as the design baseline", () => {
    expect(formatRegion([107, 117, 30, 40])).toBe("107°E – 117°E · 30°N – 40°N");
    expect(formatRegion([169, 181, -44, -33])).toBe("169°E – 181°E · 44°S – 33°S");
  });
});
