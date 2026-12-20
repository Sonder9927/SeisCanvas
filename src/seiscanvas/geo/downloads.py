"""Non-blocking geographic download jobs with observable progress/error state."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any

from seiscanvas.geo.errors import GeoError
from seiscanvas.geo.providers import download_provider, provider_by_id


def _now() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(slots=True)
class GeoDownloadJob:
    id: str
    provider_id: str
    bounds: tuple[float, float, float, float] | None
    status: str = "queued"
    bytes_received: int = 0
    bytes_total: int | None = None
    error_code: str | None = None
    error_message: str | None = None
    retryable: bool = False
    cache: dict[str, Any] | None = None
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)

    def as_api(self) -> dict[str, Any]:
        return asdict(self)


class GeoDownloadManager:
    """Start at most one active job per provider+region, in a daemon thread.

    The manager owns only process-local job state. Persistent data identity and
    provenance stay in the shared cache manifest written by the downloader.
    """

    def __init__(
        self,
        *,
        downloader: Callable[..., Any] = download_provider,
        on_complete: Callable[[], None] | None = None,
        max_jobs: int = 32,
    ) -> None:
        self._downloader = downloader
        self._on_complete = on_complete
        self._max_jobs = max_jobs
        self._jobs: dict[str, GeoDownloadJob] = {}
        self._order: list[str] = []
        self._lock = threading.RLock()

    def _find_active(self, provider_id: str, bounds: tuple[float, float, float, float] | None):
        for job_id in reversed(self._order):
            job = self._jobs[job_id]
            if (
                job.provider_id == provider_id
                and job.bounds == bounds
                and job.status in {"queued", "downloading", "validating"}
            ):
                return job
        return None

    def start(
        self,
        provider_id: str,
        *,
        bounds: tuple[float, float, float, float] | None = None,
        force: bool = False,
    ) -> dict[str, Any]:
        provider_by_id(provider_id)  # validate synchronously as API 422
        if provider_id.startswith("etopo") and bounds is None:
            raise GeoError("provider.invalid_request", "terrain download requires map bounds")
        normalized = tuple(float(value) for value in bounds) if bounds is not None else None
        with self._lock:
            active = self._find_active(provider_id, normalized)
            if active is not None:
                return active.as_api()
            job = GeoDownloadJob(
                id=f"geo-{uuid.uuid4().hex[:12]}",
                provider_id=provider_id,
                bounds=normalized,
            )
            self._jobs[job.id] = job
            self._order.append(job.id)
            self._prune()
            worker = threading.Thread(
                target=self._run,
                args=(job.id, force),
                name=f"seiscanvas-geo-{provider_id}",
                daemon=True,
            )
            worker.start()
            return job.as_api()

    def _prune(self) -> None:
        while len(self._order) > self._max_jobs:
            old_id = self._order[0]
            old = self._jobs.get(old_id)
            if old is not None and old.status in {"queued", "downloading", "validating"}:
                break
            self._order.pop(0)
            self._jobs.pop(old_id, None)

    def _run(self, job_id: str, force: bool) -> None:
        with self._lock:
            job = self._jobs[job_id]
            job.status = "downloading"
            job.updated_at = _now()
            provider_id, bounds = job.provider_id, job.bounds

        def progress(received: int, total: int | None) -> None:
            with self._lock:
                target = self._jobs.get(job_id)
                if target is None:
                    return
                target.bytes_received = max(target.bytes_received, int(received))
                if total is not None:
                    target.bytes_total = int(total)
                target.status = "downloading"
                target.updated_at = _now()

        try:
            entry = self._downloader(
                provider_id, bounds=bounds, force=force, on_progress=progress
            )
            with self._lock:
                target = self._jobs[job_id]
                target.status = "validating"
                target.updated_at = _now()
                target.bytes_received = max(target.bytes_received, entry.path.stat().st_size)
                target.bytes_total = max(target.bytes_total or 0, entry.path.stat().st_size)
                target.cache = entry.manifest
                target.status = "done"
                target.updated_at = _now()
            if self._on_complete is not None:
                self._on_complete()
        except GeoError as exc:
            with self._lock:
                target = self._jobs[job_id]
                target.status = "error"
                target.error_code = exc.code
                target.error_message = exc.message
                target.retryable = exc.retryable
                target.updated_at = _now()
        except Exception as exc:  # defensive: an unexpected provider bug must be visible
            with self._lock:
                target = self._jobs[job_id]
                target.status = "error"
                target.error_code = "provider.unexpected"
                target.error_message = str(exc)
                target.retryable = True
                target.updated_at = _now()

    def get(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                raise KeyError(job_id)
            return job.as_api()

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            return [self._jobs[job_id].as_api() for job_id in self._order if job_id in self._jobs]


__all__ = ["GeoDownloadJob", "GeoDownloadManager"]
