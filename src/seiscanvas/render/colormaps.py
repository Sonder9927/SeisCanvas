"""Curated colormap registry and GMT CPT reader.

The v0.1.0 selector shows only verified canonical names. ``cmap`` is the
registry for the scientific libraries; Matplotlib's colormap is derived from
that same object so a displayed name and an exported swatch cannot diverge.
"""

from __future__ import annotations

import colorsys
import hashlib
import math
import pathlib
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import cmap
import numpy as np
from matplotlib.colors import LinearSegmentedColormap, to_hex


class ColormapError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class ColormapDescriptor:
    name: str
    identifier: str
    source: str
    category: str

    def as_api(self) -> dict[str, Any]:
        colormap = _builtin(self.identifier)
        samples = colormap(np.linspace(0.0, 1.0, 17))
        return {
            "name": self.name,
            "identifier": self.identifier,
            "source": self.source,
            "category": self.category,
            "swatch": [to_hex(colour) for colour in samples],
        }


BUILTIN_COLORMAPS: tuple[ColormapDescriptor, ...] = (
    ColormapDescriptor("RdBu", "colorbrewer:RdBu", "ColorBrewer", "diverging"),
    ColormapDescriptor("RdYlBu", "colorbrewer:RdYlBu", "ColorBrewer", "diverging"),
    ColormapDescriptor("coolwarm", "matplotlib:coolwarm", "Matplotlib", "diverging"),
    ColormapDescriptor("vik", "crameri:vik", "Scientific Colour Maps", "diverging"),
    ColormapDescriptor("roma", "crameri:roma", "Scientific Colour Maps", "diverging"),
    ColormapDescriptor("CET_D1", "colorcet:cet_d1", "ColorCET", "diverging"),
    ColormapDescriptor("CMasher fusion", "cmasher:fusion", "CMasher", "sequential"),
    ColormapDescriptor("curl", "cmocean:curl", "CMOcean", "sequential"),
    ColormapDescriptor("delta", "cmocean:delta", "CMOcean", "sequential"),
    ColormapDescriptor("balance", "cmocean:balance", "CMOcean", "diverging"),
    ColormapDescriptor("Spectral", "colorbrewer:spectral", "ColorBrewer", "diverging"),
    ColormapDescriptor("jet", "matlab:jet", "Matplotlib/MATLAB", "rainbow"),
    ColormapDescriptor("turbo", "google:turbo", "Google", "rainbow"),
)

_BY_NAME = {entry.name: entry for entry in BUILTIN_COLORMAPS}
_BY_ID = {entry.identifier: entry for entry in BUILTIN_COLORMAPS}
# The design whitelist names ``seis`` historically. The installed registry has
# only ``matplotlib:seismic``; without the original asset we do not silently
# equate them. This is intentionally visible to callers and in STAGE-2.
UNRESOLVED_WHITELIST = ("seis",)


def list_colormaps() -> list[ColormapDescriptor]:
    return list(BUILTIN_COLORMAPS)


@lru_cache(maxsize=64)
def _builtin(identifier: str):
    return cmap.Colormap(identifier).to_mpl()


def _require_builtin(name: str) -> ColormapDescriptor:
    descriptor = _BY_NAME.get(name) or _BY_ID.get(name)
    if descriptor is None:
        raise ColormapError(
            "unknown_colormap",
            f"colormap {name!r} is not in the verified v0.1.0 selector whitelist",
        )
    return descriptor


