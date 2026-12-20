"""High-level data loading for project models and station layers."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from seiscanvas.core.errors import DataValidationError, SeisCanvasError
from seiscanvas.core.model import SeismicModel
from seiscanvas.core.stations import StationSet
from seiscanvas.io.netcdf import load_netcdf_files_model, load_netcdf_model
from seiscanvas.io.stations import load_station_layer
from seiscanvas.io.table_model import load_table_model
from seiscanvas.project.schema import ModelSettings, ProjectConfig, StationLayer


@dataclass(frozen=True, slots=True)
class ProjectData:
    models: Mapping[str, SeismicModel]
    stations: Mapping[str, StationSet]
    model_errors: Mapping[str, str] = field(default_factory=dict)


def load_model(settings: ModelSettings, base_dir: Path) -> SeismicModel:
    """Dispatch a validated model specification to the table/NetCDF adapter."""

    try:
        if settings.resolution_errors:
            raise DataValidationError(
                "incomplete scientific metadata: " + "; ".join(settings.resolution_errors)
            )
        if settings.format == "table":
            return load_table_model(settings, base_dir)
        if settings.format in ("netcdf", "gmt_grd"):
            if settings.files:
                return load_netcdf_files_model(settings, base_dir)
            return load_netcdf_model(settings, base_dir)
        raise DataValidationError(f"unsupported model format {settings.format!r}")
    except DataValidationError as exc:
        raise DataValidationError(f"model {settings.id!r}: {exc}") from exc
    except SeisCanvasError as exc:
        raise DataValidationError(f"model {settings.id!r}: {exc}") from exc


def load_project_data(
    config: ProjectConfig,
    base_dir: Path | None,
    *,
    tolerate_model_errors: bool = False,
) -> ProjectData:
    """Load every model and station layer relative to the project directory.

    ``tolerate_model_errors`` is the Web workbench path: a model that cannot be
    loaded is omitted from ``models`` and its actionable message is retained in
    ``ProjectData.model_errors`` so another valid model can still be used.
    CLI validation keeps the default strict, fail-fast behaviour.
    """

    directory = Path.cwd() if base_dir is None else Path(base_dir)
    models: dict[str, SeismicModel] = {}
    model_errors: dict[str, str] = {}
    for settings in config.models:
        try:
            models[settings.id] = load_model(settings, directory)
        except DataValidationError as exc:
            if not tolerate_model_errors:
                raise
            model_errors[settings.id] = str(exc)
    stations: dict[str, StationSet] = {}
    for layer in config.layers:
        if isinstance(layer, StationLayer):
            try:
                stations[layer.id] = load_station_layer(layer, directory)
            except DataValidationError as exc:
                raise DataValidationError(f"station layer {layer.id!r}: {exc}") from exc
    return ProjectData(models=models, stations=stations, model_errors=model_errors)


def validate_project_data(config: ProjectConfig, data: ProjectData) -> tuple[str, ...]:
    """Cross-check config references against loaded variables/topology.

    Returns non-fatal warnings; structural/reference errors raise
    DataValidationError.
    """

    warnings: list[str] = []
    if config.view.model is not None:
        model = data.models.get(config.view.model)
        if model is None:  # schema checks this, keep for direct API callers
            raise DataValidationError(f"view.model references unknown model {config.view.model!r}")
        if config.view.parameter not in model.variable_names:
            raise DataValidationError(
                f"view.parameter {config.view.parameter!r} is not a variable in model "
                f"{model.id!r}; available: {list(model.variable_names)!r}"
            )
        if config.view.depth is not None and model.level_axis != "depth":
            raise DataValidationError("view.depth was set but the selected model has no depth axis")
        if config.view.period is not None and model.level_axis != "period":
            raise DataValidationError(
                "view.period was set but the selected model has no period axis"
            )
        metadata = model.variable_metadata(config.view.parameter)
        if config.view.mode == "relative" and metadata.representation == "unknown":
            warnings.append(
                f"view.mode='relative' for {config.view.parameter!r}, but its representation is "
                "unknown; configure representation explicitly before requesting a transform"
            )
        if config.view.mode == "relative" and metadata.representation == "absolute":
            model_settings = next((entry for entry in config.models if entry.id == model.id), None)
            variable_reference = (
                model_settings.variables.get(config.view.parameter).reference
                if model_settings is not None
                and config.view.parameter in model_settings.variables
                and model_settings.variables[config.view.parameter].reference is not None
                else None
            )
            if model_settings is None or (
                model_settings.reference is None and variable_reference is None
            ):
                warnings.append(
                    f"view.mode='relative' for absolute variable {config.view.parameter!r} "
                    "has no configured reference model"
                )
    if config.section is not None and config.section.depth_range is not None:
        if not any(model.level_axis == "depth" for model in data.models.values()):
            warnings.append("section is configured but no loaded model has a depth axis")
    for model in data.models.values():
        for variable, metadata in model.provenance.variables.items():
            if metadata.representation == "unknown":
                warnings.append(
                    f"model {model.id!r} variable {variable!r} has unknown representation; "
                    "absolute/relative conversion is disabled for it"
                )
    return tuple(dict.fromkeys(warnings))


def station_set_or_error(data: ProjectData, layer_id: str | None) -> StationSet | None:
    if layer_id is None:
        return None
    if layer_id not in data.stations:
        raise DataValidationError(f"station layer {layer_id!r} is not loaded")
    return data.stations[layer_id]


__all__ = [
    "ProjectData",
    "load_model",
    "load_project_data",
    "station_set_or_error",
    "validate_project_data",
]
