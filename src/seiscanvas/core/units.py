"""Explicit unit conversion. Unknown units are never silently guessed."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

import numpy as np

from seiscanvas.core.errors import UnitError

UnitCategory = Literal["depth", "time", "frequency", "velocity", "relative", "angle"]

_DEPTH_UNITS = {
    "km": 1.0,
    "kilometer": 1.0,
    "kilometers": 1.0,
    "kilometre": 1.0,
    "kilometres": 1.0,
    "m": 0.001,
    "meter": 0.001,
    "meters": 0.001,
    "metre": 0.001,
    "metres": 0.001,
}
_TIME_UNITS = {
    "s": 1.0,
    "sec": 1.0,
    "secs": 1.0,
    "second": 1.0,
    "seconds": 1.0,
    "ms": 1e-3,
    "millisecond": 1e-3,
    "milliseconds": 1e-3,
    "min": 60.0,
    "minute": 60.0,
    "minutes": 60.0,
    "h": 3600.0,
    "hr": 3600.0,
    "hour": 3600.0,
    "hours": 3600.0,
}
_FREQUENCY_UNITS = {
    "hz": 1.0,
    "hertz": 1.0,
    "khz": 1e3,
    "mhz": 1e6,
    "1/s": 1.0,
    "s-1": 1.0,
    "s^-1": 1.0,
}
_VELOCITY_UNITS = {
    "km/s": 1.0,
    "km s-1": 1.0,
    "km s^-1": 1.0,
    "kms-1": 1.0,
    "km/sec": 1.0,
    "kilometer per second": 1.0,
    "kilometers per second": 1.0,
    "kilometre per second": 1.0,
    "kilometres per second": 1.0,
    "m/s": 0.001,
    "m s-1": 0.001,
    "m s^-1": 0.001,
    "ms-1": 0.001,
    "m/sec": 0.001,
    "meter per second": 0.001,
    "meters per second": 0.001,
    "metre per second": 0.001,
    "metres per second": 0.001,
    "cm/s": 1e-5,
    "cm s-1": 1e-5,
    "cm s^-1": 1e-5,
}
_RELATIVE_UNITS = {
    "%": 1.0,
    "percent": 1.0,
    "percentage": 1.0,
    "pct": 1.0,
    "per cent": 1.0,
    "fraction": 100.0,
    "fractional": 100.0,
    "permille": 0.1,
    "per mille": 0.1,
    "‰": 0.1,
}
_ANGLE_UNITS = {
    "degree": 1.0,
    "degrees": 1.0,
    "deg": 1.0,
    "°": 1.0,
    "radian": 180.0 / math.pi,
    "radians": 180.0 / math.pi,
    "rad": 180.0 / math.pi,
}

_CATEGORY_MAPS: dict[UnitCategory, dict[str, float]] = {
    "depth": _DEPTH_UNITS,
    "time": _TIME_UNITS,
    "frequency": _FREQUENCY_UNITS,
    "velocity": _VELOCITY_UNITS,
    "relative": _RELATIVE_UNITS,
    "angle": _ANGLE_UNITS,
}

_CANONICAL = {
    "depth": "km",
    "time": "s",
    "frequency": "Hz",
    "velocity": "km/s",
    "relative": "%",
    "angle": "degree",
}


def _key(unit: str) -> str:
    return " ".join(str(unit).strip().lower().split())


@dataclass(frozen=True, slots=True)
class UnitConversion:
    """The exact conversion applied to values, recorded for provenance."""

    original: str
    canonical: str
    factor: float
    category: str | None
    conversion: str


def classify_unit(unit: str) -> tuple[UnitCategory, str, float] | None:
    """Return (category, canonical unit, multiplicative factor) or None."""

    key = _key(unit)
    for category, mapping in _CATEGORY_MAPS.items():
        if key in mapping:
            return category, _CANONICAL[category], mapping[key]
    return None


def unit_category(unit: str) -> UnitCategory | None:
    found = classify_unit(unit)
    return None if found is None else found[0]


def _as_array(values) -> np.ndarray:
    return np.asarray(values, dtype=np.float64)


def convert_depth(values, unit: str) -> tuple[np.ndarray, UnitConversion]:
    """Convert declared depth units to internal km."""

    found = classify_unit(unit)
    if found is None or found[0] != "depth":
        raise UnitError(f"depth unit {unit!r} is not a supported length unit (use km or m)")
    category, canonical, factor = found
    return _as_array(values) * factor, UnitConversion(
        original=unit,
        canonical=canonical,
        factor=factor,
        category=category,
        conversion=f"depth: {unit} -> {canonical} (x{factor})",
    )


def convert_period(values, unit: str) -> tuple[np.ndarray, UnitConversion]:
    """Convert period units (time, or explicitly declared frequency) to seconds."""

    found = classify_unit(unit)
    if found is None or found[0] not in {"time", "frequency"}:
        raise UnitError(f"period unit {unit!r} is not a supported time/frequency unit")
    category, canonical, factor = found
    array = _as_array(values)
    if category == "time":
        converted = array * factor
        description = f"period: {unit} -> s (x{factor})"
    else:
        with np.errstate(divide="ignore", invalid="ignore"):
            converted = 1.0 / (array * factor)
        description = f"period: frequency {unit} -> 1/f in s (factor {factor})"
    if np.any(np.isfinite(converted) & (converted <= 0)):
        raise UnitError("period values must be positive after unit conversion")
    return converted, UnitConversion(
        original=unit,
        canonical="s",
        factor=factor,
        category=category,
        conversion=description,
    )


def convert_angle(values, unit: str) -> tuple[np.ndarray, UnitConversion]:
    """Convert explicitly declared coordinate angle units to degrees."""

    found = classify_unit(unit)
    if found is None or found[0] != "angle":
        raise UnitError(f"coordinate angle unit {unit!r} is not supported")
    _, canonical, factor = found
    return _as_array(values) * factor, UnitConversion(
        original=unit,
        canonical=canonical,
        factor=factor,
        category="angle",
        conversion=f"angle: {unit} -> degree (x{factor})",
    )


def convert_variable_values(
    values,
    unit: str,
    representation: str,
) -> tuple[np.ndarray, UnitConversion]:
    """Convert velocity/relative units to the internal units.

    Unknown physical quantities are preserved unchanged with their declared
    unit: Stage 1 only defines physical conversions for velocity and relative
    velocity (plus the depth/period coordinate axes). This avoids silently
    treating unrelated scalars as velocities.
    """

    array = _as_array(values)
    found = classify_unit(unit)
    if found is None:
        if representation == "relative":
            raise UnitError(
                f"relative representation requires a relative unit (e.g. %), got {unit!r}"
            )
        return array, UnitConversion(
            original=unit,
            canonical=unit.strip(),
            factor=1.0,
            category=None,
            conversion="none (unrecognized unit preserved unchanged)",
        )

    category, canonical, factor = found
    if category == "velocity":
        if representation == "relative":
            raise UnitError(
                "representation='relative' is incompatible with a velocity unit; use %/fraction"
            )
        return array * factor, UnitConversion(
            original=unit,
            canonical=canonical,
            factor=factor,
            category=category,
            conversion=f"velocity: {unit} -> {canonical} (x{factor})",
        )
    if category == "relative":
        if representation == "absolute":
            raise UnitError(
                "representation='absolute' is incompatible with a relative unit; "
                "use a velocity unit or set representation='relative'"
            )
        return array * factor, UnitConversion(
            original=unit,
            canonical=canonical,
            factor=factor,
            category=category,
            conversion=f"relative: {unit} -> {canonical} (x{factor})",
        )

    if representation == "relative":
        raise UnitError(
            f"representation='relative' requires a relative unit (e.g. %), got {unit!r}"
        )

    # Other quantities are valid data but are not converted or used for
    # absolute/relative velocity transforms.
    return array, UnitConversion(
        original=unit,
        canonical=unit.strip(),
        factor=1.0,
        category=category,
        conversion=f"none (unit {unit!r} retained for non-velocity quantity)",
    )


def is_velocity_unit(unit: str) -> bool:
    return unit_category(unit) == "velocity"


def is_relative_unit(unit: str) -> bool:
    return unit_category(unit) == "relative"