@dataclass(frozen=True, slots=True)
class CptColormap:
    """Parsed GMT CPT, including source hash and special colours."""

    name: str
    stops: tuple[tuple[float, tuple[float, float, float, float]], ...]
    background: tuple[float, float, float, float] | None
    foreground: tuple[float, float, float, float] | None
    missing: tuple[float, float, float, float] | None
    color_model: str
    sha256: str
    source_path: str | None = None
    discontinuous: bool = False

    @property
    def low(self) -> float:
        return min(stop[0] for stop in self.stops)

    @property
    def high(self) -> float:
        return max(stop[0] for stop in self.stops)

    def to_matplotlib(self):
        low, high = self.low, self.high
        span = high - low
        if span <= 0:
            raise ColormapError("invalid_cpt", "CPT has no finite non-zero value range")
        entries = [((value - low) / span, rgba) for value, rgba in self.stops]
        # Multiple entries at one position encode the discontinuity declared by
        # adjacent CPT colours. Matplotlib's piecewise-linear colormap supports
        # repeated positions; the last entry at a position wins for the lookup
        # table, while colour-bar boundaries remain represented by stops.
        colormap = LinearSegmentedColormap.from_list(
            f"cpt:{self.name}", entries, N=256
        )
        extremes: dict[str, Any] = {
            "bad": self.missing if self.missing is not None else (0.0, 0.0, 0.0, 0.0)
        }
        if self.background is not None:
            extremes["under"] = self.background
        if self.foreground is not None:
            extremes["over"] = self.foreground
        return colormap.with_extremes(**extremes)

    def swatch(self, count: int = 17) -> list[str]:
        colormap = self.to_matplotlib()
        return [to_hex(colour) for colour in colormap(np.linspace(0.0, 1.0, count))]

    def as_api(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "identifier": f"cpt:{self.name}",
            "source": "GMT CPT",
            "category": "custom",
            "swatch": self.swatch(),
            "sha256": self.sha256,
            "cpt_id": self.sha256,
            "color_model": self.color_model,
            "discrete": self.discontinuous,
            "source_path": self.source_path,
        }


def _rgba(value: float, color_model: str) -> tuple[float, float, float, float]:
    if not all(math.isfinite(component) for component in value):
        raise ColormapError("invalid_cpt", "CPT contains a non-finite colour component")
    if color_model == "HSV":
        # GMT HSV recipes use hue 0..360, saturation/value 0..1. Permit the
        # common 0..1 hue convention for hand-written files as well.
        hue = value[0] / 360.0 if value[0] > 1.0 else value[0]
        red, green, blue = colorsys.hsv_to_rgb(hue % 1.0, min(1.0, max(0.0, value[1])), min(1.0, max(0.0, value[2])))
        return red, green, blue, 1.0
    if color_model == "RGB":
        scale = 255.0 if max(value[:3]) > 1.0 else 1.0
        return (
            min(1.0, max(0.0, value[0] / scale)),
            min(1.0, max(0.0, value[1] / scale)),
            min(1.0, max(0.0, value[2] / scale)),
            1.0,
        )
    raise ColormapError("invalid_cpt", f"unsupported CPT COLOR_MODEL {color_model!r}")


def _parse_color_tokens(
    tokens: list[str], start: int, color_model: str
) -> tuple[tuple[float, float, float, float], int]:
    if start >= len(tokens):
        raise ColormapError("invalid_cpt", "CPT colour is missing after a z value")
    token = tokens[start]
    parts = token.split("/")
    if len(parts) >= 3:
        try:
            components = [float(part) for part in parts[:3]]
        except ValueError as exc:
            raise ColormapError("invalid_cpt", f"cannot parse CPT colour {token!r}") from exc
        return _rgba(components, color_model), start + 1
    if start + 2 >= len(tokens):
        raise ColormapError("invalid_cpt", f"cannot parse CPT colour near {token!r}")
    try:
        components = [float(tokens[start]), float(tokens[start + 1]), float(tokens[start + 2])]
    except ValueError as exc:
        raise ColormapError("invalid_cpt", f"cannot parse CPT colour near {token!r}") from exc
    return _rgba(components, color_model), start + 3


