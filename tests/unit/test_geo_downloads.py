from __future__ import annotations

import threading
import time

from seiscanvas.geo.cache import publish_cache_bytes, region_key
from seiscanvas.geo.downloads import GeoDownloadManager
from seiscanvas.geo.errors import GeoError


def _wait(manager: GeoDownloadManager, job_id: str, timeout: float = 3.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = manager.get(job_id)
        if job["status"] in {"done", "error"}:
            return job
        time.sleep(0.01)
    raise AssertionError("download job did not finish in time")


def _entry_for(provider_id: str, bounds, *, data: bytes = b"verified"):
    from seiscanvas.geo.providers import provider_by_id

    provider = provider_by_id(provider_id)
    return publish_cache_bytes(
        provider_id=provider.id,
        dataset_version_id=provider.dataset_version_id,
        region=region_key(bounds),
        filename="test.nc",
        data=data,
        manifest_fields={"license_id": provider.license_id},
    )


def test_async_job_reports_progress_done_and_success_callback() -> None:
    bounds = (110.0, 111.0, 30.0, 31.0)
    gate = threading.Event()
    callback: list[str] = []

    def fake_downloader(provider_id, *, bounds, on_progress=None, force=False, **_kwargs):
        assert force is False
        gate.wait(2)
        if on_progress is not None:
            on_progress(12, 24)
            on_progress(24, 24)
        return _entry_for(provider_id, bounds)

    manager = GeoDownloadManager(downloader=fake_downloader, on_complete=lambda: callback.append("ok"))
    started = manager.start("etopo_2022_surface_60s", bounds=bounds)
    assert started["status"] in {"queued", "downloading"}
    gate.set()
    job = _wait(manager, started["id"])
    assert job["status"] == "done"
    assert job["bytes_received"] == job["bytes_total"] == 24
    assert job["error_code"] is None
    assert job["cache"] is not None
    assert callback == ["ok"]


def test_download_failure_is_retryable_and_retry_gets_a_new_job() -> None:
    bounds = (110.0, 111.0, 30.0, 31.0)
    attempts: list[int] = []

    def flaky(provider_id, *, bounds, on_progress=None, force=False, **_kwargs):
        attempts.append(1)
        if len(attempts) == 1:
            raise GeoError("provider.offline", "network disabled for test", retryable=True)
        if on_progress is not None:
            on_progress(10, 10)
        return _entry_for(provider_id, bounds)

    manager = GeoDownloadManager(downloader=flaky)
    first = manager.start("etopo_2022_surface_60s", bounds=bounds)
    failed = _wait(manager, first["id"])
    assert failed["status"] == "error"
    assert failed["error_code"] == "provider.offline"
    assert failed["retryable"] is True
    retry = manager.start("etopo_2022_surface_60s", bounds=bounds)
    assert retry["id"] != first["id"]
    succeeded = _wait(manager, retry["id"])
    assert succeeded["status"] == "done"
    assert len(attempts) == 2

    # Finished jobs are listed for UI progress/history; an invalid provider is rejected before a job exists.
    assert len(manager.list()) == 2
    try:
        manager.start("not-a-provider", bounds=bounds)
    except GeoError as exc:
        assert exc.code == "provider.unknown"
    else:  # pragma: no cover
        raise AssertionError("unknown provider should fail synchronously")
