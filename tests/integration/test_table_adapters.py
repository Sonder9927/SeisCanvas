from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pytest

from seiscanvas.core.errors import DataValidationError
from seiscanvas.core.interpolation import sample_points
from seiscanvas.io.table_model import load_table_model
from seiscanvas.io.tables import read_table_file
from seiscanvas.project.schema import ModelSettings


def _settings(path: str, **overrides) -> ModelSettings:
    data = {
        "id": "synthetic",
        "name": "Synthetic table model",
        "path": path,
        "format": "table",
        "header": False,
        "delimiter": "whitespace",
        "columns": ["longitude", "latitude", "vs"],
        "units": {"vs": "km/s"},
        "representation": "absolute",
        "topology": "grid",
    }
    data.update(overrides)
    return ModelSettings(**data)


def test_table_reader_headerless_whitespace_comments_missing_and_ignore() -> None:
    path = Path(__file__).parent / "unused"
    import tempfile

    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "data.dat"
        path.write_text(
            "# comment line\n"
            "0 10 1.5 999\n"
            "\n"
            "1 10 2.5 999   # inline comment\n"
            "0 11 n/a 999\n"
            "1 11 4.5 999\n",
            encoding="utf-8",
        )
        table = read_table_file(
            path,
            header=False,
            delimiter="whitespace",
            columns=["lon", "lat", "vs", "ignore"],
            comment="#",
            missing_values=["n/a"],
        )
        assert set(table.columns) == {"longitude", "latitude", "vs"}
        np.testing.assert_allclose(table.columns["longitude"], [0, 1, 0, 1])
        assert np.isnan(table.columns["vs"][2])
        assert table.line_numbers == (2, 4, 5, 6)


def test_table_reader_header_mapping_quoted_csv_and_missing_values() -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "data.csv"
        path.write_text(
            'x;y;velocity;note\n0;"10";1.5;"first"\n1;10;-9999;"second"\n',
            encoding="utf-8",
        )
        table = read_table_file(
            path,
            header=True,
            delimiter=";",
            columns={
                "x": "longitude",
                "y": "latitude",
                "velocity": "vs",
                "note": "ignore",
            },
            missing_values=["-9999"],
        )
        assert set(table.columns) == {"longitude", "latitude", "vs"}
        assert table.columns["latitude"].tolist() == [10.0, 10.0]
        assert np.isnan(table.columns["vs"][1])


def test_table_reader_errors_are_user_actionable() -> None:
    import tempfile

    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "data.dat"
        path.write_text("0 1 2\n3 x 4\n", encoding="utf-8")
        with pytest.raises(DataValidationError, match=r"data\.dat:2|line"):
            read_table_file(path, columns=["lon", "lat", "vs"])
        path.write_text("0 1 2\n3 4\n", encoding="utf-8")
        with pytest.raises(DataValidationError, match="expected 3 fields"):
            read_table_file(path, columns=["lon", "lat", "vs"])
        path.write_text("0 1 2\n", encoding="utf-8")
        with pytest.raises(DataValidationError, match="columns is required"):
            read_table_file(path)
        with pytest.raises(DataValidationError, match="same role"):
            read_table_file(path, columns=["lon", "lon", "vs"])


def test_shuffled_rows_are_rebuilt_onto_a_nonuniform_rectilinear_grid(tmp_path: Path) -> None:
    lon = np.array([0.0, 0.5, 2.0, 5.0])
    lat = np.array([0.0, 1.0, 4.0])
    rows = []
    for y in lat:
        for x in lon:
            rows.append(f"{x} {y} {3.0 + 2.0 * x - 0.5 * y}")
    order = np.random.default_rng(42).permutation(len(rows))
    path = tmp_path / "shuffled.dat"
    path.write_text("\n".join(rows[i] for i in order) + "\n", encoding="utf-8")
    model = load_table_model(
        _settings(str(path), units={"vs": "km/s"}),
        tmp_path,
    )
    assert model.topology.kind == "rectilinear_grid"
    np.testing.assert_array_equal(model.dataset["longitude"].values, lon)
    np.testing.assert_array_equal(model.dataset["latitude"].values, lat)
    assert model.dataset["vs"].dims == ("latitude", "longitude")
    expected = 3.0 + 2.0 * lon[np.newaxis, :] - 0.5 * lat[:, np.newaxis]
    np.testing.assert_allclose(model.dataset["vs"].values, expected)
    for x, y in [(1.25, 2.2), (0.25, 0.25), (4.0, 3.5)]:
        actual = float(np.asarray(sample_points(model, "vs", x, y)))
        assert actual == pytest.approx(3.0 + 2.0 * x - 0.5 * y, abs=1e-12)
    assert model.provenance.longitude_branch == (0.0, 5.0)
    assert model.provenance.sources[0].sha256


