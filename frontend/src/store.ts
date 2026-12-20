import { create } from "zustand";
import {
  ApiClientError,
  describeClientError,
  exportFigure,
  fetchProject,
  openProject as apiOpenProject,
  queryPoints,
  requestPreview,
  requestSection,
  saveProject as apiSaveProject,
  updateProject,
} from "./api";
import type {
  ExportResponse,
  ProjectConfig,
  ProjectResponse,
  PreviewResponse,
  QueryResult,
  SectionPreviewResponse,
} from "./types";

export type LoadPhase = "idle" | "loading" | "ready" | "error";
export type ApplyPhase = "idle" | "applying" | "ready" | "error";
export type QueryPhase = "idle" | "loading" | "ready" | "outside" | "error";
export type InspectorTab = "color" | "map" | "data" | "style" | "export";
export type ThemeMode = "light" | "dark" | "system";

export interface SelectedCoordinate {
  pixelX: number;
  pixelY: number;
  longitude: number;
  latitude: number;
}

export interface SaveResult {
  ok: boolean;
  conflict?: boolean;
  error?: string;
}

interface WorkbenchState {
  project: ProjectResponse | null;
  config: ProjectConfig | null;
  preview: PreviewResponse | null;
  sectionPreview: SectionPreviewResponse | null;
  phase: LoadPhase;
  error: string | null;
  applyPhase: ApplyPhase;
  applyError: string | null;
  applyPending: boolean;
  sectionError: string | null;
  dirty: boolean;
  saving: boolean;
  saveError: string | null;
  autoApply: boolean;
  exportResult: ExportResponse | null;
  exportError: string | null;
  history: ProjectConfig[];
  historyIndex: number;
  selection: SelectedCoordinate | null;
  queryPhase: QueryPhase;
  queryError: string | null;
  queryResult: QueryResult | null;
  inspectorTab: InspectorTab;
  selectedLayerId: string | null;
  theme: ThemeMode;
  sectionPick: 0 | 1 | 2;
  load: () => Promise<void>;
  refreshPreview: () => Promise<void>;
  mutateConfig: (
    mutate: (draft: ProjectConfig) => void,
    options?: { history?: "push" | "replace" },
  ) => void;
  undo: () => void;
  redo: () => void;
  applyNow: () => Promise<boolean>;
  retryApply: () => Promise<void>;
  queryPixel: (x: number, y: number) => Promise<QueryResult | null>;
  clearSelection: () => void;
  setInspectorTab: (tab: InspectorTab) => void;
  selectLayer: (id: string | null) => void;
  setTheme: (theme: ThemeMode) => void;
  setAutoApply: (autoApply: boolean) => void;
  setSectionPick: (stage: 0 | 1 | 2) => void;
  save: (path?: string | null, overwrite?: boolean) => Promise<SaveResult>;
  openProject: (path: string) => Promise<void>;
  exportCurrent: (target: "map" | "section") => Promise<void>;
  clearExportResult: () => void;
}

let loadSequence = 0;
let applySequence = 0;
let querySequence = 0;
let applyTimer: number | undefined;

function parseTheme(value: string | null): ThemeMode {
  return value === "dark" || value === "light" || value === "system" ? value : "system";
}

function defaultTheme(): ThemeMode {
  if (typeof window === "undefined") {
    return "system";
  }
  return parseTheme(window.localStorage.getItem("seiscanvas.theme"));
}

function defaultAutoApply(): boolean {
  if (typeof window === "undefined") {
    return true;
  }
  return window.localStorage.getItem("seiscanvas.autoApply") !== "0";
}

async function readPreviews(
  config: ProjectConfig | null,
  sequence: number,
): Promise<{
  preview: PreviewResponse;
  sectionPreview: SectionPreviewResponse | null;
  sectionError: string | null;
}> {
  const preview = await requestPreview();
  if (sequence !== applySequence && sequence !== loadSequence) {
    throw new ApiClientError("stale", "stale preview", 0);
  }
  let sectionPreview: SectionPreviewResponse | null = null;
  let sectionError: string | null = null;
  if (config !== null && config.view.type !== "map" && config.section !== null) {
    try {
      sectionPreview = await requestSection();
    } catch (error) {
      sectionError = describeClientError(error);
    }
  }
  return { preview, sectionPreview, sectionError };
}

