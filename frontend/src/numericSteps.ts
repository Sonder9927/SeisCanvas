// Colorbar numeric-entry helpers.  A step is an input spinner/arrow hint only:
// it never rounds the typed range or changes explicit colorbar tick positions.

export interface ColorbarStepContext {
  quantity?: string | null;
  variable?: string | null;
  units?: string | null;
  representation?: string | null;
  mode?: string | null;
  vmin?: number | null;
  vmax?: number | null;
}

const compact = (value: string | null | undefined): string =>
  (value ?? "").normalize("NFKC").trim().toLowerCase().replace(/[\s_]+/g, "");

const VELOCITY_SCALE_TO_KM_S: Record<string, number> = {
  "km/s": 1,
  "km/s-1": 1,
  "km/s^-1": 1,
  "kms-1": 1,
  "kms^-1": 1,
  "km/sec": 1,
  "kilometerpersecond": 1,
  "kilometerspersecond": 1,
  "kilometrepersecond": 1,
  "kilometrespersecond": 1,
  "m/s": 0.001,
  "ms-1": 0.001,
  "ms^-1": 0.001,
  "m/sec": 0.001,
  "meterpersecond": 0.001,
  "meterspersecond": 0.001,
  "metrepersecond": 0.001,
  "metrespersecond": 0.001,
  "cm/s": 0.00001,
  "cms-1": 0.00001,
  "cms^-1": 0.00001,
};

const RELATIVE_UNITS = new Set(["%", "percent", "percentage", "pct", "fraction", "fractional", "permille", "‰"]);

function velocityScale(units: string | null | undefined): number | null {
  const key = compact(units).replace("·", "/");
  return VELOCITY_SCALE_TO_KM_S[key] ?? null;
}

function isRelative(context: ColorbarStepContext): boolean {
  const unit = compact(context.units);
  return context.representation === "relative"
    || context.mode === "relative"
    || RELATIVE_UNITS.has(unit);
}

function niceStep(raw: number): number {
  if (!Number.isFinite(raw) || raw <= 0) return 1;
  const magnitude = 10 ** Math.floor(Math.log10(raw));
  const fraction = raw / magnitude;
  const rounded = (fraction >= 5 ? 5 : fraction >= 2 ? 2 : 1) * magnitude;
  // Strip binary floating noise from e.g. 10 ** -2 * 1.
  return Number(rounded.toPrecision(12));
}

function rangeStep(context: ColorbarStepContext): number {
  const low = context.vmin ?? null;
  const high = context.vmax ?? null;
  if (low !== null && high !== null && Number.isFinite(low) && Number.isFinite(high) && high > low) {
    return niceStep((high - low) / 100);
  }
  const anchor = [low, high].find((value): value is number =>
    value !== null && Number.isFinite(value) && Math.abs(value) > 0);
  if (anchor !== undefined) return niceStep(Math.abs(anchor) / 100);
  return 1;
}

/**
 * Return the default spinner/arrow increment for a colorbar numeric field.
 *
 * Identity comes from the display variable's quantity/name and its unit/
 * representation.  Generic shapes use a 1-2-5 "nice" increment near 1/100 of
 * the displayed color range.  The value is only the HTML number-input step;
 * callers must still commit the exact parsed number.
 */
export function colorbarInputStep(context: ColorbarStepContext): number {
  const identity = `${compact(context.quantity)} ${compact(context.variable)}`;
  const scale = velocityScale(context.units);
  const isVelocity = scale !== null || /velocity|速度|^(?:vsv|vsh|vpv|vph|vp|vs)$/.test(compact(context.quantity) || compact(context.variable));

  if (isRelative(context)) return 0.1;

  if (scale !== null && /(?:misfit|residual|rms|拟合差|残差)/i.test(identity)) {
    // Misfit: 10 m/s = 0.01 km/s.
    return Number((0.01 / scale).toPrecision(12));
  }
  if (scale !== null && /(?:uncertain(?:ty|ties)?|uncert|error|std(?:ev|dev)?|standarddeviation|sigma|variance|不确定|误差|标准差)/i.test(identity)) {
    // Velocity uncertainty: 0.01 km/s = 10 m/s.
    return Number((0.01 / scale).toPrecision(12));
  }
  if (isVelocity && scale !== null) {
    // Absolute velocity: 0.1 km/s = 100 m/s.
    return Number((0.1 / scale).toPrecision(12));
  }
  return rangeStep(context);
}
