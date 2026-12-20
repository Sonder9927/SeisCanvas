"""Unified SeismicModel and its coordinate/topology metadata."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Any, Literal

import numpy as np
import xarray as xr

from seiscanvas.core.errors import TopologyError

VALID_MASK_VAR = "valid_mask"
TopologyKind = Literal["regular_grid", "rectilinear_grid", "scattered"]


@dataclass(frozen=True, slots=True)
class VariableMetadata:
    """Physical meaning and unit/representation metadata for one variable."""

    name: str
    units: str
    representation: Literal["absolute", "relative", "unknown"] = "unknown"
    quantity: str | None = None
    original_units: str | None = None
    original_representation: str | None = None
    conversion: str | None = None

    @property
    def is_absolute(self) -> bool:
        return self.representation == "absolute"

    @property
    def is_relative(self) -> bool:
        return self.representation == "relative"


@dataclass(frozen=True, slots=True)
class SourceRecord:
    """Identity of one source file used to build a model."""

    path: str
    sha256: str
    size_bytes: int
    role: str = "model"
    level_axis: str | None = None
    level_value: float | None = None


@dataclass(frozen=True, slots=True)
class ModelProvenance:
    """Sources, interpretation and transformation record (not just a label)."""

    sources: tuple[SourceRecord, ...] = ()
    config: Mapping[str, Any] = field(default_factory=dict)
    variables: Mapping[str, VariableMetadata] = field(default_factory=dict)
    longitude_branch: tuple[float, float] | None = None
    transformations: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()
    source_crs: str = "EPSG:4326"
    depth_positive: str = "down"
    depth_datum: str = "unspecified"
    source_attrs: Mapping[str, Any] = field(default_factory=dict)

    def with_variables(self, variables: Mapping[str, VariableMetadata]) -> ModelProvenance:
        return replace(self, variables=dict(variables))


@dataclass(frozen=True, slots=True)
class GridTopology:
    """Coordinate topology of a model dataset.

    ``kind`` is ``regular_grid``/``rectilinear_grid`` for 1-D separable axes
    (uniform or non-uniform) and ``scattered`` for point-indexed data.
    ``coordinate_axes`` names geographic/level coordinates; ``level_axis`` is
    ``depth`` or ``period`` when the model has a true level dimension.
    """

    kind: TopologyKind
    dims: tuple[str, ...]
    coordinate_axes: tuple[str, ...]
    level_axis: str | None = None

    @property
    def is_grid(self) -> bool:
        return self.kind in ("regular_grid", "rectilinear_grid")

    @property
    def is_scattered(self) -> bool:
        return self.kind == "scattered"


@dataclass(frozen=True, slots=True)
class SeismicModel:
    """Unified in-memory model shared by Python, CLI and API layers.

    The dataset is normalised:

    * grid data have dims in canonical order
      ``("latitude", "longitude")`` or ``("depth"/"period", "latitude", "longitude")``;
    * scattered data have dims ``("point",)`` with longitude/latitude (and
      optionally depth/period) auxiliary coordinates;
    * coordinates are sorted ascending, continuous in one longitude branch,
      and internal units are km (depth), s (period), degree (lon/lat) and
      km/s or % for velocity metadata.
    """

    id: str
    name: str
    dataset: xr.Dataset
    topology: GridTopology
    provenance: ModelProvenance

    @property
    def variable_names(self) -> tuple[str, ...]:
        return tuple(name for name in self.dataset.data_vars if name != VALID_MASK_VAR)

    def variable_metadata(self, variable: str) -> VariableMetadata:
        try:
            return self.provenance.variables[variable]
        except KeyError as exc:
            raise KeyError(f"no metadata for model variable {variable!r}") from exc

    def field(self, variable: str) -> xr.DataArray:
        if variable not in self.dataset or variable == VALID_MASK_VAR:
            raise KeyError(f"unknown model variable {variable!r}")
        return self.dataset[variable]

    def valid_mask(self, variable: str) -> xr.DataArray:
        """Boolean validity at nodes: finite data AND native valid_mask if present."""

        data = self.field(variable)
        mask = xr.ones_like(data, dtype=bool) & np.isfinite(data)
        if VALID_MASK_VAR in self.dataset:
            native = self.dataset[VALID_MASK_VAR]
            if native.dtype == bool:
                native_bool = native
            else:
                native_bool = native.astype(bool)
            mask = mask & native_bool
        return mask.transpose(*data.dims)

    @property
    def has_valid_mask(self) -> bool:
        return VALID_MASK_VAR in self.dataset

    @property
    def level_axis(self) -> str | None:
        return self.topology.level_axis

    @property
    def level_values(self) -> np.ndarray | None:
        axis = self.level_axis
        if axis is None:
            return None
        if self.topology.is_grid:
            return np.asarray(self.dataset[axis].values, dtype=np.float64)
        if axis in self.dataset.coords:
            return np.asarray(self.dataset.coords[axis].values, dtype=np.float64)
        return None

    def with_dataset(
        self,
        dataset: xr.Dataset,
        *,
        provenance: ModelProvenance | None = None,
        topology: GridTopology | None = None,
    ) -> SeismicModel:
        return replace(
            self,
            dataset=dataset,
            provenance=provenance if provenance is not None else self.provenance,
            topology=topology if topology is not None else self.topology,
        )

    def __post_init__(self) -> None:
        # Cheap structural validation for programmatically constructed models.
        if not self.variable_names:
            raise TopologyError(f"model {self.id!r} has no data variables")
        for name in self.variable_names:
            axis_set = set(self.dataset[name].dims)
            unknown = axis_set - set(self.topology.coordinate_axes) - {"point"}
            if unknown:
                raise TopologyError(
                    f"model variable {name!r} has unknown dimensions: {sorted(unknown)}"
                )