def test_duplicate_identical_rows_collapse_but_conflicting_duplicates_are_rejected(
    tmp_path: Path,
) -> None:
    base = ["0 0 1", "1 0 2", "0 1 3", "1 1 4"]
    path = tmp_path / "duplicate.dat"
    path.write_text("\n".join([*base, "1 1 4"]) + "\n", encoding="utf-8")
    model = load_table_model(_settings(str(path)), tmp_path)
    assert model.dataset["vs"].values.tolist() == [[1.0, 2.0], [3.0, 4.0]]
    assert any("duplicate" in note for note in model.provenance.notes)

    path.write_text("\n".join([*base, "1 1 99"]) + "\n", encoding="utf-8")
    with pytest.raises(DataValidationError, match="conflicting values"):
        load_table_model(_settings(str(path)), tmp_path)


def test_missing_node_is_preserved_as_nan_and_not_filled_by_table_adapter(tmp_path: Path) -> None:
    path = tmp_path / "hole.dat"
    path.write_text("0 0 1\n1 0 2\n0 1 3\n", encoding="utf-8")
    model = load_table_model(_settings(str(path)), tmp_path)
    assert model.dataset["vs"].shape == (2, 2)
    assert np.isnan(model.dataset["vs"].values[1, 1])
    assert any("missing grid nodes" in note for note in model.provenance.notes)
    assert np.isnan(float(np.asarray(sample_points(model, "vs", 0.7, 0.7))))
    assert float(np.asarray(sample_points(model, "vs", 0.0, 0.0))) == pytest.approx(1.0)


def test_multi_file_periods_use_explicit_metadata_not_filename_inference(tmp_path: Path) -> None:
    lon = np.array([0.0, 1.0])
    lat = np.array([0.0, 1.0])
    for label, _period, base in [("f010", 10.0, 2.0), ("f020", 20.0, 5.0)]:
        lines = []
        for y in lat:
            for x in lon:
                lines.append(f"{x} {y} {base + x + y}")
        (tmp_path / f"{label}.dat").write_text("\n".join(lines) + "\n", encoding="utf-8")
    settings = ModelSettings(
        id="rayleigh",
        name="Rayleigh",
        format="table",
        header=False,
        delimiter="whitespace",
        columns=["longitude", "latitude", "phase_velocity"],
        units={"period": "s", "phase_velocity": "km/s"},
        representation="absolute",
        topology="grid",
        files=[
            {"path": "f010.dat", "period": 10},
            {"path": "f020.dat", "period": 20},
        ],
    )
    model = load_table_model(settings, tmp_path)
    assert model.topology.level_axis == "period"
    assert model.dataset["period"].values.tolist() == [10.0, 20.0]
    assert model.dataset["phase_velocity"].dims == ("period", "latitude", "longitude")
    np.testing.assert_allclose(
        model.dataset["phase_velocity"].values[1],
        5.0 + lon[np.newaxis, :] + lat[:, np.newaxis],
    )
    assert [source.level_value for source in model.provenance.sources] == [10.0, 20.0]
    assert len({source.sha256 for source in model.provenance.sources}) == 2
    # The files' own values determine the result; no f010=10 s inference is used.
    assert float(
        np.asarray(sample_points(model, "phase_velocity", 0.5, 0.5, levels=15.0))
    ) == pytest.approx((2.0 + 1.0) * 0.5 + (5.0 + 1.0) * 0.5)


