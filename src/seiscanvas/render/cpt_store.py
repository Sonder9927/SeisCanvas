"""Persistent, project-local store for accepted custom CPT colormaps.

The store is deliberately small and content-addressed: the CPT bytes live at
``<project>/.seiscanvas/colormaps/<sha256>.cpt`` with a tiny JSON sidecar for
the user-visible name and original filename.  An unsaved project uses an
in-memory store; Save As copies it to the destination project directory.

Stable project references are ``colormap.cpt_id`` (the full SHA-256).  The
legacy ``colormap.cpt_path`` remains readable and is migrated on project load.
A missing ``cpt_id`` is an explicit error, never a reason to fall back to a
same-named built-in palette.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
from dataclasses import dataclass, replace
from pathlib import Path

from seiscanvas.render.colormaps import ColormapError, CptColormap, load_cpt

STORE_DIRECTORY = Path(".seiscanvas") / "colormaps"
_ID_PATTERN = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True, slots=True)
class StoredCpt:
    cpt_id: str
    cpt: CptColormap
    data: bytes
    path: Path | None
    original_filename: str | None = None


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _atomic_write(path: Path, data: bytes) -> None:
    temp_path = path.with_name(f".{path.name}.{secrets.token_hex(5)}.tmp")
    try:
        temp_path.write_bytes(data)
        os.replace(temp_path, path)
    finally:
        try:
            temp_path.unlink(missing_ok=True)
        except OSError:
            pass


class PersistentCptStore:
    """Content-addressed CPT library, per project directory or in memory."""

    def __init__(self, base_dir: Path | None) -> None:
        self.base_dir = Path(base_dir) if base_dir is not None else None
        self.directory = self.base_dir / STORE_DIRECTORY if self.base_dir is not None else None
        self.by_id: dict[str, StoredCpt] = {}
        self.by_name: dict[str, CptColormap] = {}
        self.issues: list[str] = []
        if self.directory is not None:
            self.load()

    @property
    def persistent(self) -> bool:
        return self.directory is not None

    def load(self) -> None:
        """Load all valid sidecar+CPT pairs; keep integrity issues as warnings."""

        self.by_id.clear()
        self.by_name.clear()
        self.issues.clear()
        if self.directory is None or not self.directory.is_dir():
            return
        for metadata_path in sorted(self.directory.glob("*.json")):
            try:
                metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
                if not isinstance(metadata, dict):
                    raise ValueError("metadata is not an object")
                cpt_id = str(metadata.get("cpt_id", ""))
                name = str(metadata.get("name", "")).strip()
                if not _ID_PATTERN.fullmatch(cpt_id):
                    raise ValueError("invalid cpt_id")
                if metadata_path.stem != cpt_id:
                    raise ValueError("sidecar filename does not match cpt_id")
                if not name:
                    raise ValueError("missing stored name")
                cpt_path = self.directory / f"{cpt_id}.cpt"
                if not cpt_path.is_file():
                    raise ValueError("CPT data file is missing")
                data = cpt_path.read_bytes()
                if _sha256(data) != cpt_id:
                    raise ValueError("CPT data hash does not match its cpt_id")
                cpt = load_cpt(cpt_path, name=name)
                if cpt.sha256 != cpt_id:
                    raise ValueError("parsed CPT hash does not match its cpt_id")
                record = StoredCpt(
                    cpt_id=cpt_id,
                    cpt=cpt,
                    data=data,
                    path=cpt_path,
                    original_filename=metadata.get("original_filename"),
                )
                if name in self.by_name and self.by_name[name].sha256 != cpt_id:
                    raise ValueError(f"stored CPT name {name!r} is duplicated by another id")
                self.by_id[cpt_id] = record
                self.by_name[name] = cpt
            except (OSError, ValueError, UnicodeError, ColormapError) as exc:
                self.issues.append(f"stored CPT {metadata_path.name} was ignored: {exc}")

    def add(
        self,
        cpt: CptColormap,
        data: bytes,
        *,
        original_filename: str | None = None,
    ) -> StoredCpt:
        """Store original CPT bytes and return a stable record.

        `cpt.sha256` is the byte hash produced by parse/load; the persisted id
        is the same hash so a project reference can never depend on a filename.
        """

        raw = bytes(data)
        digest = _sha256(raw)
        if digest != cpt.sha256:
            raise ColormapError(
                "invalid_cpt",
                "CPT bytes changed between parsing and persistence; import was not stored",
            )
        existing = self.by_id.get(digest)
        if existing is not None:
            return existing
        path = self.directory / f"{digest}.cpt" if self.directory is not None else None
        stored = StoredCpt(
            cpt_id=digest,
            cpt=replace(cpt, source_path=str(path) if path is not None else cpt.source_path),
            data=raw,
            path=path,
            original_filename=original_filename,
        )
        if self.directory is not None:
            self.directory.mkdir(parents=True, exist_ok=True)
            _atomic_write(self.directory / f"{digest}.cpt", raw)
            metadata = {
                "schema_version": 1,
                "cpt_id": digest,
                "name": cpt.name,
                "original_filename": original_filename,
                "sha256": digest,
            }
            _atomic_write(
                self.directory / f"{digest}.json",
                json.dumps(metadata, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8"),
            )
        self.by_id[digest] = stored
        self.by_name[cpt.name] = stored.cpt
        return stored

    def get(self, cpt_id: str) -> StoredCpt | None:
        return self.by_id.get(cpt_id)

    def find_name(self, name: str) -> StoredCpt | None:
        for record in self.by_id.values():
            if record.cpt.name == name:
                return record
        return None

    def copy_to(self, destination_base: Path) -> None:
        """Copy the library for Save As to another project directory."""

        if self.base_dir is not None and destination_base.resolve() == self.base_dir.resolve():
            return
        target_directory = destination_base / STORE_DIRECTORY
        target_directory.mkdir(parents=True, exist_ok=True)
        for record in self.by_id.values():
            data_path = target_directory / f"{record.cpt_id}.cpt"
            metadata_path = target_directory / f"{record.cpt_id}.json"
            # Content-addressed files are immutable for a given id.
            if not data_path.exists():
                _atomic_write(data_path, record.data)
            elif data_path.read_bytes() != record.data:
                raise ValueError(f"destination CPT {record.cpt_id} already exists with different bytes")
            if not metadata_path.exists():
                metadata = {
                    "schema_version": 1,
                    "cpt_id": record.cpt_id,
                    "name": record.cpt.name,
                    "original_filename": record.original_filename,
                    "sha256": record.cpt_id,
                }
                _atomic_write(
                    metadata_path,
                    json.dumps(metadata, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8"),
                )


def load_persisted_cpt(base_dir: Path | None, cpt_id: str) -> CptColormap:
    """Resolve a stable project cpt_id, with explicit failure for missing data."""

    if base_dir is None or not _ID_PATTERN.fullmatch(cpt_id):
        raise ColormapError(
            "cpt_missing",
            f"stored CPT reference {cpt_id!r} is invalid or has no project store; "
            "re-import the CPT or choose a valid color map (no automatic fallback)",
        )
    directory = Path(base_dir) / STORE_DIRECTORY
    data_path = directory / f"{cpt_id}.cpt"
    metadata_path = directory / f"{cpt_id}.json"
    if not data_path.is_file():
        raise ColormapError(
            "cpt_missing",
            f"stored CPT {cpt_id} is missing from the project; "
            "re-import the CPT or choose a valid color map (no automatic fallback)",
        )
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        name = str(metadata["name"])
        data = data_path.read_bytes()
        if _sha256(data) != cpt_id:
            raise ValueError("CPT data hash does not match cpt_id")
        cpt = load_cpt(data_path, name=name)
        if cpt.sha256 != cpt_id:
            raise ValueError("parsed CPT hash does not match cpt_id")
        return cpt
    except (OSError, ValueError, KeyError, TypeError, UnicodeError, ColormapError) as exc:
        raise ColormapError(
            "cpt_missing",
            f"stored CPT {cpt_id} is unreadable ({exc}); "
            "re-import the CPT or choose a valid color map (no automatic fallback)",
        ) from exc


def migrate_legacy_colormap(config, base_dir: Path, store: PersistentCptStore):
    """Return (possibly migrated config, warnings) for legacy cpt_path projects.

    The top-level map/uniform colormap and both split-section band references
    are migrated.  Missing legacy files keep their explicit path and warn; no
    fallback palette is ever chosen.
    """

    warnings: list[str] = []

    def migrate_one(band, label: str):
        if band.cpt_id is not None or band.cpt_path is None:
            return band
        path = Path(band.cpt_path)
        if not path.is_absolute():
            path = base_dir / path
        try:
            data = path.read_bytes()
            cpt = load_cpt(path, name=band.name)
            record = store.add(cpt, data, original_filename=path.name)
        except (OSError, ColormapError) as exc:
            warnings.append(
                f"{label} legacy CPT {band.cpt_path!r} could not be migrated: {exc}"
            )
            return band
        migrated = band.model_copy(update={"cpt_id": record.cpt_id})
        warnings.append(
            f"{label} legacy CPT {band.cpt_path!r} migrated to project store id {record.cpt_id}"
        )
        return migrated

    config = config.model_copy(
        update={"colormap": migrate_one(config.colormap, "colormap")}
    )
    section_scale = config.section_color_scale
    upper = migrate_one(section_scale.upper, "section_color_scale.upper")
    lower = migrate_one(section_scale.lower, "section_color_scale.lower")
    if upper is not section_scale.upper or lower is not section_scale.lower:
        config = config.model_copy(
            update={
                "section_color_scale": section_scale.model_copy(
                    update={"upper": upper, "lower": lower}
                )
            }
        )
    return config, warnings


__all__ = [
    "PersistentCptStore",
    "StoredCpt",
    "load_persisted_cpt",
    "migrate_legacy_colormap",
    "STORE_DIRECTORY",
]
