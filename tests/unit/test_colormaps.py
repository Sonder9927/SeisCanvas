from __future__ import annotations

import numpy as np
import pytest
from matplotlib.colors import to_rgba

from seiscanvas.render.colormaps import (
    BUILTIN_COLORMAPS,
    ColormapError,
    cpt_name_conflict,
    find_cpt_duplicate,
    list_colormaps,
    load_cpt,
    parse_cpt,
    resolve_colormap,
)


def test_whitelist_contains_verified_default_and_scientific_colormaps() -> None:
    names = [entry.name for entry in list_colormaps()]
    for required in [
        "RdBu",
        "RdYlBu",
        "coolwarm",
        "vik",
        "roma",
        "CET_D1",
        "CMasher fusion",
        "curl",
        "delta",
        "balance",
        "Spectral",
        "jet",
        "turbo",
    ]:
        assert required in names
    # seis cannot be identified with matplotlib seismic without the original
    # asset, so it is deliberately not exposed as a fake canonical name.
    assert "seis" not in names
    api = [entry.as_api() for entry in BUILTIN_COLORMAPS]
    assert all(len(item["swatch"]) == 17 for item in api)
    assert all(item["swatch"][0] != item["swatch"][-1] for item in api)


def test_default_rdbu_unchanged_direction_and_reverse_swaps_it() -> None:
    normal, descriptor = resolve_colormap("RdBu")
    reversed_cmap, _ = resolve_colormap("RdBu", reverse=True)
    assert descriptor["identifier"] == "colorbrewer:RdBu"
    low = to_rgba(normal(0.0))
    high = to_rgba(normal(1.0))
    # ColorBrewer RdBu's original direction is low red → high blue. The design
    # pins "RdBu, not RdBu_r", so this direction must not be silently swapped.
    assert low[0] > low[2]  # low end is red
    assert high[2] > high[0]  # high end is blue
    assert to_rgba(reversed_cmap(0.0)) == pytest.approx(high)
    assert to_rgba(reversed_cmap(1.0)) == pytest.approx(low)
    # The default is RdBu, not the reversed RdBu_r.
    assert descriptor["name"] == "RdBu"
    with pytest.raises(ColormapError, match="whitelist"):
        resolve_colormap("not-a-real-colormap")


def test_parse_continuous_cpt_and_special_colours() -> None:
    text = (
        "# COLOR_MODEL = RGB\n"
        "0 255 0 0 10 0 0 255\n"
        "B 255 255 255\n"
        "F 0 0 0\n"
        "N 128 128 128\n"
    )
    cpt = parse_cpt(text, name="demo")
    assert cpt.low == 0.0 and cpt.high == 10.0 and not cpt.discontinuous
    assert cpt.background == pytest.approx((1.0, 1.0, 1.0, 1.0))
    assert cpt.missing == pytest.approx((128 / 255, 128 / 255, 128 / 255, 1.0))
    cmap = cpt.to_matplotlib()
    assert to_rgba(cmap(0.0)) == pytest.approx((1.0, 0.0, 0.0, 1.0))
    assert to_rgba(cmap(0.5)) == pytest.approx((0.5, 0.0, 0.5, 1.0), abs=0.03)
    assert to_rgba(cmap(1.0)) == pytest.approx((0.0, 0.0, 1.0, 1.0))
    assert to_rgba(cmap(np.nan)) == pytest.approx(cpt.missing)
    assert to_rgba(cmap(-1.0)) == pytest.approx((1.0, 1.0, 1.0, 1.0))  # under
    assert to_rgba(cmap(11.0)) == pytest.approx((0.0, 0.0, 0.0, 1.0))  # over
    assert cpt.sha256 == __import__("hashlib").sha256(text.encode()).hexdigest()


def test_parse_slash_rgb_and_hsv_cpt_colours() -> None:
    rgb = parse_cpt("0 255/0/0 5 0/255/0\n")
    assert rgb.stops[0][1] == pytest.approx((1.0, 0.0, 0.0, 1.0))
    assert rgb.stops[1][1] == pytest.approx((0.0, 1.0, 0.0, 1.0))
    hsv = parse_cpt("# COLOR_MODEL = HSV\n0 0/1/1 10 120/1/1\n")
    assert hsv.color_model == "HSV"
    assert hsv.stops[0][1] == pytest.approx((1.0, 0.0, 0.0, 1.0))
    assert hsv.stops[1][1] == pytest.approx((0.0, 1.0, 0.0, 1.0), abs=1e-9)