def test_file_level_metadata_disagreement_is_detected(tmp_path: Path) -> None:
    path = tmp_path / "level.dat"
    path.write_text("0 0 10 1\n1 0 10 2\n0 1 10 3\n1 1 10 4\n", encoding="utf-8")
    settings = ModelSettings(
        id="m",
        name="m",
        format="table",
        header=False,
        columns=["lon", "lat", "depth", "vs"],
        units={"depth": "km", "vs": "km/s"},
        representation="absolute",
        topology="grid",
        files=[{"path": "level.dat", "depth": 20}],
    )
    with pytest.raises(DataValidationError, match="disagrees"):
        load_table_model(settings, tmp_path)


def test_depth_sign_and_unit_conversion_for_model_axes(tmp_path: Path) -> None:
    path = tmp_path / "up.dat"
    path.write_text(
        "0 0 1000 1\n1 0 1000 2\n0 1 1000 3\n1 1 1000 4\n"
        "0 0 2000 5\n1 0 2000 6\n0 1 2000 7\n1 1 2000 8\n",
        encoding="utf-8",
    )
    settings = ModelSettings(
        id="m",
        name="m",
        path=str(path),
        format="table",
        header=False,
        columns=["lon", "lat", "depth", "vs"],
        units={"depth": "m", "vs": "m/s"},
        representation="absolute",
        depth_positive="up",
        topology="grid",
    )
    model = load_table_model(settings, tmp_path)
    assert model.dataset["depth"].values.tolist() == [-2.0, -1.0]
    np.testing.assert_allclose(model.dataset["vs"].values[1], [[0.001, 0.002], [0.003, 0.004]])
    assert model.variable_metadata("vs").units == "km/s"
    assert model.variable_metadata("vs").original_units == "m/s"


def test_stage1_table_requires_depth_and_variable_units_and_rejects_bad_units(
    tmp_path: Path,
) -> None:
    path = tmp_path / "d.dat"
    path.write_text(
        "0 0 0 1\n1 0 0 2\n0 1 0 3\n1 1 0 4\n0 0 10 5\n1 0 10 6\n0 1 10 7\n1 1 10 8\n",
        encoding="utf-8",
    )
    base = dict(
        id="m",
        name="m",
        path=str(path),
        format="table",
        header=False,
        columns=["lon", "lat", "depth", "vs"],
        representation="absolute",
        topology="grid",
    )
    with pytest.raises(DataValidationError, match="units.depth"):
        load_table_model(ModelSettings(**base, units={"vs": "km/s"}), tmp_path)
    with pytest.raises(DataValidationError, match="units.vs"):
        load_table_model(ModelSettings(**base, units={"depth": "km"}), tmp_path)
    with pytest.raises(DataValidationError, match="depth unit"):
        load_table_model(ModelSettings(**base, units={"depth": "furlong", "vs": "km/s"}), tmp_path)
    with pytest.raises(DataValidationError, match="relative"):
        load_table_model(
            ModelSettings(
                **{**base, "representation": "relative"},
                units={"depth": "km", "vs": "km/s"},
            ),
            tmp_path,
        )
    with pytest.raises(DataValidationError, match="unknown fields"):
        load_table_model(
            ModelSettings(
                **base,
                units={"depth": "km", "vs": "km/s", "typo": "km/s"},
            ),
            tmp_path,
        )