function queueApply(delay = 320): void {
  const state = useWorkbench.getState();
  if (state.config === null || !state.autoApply) {
    return;
  }
  const sequence = ++applySequence;
  if (applyTimer !== undefined) {
    window.clearTimeout(applyTimer);
  }
  useWorkbench.setState({ applyPhase: "applying", applyError: null });
  applyTimer = window.setTimeout(() => {
    applyTimer = undefined;
    void performApply(sequence);
  }, delay);
}

async function performApply(sequence: number): Promise<boolean> {
  const state = useWorkbench.getState();
  if (state.config === null) {
    return false;
  }
  const sent = state.config;
  try {
    const project = await updateProject(sent);
    if (sequence !== applySequence) {
      return false;
    }
    useWorkbench.setState({ project });
    const { preview, sectionPreview, sectionError } = await readPreviews(sent, applySequence);
    if (sequence !== applySequence) {
      return false;
    }
    useWorkbench.setState({
      preview,
      sectionPreview,
      sectionError,
      applyPhase: "ready",
      applyError: null,
      applyPending: false,
      phase: "ready",
      selection: null,
      queryPhase: "idle",
      queryResult: null,
      queryError: null,
      project,
    });
    return true;
  } catch (error) {
    if (sequence === applySequence) {
      useWorkbench.setState({
        applyPhase: "error",
        applyError: describeClientError(error),
      });
    }
    return false;
  }
}