def test_parse_discrete_jump_cpt() -> None:
    text = (
        "0 255 0 0 5 255 0 0\n"
        "5 0 0 255 10 0 0 255\n"
    )
    cpt = parse_cpt(text, name="discrete")
    assert cpt.discontinuous
    cmap = cpt.to_matplotlib()
    low = to_rgba(cmap(0.24))
    high = to_rgba(cmap(0.76))
    assert low[0] > low[2]  # red side
    assert high[2] > high[0]  # blue side
    assert low[0] > low[2] + 0.5
    assert high[2] > high[0] + 0.5


def test_cpt_files_load_with_stable_hash_and_clear_errors(tmp_path) -> None:
    path = tmp_path / "demo.cpt"
    path.write_text("0 0 0 0 1 255 255 255\nN 128 128 128\n", encoding="utf-8")
    loaded = load_cpt(path, name="demo")
    assert loaded.name == "demo" and loaded.source_path == str(path)
    assert loaded.sha256 == __import__("hashlib").sha256(path.read_bytes()).hexdigest()
    colormap, descriptor = resolve_colormap("demo", cpt_path=path)
    assert descriptor["identifier"] == "cpt:demo"
    assert to_rgba(colormap(0.0)) == pytest.approx((0.0, 0.0, 0.0, 1.0))

    with pytest.raises(ColormapError, match="at least two"):
        parse_cpt("0 255 0 0\n")
    with pytest.raises(ColormapError, match="cannot parse"):
        parse_cpt("x 255 0 0 1 0 255 0\n")
    with pytest.raises(ColormapError, match="non-zero"):
        parse_cpt("0 255 0 0 0 0 255 0\n")
    with pytest.raises(ColormapError, match="COLOR_MODEL"):
        parse_cpt("# COLOR_MODEL = CMYK\n0 1 1 1 1 1 1 1\n")
    with pytest.raises(ColormapError, match="cannot read"):
        load_cpt(tmp_path / "missing.cpt")


def test_normalized_cpt_duplicates_ignore_the_z_range_but_require_exact_palette() -> None:
    alpha = parse_cpt("0 0 0 255 1 255 0 0\n", name="alpha")
    same_normalized = parse_cpt("0 0 0 255 10 255 0 0\n", name="beta")
    different = parse_cpt("0 0 255 0 1 0 0 255\n", name="gamma")

    duplicate = find_cpt_duplicate(same_normalized, {"alpha": alpha})
    assert duplicate is not None
    assert duplicate["kind"] == "imported" and duplicate["name"] == "alpha"
    assert find_cpt_duplicate(different, {"alpha": alpha}) is None
    conflicting_name = parse_cpt("0 0 255 0 1 0 0 255\n", name="alpha")
    assert "alpha" in (cpt_name_conflict(conflicting_name, {"alpha": alpha}) or "")
    assert "RdBu" in (cpt_name_conflict(parse_cpt("0 0 255 0 1 0 0 255\n", name="RdBu"), {}) or "")


def test_cpt_duplicate_of_builtin_is_proven_by_normalized_samples() -> None:
    colormap, _ = resolve_colormap("RdBu")
    colours = np.asarray(colormap(np.linspace(0.0, 1.0, 256)), dtype=float)
    lines = ["# COLOR_MODEL = RGB"]
    lines.extend(
        f"{index} {red:.12f} {green:.12f} {blue:.12f}"
        for index, (red, green, blue) in enumerate(colours[:, :3])
    )
    duplicate_src = parse_cpt("\n".join(lines), name="RdBu copy")
    duplicate = find_cpt_duplicate(duplicate_src, {})
    assert duplicate is not None
    assert duplicate["kind"] == "builtin" and duplicate["name"] == "RdBu"

    # An endpoint change is enough to refuse automatic deduplication.
    changed = duplicate_src.stops[0][1]
    tweaked = tuple(min(1.0, component + 0.02) if i == 0 else component for i, component in enumerate(changed))
    changed_src = parse_cpt(
        "\n".join([f"{duplicate_src.low:.12f} {tweaked[0]:.12f} {tweaked[1]:.12f} {tweaked[2]:.12f}", "1 0 0 1"]),
        name="not RdBu",
    )
    assert find_cpt_duplicate(changed_src, {}) is None
