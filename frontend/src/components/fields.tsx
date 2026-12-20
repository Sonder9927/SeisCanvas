import { useEffect, useState, type KeyboardEvent } from "react";

interface NumberFieldProps {
  label: string;
  value: number | null;
  onCommit: (value: number | null) => void;
  step?: number | "any";
  min?: number;
  max?: number;
  allowEmpty?: boolean;
  testId?: string;
  className?: string;
}

export function NumberField({
  label,
  value,
  onCommit,
  step = "any",
  min,
  max,
  allowEmpty = false,
  testId,
  className,
}: NumberFieldProps) {
  const format = (input: number | null) => (input === null ? "" : String(input));
  const [text, setText] = useState(format(value));
  useEffect(() => {
    setText(format(value));
  }, [value]);

  const commit = () => {
    const trimmed = text.trim();
    if (trimmed === "") {
      if (allowEmpty) {
        onCommit(null);
      } else {
        setText(format(value));
      }
      return;
    }
    const parsed = Number(trimmed);
    if (!Number.isFinite(parsed) || (min !== undefined && parsed < min) || (max !== undefined && parsed > max)) {
      setText(format(value));
      return;
    }
    onCommit(parsed);
  };

  const handleKey = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Enter") {
      event.currentTarget.blur();
    }
  };

  return (
    <label className={`field ${className ?? ""}`}>
      <span>{label}</span>
      <input
        aria-label={label}
        data-testid={testId}
        type="number"
        step={step}
        min={min}
        max={max}
        value={text}
        onChange={(event) => setText(event.target.value)}
        onBlur={commit}
        onKeyDown={handleKey}
      />
    </label>
  );
}

interface TextFieldProps {
  label: string;
  value: string;
  onCommit: (value: string) => void;
  placeholder?: string;
  testId?: string;
  className?: string;
  multiline?: boolean;
}

export function TextField({
  label,
  value,
  onCommit,
  placeholder,
  testId,
  className,
  multiline = false,
}: TextFieldProps) {
  const [text, setText] = useState(value);
  useEffect(() => {
    setText(value);
  }, [value]);
  const commit = () => onCommit(text);

  if (multiline) {
    return (
      <label className={`field ${className ?? ""}`}>
        <span>{label}</span>
        <textarea
          aria-label={label}
          data-testid={testId}
          rows={3}
          value={text}
          placeholder={placeholder}
          onChange={(event) => setText(event.target.value)}
          onBlur={commit}
        />
      </label>
    );
  }
  return (
    <label className={`field ${className ?? ""}`}>
      <span>{label}</span>
      <input
        aria-label={label}
        data-testid={testId}
        type="text"
        value={text}
        placeholder={placeholder}
        onChange={(event) => setText(event.target.value)}
        onBlur={commit}
        onKeyDown={(event) => {
          if (event.key === "Enter") {
            event.currentTarget.blur();
          }
        }}
      />
    </label>
  );
}

export function parseKeyValues(text: string): Record<string, string> {
  const output: Record<string, string> = {};
  for (const line of text.split(/[\n,]+/)) {
    const trimmed = line.trim();
    if (!trimmed) {
      continue;
    }
    const index = trimmed.indexOf("=");
    if (index <= 0) {
      continue;
    }
    output[trimmed.slice(0, index).trim()] = trimmed.slice(index + 1).trim();
  }
  return output;
}

interface SwitchProps {
  label: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
  disabled?: boolean;
  testId?: string;
  className?: string;
}

/** Accessible checkbox switch with the label on the same row. */
export function Switch({
  label,
  checked,
  onChange,
  disabled = false,
  testId,
  className,
}: SwitchProps) {
  return (
    <label className={`switch-row ${className ?? ""}`}>
      <input
        type="checkbox"
        aria-label={label}
        data-testid={testId}
        checked={checked}
        disabled={disabled}
        onChange={(event) => onChange(event.target.checked)}
      />
      <span className="switch-track" aria-hidden="true"><span /></span>
      <span className="switch-label">{label}</span>
    </label>
  );
}