export const useWorkbench = create<WorkbenchState>()((set, get) => ({
  project: null,
  config: null,
  preview: null,
  sectionPreview: null,
  phase: "idle",
  error: null,
  applyPhase: "idle",
  applyError: null,
  applyPending: false,
  sectionError: null,
  dirty: false,
  saving: false,
  saveError: null,
  autoApply: defaultAutoApply(),
  exportResult: null,
  exportError: null,
  history: [],
  historyIndex: -1,
  selection: null,
  queryPhase: "idle",
  queryError: null,
  queryResult: null,
  inspectorTab: "color",
  selectedLayerId: null,
  theme: defaultTheme(),
  sectionPick: 0,

  load: async () => {
    const sequence = ++loadSequence;
    applySequence += 1;
    if (applyTimer !== undefined) {
      window.clearTimeout(applyTimer);
      applyTimer = undefined;
    }
    querySequence += 1;
    set({ phase: "loading", error: null, applyPhase: "idle", applyError: null });
    try {
      const project = await fetchProject();
      if (sequence !== loadSequence) {
        return;
      }
      const config = project.config;
      set({ project, config });
      if (config === null) {
        set({ phase: "error", error: "工程配置缺失。" });
        return;
      }
      const { preview, sectionPreview, sectionError } = await readPreviews(config, sequence);
      if (sequence !== loadSequence) {
        return;
      }
      set({
        project,
        config,
        preview,
        sectionPreview,
        sectionError,
        phase: "ready",
        error: null,
        applyPhase: "ready",
        applyPending: false,
        dirty: false,
        history: [structuredClone(config)],
        historyIndex: 0,
        selection: null,
        queryPhase: "idle",
        queryResult: null,
        queryError: null,
        sectionPick: 0,
      });
    } catch (error) {
      if (sequence !== loadSequence) {
        return;
      }
      set({ phase: "error", error: describeClientError(error) });
    }
  },

  refreshPreview: async () => {
    // Ordinary state revisions (save, validated geographic-cache arrival) can
    // invalidate the render record's revision without changing the config
    // draft. Refresh only the server project metadata and preview records, so
    // map point queries stay revision-synchronized while unsaved settings are
    // never overwritten.
    const before = get();
    if (
      before.project === null
      || before.phase === "loading"
      || before.applyPending
      || before.applyPhase === "applying"
    ) {
      return;
    }
    const calledWhileSaving = before.saving;
    const sequence = ++loadSequence;
    const requestApplySequence = applySequence;
    querySequence += 1;
    try {
      const project = await fetchProject();
      if (sequence !== loadSequence || project.config === null) return;
      const { preview, sectionPreview, sectionError } = await readPreviews(
        project.config,
        sequence,
      );
      if (sequence !== loadSequence) return;
      const current = get();
      if (
        requestApplySequence !== applySequence
        || current.applyPending
        || current.applyPhase === "applying"
        || (!calledWhileSaving && current.saving)
      ) {
        return;
      }
      set({
        project,
        preview,
        sectionPreview,
        sectionError,
        applyPhase: current.applyPhase === "error" ? "ready" : current.applyPhase,
        applyError: current.applyPhase === "error" ? null : current.applyError,
        selection: null,
        queryPhase: "idle",
        queryResult: null,
        queryError: null,
      });
    } catch {
      // Background synchronization is best-effort; the next watcher tick or
      // explicit action retries. Never replace the user's config draft here.
    }
  },

  mutateConfig: (mutate, options) => {
    const state = get();
    if (state.config === null) {
      return;
    }
    const next = structuredClone(state.config);
    mutate(next);
    const history = state.history.slice(0, state.historyIndex + 1);
    const replaceLast = options?.history === "replace" && state.historyIndex >= 0;
    if (replaceLast) {
      // A continuous slider drag is one undo step: replace its in-progress tip
      // instead of pushing one history entry per input event.
      history[state.historyIndex] = structuredClone(next);
    } else {
      history.push(structuredClone(next));
      if (history.length > 70) {
        history.shift();
      }
    }
    set({
      config: next,
      history,
      historyIndex: replaceLast ? state.historyIndex : history.length - 1,
      dirty: true,
      applyError: null,
      applyPending: true,
    });
    queueApply();
  },

  undo: () => {
    const state = get();
    if (state.historyIndex <= 0) {
      return;
    }
    const index = state.historyIndex - 1;
    const config = structuredClone(state.history[index]);
    set({ config, historyIndex: index, dirty: true, applyError: null, applyPending: true });
    queueApply(0);
  },

  redo: () => {
    const state = get();
    if (state.historyIndex < 0 || state.historyIndex >= state.history.length - 1) {
      return;
    }
    const index = state.historyIndex + 1;
    const config = structuredClone(state.history[index]);
    set({ config, historyIndex: index, dirty: true, applyError: null, applyPending: true });
    queueApply(0);
  },

  applyNow: async () => {
    if (get().config === null) {
      return false;
    }
    if (applyTimer !== undefined) {
      window.clearTimeout(applyTimer);
      applyTimer = undefined;
    }
    const sequence = ++applySequence;
    set({ applyPhase: "applying", applyError: null });
    return performApply(sequence);
  },

  retryApply: async () => {
    await get().applyNow();
  },

  queryPixel: async (x, y) => {
    const state = get();
    const preview = state.preview;
    if (preview === null) {
      return null;
    }
    if (state.applyPhase === "applying" || state.applyPhase === "error" || state.saving) {
      return null;
    }
    const sequence = ++querySequence;
    const renderedId = preview.render_id;
    set({ queryPhase: "loading", queryError: null });
    try {
      const response = await queryPoints(renderedId, [{ kind: "pixel", x, y }]);
      if (sequence !== querySequence || get().preview?.render_id !== renderedId) {
        return null;
      }
      const result = response.results[0];
      if (
        result === undefined ||
        !result.in_map ||
        result.longitude === null ||
        result.latitude === null
      ) {
        set({ selection: null, queryPhase: "outside", queryResult: result ?? null, queryError: null });
        return result ?? null;
      }
      set({
        selection: {
          pixelX: x,
          pixelY: y,
          longitude: result.longitude,
          latitude: result.latitude,
        },
        queryPhase: "ready",
        queryResult: result,
        queryError: null,
      });
      return result;
    } catch (error) {
      if (sequence !== querySequence || get().preview?.render_id !== renderedId) {
        return null;
      }
      set({
        selection: null,
        queryPhase: "error",
        queryResult: null,
        queryError: describeClientError(error),
      });
      return null;
    }
  },

  clearSelection: () => {
    querySequence += 1;
    set({ selection: null, queryPhase: "idle", queryError: null, queryResult: null });
  },

  setInspectorTab: (tab) => set({ inspectorTab: tab }),
  selectLayer: (id) => set({ selectedLayerId: id }),
  setTheme: (theme) => {
    set({ theme });
  },
  setAutoApply: (autoApply) => {
    if (autoApply === get().autoApply) return;
    if (!autoApply && applyTimer !== undefined) {
      window.clearTimeout(applyTimer);
      applyTimer = undefined;
      applySequence += 1;
    }
    window.localStorage.setItem("seiscanvas.autoApply", autoApply ? "1" : "0");
    set({ autoApply });
    if (autoApply && get().applyPending) {
      queueApply(0);
    } else if (!autoApply && get().applyPhase === "applying") {
      set({ applyPhase: "ready" });
    }
  },
  setSectionPick: (stage) => set({ sectionPick: stage }),

  save: async (path, overwrite = false) => {
    const state = get();
    if (state.config === null) {
      return { ok: false, error: "工程尚未加载。" };
    }
    set({ saving: true, saveError: null });
    try {
      if (state.dirty || state.applyPhase === "error") {
        const ok = await get().applyNow();
        if (!ok) {
          const message = get().applyError ?? "工程配置未通过验证，无法保存。";
          set({ saving: false, saveError: message });
          return { ok: false, error: message };
        }
      }
      const saved = await apiSaveProject(path ?? null, overwrite);
      const current = get().config;
      set({
        project: saved,
        config: saved.config ?? current,
        saveError: null,
        dirty: false,
      });
      // Saving bumps the server revision without changing the rendered view.
      // Keep saving=true while re-creating the preview record, so an immediate
      // map click cannot use the pre-save render id and receive stale_render.
      await get().refreshPreview();
      set({ saving: false });
      return { ok: true };
    } catch (error) {
      const conflict = error instanceof ApiClientError && error.code === "file_exists";
      const message = describeClientError(error);
      set({ saving: false, saveError: message });
      return { ok: false, conflict, error: message };
    }
  },

  openProject: async (path) => {
    try {
      const project = await apiOpenProject(path);
      const config = project.config;
      if (config === null) {
        throw new Error("打开的项目没有配置。");
      }
      applySequence += 1;
      loadSequence += 1;
      querySequence += 1;
      if (applyTimer !== undefined) {
        window.clearTimeout(applyTimer);
        applyTimer = undefined;
      }
      set({ project, config, phase: "loading", error: null, dirty: false });
      const { preview, sectionPreview, sectionError } = await readPreviews(
        config,
        loadSequence,
      );
      set({
        project,
        config,
        preview,
        sectionPreview,
        sectionError,
        phase: "ready",
        error: null,
        applyPhase: "ready",
        applyError: null,
        applyPending: false,
        dirty: false,
        history: [structuredClone(config)],
        historyIndex: 0,
        selection: null,
        queryPhase: "idle",
        queryResult: null,
        queryError: null,
        sectionPick: 0,
        selectedLayerId: null,
      });
    } catch (error) {
      set({ error: describeClientError(error), phase: "error" });
    }
  },

  exportCurrent: async (target) => {
    set({ exportResult: null, exportError: null });
    try {
      if (get().dirty || get().applyPhase === "error") {
        const ok = await get().applyNow();
        if (!ok) {
          set({ exportError: get().applyError ?? "工程尚未通过验证，无法导出。" });
          return;
        }
      }
      const result = await exportFigure(target);
      set({ exportResult: result, exportError: null });
    } catch (error) {
      set({ exportError: describeClientError(error) });
    }
  },

  clearExportResult: () => set({ exportResult: null, exportError: null }),
}));
