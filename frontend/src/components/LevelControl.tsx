import { useEffect, useId, useRef, useState } from "react";
import { Icon } from "./Icon";

interface LevelControlProps {
  axis: "depth" | "period";
  levels: number[];
  value: number | null;
  onChange: (value: number, history?: "push" | "replace") => void;
}

function formatNumber(value: number): string {
  return Number(value.toPrecision(12)).toString();
}

/**
 * Native-layer index slider plus an editable physical-value field.
 * The slider steps over native indices (safe for non-uniform grids) while the
 * text field may request an in-domain interpolated level by actual value.
 */
export function LevelControl({ axis, levels, value, onChange }: LevelControlProps) {
  const label = axis === "depth" ? "深度" : "周期";
  const unit = axis === "depth" ? "km" : "s";
  const errorId = useId();
  const ordered = [...levels].sort((a, b) => a - b);
  const tolerance = 1e-9 * Math.max(1, Math.abs(ordered[ordered.length - 1] ?? 1));
  const isNative = value !== null && ordered.some((level) => Math.abs(level - value) <= tolerance);
  const nearestIndex =
    value === null || ordered.length === 0
      ? 0
      : ordered.reduce((best, level, index) =>
          Math.abs(level - value) < Math.abs(ordered[best] - value) ? index : best,
        0);

  const [text, setText] = useState(value === null ? "" : formatNumber(value));
  const [error, setError] = useState<string | null>(null);
  const dragging = useRef(false);
  const dragPushed = useRef(false);

  useEffect(() => {
    setText(value === null ? "" : formatNumber(value));
    setError(null);
  }, [value, axis]);

  const commitText = () => {
    const trimmed = text.trim();
    if (trimmed === "") {
      setError(`请输入 ${label}值，或使用滑块选择原生层`);
      return;
    }
    const parsed = Number(trimmed);
    const low = ordered[0];
    const high = ordered[ordered.length - 1];
    if (!Number.isFinite(parsed)) {
      setError("请输入有效的数字");
      return;
    }
    if (parsed < low - tolerance || parsed > high + tolerance) {
      setError(`请输入 ${formatNumber(low)}–${formatNumber(high)} ${unit} 范围内的值；不支持外推`);
      return;
    }
    setError(null);
    if (value !== null && Math.abs(parsed - value) <= tolerance) {
      setText(formatNumber(value));
      return;
    }
    onChange(parsed);
  };

  const resetInput = () => {
    setText(value === null ? "" : formatNumber(value));
    setError(null);
  };

  let lowerIndex = -1;
  let upperIndex = -1;
  if (value !== null) {
    for (let index = 0; index < ordered.length; index += 1) {
      if (ordered[index] < value - tolerance) lowerIndex = index;
      else break;
    }
    upperIndex = ordered.findIndex((level) => level > value + tolerance);
  }
  const showSlider = ordered.length > 0;

  return (
    <div className="level-control" data-testid="level-control" role="group" aria-label={`${label}选择`}>
      <div className="level-label">
        <span className="level-label__name">{label}</span>
        <span className="level-label__unit">{unit}</span>
      </div>
      {showSlider ? (
        <>
          <button
            type="button"
            className="icon-button level-step"
            aria-label={`前一${label}层`}
            title={`前一${label}层`}
            disabled={lowerIndex < 0}
            onClick={() => onChange(ordered[lowerIndex])}
          >
            <Icon name="chevronLeft" size={14} />
          </button>
          <div className="level-track-wrap">
            <input
              className="level-slider"
              data-testid="level-slider"
              type="range"
              aria-label={`${label}滑块`}
              min={0}
              max={Math.max(ordered.length - 1, 0)}
              step={1}
              value={nearestIndex}
              style={{
                background: `linear-gradient(to right, var(--accent) ${ordered.length <= 1 ? 100 : (nearestIndex / (ordered.length - 1)) * 100}%, var(--line-strong) ${ordered.length <= 1 ? 100 : (nearestIndex / (ordered.length - 1)) * 100}%)`,
              }}
              aria-valuetext={`${value === null ? "未选择" : `${formatNumber(value)} ${unit}`}，${isNative ? "原生层" : "插值层"}`}
              onPointerDown={() => {
                dragging.current = true;
                dragPushed.current = false;
              }}
              onPointerUp={() => {
                dragging.current = false;
              }}
              onPointerCancel={() => {
                dragging.current = false;
              }}
              onBlur={() => {
                dragging.current = false;
              }}
              onChange={(event) => {
                const next = ordered[Number(event.currentTarget.value)];
                const replace = dragging.current && dragPushed.current;
                onChange(next, replace ? "replace" : "push");
                if (dragging.current) dragPushed.current = true;
              }}
            />
            <div className="level-bounds" aria-hidden="true">
              <span>{formatNumber(ordered[0])}</span>
              <span className="level-bound-kind" data-testid="level-kind">{isNative ? "原生层" : "插值层"}</span>
              <span>{formatNumber(ordered[ordered.length - 1])}</span>
            </div>
          </div>
          <button
            type="button"
            className="icon-button level-step"
            aria-label={`后一${label}层`}
            title={`后一${label}层`}
            disabled={upperIndex < 0}
            onClick={() => onChange(ordered[upperIndex])}
          >
            <Icon name="chevronRight" size={14} />
          </button>
        </>
      ) : null}
      <div className="level-input-wrap">
        <input
          className={`quick-level-input${error ? " has-error" : ""}`}
          data-testid="quick-level-input"
          type="text"
          inputMode="decimal"
          aria-label={`${label} ${unit}`}
          aria-invalid={error ? "true" : undefined}
          aria-describedby={error ? errorId : undefined}
          value={text}
          onChange={(event) => {
            setText(event.target.value);
            if (error) setError(null);
          }}
          onBlur={commitText}
          onKeyDown={(event) => {
            if (event.key === "Enter") event.currentTarget.blur();
          }}
        />
        <span className="level-input-unit">{unit}</span>
      </div>
      {error ? (
        <span className="level-error" id={errorId} role="alert" data-testid="level-error">
          {error}
          <button type="button" className="link-button" onClick={resetInput}>
            恢复
          </button>
        </span>
      ) : null}
    </div>
  );
}
