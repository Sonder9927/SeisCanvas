"""FastAPI application factory for the local, loopback-only SeisCanvas service."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import tempfile
from collections.abc import Iterable
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import urlsplit

import numpy as np
from fastapi import FastAPI, File, Request, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException as StarletteHTTPException

from seiscanvas import __version__
from seiscanvas.core.errors import DataValidationError
from seiscanvas.project.config import ConfigError, default_project_config
from seiscanvas.project.schema import ProjectConfig
from seiscanvas.render.preview import PreviewRenderError
from seiscanvas.server.errors import ApiError
from seiscanvas.server.queries import answer_query
from seiscanvas.server.schemas import (
    ColormapImportRequest,
    ExportRequest,
    ExportResponse,
    GeoDownloadJobsResponse,
    GeoDownloadRequest,
    GeoDownloadResponse,
    HealthResponse,
    ModelInspectRequest,
    ModelSummary,
    OpenProjectRequest,
    PreviewResponse,
    ProjectResponse,
    ProjectRevisionResponse,
    QueryRequest,
    QueryResponse,
    SaveProjectRequest,
    SectionPreviewResponse,
    UploadResponse,
)
from seiscanvas.server.state import ProjectState, RenderNotFoundError, RenderStore

logger = logging.getLogger("seiscanvas.server")

_DEFAULT_ALLOWED_HOSTS = frozenset({"127.0.0.1", "localhost", "::1", "testserver", "testclient"})
_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


def _hostname(value: str) -> str:
    try:
        hostname = urlsplit(f"//{value}").hostname
    except ValueError:
        return ""
    return (hostname or "").rstrip(".").lower()


def _local_security_response(code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=403 if code in {"invalid_origin", "cross_site_request", "missing_request_header"} else 400,
        content={"error": {"code": code, "message": message}},
    )


class WebAssetsError(RuntimeError):
    """The built frontend is absent from this installation or source tree."""


def web_dist_dir() -> Path:
    """Return the installed build output directory ``seiscanvas/web/dist``."""

    return Path(__file__).resolve().parents[1] / "web" / "dist"


def _require_web_assets() -> Path:
    directory = web_dist_dir()
    index = directory / "index.html"
    if not index.is_file():
        raise WebAssetsError(
            "SeisCanvas web assets are missing. Install the complete wheel, or in a "
            "development checkout run `cd frontend && npm ci && npm run build`."
        )
    return directory


def _error_response(
    status_code: int,
    code: str,
    message: str,
    *,
    field: str | None = None,
    details: object | None = None,
) -> JSONResponse:
    error: dict[str, object] = {"code": code, "message": message}
    if field is not None:
        error["field"] = field
    if details is not None:
        error["details"] = details
    return JSONResponse(status_code=status_code, content={"error": error})


def create_app(
    config: ProjectConfig | None = None,
    *,
    source_path: Path | None = None,
    allowed_hosts: Iterable[str] | None = None,
    max_upload_bytes: int = 200 * 1024 * 1024,
    auto_terrain: bool = True,
) -> FastAPI:
    """Create an isolated application instance for a validated project."""

    assets_dir = _require_web_assets()
    if max_upload_bytes < 1:
        raise ValueError("max_upload_bytes must be positive")
    hosts = frozenset(
        host.rstrip(".").lower() for host in (allowed_hosts or _DEFAULT_ALLOWED_HOSTS)
    )
    project = ProjectState(config or default_project_config(), source_path=source_path)
    renders = RenderStore(project)

    app = FastAPI(
        title="SeisCanvas",
        version=__version__,
        description="Local SeisCanvas scientific plotting workbench API",
        openapi_url="/api/openapi.json",
        docs_url=None,
        redoc_url=None,
    )
    app.state.project_state = project
    app.state.render_store = renders
    from seiscanvas.geo.downloads import GeoDownloadManager

    downloads = GeoDownloadManager(on_complete=project.invalidate_geographic_cache)
    project.geo_downloads = downloads
    app.state.geo_downloads = downloads
    if auto_terrain:
        # Startup is a demand point too: a saved project may already have an
        # enabled auto terrain layer while the shared cache lacks this region.
        project.schedule_auto_terrain_downloads(None)
    app.state.max_upload_bytes = max_upload_bytes

    @app.middleware("http")
    async def local_only_guard(request: Request, call_next):
        """Reject DNS-rebinding hosts and browser cross-site mutations.

        The service is loopback-only, but a malicious web page can still try
        to send requests to 127.0.0.1.  Browsers add Origin/Sec-Fetch headers
        to those requests; a same-origin UI must carry our explicit request
        header.  Non-browser clients (CLI/tests) carry neither and remain
        usable without pretending to be an authenticated remote API.
        """

        if _hostname(request.headers.get("host", "")) not in hosts:
            return _local_security_response(
                "invalid_host", "The Host header is not an allowed local host."
            )
        if request.method in _UNSAFE_METHODS:
            origin = request.headers.get("origin")
            if origin:
                parsed_origin = urlsplit(origin)
                origin_host = (parsed_origin.hostname or "").rstrip(".").lower()
                if parsed_origin.scheme not in {"http", "https"} or origin_host not in hosts:
                    return _local_security_response(
                        "invalid_origin", "Cross-origin changes are not allowed."
                    )
            site = request.headers.get("sec-fetch-site")
            if site is not None and site.lower() not in {"same-origin", "none"}:
                return _local_security_response(
                    "cross_site_request", "Cross-site changes are not allowed."
                )
            browser_request = (
                origin is not None
                or site is not None
                or request.headers.get("sec-fetch-mode") is not None
            )
            if browser_request and request.headers.get("x-seiscanvas-request") != "1":
                return _local_security_response(
                    "missing_request_header", "The SeisCanvas request header is required."
                )
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data: blob:; connect-src 'self'; font-src 'self'; "
            "object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
        )
        return response

    def record_or_404(render_id: str):
        try:
            return renders.get(render_id)
        except RenderNotFoundError as exc:
            raise ApiError(
                404,
                "render_not_found",
                "The requested preview is not available. Render a new preview.",
                field="render_id",
            ) from exc

    @app.get("/api/health", response_model=HealthResponse, tags=["system"])
    def health() -> HealthResponse:
        return HealthResponse(status="ok", version=__version__)

    @app.get("/api/project", response_model=ProjectResponse, tags=["project"])
    def get_project(request: Request) -> ProjectResponse:
        return request.app.state.project_state.to_project_response()

    @app.get("/api/project/revision", response_model=ProjectRevisionResponse, tags=["project"])
    def get_project_revision(request: Request) -> ProjectRevisionResponse:
        state: ProjectState = request.app.state.project_state
        return ProjectRevisionResponse(
            revision=state.revision, reload_generation=state.reload_generation
        )

    @app.put("/api/project", response_model=ProjectResponse, tags=["project"])
    async def update_project(payload: ProjectConfig, request: Request) -> ProjectResponse:
        state: ProjectState = request.app.state.project_state
        previous = state.config
        try:
            await run_in_threadpool(state.update_config, payload)
        except DataValidationError as exc:
            raise ApiError(422, "data_validation_failed", str(exc)) from exc
        state.schedule_auto_terrain_downloads(previous)
        return state.to_project_response()

    @app.post("/api/project/save", response_model=ProjectResponse, tags=["project"])
    async def save_project(payload: SaveProjectRequest, request: Request) -> ProjectResponse:
        state: ProjectState = request.app.state.project_state
        try:
            await run_in_threadpool(
                state.save_project, payload.path, overwrite=payload.overwrite
            )
        except FileExistsError as exc:
            raise ApiError(
                409,
                "file_exists",
                "The destination already exists. Confirm overwrite to replace it.",
                field="path",
            ) from exc
        except ValueError as exc:
            raise ApiError(422, "save_failed", str(exc), field="path") from exc
        return state.to_project_response()

    @app.post("/api/project/open", response_model=ProjectResponse, tags=["project"])
    async def open_project(payload: OpenProjectRequest, request: Request) -> ProjectResponse:
        state: ProjectState = request.app.state.project_state
        try:
            await run_in_threadpool(state.open_project, payload.path)
        except (ConfigError, DataValidationError) as exc:
            raise ApiError(422, "project_open_failed", str(exc), field="path") from exc
        return state.to_project_response()

    @app.get("/api/models/{model_id}", response_model=ModelSummary, tags=["models"])
    def get_model(model_id: str, request: Request) -> ModelSummary:
        state: ProjectState = request.app.state.project_state
        model = state.data.models.get(model_id)
        if model is None:
            raise ApiError(
                404,
                "model_not_found",
                f"No loaded model named {model_id!r}.",
                field="model_id",
            )
        return state.model_summary(model)

    @app.post("/api/models/inspect", tags=["models"])
    def inspect_model(payload: ModelInspectRequest, request: Request) -> dict[str, Any]:
        from seiscanvas.io.inspect import inspect_input

        state: ProjectState = request.app.state.project_state
        path = Path(payload.path)
        if not path.is_absolute():
            path = state.base_dir / path
        try:
            return inspect_input(path, payload.format)
        except DataValidationError as exc:
            raise ApiError(422, "model_inspect_failed", str(exc)) from exc

    @app.post("/api/render/preview", response_model=PreviewResponse, tags=["render"])
    async def create_preview(request: Request) -> PreviewResponse:
        try:
            record = await run_in_threadpool(request.app.state.render_store.render)
        except PreviewRenderError as exc:
            raise ApiError(422, exc.code, exc.message) from exc
        return record.to_response()

    @app.get("/api/render/{render_id}", response_model=PreviewResponse, tags=["render"])
    def get_render(render_id: str, request: Request) -> PreviewResponse:
        return record_or_404(render_id).to_response()

    @app.get("/api/render/{render_id}/image", tags=["render"])
    def get_render_image(render_id: str, request: Request) -> Response:
        try:
            record = renders.get(render_id)
        except RenderNotFoundError:
            try:
                section = renders.get_section(render_id)
            except RenderNotFoundError as exc:
                raise ApiError(
                    404,
                    "render_not_found",
                    "The requested preview is not available. Render a new preview.",
                    field="render_id",
                ) from exc
            record = section
        return Response(
            content=record.png,
            media_type="image/png",
            headers={"Cache-Control": "no-store"},
        )

    @app.post(
        "/api/render/section",
        response_model=SectionPreviewResponse,
        tags=["render"],
    )
    async def create_section_preview(request: Request) -> SectionPreviewResponse:
        try:
            record = await run_in_threadpool(request.app.state.render_store.render_section)
        except PreviewRenderError as exc:
            raise ApiError(422, exc.code, exc.message) from exc
        return record.to_response()

    @app.get(
        "/api/render/section/{render_id}",
        response_model=SectionPreviewResponse,
        tags=["render"],
    )
    def get_section_render(render_id: str, request: Request) -> SectionPreviewResponse:
        try:
            return request.app.state.render_store.get_section(render_id).to_response()
        except RenderNotFoundError as exc:
            raise ApiError(
                404,
                "render_not_found",
                "The requested section render is not available. Render a new section.",
                field="render_id",
            ) from exc

    @app.post("/api/query", response_model=QueryResponse, tags=["render"])
    def query(request: QueryRequest, http_request: Request) -> QueryResponse:
        state: ProjectState = http_request.app.state.project_state
        record = record_or_404(request.render_id)
        if record.revision != state.revision:
            raise ApiError(
                409,
                "stale_render",
                "This preview belongs to an older project revision. Render a new preview.",
            )
        response = answer_query(record, request)
        if record.preparation is not None:
            from seiscanvas.render.engine import evaluate_map_values

            result_values: list[Any] = [result for result in response.results]
            point_indices = [
                index
                for index, result in enumerate(result_values)
                if result.in_map and result.longitude is not None and result.latitude is not None
            ]
            if point_indices:
                longitude = [float(result_values[index].longitude) for index in point_indices]
                latitude = [float(result_values[index].latitude) for index in point_indices]
                values, statuses, sources = evaluate_map_values(
                    record.preparation,
                    state.config,
                    state.data,
                    np.asarray(longitude, dtype=float),
                    np.asarray(latitude, dtype=float),
                )
                for index, value, status, source in zip(
                    point_indices, values, statuses, sources, strict=True
                ):
                    result = result_values[index]
                    result_values[index] = result.model_copy(
                        update={
                            "value": float(value) if status == "ok" else None,
                            "value_status": status,
                            "value_source": source,
                            "level_interpolated": record.preparation.level_interpolated,
                        }
                    )
            for index, result in enumerate(result_values):
                if not result.in_map:
                    result_values[index] = result.model_copy(update={"value_status": "outside"})
            response = response.model_copy(update={"results": result_values})
        return response

    @app.post("/api/export", response_model=ExportResponse, tags=["export"])
    async def export_figure(
        request: Request,
        payload: ExportRequest | None = None,
    ) -> ExportResponse:
        state: ProjectState = request.app.state.project_state
        body = payload or ExportRequest()
        try:
            result = await run_in_threadpool(
                state.export_file,
                target=body.target,
                fmt=body.format,
                dpi=body.dpi,
            )
        except PreviewRenderError as exc:
            raise ApiError(422, exc.code, exc.message) from exc
        return ExportResponse(**result)

    @app.get("/api/exports/{filename}", tags=["export"])
    def download_export(filename: str, request: Request) -> Response:
        if Path(filename).name != filename or filename in {"", ".", ".."}:
            raise ApiError(400, "invalid_filename", "Export filename is not valid.", field="filename")
        state: ProjectState = request.app.state.project_state
        candidate = state.resolve_exported_file(filename)
        if candidate is None or not candidate.is_file():
            raise ApiError(404, "export_not_found", f"Export {filename!r} was not found.")
        media = {".png": "image/png", ".pdf": "application/pdf", ".svg": "image/svg+xml"}.get(
            candidate.suffix.lower(), "application/octet-stream"
        )
        return FileResponse(candidate, media_type=media, filename=candidate.name)

    @app.get("/api/colormaps", tags=["colormaps"])
    def get_colormaps(request: Request) -> dict[str, Any]:
        from seiscanvas.render.colormaps import UNRESOLVED_WHITELIST, list_colormaps

        state: ProjectState = request.app.state.project_state
        with state._lock:
            imported = [cpt.as_api() for cpt in state.imported_colormaps.values()]
        return {
            "colormaps": [entry.as_api() for entry in list_colormaps()],
            "unresolved": list(UNRESOLVED_WHITELIST),
            "imported": imported,
        }

    @app.post("/api/colormaps/import", tags=["colormaps"])
    def import_colormap(payload: ColormapImportRequest, request: Request) -> dict[str, Any]:
        from seiscanvas.render.colormaps import (
            ColormapError,
            cpt_name_conflict,
            find_cpt_duplicate,
            list_colormaps,
            load_cpt,
            parse_cpt,
        )

        if (payload.path is None) == (payload.text is None):
            raise ApiError(
                422,
                "invalid_request",
                "Provide exactly one of a CPT path or CPT text.",
            )
        state: ProjectState = request.app.state.project_state
        try:
            original_filename: str | None = None
            if payload.text is not None:
                cpt_bytes = payload.text.encode("utf-8")
                cpt = parse_cpt(payload.text, name="imported")
            else:
                assert payload.path is not None
                path = Path(payload.path)
                if not path.is_absolute():
                    path = state.base_dir / path
                cpt = load_cpt(path)
                cpt_bytes = path.read_bytes()
                original_filename = path.name
            with state._lock:
                duplicate = find_cpt_duplicate(cpt, state.imported_colormaps)
                if duplicate is None:
                    conflict = cpt_name_conflict(cpt, state.imported_colormaps)
                    if conflict is not None:
                        raise ColormapError(
                            "colormap_name_conflict",
                            f"CPT name {cpt.name!r} conflicts with {conflict}; "
                            "rename the CPT and retry (the existing colormap was not replaced)",
                        )
                    record = state.colormap_store.add(
                        cpt, cpt_bytes, original_filename=original_filename
                    )
                    descriptor = record.cpt.as_api()
                elif duplicate["kind"] == "builtin":
                    descriptor = next(
                        entry.as_api()
                        for entry in list_colormaps()
                        if entry.identifier == duplicate["identifier"]
                    )
                else:
                    descriptor = state.imported_colormaps[duplicate["name"]].as_api()
        except ColormapError as exc:
            raise ApiError(422, exc.code, exc.message) from exc
        return {
            "colormap": descriptor,
            "deduplicated": duplicate is not None,
            "duplicate_of": duplicate,
        }

    @app.get("/api/geo/providers", tags=["geo"])
    def get_geo_providers(request: Request) -> dict[str, Any]:
        from seiscanvas.geo.cache import region_key
        from seiscanvas.geo.providers import cached_provider_entry, list_providers

        state: ProjectState = request.app.state.project_state
        bounds = tuple(float(value) for value in state.config.map.region)
        entries = []
        for provider in list_providers():
            entry = cached_provider_entry(
                provider.id,
                bounds=bounds if provider.kind == "terrain" else None,
            )
            entries.append(
                {
                    **provider.as_api(),
                    "cached": entry is not None,
                    "cache_region": (
                        region_key(bounds) if provider.kind == "terrain" else "global"
                    ),
                    "cache_manifest": entry.manifest if entry is not None else None,
                }
            )
        from seiscanvas.geo.builtin import builtin_assets

        return {
            "providers": entries,
            "downloads_automatic": True,
            "bundled": [asset.as_manifest() for asset in builtin_assets().values()],
        }

    @app.get("/api/geo/downloads", response_model=GeoDownloadJobsResponse, tags=["geo"])
    def geo_download_jobs(request: Request) -> GeoDownloadJobsResponse:
        manager = request.app.state.geo_downloads
        return GeoDownloadJobsResponse(jobs=manager.list())

    @app.post("/api/geo/downloads", response_model=GeoDownloadJobsResponse, tags=["geo"])
    async def geo_download_start(
        payload: GeoDownloadRequest, request: Request
    ) -> GeoDownloadJobsResponse:
        from seiscanvas.geo.providers import provider_by_id

        state: ProjectState = request.app.state.project_state
        try:
            provider = provider_by_id(payload.provider_id)
            bounds = (
                payload.bounds
                if payload.bounds is not None
                else (tuple(float(value) for value in state.config.map.region)
                      if provider.kind == "terrain" else None)
            )
            job = request.app.state.geo_downloads.start(
                payload.provider_id, bounds=bounds
            )
        except Exception as exc:
            from seiscanvas.geo.errors import GeoError

            if isinstance(exc, GeoError):
                raise ApiError(422, exc.code, exc.message) from exc
            raise
        return GeoDownloadJobsResponse(
            jobs=[request.app.state.geo_downloads.get(job["id"])]
        )

    @app.get("/api/geo/downloads/{job_id}", response_model=GeoDownloadJobsResponse, tags=["geo"])
    def geo_download_job(job_id: str, request: Request) -> GeoDownloadJobsResponse:
        try:
            job = request.app.state.geo_downloads.get(job_id)
        except KeyError as exc:
            raise ApiError(404, "geo_download_not_found", "The geographic download job is not available.") from exc
        return GeoDownloadJobsResponse(jobs=[job])

    @app.post("/api/geo/download", response_model=GeoDownloadResponse, tags=["geo"])
    async def geo_download(payload: GeoDownloadRequest, request: Request) -> GeoDownloadResponse:
        from seiscanvas.geo.errors import GeoError
        from seiscanvas.geo.providers import download_provider, provider_by_id

        state: ProjectState = request.app.state.project_state
        try:
            provider = provider_by_id(payload.provider_id)
            bounds = (
                payload.bounds
                if payload.bounds is not None
                else tuple(float(value) for value in state.config.map.region)
            )
            if provider.kind == "coastline":
                bounds_for_download = None
            else:
                bounds_for_download = bounds
            entry = await run_in_threadpool(
                download_provider, payload.provider_id, bounds=bounds_for_download
            )
        except GeoError as exc:
            raise ApiError(422, exc.code, exc.message, details={"retryable": exc.retryable}) from exc
        state.invalidate_geographic_cache()
        return GeoDownloadResponse(cache=entry.manifest)

    @app.post("/api/uploads", response_model=UploadResponse, tags=["files"])
    async def upload_file(
        request: Request, file: Annotated[UploadFile, File()]
    ) -> UploadResponse:
        state: ProjectState = request.app.state.project_state
        original_name = Path(file.filename or "upload.bin").name
        original_name = re.sub(r"[\x00-\x1f\\/]+", "_", original_name).strip() or "upload.bin"
        if original_name in {".", ".."}:
            original_name = "upload.bin"
        upload_dir = state.base_dir / "uploads"
        if upload_dir.is_symlink():
            raise ApiError(
                400,
                "upload_dir_unsafe",
                "The uploads directory must be a real directory inside the project directory.",
            )
        upload_dir.mkdir(parents=True, exist_ok=True)
        if not upload_dir.resolve().is_relative_to(state.base_dir.resolve()):
            raise ApiError(
                400,
                "upload_dir_unsafe",
                "The uploads directory is outside the project directory.",
            )
        destination = upload_dir / original_name
        counter = 1
        while destination.exists():
            destination = upload_dir / f"{Path(original_name).stem}-{counter}{destination.suffix}"
            counter += 1
        maximum = request.app.state.max_upload_bytes
        total = 0
        digest = hashlib.sha256()
        descriptor, temporary_name = tempfile.mkstemp(prefix=".upload.", dir=upload_dir)
        temporary = Path(temporary_name)
        try:
            with os.fdopen(descriptor, "wb") as handle:
                while chunk := await file.read(1024 * 1024):
                    total += len(chunk)
                    if total > maximum:
                        raise ApiError(413, "upload_too_large", "Uploads are limited to 200 MiB.")
                    digest.update(chunk)
                    handle.write(chunk)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, destination)
        finally:
            await file.close()
            temporary.unlink(missing_ok=True)
        relative = destination.relative_to(state.base_dir).as_posix()
        return UploadResponse(
            path=relative,
            filename=destination.name,
            bytes=total,
            sha256=digest.hexdigest(),
        )

    @app.exception_handler(ApiError)
    async def handle_api_error(_request: Request, exc: ApiError) -> JSONResponse:
        return _error_response(
            exc.status_code,
            exc.code,
            exc.message,
            field=exc.field,
            details=exc.details,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return _error_response(
            422,
            "invalid_request",
            "Request validation failed.",
            details=jsonable_encoder(exc.errors()),
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(
        _request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(
            exc.status_code, "http_error"
        )
        return _error_response(exc.status_code, code, str(exc.detail))

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled API error: %s", exc)
        return _error_response(500, "internal_error", "An unexpected server error occurred.")

    app.mount("/", StaticFiles(directory=str(assets_dir), html=True), name="web")
    return app
