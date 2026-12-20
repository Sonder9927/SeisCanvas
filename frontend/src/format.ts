export function formatLongitude(value: number, digits = 4): string {
  if (!Number.isFinite(value)) {
    return "—";
  }
  if (Math.abs(value) < 10 ** -digits / 2) {
    return `${value.toFixed(digits)}°`;
  }
  const hemisphere = value > 0 ? "E" : "W";
  return `${Math.abs(value).toFixed(digits)}°${hemisphere}`;
}

export function formatLatitude(value: number, digits = 4): string {
  if (!Number.isFinite(value)) {
    return "—";
  }
  if (Math.abs(value) < 10 ** -digits / 2) {
    return `${value.toFixed(digits)}°`;
  }
  const hemisphere = value > 0 ? "N" : "S";
  return `${Math.abs(value).toFixed(digits)}°${hemisphere}`;
}

export function formatCoordinates(longitude: number, latitude: number, digits = 4): string {
  return `${formatLongitude(longitude, digits)}, ${formatLatitude(latitude, digits)}`;
}

function compactFixed(value: number, maxDigits: number): string {
  const fixed = value.toFixed(maxDigits);
  return fixed.includes(".") ? fixed.replace(/\.?0+$/, "") : fixed;
}

function shortAxis(value: number, axis: "lon" | "lat"): string {
  if (!Number.isFinite(value)) {
    return "—";
  }
  const absolute = compactFixed(Math.abs(value), 3);
  if (Math.abs(value) < 1e-9) {
    return "0°";
  }
  const hemisphere =
    axis === "lon" ? (value > 0 ? "E" : "W") : value > 0 ? "N" : "S";
  return `${absolute}°${hemisphere}`;
}

export function formatRegion(region: number[]): string {
  if (region.length !== 4) {
    return "—";
  }
  const [west, east, south, north] = region;
  return `${shortAxis(west, "lon")} – ${shortAxis(east, "lon")} · ${shortAxis(south, "lat")} – ${shortAxis(north, "lat")}`;
}
