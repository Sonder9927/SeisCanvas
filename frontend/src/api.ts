import type {
  ColormapDescriptor,
  ExportResponse,
  ModelInspectResponse,
  ProjectConfig,
  ProjectResponse,
  PreviewResponse,
  GeoDownloadJobsResponse,
  ProviderInfo,
  QueryPoint,
  QueryResponse,
  SectionPreviewResponse,
  UploadResponse,
} from "./types";

export class ApiClientError extends Error {
  readonly code: string;
  readonly status: number;
  readonly details: unknown;
  readonly field?: string;

  constructor(code: string, message: string, status: number, details?: unknown, field?: string) {
    super(message);
    this.name = "ApiClientError";
    this.code = code;
    this.status = status;
    this.details = details;
    this.field = field;
  }
}

interface ErrorEnvelope {
  error?: { code?: string; message?: string; details?: unknown; field?: string };
}

async function readError(response: Response): Promise<ApiClientError> {
  let payload: ErrorEnvelope | null = null;
  try {
    payload = (await response.json()) as ErrorEnvelope;
  } catch {
    payload = null;
  }
  const code = payload?.error?.code ?? "http_error";
  const message = payload?.error?.message ?? `请求失败（HTTP ${response.status}）`;
  return new ApiClientError(
    code,
    message,
    response.status,
    payload?.error?.details,
    payload?.error?.field,
  );
}

async function requestJson<T>(input: string, init?: RequestInit): Promise<T> {
  const method = (init?.method ?? "GET").toUpperCase();
  if (["POST", "PUT", "PATCH", "DELETE"].includes(method)) {
    const headers = new Headers(init?.headers);
    headers.set("X-SeisCanvas-Request", "1");
    init = { ...init, headers };
  }
  let response: Response;
  try {
    response = await fetch(input, init);
  } catch {
    throw new ApiClientError(
      "network_error",
      "无法连接本地 SeisCanvas 服务。请确认 seiscanvas web 仍在运行，然后重试。",
      0,
    );
  }
  if (!response.ok) {
    throw await readError(response);
  }
  try {
    return (await response.json()) as T;
  } catch {
    throw new ApiClientError("invalid_response", "本地服务返回了无法解析的响应。", response.status);
  }
}

export function fetchProject(): Promise<ProjectResponse> {
  return requestJson<ProjectResponse>("/api/project");
}

export function fetchProjectRevision(): Promise<{ revision: number; reload_generation: number }> {
  return requestJson<{ revision: number; reload_generation: number }>("/api/project/revision");
}

export function requestPreview(): Promise<PreviewResponse> {
  return requestJson<PreviewResponse>("/api/render/preview", { method: "POST" });
}

export function requestSection(): Promise<SectionPreviewResponse> {
  return requestJson<SectionPreviewResponse>("/api/render/section", { method: "POST" });
}

export function updateProject(config: ProjectConfig): Promise<ProjectResponse> {
  return requestJson<ProjectResponse>("/api/project", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(config),
  });
}

export function saveProject(path: string | null, overwrite = false): Promise<ProjectResponse> {
  return requestJson<ProjectResponse>("/api/project/save", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path, overwrite }),
  });
}

export function openProject(path: string): Promise<ProjectResponse> {
  return requestJson<ProjectResponse>("/api/project/open", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path }),
  });
}

export function exportFigure(
  target: "map" | "section",
  format?: "png" | "pdf" | "svg",
  dpi?: number,
): Promise<ExportResponse> {
  return requestJson<ExportResponse>("/api/export", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ target, format: format ?? null, dpi: dpi ?? null }),
  });
}

export function queryPoints(renderId: string, points: QueryPoint[]): Promise<QueryResponse> {
  return requestJson<QueryResponse>("/api/query", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ render_id: renderId, points }),
  });
}

export function fetchColormaps(): Promise<{
  colormaps: ColormapDescriptor[];
  unresolved: string[];
  imported?: ColormapDescriptor[];
}> {
  return requestJson("/api/colormaps");
}

export function importColormap(payload: {
  path?: string;
  text?: string;
}): Promise<{
  colormap: ColormapDescriptor;
  deduplicated: boolean;
  duplicate_of: {
    kind: "builtin" | "imported";
    name: string;
    identifier: string;
    source: string;
    source_path: string | null;
  } | null;
}> {
  return requestJson("/api/colormaps/import", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function fetchProviders(): Promise<{
  providers: ProviderInfo[];
  downloads_automatic: boolean;
  bundled: import("./types").BuiltinGeoAsset[];
}> {
  return requestJson("/api/geo/providers");
}

export function downloadProvider(providerId: string): Promise<{ cache: Record<string, unknown> }> {
  return requestJson("/api/geo/download", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ provider_id: providerId, bounds: null }),
  });
}

export function startGeoDownload(
  providerId: string,
  bounds: [number, number, number, number] | null = null,
): Promise<GeoDownloadJobsResponse> {
  return requestJson("/api/geo/downloads", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ provider_id: providerId, bounds }),
  });
}

export function fetchGeoDownloads(): Promise<GeoDownloadJobsResponse> {
  return requestJson("/api/geo/downloads");
}

export async function uploadFile(file: File): Promise<UploadResponse> {
  const form = new FormData();
  form.append("file", file, file.name);
  return requestJson<UploadResponse>("/api/uploads", { method: "POST", body: form });
}

export function inspectModel(
  path: string,
  format?: "table" | "netcdf" | "gmt_grd" | null,
): Promise<ModelInspectResponse> {
  return requestJson<ModelInspectResponse>("/api/models/inspect", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path, format: format ?? null }),
  });
}

export function describeClientError(error: unknown): string {
  if (error instanceof Error) {
    return error.message;
  }
  return "发生未知错误。";
}
