"""Read and validate SeisCanvas project documents."""

from __future__ import annotations

import os
import tempfile
import tomllib
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from pathlib import Path

import tomli_w
from pydantic import ValidationError

from seiscanvas.project.minimal import resolve_minimal_project
from seiscanvas.project.schema import ProjectConfig

_DEFAULTS_RESOURCE = "defaults.toml"


class ConfigError(ValueError):
    """A user-facing project configuration error."""


@dataclass(frozen=True, slots=True)
class LoadedProject:
    """A validated project and where it came from (``None`` means memory only)."""

    config: ProjectConfig
    path: Path | None
    resolution_notes: tuple[str, ...] = ()

    @property
    def unsaved(self) -> bool:
        return self.path is None


def default_config_text() -> str:
    """Return the packaged default TOML document verbatim."""

    return resources.files("seiscanvas.project").joinpath(_DEFAULTS_RESOURCE).read_text(
        encoding="utf-8"
    )


@lru_cache(maxsize=1)
def default_project_config() -> ProjectConfig:
    """Return the validated packaged default empty project."""

    return _parse_config_text(default_config_text())


def _format_validation_error(exc: ValidationError) -> str:
    lines: list[str] = []
    for item in exc.errors(include_url=False):
        location = ".".join(str(part) for part in item.get("loc", ())) or "(root)"
        message = item.get("msg", "invalid value")
        if item.get("type") == "extra_forbidden":
            message = "unrecognised or not yet implemented field for the Stage 0 project schema"
        lines.append(f"  - {location}: {message}")
    return "\n".join(lines)


def _parse_config_with_notes(
    text: str,
    *,
    base_dir: Path | None = None,
    source_name: str | None = None,
) -> tuple[ProjectConfig, tuple[str, ...]]:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"TOML syntax error: {exc}") from exc
    if not isinstance(data, dict):  # pragma: no cover - tomllib always returns a dict
        raise ConfigError("the project document must be a TOML table")
    try:
        config, notes = resolve_minimal_project(
            data,
            base_dir=Path.cwd() if base_dir is None else base_dir,
            source_name=source_name,
        )
        return config, notes
    except ValidationError as exc:
        raise ConfigError("invalid project configuration:\n" + _format_validation_error(exc)) from exc


def _parse_config_text(
    text: str,
    *,
    base_dir: Path | None = None,
    source_name: str | None = None,
) -> ProjectConfig:
    return _parse_config_with_notes(text, base_dir=base_dir, source_name=source_name)[0]


def parse_project_text(
    text: str, *, base_dir: str | Path | None = None
) -> ProjectConfig:
    """Validate project text, resolving safe minimal-config omissions.

    ``base_dir`` is the directory used to resolve data-file references for
    metadata inspection; it defaults to the current working directory.  For a
    file-backed project prefer :func:`load_project_file`, which also uses the
    filename as the default project name and resolves relative to the file.
    """

    directory = Path(base_dir) if base_dir is not None else None
    return _parse_config_text(text, base_dir=directory)


def load_project_file(path: str | Path) -> LoadedProject:
    """Read and validate ``path``. Relative paths in the document are not resolved yet."""

    config_path = Path(path).expanduser()
    # Windows raises PermissionError (not IsADirectoryError) for read_bytes() on
    # a directory; make the user-facing classification identical on all OSes.
    if config_path.is_dir():
        raise ConfigError(f"project path is a directory: {config_path}")
    try:
        raw = config_path.read_bytes()
    except FileNotFoundError as exc:
        raise ConfigError(f"project file does not exist: {config_path}") from exc
    except IsADirectoryError as exc:
        raise ConfigError(f"project path is a directory: {config_path}") from exc
    except OSError as exc:
        raise ConfigError(f"cannot read project file {config_path}: {exc}") from exc
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ConfigError(f"project file is not valid UTF-8: {config_path}") from exc
    config, notes = _parse_config_with_notes(
        text, base_dir=config_path.resolve().parent, source_name=config_path.name
    )
    return LoadedProject(config=config, path=config_path.resolve(), resolution_notes=notes)


def project_config_dict(config: ProjectConfig) -> dict:
    """Return a TOML-writable, schema-round-trippable dict for a config."""

    data = config.model_dump(mode="json", exclude_none=True)
    for model in data.get("models", []):
        model.pop("resolution_errors", None)
        if not model.get("files"):
            model.pop("files", None)
        if not model.get("path"):
            model.pop("path", None)
    return data


def project_config_text(config: ProjectConfig) -> str:
    """Serialise a validated project as TOML (never used for user data files)."""

    return tomli_w.dumps(project_config_dict(config))


def save_project_file(config: ProjectConfig, path: str | Path, *, overwrite: bool = False) -> Path:
    """Atomically save a project TOML, refusing to overwrite unless authorised."""

    target = Path(path).expanduser()
    if target.exists() and not overwrite:
        raise FileExistsError(f"refusing to overwrite existing project: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    text = project_config_text(config)
    descriptor, temporary_name = tempfile.mkstemp(prefix=f".{target.name}.", dir=target.parent)
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_path, target)
    finally:
        temporary_path.unlink(missing_ok=True)
    return target.resolve()


def rebase_project_paths(config: ProjectConfig, old_directory: Path, new_directory: Path) -> ProjectConfig:
    """Return a config whose relative file references point from the new directory."""

    data = config.model_dump(mode="json")

    def rebase(value: str | None) -> str | None:
        if value is None:
            return None
        path = Path(value).expanduser()
        if not path.is_absolute():
            path = old_directory / path
        try:
            relative = os.path.relpath(path.resolve(), new_directory.resolve())
        except ValueError:
            return str(path.resolve())
        return relative.replace(os.sep, "/")

    for model in data.get("models", []):
        if model.get("path"):
            model["path"] = rebase(model["path"])
        for file_entry in model.get("files", []) or []:
            file_entry["path"] = rebase(file_entry["path"])
        references = []
        if isinstance(model.get("reference"), dict):
            references.append(model["reference"])
        for variable in (model.get("variables") or {}).values():
            if isinstance(variable, dict) and isinstance(variable.get("reference"), dict):
                references.append(variable["reference"])
        for reference in references:
            if reference.get("path"):
                reference["path"] = rebase(reference["path"])
    for layer in data.get("layers", []) or []:
        if layer.get("path"):
            layer["path"] = rebase(layer["path"])
    colormap = data.get("colormap")
    if isinstance(colormap, dict) and colormap.get("cpt_path"):
        colormap["cpt_path"] = rebase(colormap["cpt_path"])
    section_scale = data.get("section_color_scale")
    if isinstance(section_scale, dict):
        for band_key in ("upper", "lower"):
            band = section_scale.get(band_key)
            if isinstance(band, dict) and band.get("cpt_path"):
                band["cpt_path"] = rebase(band["cpt_path"])
    return ProjectConfig.model_validate(data)
