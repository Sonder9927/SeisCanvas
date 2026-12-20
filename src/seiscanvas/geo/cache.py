"""Atomic, manifest-validated cache for downloaded geographic resources."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import platformdirs

CACHE_ENV = "SEISCANVAS_CACHE_DIR"


class GeoCacheError(ValueError):
    def __init__(self, code: str, message: str, *, retryable: bool = False) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retryable = retryable


def cache_root() -> Path:
    override = os.environ.get(CACHE_ENV)
    if override:
        return Path(override).expanduser()
    return Path(platformdirs.user_cache_dir("seiscanvas"))


def region_key(bounds: tuple[float, float, float, float] | None) -> str:
    if bounds is None:
        return "global"
    west, east, south, north = bounds
    return f"bbox_{west:.4f}_{east:.4f}_{south:.4f}_{north:.4f}".replace("-", "m")


def provider_cache_dir(
    provider_id: str, dataset_version_id: str, region: str = "global"
) -> Path:
    root = cache_root() / "geo"
    return root / provider_id / dataset_version_id / region


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@dataclass(frozen=True, slots=True)
class CacheEntry:
    directory: Path
    path: Path
    manifest: dict[str, Any]


def valid_cache_entry(
    provider_id: str,
    dataset_version_id: str,
    region: str = "global",
    *,
    verify_hash: bool = True,
) -> CacheEntry | None:
    """Return a cache entry only when its manifest and data hash are valid."""

    directory = provider_cache_dir(provider_id, dataset_version_id, region)
    manifest_path = directory / "manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(manifest, dict) or manifest.get("validated") is not True:
        return None
    filename = manifest.get("file")
    if not isinstance(filename, str) or Path(filename).name != filename:
        return None
    data_path = directory / filename
    if not data_path.is_file():
        return None
    if verify_hash:
        try:
            if sha256_file(data_path) != manifest.get("sha256"):
                return None
        except OSError:
            return None
    return CacheEntry(directory=directory, path=data_path, manifest=manifest)


def _write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    temp_path = Path(temp_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(temp_path, path)
    finally:
        temp_path.unlink(missing_ok=True)


def publish_cache_bytes(
    *,
    provider_id: str,
    dataset_version_id: str,
    region: str,
    filename: str,
    data: bytes,
    manifest_fields: dict[str, Any],
) -> CacheEntry:
    """Write a fully downloaded/validated file atomically and publish a manifest.

    A failure before this call leaves no ``validated`` manifest; a pre-existing
    file is replaced only after a complete new download is available.
    """

    directory = provider_cache_dir(provider_id, dataset_version_id, region)
    directory.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256(data).hexdigest()
    descriptor, temp_name = tempfile.mkstemp(prefix=f".{filename}.", dir=directory)
    temp_path = Path(temp_name)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, directory / filename)
    finally:
        temp_path.unlink(missing_ok=True)
    manifest = {
        **manifest_fields,
        "provider_id": provider_id,
        "dataset_version_id": dataset_version_id,
        "region": region,
        "file": filename,
        "bytes": len(data),
        "sha256": digest,
        "validated": True,
        "validated_at": datetime.now(UTC).isoformat(),
    }
    _write_json_atomic(directory / "manifest.json", manifest)
    return CacheEntry(directory=directory, path=directory / filename, manifest=manifest)


def write_manifest(directory: Path, manifest: dict[str, Any]) -> None:
    _write_json_atomic(directory / "manifest.json", manifest)


def remove_manifest(directory: Path) -> None:
    try:
        (directory / "manifest.json").unlink()
    except FileNotFoundError:
        pass


def clear_cache(provider_id: str | None = None) -> int:
    """Remove validated cache directories (used by an explicit maintenance action)."""

    root = cache_root() / "geo"
    target = root / provider_id if provider_id else root
    if not target.exists():
        return 0
    removed = 0
    for manifest in sorted(target.rglob("manifest.json"), reverse=True):
        if manifest.is_file():
            removed += 1
    import shutil

    shutil.rmtree(target)
    return removed
