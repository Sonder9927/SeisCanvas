"""Resolve configured geographic layers to local files without downloading."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from seiscanvas.geo.builtin import builtin_asset
from seiscanvas.geo.cache import region_key, valid_cache_entry
from seiscanvas.geo.errors import GeoError
from seiscanvas.geo.providers import (
    coastline_provider_for,
    default_topography_provider,
    provider_by_id,
    vector_provider_for,
)
from seiscanvas.project.schema import (
    BoundaryLayer,
    CoastlineLayer,
    LakeLayer,
    LandLayer,
    OceanLayer,
    ProjectConfig,
    TopographyLayer,
)


@dataclass(frozen=True, slots=True)
class ResolvedResource:
    layer_id: str
    kind: str
    status: str
    reason: str
    path: Path | None = None
    provider_id: str | None = None
    manifest: dict | None = None
    attribution: str | None = None
    license_id: str | None = None
    license_url: str | None = None
    vertical_datum: str | None = None
    source: str | None = None
    category: str | None = None
    resolution: str | None = None
    version: str | None = None


def _project_base(base_dir: Path, relative: str) -> Path:
    candidate = Path(relative)
    return candidate if candidate.is_absolute() else base_dir / candidate


def _local_file(layer, *, base_dir: Path, kind: str) -> ResolvedResource | None:
    if layer.source != "file":
        return None
    assert layer.path is not None
    path = _project_base(base_dir, layer.path)
    if path.is_file():
        return ResolvedResource(
            layer_id=layer.id, kind=kind, status="available", reason="local_file",
            path=path, source="file", category="custom",
        )
    return ResolvedResource(
        layer_id=layer.id, kind=kind, status="unavailable",
        reason="local_file_missing", source="file", category="custom",
    )


def resolve_topography_layer(
    layer: TopographyLayer,
    *,
    base_dir: Path,
    bounds: tuple[float, float, float, float],
) -> ResolvedResource:
    local = _local_file(layer, base_dir=base_dir, kind="topography")
    if local is not None:
        return local
    try:
        provider = (
            provider_by_id(layer.provider) if layer.provider else default_topography_provider()
        )
    except GeoError:
        return ResolvedResource(
            layer_id=layer.id, kind="topography", status="unavailable", reason="unknown_provider"
        )
    if provider.kind != "terrain":
        return ResolvedResource(
            layer_id=layer.id, kind="topography", status="unavailable",
            reason="provider_is_not_terrain",
        )
    entry = valid_cache_entry(provider.id, provider.dataset_version_id, region_key(bounds))
    if entry is None:
        return ResolvedResource(
            layer_id=layer.id, kind="topography", status="unavailable",
            reason="no_local_resource", provider_id=provider.id, source=layer.source,
            attribution=provider.attribution, license_id=provider.license_id,
            license_url=provider.license_url, resolution=provider.resolution,
        )
    return ResolvedResource(
        layer_id=layer.id, kind="topography", status="available", reason="validated_cache",
        path=entry.path, provider_id=provider.id, manifest=entry.manifest,
        attribution=str(entry.manifest.get("attribution_text") or provider.attribution),
        license_id=str(entry.manifest.get("license_id") or provider.license_id),
        license_url=provider.license_url,
        vertical_datum=(
            str(entry.manifest.get("vertical_datum"))
            if entry.manifest.get("vertical_datum") is not None
            else None
        ),
        source="cache", category="downloaded", resolution=provider.resolution,
        version=str(entry.manifest.get("dataset_version_id") or provider.dataset_version_id),
    )


def _vector_kind(layer) -> str:
    if isinstance(layer, CoastlineLayer):
        return "coastline"
    if isinstance(layer, LandLayer):
        return "land"
    if isinstance(layer, OceanLayer):
        return "ocean"
    if isinstance(layer, LakeLayer):
        return "lake"
    if isinstance(layer, BoundaryLayer):
        return "boundary_country" if layer.admin_level == "country" else "boundary_admin1"
    raise TypeError(f"not a vector geographic layer: {type(layer).__name__}")


def resolve_vector_layer(
    layer,
    *,
    base_dir: Path,
    kind: str,
    resolution: str,
) -> ResolvedResource:
    local = _local_file(layer, base_dir=base_dir, kind=kind)
    if local is not None:
        return local

    asset = builtin_asset(kind) if resolution == "50m" else None
    if asset is not None and layer.source in {"auto", "builtin"}:
        manifest = asset.as_manifest()
        return ResolvedResource(
            layer_id=layer.id, kind=kind, status="available", reason="bundled_50m",
            path=asset.path, provider_id=f"natural_earth_{kind}_50m",
            manifest=manifest, attribution=str(manifest["attribution_text"]),
            license_id=str(manifest["license_id"]), license_url=str(manifest["license_url"]),
            source="builtin", category="builtin", resolution="50m",
            version=asset.version,
        )

    if layer.source == "builtin":
        return ResolvedResource(
            layer_id=layer.id, kind=kind, status="unavailable",
            reason="no_bundled_resolution", source="builtin", resolution=resolution,
        )

    provider = None
    try:
        if layer.provider:
            provider = provider_by_id(layer.provider)
        elif kind == "coastline":
            provider = coastline_provider_for(resolution)
        else:
            provider = vector_provider_for(kind, resolution)
    except GeoError:
        return ResolvedResource(
            layer_id=layer.id, kind=kind, status="unavailable",
            reason="unknown_provider", source=layer.source, resolution=resolution,
        )
    if provider is None:
        return ResolvedResource(
            layer_id=layer.id, kind=kind, status="unavailable",
            reason="no_local_resource", source=layer.source, resolution=resolution,
        )
    if provider.kind != kind:
        return ResolvedResource(
            layer_id=layer.id, kind=kind, status="unavailable",
            reason="provider_kind_mismatch", provider_id=provider.id,
            source=layer.source, resolution=resolution,
        )
    entry = valid_cache_entry(provider.id, provider.dataset_version_id, "global")
    if entry is None:
        return ResolvedResource(
            layer_id=layer.id, kind=kind, status="unavailable",
            reason="no_local_resource", provider_id=provider.id, source=layer.source,
            attribution=provider.attribution, license_id=provider.license_id,
            license_url=provider.license_url, resolution=provider.resolution,
        )
    return ResolvedResource(
        layer_id=layer.id, kind=kind, status="available", reason="validated_cache",
        path=entry.path, provider_id=provider.id, manifest=entry.manifest,
        attribution=str(entry.manifest.get("attribution_text") or provider.attribution),
        license_id=str(entry.manifest.get("license_id") or provider.license_id),
        license_url=provider.license_url, source="cache", category="downloaded",
        resolution=provider.resolution,
        version=str(entry.manifest.get("dataset_version_id") or provider.dataset_version_id),
    )


def resolve_coastline_layer(
    layer: CoastlineLayer,
    *,
    base_dir: Path,
) -> ResolvedResource:
    return resolve_vector_layer(
        layer, base_dir=base_dir, kind="coastline", resolution=layer.resolution
    )


def resolve_area_layer(layer: LandLayer | OceanLayer | LakeLayer, *, base_dir: Path) -> ResolvedResource:
    return resolve_vector_layer(
        layer, base_dir=base_dir, kind=_vector_kind(layer), resolution=layer.resolution
    )


def resolve_boundary_layer(layer: BoundaryLayer, *, base_dir: Path) -> ResolvedResource:
    return resolve_vector_layer(
        layer, base_dir=base_dir, kind=_vector_kind(layer), resolution=layer.resolution
    )


def resolve_geographic_resources(
    config: ProjectConfig,
    *,
    base_dir: Path,
) -> dict[str, ResolvedResource]:
    bounds = tuple(float(value) for value in config.map.region)
    resolved: dict[str, ResolvedResource] = {}
    for layer in config.layers:
        if isinstance(layer, TopographyLayer):
            resolved[layer.id] = resolve_topography_layer(layer, base_dir=base_dir, bounds=bounds)
        elif isinstance(layer, (CoastlineLayer, LandLayer, OceanLayer, LakeLayer, BoundaryLayer)):
            resolved[layer.id] = resolve_vector_layer(
                layer,
                base_dir=base_dir,
                kind=_vector_kind(layer),
                resolution=layer.resolution,
            )
    return resolved


__all__ = [
    "ResolvedResource",
    "resolve_area_layer",
    "resolve_boundary_layer",
    "resolve_coastline_layer",
    "resolve_geographic_resources",
    "resolve_topography_layer",
    "resolve_vector_layer",
]
