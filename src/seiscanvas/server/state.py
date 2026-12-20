"""In-memory project and render state for the local single-user application."""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import tempfile
import threading
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from seiscanvas import __version__
from seiscanvas.core.model import SeismicModel
from seiscanvas.io.registry import ProjectData, load_project_data, validate_project_data
from seiscanvas.project.config import (
    load_project_file,
    rebase_project_paths,
    save_project_file,
)
from seiscanvas.project.schema import ProjectConfig
from seiscanvas.render.cpt_store import (
    PersistentCptStore,
    migrate_legacy_colormap,
)
from seiscanvas.render.models import PreviewMetadata
from seiscanvas.render.preview import render_preview
from seiscanvas.server.schemas import (
    GeographicLayerState,
    GeographicResourcesState,
    MapInfo,
    ModelSummary,
    PreviewResponse,
    ProjectInfo,
    ProjectResponse,
    ResourcesState,
    SectionPreviewResponse,
    SourceInfo,
    SourceSummary,
    StationLayerSummary,
    VariableSummary,
    ViewInfo,
)

if TYPE_CHECKING:
    from seiscanvas.render.colormaps import CptColormap
    from seiscanvas.render.engine import MapPreparation, RenderedMap, RenderedSection


class RenderNotFoundError(KeyError):
    """The requested render id is unknown or was evicted from the small cache."""


@dataclass(frozen=True, slots=True)
class RenderRecord:
    render_id: str
    revision: int
    png: bytes
    metadata: PreviewMetadata
    preparation: MapPreparation | None = None

    def to_response(self) -> PreviewResponse:
        return PreviewResponse(
            render_id=self.render_id,
            revision=self.revision,
            image_url=f"/api/render/{self.render_id}/image",
            metadata=self.metadata,
        )


@dataclass(frozen=True, slots=True)
class SectionRenderRecord:
    render_id: str
    revision: int
    png: bytes
    metadata: object

    def to_response(self) -> SectionPreviewResponse:
        return SectionPreviewResponse(
            render_id=self.render_id,
            revision=self.revision,
            image_url=f"/api/render/{self.render_id}/image",
            metadata=self.metadata,
        )