def parse_cpt(text: str, *, name: str = "custom", source_path: str | None = None) -> CptColormap:
    """Parse common GMT CPT colour-stop syntax.

    Supports RGB/HSV, slash-separated or three-token colours, continuous
    segments and discrete jumps (duplicate z values with different colours),
    plus B/F/N special colours. Unknown non-comment syntax raises a specific
    :class:`ColormapError` instead of silently becoming a different palette.
    """

    color_model = "RGB"
    for line in text.splitlines():
        if "COLOR_MODEL" in line.upper():
            match = re.search(r"COLOR_MODEL\s*=\s*(\S+)", line, re.IGNORECASE)
            if match:
                model = match.group(1).strip().upper()
                if model not in {"RGB", "HSV"}:
                    raise ColormapError(
                        "invalid_cpt", f"unsupported CPT COLOR_MODEL {model!r}"
                    )
                color_model = model
    stops: list[tuple[float, tuple[float, float, float, float]]] = []
    background = foreground = missing = None
    for line_number, raw in enumerate(text.splitlines(), start=1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        tokens = line.split()
        head = tokens[0].upper()
        if head in {"B", "F", "N"}:
            colour, end = _parse_color_tokens(tokens, 1, color_model)
            if end != len(tokens):
                raise ColormapError(
                    "invalid_cpt", f"CPT line {line_number}: unexpected tokens after {head}"
                )
            if head == "B":
                background = colour
            elif head == "F":
                foreground = colour
            else:
                missing = colour
            continue
        index = 0
        while index < len(tokens):
            try:
                z_value = float(tokens[index])
            except ValueError as exc:
                if stops:
                    # Annotation text after a colour is not a colour stop.
                    break
                raise ColormapError(
                    "invalid_cpt", f"CPT line {line_number}: cannot parse z value {tokens[index]!r}"
                ) from exc
            index += 1
            colour, index = _parse_color_tokens(tokens, index, color_model)
            if not math.isfinite(z_value):
                raise ColormapError("invalid_cpt", f"CPT line {line_number}: non-finite z value")
            stops.append((z_value, colour))
        if index == 0 and tokens:
            raise ColormapError("invalid_cpt", f"CPT line {line_number}: no colour stops")
    if len(stops) < 2:
        raise ColormapError(
            "invalid_cpt", "CPT must define at least two (z, colour) stops"
        )
    stops.sort(key=lambda item: item[0])
    values = [item[0] for item in stops]
    if len(set(values)) < 2:
        raise ColormapError("invalid_cpt", "CPT must cover a non-zero z range")
    discontinuous = any(
        a[0] == b[0] and a[1] != b[1] for a, b in zip(stops, stops[1:], strict=False)
    )
    if discontinuous:
        # Merge exact duplicates only where the source actually repeats a colour.
        cleaned: list[tuple[float, tuple[float, float, float, float]]] = []
        for value, colour in stops:
            if cleaned and cleaned[-1][0] == value and cleaned[-1][1] == colour:
                continue
            cleaned.append((value, colour))
        stops = cleaned
    return CptColormap(
        name=name,
        stops=tuple(stops),
        background=background,
        foreground=foreground,
        missing=missing,
        color_model=color_model,
        sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
        source_path=source_path,
        discontinuous=discontinuous,
    )


def load_cpt(path: pathlib.Path | str, *, name: str | None = None) -> CptColormap:
    file_path = pathlib.Path(path)
    try:
        data = file_path.read_bytes()
    except OSError as exc:
        raise ColormapError("cpt_unreadable", f"cannot read CPT {file_path}: {exc}") from exc
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ColormapError("invalid_cpt", f"CPT {file_path} is not UTF-8 text") from exc
    parsed = parse_cpt(text, name=name or file_path.stem, source_path=str(file_path))
    return CptColormap(
        name=parsed.name,
        stops=parsed.stops,
        background=parsed.background,
        foreground=parsed.foreground,
        missing=parsed.missing,
        color_model=parsed.color_model,
        sha256=hashlib.sha256(data).hexdigest(),
        source_path=str(file_path),
        discontinuous=parsed.discontinuous,
    )


def resolve_colormap(
    name: str,
    *,
    reverse: bool = False,
    cpt_path: pathlib.Path | str | None = None,
    cpt_id: str | None = None,
    base_dir: pathlib.Path | None = None,
):
    """Return a Matplotlib colormap and source metadata for a project setting.

    A persisted ``cpt_id`` is authoritative and resolved from the project store.
    A missing stable reference raises an explicit ``cpt_missing`` error and is
    never replaced by a same-named built-in or by an old path.
    """

    if cpt_id is not None:
        from seiscanvas.render.cpt_store import load_persisted_cpt

        cpt = load_persisted_cpt(base_dir, cpt_id)
        colormap = cpt.to_matplotlib()
        if reverse:
            colormap = colormap.reversed()
        return colormap, cpt.as_api()
    if cpt_path is not None:
        path = pathlib.Path(cpt_path)
        if not path.is_absolute() and base_dir is not None:
            path = base_dir / path
        cpt = load_cpt(path, name=name)
        colormap = cpt.to_matplotlib()
        if reverse:
            colormap = colormap.reversed()
        return colormap, cpt.as_api()
    descriptor = _require_builtin(name)
    colormap = _builtin(descriptor.identifier)
    if reverse:
        colormap = colormap.reversed()
    return colormap, descriptor.as_api()


def _normalized_stops(cpt: CptColormap) -> tuple[tuple[float, tuple[float, float, float, float]], ...]:
    span = cpt.high - cpt.low
    if span <= 0:
        raise ColormapError("invalid_cpt", "CPT must cover a non-zero z range")
    return tuple(
        (float((level - cpt.low) / span), tuple(float(component) for component in colour))
        for level, colour in cpt.stops
    )


def _optional_rgba_equal(
    left: tuple[float, float, float, float] | None,
    right: tuple[float, float, float, float] | None,
) -> bool:
    if left is None or right is None:
        return left is None and right is None
    return bool(np.allclose(np.asarray(left), np.asarray(right), rtol=0.0, atol=1e-9))


def _cpt_palettes_equal(left: CptColormap, right: CptColormap) -> bool:
    """Prove two CPTs encode the same normalized palette and special slots."""

    left_stops = _normalized_stops(left)
    right_stops = _normalized_stops(right)
    if len(left_stops) != len(right_stops) or left.discontinuous != right.discontinuous:
        return False
    for (left_level, left_colour), (right_level, right_colour) in zip(
        left_stops, right_stops, strict=True
    ):
        if not math.isclose(left_level, right_level, rel_tol=0.0, abs_tol=1e-9):
            return False
        if not np.allclose(left_colour, right_colour, rtol=0.0, atol=1e-9):
            return False
    for field in ("background", "foreground", "missing"):
        if not _optional_rgba_equal(getattr(left, field), getattr(right, field)):
            return False
    return True


def _builtin_duplicate(cpt: CptColormap) -> ColormapDescriptor | None:
    """Conservatively match a CPT against built-in palette functions.

    The comparison covers all 256 normalized samples plus the CPT's endpoints
    and segment boundaries.  A CPT that declares B/F/N colours is not equated
    with a built-in because those out-of-range semantics differ; this avoids
    silently dropping user-specified special colours.
    """

    if any(value is not None for value in (cpt.background, cpt.foreground, cpt.missing)):
        return None
    normalized = _normalized_stops(cpt)
    positions = np.unique(
        np.concatenate((np.linspace(0.0, 1.0, 257), np.asarray([item[0] for item in normalized])))
    )
    samples = np.asarray(cpt.to_matplotlib()(positions), dtype=float)
    for descriptor in BUILTIN_COLORMAPS:
        candidate = np.asarray(_builtin(descriptor.identifier)(positions), dtype=float)
        if candidate.shape == samples.shape and np.allclose(
            samples, candidate, rtol=0.0, atol=1e-6
        ):
            return descriptor
    return None


def find_cpt_duplicate(
    cpt: CptColormap, imported: dict[str, CptColormap] | None = None
) -> dict[str, str | None] | None:
    """Return the canonical existing palette for a proven CPT duplicate.

    The result is either a built-in descriptor or one previously imported CPT.
    ``None`` means no exact normalized-palette match; name similarity alone is
    never used for deduplication.
    """

    builtin = _builtin_duplicate(cpt)
    if builtin is not None:
        return {
            "kind": "builtin",
            "name": builtin.name,
            "identifier": builtin.identifier,
            "source": builtin.source,
            "source_path": None,
        }
    for existing in (imported or {}).values():
        if _cpt_palettes_equal(cpt, existing):
            return {
                "kind": "imported",
                "name": existing.name,
                "identifier": f"cpt:{existing.name}",
                "source": "GMT CPT",
                "source_path": existing.source_path,
            }
    return None


def cpt_name_conflict(
    cpt: CptColormap, imported: dict[str, CptColormap] | None = None
) -> str | None:
    """Return why a new CPT name would overwrite an existing palette, or None.

    A same-name CPT with an identical normalized palette is handled as a
    duplicate *before* this check.  This function therefore only labels actual
    conflicts: the caller must reject them visibly instead of replacing an
    existing built-in/imported name.
    """

    folded = cpt.name.strip().casefold()
    for descriptor in BUILTIN_COLORMAPS:
        if descriptor.name.strip().casefold() == folded:
            return f"built-in colormap {descriptor.name!r}"
    for name in (imported or {}):
        if name.strip().casefold() == folded:
            return f"imported colormap {name!r}"
    return None


__all__ = [
    "BUILTIN_COLORMAPS",
    "UNRESOLVED_WHITELIST",
    "ColormapDescriptor",
    "ColormapError",
    "CptColormap",
    "cpt_name_conflict",
    "find_cpt_duplicate",
    "list_colormaps",
    "load_cpt",
    "parse_cpt",
    "resolve_colormap",
]
