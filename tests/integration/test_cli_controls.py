from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from seiscanvas.cli import _reload_project
from seiscanvas.project.config import default_config_text, load_project_file
from seiscanvas.server.app import create_app


def _write_reload_project(path: Path, *, name: str, offset: int) -> None:
    # A tiny valid table model makes the data reload observable as well as the
    # project name. All required scientific metadata is explicit.
    values = [[1, 2], [3, 4]]
    rows = "lon,lat,vs\n" + "\n".join(
        f"{x},{y},{values[y][x] + offset}" for y in range(2) for x in range(2)
    )
    text = default_config_text().replace('name = "Untitled"', f'name = "{name}"')
    text += (
        "\n[[models]]\n"
        'id = "reload-model"\n'
        'name = "Reload Model"\n'
        'path = "model.csv"\n'
        'format = "table"\n'
        "header = true\n"
        'delimiter = "comma"\n'
        'units = { vs = "km/s" }\n'
        'representation = "absolute"\n'
        'crs = "EPSG:4326"\n'
        'depth_positive = "down"\n'
    )
    path.write_text(text, encoding="utf-8")
    (path.parent / "model.csv").write_text(rows + "\n", encoding="utf-8")


def test_cli_reload_reads_config_and_model_data_and_updates_browser_revision(
    tmp_path: Path, capsys
) -> None:
    path = tmp_path / "seiscanvas.toml"
    _write_reload_project(path, name="Before", offset=0)
    loaded = load_project_file(path)
    application = create_app(loaded.config, source_path=loaded.path)
    state = application.state.project_state
    assert state.config.project.name == "Before"
    assert float(state.data.models["reload-model"].dataset["vs"].values.max()) == 4.0
    old_revision = state.revision
    assert state.reload_generation == 0

    _write_reload_project(path, name="After", offset=10)
    assert _reload_project(application) is True
    assert state.config.project.name == "After"
    assert float(state.data.models["reload-model"].dataset["vs"].values.max()) == 14.0
    assert state.revision == old_revision + 1
    assert state.reload_generation == 1
    with TestClient(application) as client:
        assert client.get("/api/project/revision").json() == {
            "revision": state.revision,
            "reload_generation": 1,
        }
        assert client.get("/api/project").json()["project"]["name"] == "After"
        assert client.get("/api/project").json()["reload_generation"] == 1
    assert "Reloaded project:" in capsys.readouterr().out

    # Ordinary resource completion/cache invalidation bumps only revision; it
    # is not an explicit file reload and must not trigger a web reload.
    state.invalidate_geographic_cache()
    assert state.revision == old_revision + 2
    assert state.reload_generation == 1
    with TestClient(application) as client:
        assert client.get("/api/project/revision").json() == {
            "revision": state.revision,
            "reload_generation": 1,
        }

    # Missing replacement model data fails before the in-memory state is mutated; reload_generation stays.
    _write_reload_project(path, name="Broken", offset=0)
    (tmp_path / "model.csv").unlink()
    after_config = state.config
    after_data = state.data
    after_revision = state.revision
    after_generation = state.reload_generation
    assert _reload_project(application) is False
    assert state.config is after_config
    assert state.data is after_data
    assert state.revision == after_revision
    assert state.reload_generation == after_generation
    assert "Reload failed; keeping the previous project" in capsys.readouterr().out
    with TestClient(application) as client:
        assert client.get("/api/project/revision").json() == {
            "revision": after_revision,
            "reload_generation": after_generation,
        }


def test_cli_reload_without_a_file_warns_and_leaves_in_memory_project_unchanged(capsys) -> None:
    application = create_app()
    state = application.state.project_state
    before_revision = state.revision
    before_config = state.config
    assert _reload_project(application) is False
    assert state.revision == before_revision
    assert state.config is before_config
    assert "No project file to reload" in capsys.readouterr().out