class ProjectState:
    """The loaded project, its revision counter and the current render inputs."""

    def __init__(
        self,
        config: ProjectConfig,
        source_path: Path | None = None,
        data: ProjectData | None = None,
    ) -> None:
        self.source_path = source_path
        self.revision = 1
        self.reload_generation = 0
        self.base_dir = source_path.parent if source_path is not None else Path.cwd()
        self._lock = threading.RLock()
        self.geo_downloads = None
        self._exported_files: dict[str, Path] = {}
        # Custom CPTs accepted through /api/colormaps/import live in the
        # project store (or an in-memory store for an unsaved project).  The
        # colormap name is the lookup key for duplicate detection, but the
        # persisted project reference is the content-addressed cpt_id.
        self.colormap_store = PersistentCptStore(
            self.base_dir if source_path is not None else None
        )
        self.imported_colormaps: dict[str, CptColormap] = self.colormap_store.by_name
        store_warnings = list(self.colormap_store.issues)
        if source_path is not None:
            migrated, migration_warnings = migrate_legacy_colormap(
                config, self.base_dir, self.colormap_store
            )
            config = migrated
            store_warnings.extend(migration_warnings)
        self.config = config
        if data is not None:
            self.data = data
        else:
            tolerate = len(config.models) > 1 or any(
                model.resolution_errors for model in config.models
            )
            self.data = load_project_data(
                config, self.base_dir, tolerate_model_errors=tolerate
            )
        self.last_warnings: tuple[str, ...] = tuple(
            dict.fromkeys((*store_warnings, *self.data.model_errors.values()))
        )
        self._data_signature = self._signature_for(config)
        self._map_prep_cache: OrderedDict[str, MapPreparation] = OrderedDict()
        self._map_prep_cache_limit = 4
        self._last_map_render_key: tuple[int, str, str] | None = None
        self._last_map_render: RenderedMap | None = None
        self._last_section_render_key: tuple[int, str, str] | None = None
        self._last_section_render: RenderedSection | None = None
        self._cache_counters = {
            "map_render_hits": 0,
            "map_render_misses": 0,
            "map_prep_hits": 0,
            "map_prep_misses": 0,
            "section_render_hits": 0,
            "section_render_misses": 0,
        }

    def cache_stats(self) -> dict[str, int]:
        """Process-local cache effectiveness counters (for benchmarks/diagnostics)."""

        return {
            **self._cache_counters,
            "map_prep_entries": len(self._map_prep_cache),
            "map_prep_cache_limit": self._map_prep_cache_limit,
        }

    def clear_caches(self) -> None:
        self._map_prep_cache.clear()
        self._last_map_render_key = None
        self._last_map_render = None
        self._last_section_render_key = None
        self._last_section_render = None

    def _map_preparation_key(self, config: ProjectConfig) -> str:
        """Key scientific preparation only; style/colour/layout are re-applied.

        A colour, font, width, colourbar or section-split change must not
        re-sample a 2-D map model.  Everything that can affect map values,
        mask, reference, slice or grid stays in the key, so a cached preparation
        is never reused for changed science.
        """

        data = config.model_dump(mode="json")
        for decorative in (
            "colormap",
            "style",
            "layout",
            "export",
            "section",
            "section_color_scale",
        ):
            data.pop(decorative, None)
        return json.dumps(
            {"config": data, "base_dir": str(self.base_dir)},
            sort_keys=True,
            ensure_ascii=False,
        )

    def _map_preparation_for_cache(self) -> MapPreparation:
        from seiscanvas.render.engine import prepare_map_data

        key = self._map_preparation_key(self.config)
        cached = self._map_prep_cache.get(key)
        if cached is not None:
            self._map_prep_cache.move_to_end(key)
            self._cache_counters["map_prep_hits"] += 1
            return cached
        self._cache_counters["map_prep_misses"] += 1
        prepared = prepare_map_data(self.config, self.data, self.base_dir)
        self._map_prep_cache[key] = prepared
        while len(self._map_prep_cache) > self._map_prep_cache_limit:
            self._map_prep_cache.popitem(last=False)
        return prepared

    def _signature_for(self, config: ProjectConfig) -> str:
        """Identity of loaded scientific inputs, including file fingerprints.

        Fingerprints allow a rewritten model/reference/station/layer file (same
        path) to invalidate the derived scientific caches without a config edit,
        while the JSON configuration part still captures structural/unit
        changes.  A file present->absent or changed size/mtime is a new identity.
        """

        fingerprints: dict[str, list[object]] = {}
        file_paths: list[str] = []
        for model in config.models:
            if model.path:
                file_paths.append(model.path)
            file_paths.extend(entry.path for entry in model.files)
            if model.reference is not None and model.reference.path:
                file_paths.append(model.reference.path)
            for variable in model.variables.values():
                reference = variable.reference
                if reference is not None and reference.path:
                    file_paths.append(reference.path)
        for layer in config.layers:
            path = getattr(layer, "path", None)
            if path:
                file_paths.append(path)
        for raw in file_paths:
            path = Path(raw).expanduser()
            if not path.is_absolute():
                path = self.base_dir / path
            try:
                stat = path.stat()
                fingerprints[raw] = [str(path), stat.st_size, stat.st_mtime_ns]
            except OSError:
                fingerprints[raw] = [str(path), None, None]
        return json.dumps(
            {
                "models": [model.model_dump(mode="json") for model in config.models],
                "stations": [
                    layer.model_dump(mode="json")
                    for layer in config.layers
                    if layer.type == "station"
                ],
                "files": fingerprints,
            },
            sort_keys=True,
            ensure_ascii=False,
        )

    def _refresh_loaded_inputs_if_changed(self) -> bool:
        """Reload requested scientific inputs whose file fingerprint changed.

        Config-update requests and standalone preview/export requests can arrive
        after an input file was rewritten on disk.  Re-stat before reusing
        caches so an unchanged config can never serve stale sampled data.
        Caller holds ``self._lock``.
        """

        signature = self._signature_for(self.config)
        if signature == self._data_signature:
            return False
        new_data = load_project_data(
            self.config,
            self.base_dir,
            tolerate_model_errors=len(self.config.models) > 1 or bool(self.data.model_errors),
        )
        validate_project_data(self.config, new_data)
        self.data = new_data
        self._data_signature = signature
        self.clear_caches()
        self.revision += 1
        return True

    def update_config(self, config: ProjectConfig) -> str:
        """Validate/reload data before mutating state; bump revision on success."""

        signature = self._signature_for(config)
        with self._lock:
            new_data = self.data
            data_changed = signature != self._data_signature
            if data_changed:
                new_data = load_project_data(
                    config,
                    self.base_dir,
                    tolerate_model_errors=len(config.models) > 1 or bool(self.data.model_errors),
                )
            warnings = [*new_data.model_errors.values(), *validate_project_data(config, new_data)]
            config, migration_warnings = migrate_legacy_colormap(
                config, self.base_dir, self.colormap_store
            )
            warnings.extend(migration_warnings)
            self.config = config
            self.data = new_data
            self._data_signature = signature
            self.last_warnings = tuple(dict.fromkeys(warnings))
            if data_changed:
                self.clear_caches()
            self.revision += 1
            return "updated"

    def invalidate_geographic_cache(self) -> None:
        """Invalidate cached previews after a validated geographic download arrives."""

        with self._lock:
            self.clear_caches()
            self.revision += 1

    def _missing_auto_terrain_requests(
        self, config: ProjectConfig
    ) -> set[tuple[str, tuple[float, float, float, float]]]:
        """Return provider/region pairs demanded by visible auto terrain but not cached."""

        from seiscanvas.geo.cache import region_key, valid_cache_entry
        from seiscanvas.geo.providers import provider_by_id

        bounds: tuple[float, float, float, float] = tuple(
            float(value) for value in config.map.region
        )
        missing: set[tuple[str, tuple[float, float, float, float]]] = set()
        for layer in config.layers:
            if layer.type != "topography" or not layer.visible or layer.source != "auto":
                continue
            provider_id = layer.provider or "etopo_2022_surface_60s"
            try:
                provider = provider_by_id(provider_id)
            except Exception:
                continue
            if provider.kind != "terrain":
                continue
            # Only a manifest-valid entry with the expected full-file hash
            # removes the demand.  A missing or corrupt cache remains eligible
            # for automatic fetch and can also be retried from the map UI.
            cached = valid_cache_entry(
                provider.id,
                provider.dataset_version_id,
                region_key(bounds),
            )
            if cached is None:
                missing.add((provider.id, bounds))
        return missing

    def schedule_auto_terrain_downloads(self, previous: ProjectConfig | None) -> list[str]:
        """Queue only newly-demanded missing regional terrain fetches.

        Demand is a visible ``source="auto"`` topography layer plus the current
        map region and selected terrain provider.  A startup call passes
        ``previous=None``; later calls diff against the last config, so a
        region change or first enable queues one background fetch per
        provider/region.  Existing cache, an active job, and a previously failed
        unchanged request do not create repeated downloads on unrelated edits.
        """

        manager = self.geo_downloads
        if manager is None:
            return []
        before = self._missing_auto_terrain_requests(previous) if previous is not None else set()
        after = self._missing_auto_terrain_requests(self.config)
        started: list[str] = []
        for provider_id, bounds in sorted(after - before):
            try:
                job = manager.start(provider_id, bounds=bounds)
                started.append(job["id"])
            except Exception:
                # Rendering must remain usable with the base map; a failed
                # background trigger is reported through /api/geo/downloads.
                continue
        return started

    def save_project(self, target: str | None, *, overwrite: bool = False) -> None:
        """Save atomically to the current file or an explicitly chosen path."""


        with self._lock:
            if self.data.model_errors:
                raise ValueError(
                    "cannot save while models have unresolved data/config errors: "
                    + " | ".join(self.data.model_errors.values())
                )
            if target is None:
                if self.source_path is None:
                    raise ValueError("this project has no file path yet; choose a save path")
                destination = self.source_path
            else:
                destination = Path(target).expanduser()
                if not destination.is_absolute():
                    destination = self.base_dir / destination
                destination = destination.resolve()
            same_file = self.source_path is not None and destination == self.source_path.resolve()
            if destination.exists() and not same_file and not overwrite:
                raise FileExistsError(f"{destination} already exists")
            config_to_save = self.config
            moved_project = destination.parent != self.base_dir
            if moved_project:
                config_to_save = rebase_project_paths(
                    self.config, self.base_dir, destination.parent
                )
                # The custom-CPT library moves with the project.  This is the
                # Save As migration path for both cpt_id and legacy cpt_path
                # projects; content-addressed files are safe to merge.
                self.colormap_store.copy_to(destination.parent)
            save_project_file(config_to_save, destination, overwrite=True)
            self.config = config_to_save
            self.source_path = destination
            self.base_dir = destination.parent
            if moved_project:
                self.colormap_store = PersistentCptStore(destination.parent)
                self.imported_colormaps = self.colormap_store.by_name
                if self.colormap_store.issues:
                    self.last_warnings = tuple(
                        dict.fromkeys((*self.last_warnings, *self.colormap_store.issues))
                    )
            if moved_project:
                self.clear_caches()
            self.revision += 1

    def open_project(self, path: str) -> None:
        """Load a different validated project from an explicitly requested path."""

        destination = Path(path).expanduser()
        if not destination.is_absolute():
            destination = self.base_dir / destination
        loaded = load_project_file(destination)
        assert loaded.path is not None
        config = loaded.config
        new_data = load_project_data(
            config,
            loaded.path.parent,
            tolerate_model_errors=len(config.models) > 1
            or any(model.resolution_errors for model in config.models),
        )
        validate_project_data(config, new_data)
        with self._lock:
            store = PersistentCptStore(loaded.path.parent)
            config, migration_warnings = migrate_legacy_colormap(
                config, loaded.path.parent, store
            )
            self.colormap_store = store
            self.imported_colormaps = store.by_name
            self.config = config
            self.source_path = loaded.path
            self.base_dir = loaded.path.parent
            self.data = new_data
            self._data_signature = self._signature_for(config)
            self.last_warnings = tuple(
                dict.fromkeys(
                    [*store.issues, *migration_warnings, *new_data.model_errors.values()]
                )
            )
            self.clear_caches()
            self.revision += 1
            self.reload_generation += 1
        self.schedule_auto_terrain_downloads(None)

    def _geographic_resources(self) -> GeographicResourcesState:
        from seiscanvas.geo.resources import resolve_geographic_resources

        resolved = resolve_geographic_resources(self.config, base_dir=self.base_dir)
        layers: list[GeographicLayerState] = []
        geographic_types = {"topography", "coastline", "land", "ocean", "lake", "boundary"}
        for layer in self.config.layers:
            if layer.type not in geographic_types:
                continue
            resource = resolved.get(layer.id)
            layers.append(
                GeographicLayerState(
                    id=layer.id,
                    name=layer.name,
                    type=layer.type,
                    source=layer.source,
                    visible=layer.visible,
                    status=resource.status if resource is not None else "unavailable",
                    reason=resource.reason if resource is not None else "no_local_resource",
                    provider=resource.provider_id if resource is not None else None,
                    attribution=resource.attribution if resource is not None else None,
                    license_id=resource.license_id if resource is not None else None,
                    license_url=resource.license_url if resource is not None else None,
                    category=resource.category if resource is not None else None,
                    resolution=resource.resolution if resource is not None else None,
                    version=resource.version if resource is not None else None,
                )
            )
        return GeographicResourcesState(
            available=any(layer.status == "available" for layer in layers),
            layers=layers,
        )

    def _has_available_geography(self) -> bool:
        from seiscanvas.geo.resources import resolve_geographic_resources

        resolved = resolve_geographic_resources(self.config, base_dir=self.base_dir)
        return any(resource.status == "available" for resource in resolved.values())

    def render_map(self) -> RenderedMap:
        """Render the current map, reusing safe derived data and identical results."""

        from seiscanvas.render.engine import RenderedMap, render_coordinate_map, render_model_map

        with self._lock:
            self._refresh_loaded_inputs_if_changed()
            render_key = (self.revision, self._data_signature, str(self.base_dir))
            if self._last_map_render is not None and self._last_map_render_key == render_key:
                self._cache_counters["map_render_hits"] += 1
                return self._last_map_render
            self._cache_counters["map_render_misses"] += 1
            if self.config.view.model is not None:
                prepared = self._map_preparation_for_cache()
                result = render_model_map(
                    self.config, self.data, self.base_dir, preparation=prepared
                )
                # Retain the recoloured preparation with its current arrays.
                key = self._map_preparation_key(self.config)
                self._map_prep_cache[key] = result.preparation
                self._map_prep_cache.move_to_end(key)
                while len(self._map_prep_cache) > self._map_prep_cache_limit:
                    self._map_prep_cache.popitem(last=False)
            elif (
                self.config.view.type == "map"
                and self.config.map.projection == "mercator"
                and self.config.map.central_longitude is None
                and self.config.map.central_latitude is None
                and self.config.map.standard_parallels is None
                and not self._has_available_geography()
            ):
                rendered = render_preview(self.config)
                result = RenderedMap(
                    png=rendered.png, metadata=rendered.metadata, preparation=None
                )
            else:
                rendered_coordinate = render_coordinate_map(
                    self.config, self.data, self.base_dir
                )
                result = RenderedMap(
                    png=rendered_coordinate.png,
                    metadata=rendered_coordinate.metadata,
                    preparation=None,
                )
            self._last_map_render_key = render_key
            self._last_map_render = result
            return result

    def render_section(self) -> RenderedSection:
        from seiscanvas.render.engine import render_section_view

        with self._lock:
            self._refresh_loaded_inputs_if_changed()
            key = (self.revision, self._data_signature, str(self.base_dir))
            if (
                self._last_section_render is not None
                and self._last_section_render_key == key
            ):
                self._cache_counters["section_render_hits"] += 1
                return self._last_section_render
            self._cache_counters["section_render_misses"] += 1
            rendered = render_section_view(self.config, self.data, self.base_dir)
            self._last_section_render_key = key
            self._last_section_render = rendered
            return rendered

    def export_file(
        self,
        *,
        target: str = "map",
        fmt: str | None = None,
        dpi: int | None = None,
    ) -> dict[str, object]:
        """Render through the shared figure builder and write a non-overwriting file."""

        from seiscanvas.render.engine import render_export_bytes

        with self._lock:
            self._refresh_loaded_inputs_if_changed()
        format_name = (fmt or self.config.export.format).lower()
        export_directory = Path(self.config.export.directory)
        if not export_directory.is_absolute():
            export_directory = self.base_dir / export_directory
        export_directory.mkdir(parents=True, exist_ok=True)
        preparation = (
            self._map_preparation_for_cache()
            if target == "map" and self.config.view.model is not None
            else None
        )
        payload, extra = render_export_bytes(
            self.config,
            self.data,
            self.base_dir,
            target=target,
            fmt=format_name,
            dpi=dpi,
            preparation=preparation,
        )
        if self.config.view.model is not None:
            stem_parts = [self.config.view.model, self.config.view.parameter or "variable"]
            if self.config.view.depth is not None:
                stem_parts.append(f"d{self.config.view.depth:g}")
            if self.config.view.period is not None:
                stem_parts.append(f"t{self.config.view.period:g}")
            if self.config.view.mode is not None:
                stem_parts.append(self.config.view.mode)
        else:
            stem_parts = ["seiscanvas", "map"]
        if target == "section":
            stem_parts.append("section")
        stem = "-".join(re.sub(r"[^A-Za-z0-9_.-]+", "-", part).strip("-") or "x" for part in stem_parts)
        candidate = export_directory / f"{stem}.{format_name}"
        counter = 1
        while candidate.exists():
            counter += 1
            candidate = export_directory / f"{stem}-{counter}.{format_name}"
        descriptor, temporary_name = tempfile.mkstemp(
            prefix=f".{candidate.name}.", dir=export_directory
        )
        temporary_path = Path(temporary_name)
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary_path, candidate)
        finally:
            temporary_path.unlink(missing_ok=True)
        sidecar = candidate.with_name(candidate.name + ".json")
        sidecar.write_text(
            json.dumps(
                {
                    **extra,
                    "software_version": __version__,
                    "project_schema_version": self.config.version,
                    "project": self.config.project.name,
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        with self._lock:
            self._exported_files[candidate.name] = candidate.resolve()
        relative = candidate
        try:
            relative = candidate.relative_to(self.base_dir)
        except ValueError:
            pass
        return {
            "filename": candidate.name,
            "path": str(candidate),
            "relative_path": str(relative),
            "sidecar_path": str(sidecar),
            "format": format_name,
            "dpi": int(extra["dpi"]),
            "target": target,
            "bytes": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
            "download_url": f"/api/exports/{candidate.name}",
            "image_metadata": extra["image_metadata"],
        }

    def resolve_exported_file(self, filename: str) -> Path | None:
        """Return only files written by this process's export operation."""

        with self._lock:
            return self._exported_files.get(filename)

    def to_project_response(self) -> ProjectResponse:
        source_path = self.source_path
        return ProjectResponse(
            schema_version=self.config.version,
            app_version=__version__,
            revision=self.revision,
            reload_generation=self.reload_generation,
            project=ProjectInfo(name=self.config.project.name),
            map=MapInfo(
                region=self.config.map.region,
                projection=self.config.map.projection,
            ),
            view=ViewInfo(type=self.config.view.type),
            source=SourceInfo(
                kind="file" if source_path is not None else "empty",
                path=str(source_path) if source_path is not None else None,
                unsaved=self.config is not None and source_path is None,
            ),
            resources=ResourcesState(geographic=self._geographic_resources()),
            models=[self.model_summary(model) for model in self.data.models.values()],
            station_layers=[
                StationLayerSummary(
                    id=station_set.layer_id,
                    station_count=len(station_set.stations),
                    source_path=station_set.source_path,
                )
                for station_set in self.data.stations.values()
            ],
            config=self.config,
            warnings=list(
                dict.fromkeys([*self.last_warnings, *self.data.model_errors.values()])
            ),
        )

    @staticmethod
    def model_summary(model: SeismicModel) -> ModelSummary:
        levels = model.level_values
        return ModelSummary(
            id=model.id,
            name=model.name,
            topology=model.topology.kind,
            dims=model.topology.dims,
            coordinate_axes=model.topology.coordinate_axes,
            level_axis=model.level_axis,
            levels=[float(level) for level in levels] if levels is not None else None,
            longitude_branch=model.provenance.longitude_branch,
            variables=[
                VariableSummary(
                    name=name,
                    units=model.variable_metadata(name).units,
                    representation=model.variable_metadata(name).representation,
                    quantity=model.variable_metadata(name).quantity,
                )
                for name in model.variable_names
            ],
            sources=[
                SourceSummary(
                    path=source.path,
                    sha256=source.sha256,
                    size_bytes=source.size_bytes,
                    role=source.role,
                    level_axis=source.level_axis,
                    level_value=source.level_value,
                )
                for source in model.provenance.sources
            ],
        )


class RenderStore:
    """Serialise figure construction and keep a tiny bounded set of previews."""

    def __init__(self, project: ProjectState, max_entries: int = 8) -> None:
        self._project = project
        self._max_entries = max_entries
        self._records: OrderedDict[str, RenderRecord] = OrderedDict()
        self._section_records: OrderedDict[str, SectionRenderRecord] = OrderedDict()
        self._lock = threading.Lock()

    def render(self) -> RenderRecord:
        # Serialising Matplotlib figure construction in one process keeps font
        # and canvas work deterministic and out of the API event loop.
        with self._lock:
            rendered = self._project.render_map()
            render_id = f"r-{secrets.token_hex(8)}"
            record = RenderRecord(
                render_id=render_id,
                revision=self._project.revision,
                png=rendered.png,
                metadata=rendered.metadata,
                preparation=rendered.preparation,
            )
            self._records[render_id] = record
            while len(self._records) > self._max_entries:
                self._records.popitem(last=False)
            return record

    def render_section(self) -> SectionRenderRecord:
        with self._lock:
            rendered = self._project.render_section()
            render_id = f"s-{secrets.token_hex(8)}"
            record = SectionRenderRecord(
                render_id=render_id,
                revision=self._project.revision,
                png=rendered.png,
                metadata=rendered.metadata,
            )
            self._section_records[render_id] = record
            while len(self._section_records) > self._max_entries:
                self._section_records.popitem(last=False)
            return record

    def get(self, render_id: str) -> RenderRecord:
        with self._lock:
            record = self._records.get(render_id)
            if record is None:
                raise RenderNotFoundError(render_id)
            return record

    def get_section(self, render_id: str) -> SectionRenderRecord:
        with self._lock:
            record = self._section_records.get(render_id)
            if record is None:
                raise RenderNotFoundError(render_id)
            return record
