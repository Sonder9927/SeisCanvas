import { describe, expect, it } from "vitest";
import {
  clientPointToNaturalPixel,
  fitContain,
  isWithinImage,
  naturalPixelToClientPoint,
  pixelInAxes,
} from "./geometry";

describe("fitContain", () => {
  it("fits a wide image to the container width and centres it vertically", () => {
    expect(fitContain(600, 800, 1000, 500)).toEqual({
      left: 0,
      top: 250,
      width: 600,
      height: 300,
    });
  });

  it("fits a wide image to the container width with vertical letterboxing", () => {
    const rect = fitContain(800, 600, 1000, 500);
    expect(rect.width).toBe(800);
    expect(rect.height).toBe(400);
    expect(rect.left).toBe(0);
    expect(rect.top).toBe(100);
  });

  it("handles the default figure's tall aspect without distortion", () => {
    const rect = fitContain(900, 600, 1063, 1241);
    expect(rect.width / rect.height).toBeCloseTo(1063 / 1241, 12);
    expect(rect.height).toBeCloseTo(600, 10);
    expect(rect.left).toBeGreaterThan(0);
    expect(rect.top).toBe(0);
    expect(rect.left + rect.width / 2).toBeCloseTo(450, 10);
  });

  it("returns an empty rectangle for invalid sizes", () => {
    expect(fitContain(0, 600, 1000, 500)).toEqual({ left: 0, top: 0, width: 0, height: 0 });
    expect(fitContain(600, 600, -1, 500).width).toBe(0);
    expect(fitContain(Number.NaN, 600, 1000, 500).width).toBe(0);
  });
});

describe("client ↔ natural pixel geometry", () => {
  const rect = { left: 37.5, top: 19.25, width: 523.7, height: 611.2 };

  it("maps the image centre and edges to original image pixels", () => {
    const image = { width: 1063, height: 1241 };
    const centre = clientPointToNaturalPixel(
      rect.left + rect.width / 2,
      rect.top + rect.height / 2,
      rect,
      image.width,
      image.height,
    );
    expect(centre.x).toBeCloseTo(531.5, 9);
    expect(centre.y).toBeCloseTo(620.5, 9);

    expect(
      clientPointToNaturalPixel(rect.left, rect.top, rect, image.width, image.height),
    ).toEqual({ x: 0, y: 0 });
    const bottomRight = clientPointToNaturalPixel(
      rect.left + rect.width,
      rect.top + rect.height,
      rect,
      image.width,
      image.height,
    );
    expect(bottomRight.x).toBeCloseTo(1063, 9);
    expect(bottomRight.y).toBeCloseTo(1241, 9);
  });

  it("round-trips across fractional CSS sizes (browser zoom and high-DPR CSS pixels)", () => {
    // devicePixelRatio is deliberately not an input: getBoundingClientRect
    // already reports CSS pixels, so the same geometry must work for any DPR.
    const image = { width: 1063, height: 1241 };
    for (const pixel of [
      { x: 0, y: 0 },
      { x: 128, y: 44.65147337731082 },
      { x: 573, y: 586.8257366886552 },
      { x: 1018, y: 1129 },
      { x: 1063, y: 1241 },
    ]) {
      const client = naturalPixelToClientPoint(pixel, rect, image.width, image.height);
      const back = clientPointToNaturalPixel(
        client.x,
        client.y,
        rect,
        image.width,
        image.height,
      );
      expect(back.x).toBeCloseTo(pixel.x, 9);
      expect(back.y).toBeCloseTo(pixel.y, 9);
    }
  });

  it("rejects degenerate image rectangles or natural sizes", () => {
    expect(() =>
      clientPointToNaturalPixel(0, 0, { left: 0, top: 0, width: 0, height: 1 }, 1, 1),
    ).toThrow(/no size/);
    expect(() =>
      clientPointToNaturalPixel(0, 0, { left: 0, top: 0, width: 1, height: 1 }, 0, 1),
    ).toThrow(/natural image size/);
  });
});

describe("map validity helpers", () => {
  const image = { width: 1063, height: 1241 };

  it("considers the image boundary inclusive", () => {
    expect(isWithinImage({ x: 0, y: 0 }, image.width, image.height)).toBe(true);
    expect(isWithinImage({ x: 1063, y: 1241 }, image.width, image.height)).toBe(true);
    expect(isWithinImage({ x: -0.01, y: 10 }, image.width, image.height)).toBe(false);
    expect(isWithinImage({ x: 10, y: 1241.01 }, image.width, image.height)).toBe(false);
  });

  it("considers the axes boundary part of the map", () => {
    const bbox = { left: 128, top: 44.65, right: 1018, bottom: 1129 };
    expect(pixelInAxes({ x: 128, y: 44.65 }, bbox)).toBe(true);
    expect(pixelInAxes({ x: 1018, y: 1129 }, bbox)).toBe(true);
    expect(pixelInAxes({ x: 127.99, y: 500 }, bbox)).toBe(false);
    expect(pixelInAxes({ x: 500, y: 1129.01 }, bbox)).toBe(false);
  });
});
