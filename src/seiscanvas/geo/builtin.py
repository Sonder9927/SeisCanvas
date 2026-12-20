"""Bundled Natural Earth 1:50m vector resources.

The small archives in ``geo/data`` ship in the wheel so the default map does not
need a cache, network access, or a user-supplied map file.  Their provenance,
per-file embedded Natural Earth versions, source URL, byte size, SHA-256 and
public-domain license are recorded in ``builtin_manifest.json``.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

_DATA_DIR = Path(__file__).resolve().parent / "data"
_MANIFEST_PATH = _DATA_DIR / "builtin_manifest.json"
_ENV_KINDS = {
    "coastline": "coastline",
    "land": "land",
    "ocean": "ocean",
    "lake": "lake",
    "boundary_country": "boundary_country",
    "boundary_admin1": "boundary_admin1",
}


@dataclass(frozen=True, slots=True)
class BuiltinAsset:
    kind: str
    file: str
    version: str
    bytes: int
    sha256: str
    source_url: str

    @property
    def path(self) -> Path:
        return _DATA_DIR / "ne_50m" / self.file

    def as_manifest(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "file": self.file,
            "version": self.version,
            "resolution": "50m",
            "format": "zip/shapefile",
            "source_url": self.source_url,
            "bytes": self.bytes,
            "sha256": self.sha256,
            "license_id": "natural_earth_public_domain",
            "license_url": "https://www.naturalearthdata.com/about/terms-of-use/",
            "attribution_text": "Made with Natural Earth.",
            "attribution_required": False,
            "not_for_navigation": False,
            "bundled": True,
        }


@lru_cache(maxsize=1)
def builtin_manifest() -> dict[str, Any]:
    return json.loads(_MANIFEST_PATH.read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def builtin_assets() -> dict[str, BuiltinAsset]:
    return {
        item["kind"]: BuiltinAsset(
            kind=item["kind"],
            file=item["file"],
            version=str(item["version"]),
            bytes=int(item["bytes"]),
            sha256=str(item["sha256"]),
            source_url=str(item["source_url"]),
        )
        for item in builtin_manifest()["files"]
    }


def builtin_asset(kind: str) -> BuiltinAsset | None:
    """Return the bundled 1:50m asset for a layer kind, if one exists."""

    return builtin_assets().get(kind)


def verify_builtin_assets() -> list[str]:
    """Return manifest/checksum violations for the bundled set (empty means OK)."""

    problems: list[str] = []
    for kind, asset in builtin_assets().items():
        if not asset.path.is_file():
            problems.append(f"{kind}: missing {asset.path}")
            continue
        if asset.path.stat().st_size != asset.bytes:
            problems.append(f"{kind}: byte size mismatch")
        if hashlib.sha256(asset.path.read_bytes()).hexdigest() != asset.sha256:
            problems.append(f"{kind}: SHA-256 mismatch")
    return problems


def builtin_kinds() -> tuple[str, ...]:
    return tuple(sorted(builtin_assets()))


__all__ = [
    "BuiltinAsset",
    "builtin_asset",
    "builtin_assets",
    "builtin_kinds",
    "builtin_manifest",
    "verify_builtin_assets",
]