def test_dateline_table_rows_are_unwrapped_into_one_continuous_branch(tmp_path: Path) -> None:
    lon = np.array([178.0, 179.0, 180.0, 181.0, 182.0])
    lat = np.array([0.0, 1.0])
    rows = []
    for y in lat:
        for x in lon:
            # Encode two points on the eastern side of 180 using negative lon.
            encoded = x - 360.0 if x > 180.0 else x
            rows.append(f"{encoded} {y} {3.0 + 0.25 * x - 0.1 * y}")
    path = tmp_path / "dateline.dat"
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    model = load_table_model(_settings(str(path)), tmp_path)
    assert model.dataset["longitude"].values.tolist() == [178.0, 179.0, 180.0, 181.0, 182.0]
    assert model.provenance.longitude_branch == (178.0, 182.0)
    assert float(np.asarray(sample_points(model, "vs", 180.5, 0.5))) == pytest.approx(
        3.0 + 0.25 * 180.5 - 0.05
    )
    assert float(np.asarray(sample_points(model, "vs", -179.5, 0.5))) == pytest.approx(
        3.0 + 0.25 * 180.5 - 0.05
    )


def test_declared_projected_crs_is_transformed_to_wgs84_dateline_coordinates(
    tmp_path: Path,
) -> None:
    radius = 6378137.0
    lon = np.array([-10.0, 10.0])
    lat = np.array([-5.0, 5.0])
    rows = []
    for y in lat:
        for x in lon:
            x_web = radius * math.radians(x)
            y_web = radius * math.log(math.tan(math.pi / 4 + math.radians(y) / 2))
            rows.append(f"{x_web} {y_web} {1.0 + x + y}")
    path = tmp_path / "web.dat"
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")
    settings = _settings(
        str(path),
        columns=["x", "y", "vs"],
        units={"vs": "km/s"},
        crs="EPSG:3857",
    )
    model = load_table_model(settings, tmp_path)
    np.testing.assert_allclose(model.dataset["longitude"].values, [-10.0, 10.0], atol=1e-9)
    np.testing.assert_allclose(model.dataset["latitude"].values, [-5.0, 5.0], atol=1e-9)
    assert any("crs" in transform for transform in model.provenance.transformations)


def test_header_true_default_mapping_and_no_row_order_dependence(tmp_path: Path) -> None:
    path = tmp_path / "headers.csv"
    path.write_text(
        "stlo,stla,vs\n1,0,4\n0,0,2\n1,1,5\n0,1,3\n",
        encoding="utf-8",
    )
    settings = _settings(
        str(path),
        header=True,
        delimiter="comma",
        columns=None,
        units={"vs": "km/s"},
    )
    model = load_table_model(settings, tmp_path)
    np.testing.assert_allclose(model.dataset["vs"].values, [[2, 4], [3, 5]])
    assert model.topology.kind == "regular_grid"


def test_reading_source_file_never_modifies_input_bytes(tmp_path: Path) -> None:
    path = tmp_path / "source.dat"
    path.write_text("0 0 1\n1 0 2\n0 1 3\n1 1 4\n", encoding="utf-8")
    before = path.read_bytes()
    load_table_model(_settings(str(path)), tmp_path)
    assert path.read_bytes() == before


def test_per_variable_units_and_representation_override_model_defaults(tmp_path: Path) -> None:
    path = tmp_path / "variables.csv"
    path.write_text(
        "longitude,latitude,vs,dvs\n0,0,1000,0.05\n1,0,2000,0.10\n0,1,3000,0.15\n1,1,4000,0.20\n",
        encoding="utf-8",
    )
    settings = _settings(
        str(path),
        header=True,
        delimiter="comma",
        columns=None,
        units={"vs": "m/s"},
        representation="absolute",
        variables={"dvs": {"units": "fraction", "representation": "relative"}},
    )
    model = load_table_model(settings, tmp_path)
    assert set(model.variable_names) == {"vs", "dvs"}
    assert model.variable_metadata("vs").units == "km/s"
    assert model.variable_metadata("vs").representation == "absolute"
    assert model.variable_metadata("vs").original_units == "m/s"
    assert model.variable_metadata("dvs").units == "%"
    assert model.variable_metadata("dvs").representation == "relative"
    assert model.variable_metadata("dvs").original_units == "fraction"
    np.testing.assert_allclose(model.dataset["vs"].values, [[1.0, 2.0], [3.0, 4.0]])
    np.testing.assert_allclose(model.dataset["dvs"].values, [[5.0, 10.0], [15.0, 20.0]])
