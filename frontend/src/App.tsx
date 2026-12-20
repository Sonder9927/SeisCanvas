import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
} from "react";
import {
  describeClientError,
  fetchColormaps,
  fetchProjectRevision,
  inspectModel,
  uploadFile,
} from "./api";
import { Icon } from "./components/Icon";
import { MapPreview } from "./components/MapPreview";
import { Inspector } from "./components/Inspector";
import { LevelControl } from "./components/LevelControl";
import { SectionView } from "./components/SectionView";
import { TextField, parseKeyValues } from "./components/fields";
import { formatCoordinates, formatRegion } from "./format";
import {
  layerStatusLabel,
  layerTypeLabel,
  modelKindDescription,
  modelLevelSummary,
  modelTopologyLabel,
} from "./labels";
import { useWorkbench, type ThemeMode } from "./store";
import { areaColorDefault, boundaryStyleDefaults, GEO_STYLE_DEFAULTS } from "./geoStyles";
import type {
  ColormapDescriptor,
  LayerConfig,
  LayerType,
  ModelConfig,
  ModelInspectResponse,
  ProjectConfig,
  SectionConfig,
} from "./types";

const APP_VERSION = __SEISCANVAS_VERSION__;
type ModalKind = "model" | "layer" | "open" | "save-as" | null;

function defaultSection(region: [number, number, number, number]): SectionConfig {
  const [west, east, south, north] = region;
  return {
    start: [west + (east - west) * 0.32, south + (north - south) * 0.42],
    end: [west + (east - west) * 0.68, south + (north - south) * 0.58],
    depth_range: null,
    sampling: "geodesic_equidistant",
    samples: 201,
    aspect: "auto",
  };
}

function Modal({
  title,
  onClose,
  children,
  wide = false,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
  wide?: boolean;
}) {
  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onPointerDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className={`modal-card${wide ? " is-wide" : ""}`} role="dialog" aria-modal="true" aria-label={title}>
        <header className="modal-header">
          <h2>{title}</h2>
          <button type="button" className="icon-button" aria-label="关闭对话框" onClick={onClose}>
            ×
          </button>
        </header>
        <div className="modal-body">{children}</div>
      </div>
    </div>
  );
}

function PanelRail({ side, onExpand }: { side: "left" | "right"; onExpand: () => void }) {
  const left = side === "left";
  const label = left ? "展开模型面板" : "展开属性面板";
  return (
    <aside className={`panel-rail ${side}-rail`} aria-label={left ? "模型侧栏已折叠" : "属性侧栏已折叠"}>
      <button
        type="button"
        className="panel-rail__button"
        aria-label={label}
        title={label}
        onClick={onExpand}
      >
        <Icon name={left ? "chevronRight" : "chevronLeft"} size={15} />
        <span>{left ? "模型" : "属性"}</span>
      </button>
    </aside>
  );
}

function LeftPanel({
  onAddModel,
  onAddLayer,
  onCollapse,
}: {
  onAddModel: () => void;
  onAddLayer: () => void;
  onCollapse: () => void;
}) {
  const project = useWorkbench((state) => state.project);
  const config = useWorkbench((state) => state.config);
  const preview = useWorkbench((state) => state.preview);
  const mutateConfig = useWorkbench((state) => state.mutateConfig);
  const selectLayer = useWorkbench((state) => state.selectLayer);
  const selectedLayerId = useWorkbench((state) => state.selectedLayerId);
  const applyPhase = useWorkbench((state) => state.applyPhase);
  const setSectionPick = useWorkbench((state) => state.setSectionPick);
  if (project === null || config === null) {
    return <div className="panel-empty">正在读取工程…</div>;
  }
  const statusById = new Map((preview?.metadata.layers ?? []).map((layer) => [layer.id, layer]));
  const resourceStatusById = new Map(
    project.resources.geographic.layers.map((layer) => [layer.id, layer.status]),
  );
  const chooseModel = (modelId: string) => {
    const model = project.models.find((item) => item.id === modelId);
    if (model === undefined) return;
    mutateConfig((draft) => {
      draft.view.model = model.id;
      const variable = model.variables[0];
      draft.view.parameter = variable?.name ?? null;
      draft.view.depth = model.level_axis === "depth" ? model.levels?.[0] ?? null : null;
      draft.view.period = model.level_axis === "period" ? model.levels?.[0] ?? null : null;
      draft.view.mode = variable?.representation === "relative" ? "relative" : "absolute";
      if (model.level_axis !== "depth" && draft.view.type !== "map") draft.view.type = "map";
    });
    setSectionPick(0);
  };
  const chooseVariable = (modelId: string, variableName: string) => {
    const model = project.models.find((item) => item.id === modelId);
    const variable = model?.variables.find((item) => item.name === variableName);
    if (model === undefined || variable === undefined) return;
    mutateConfig((draft) => {
      draft.view.model = model.id;
      draft.view.parameter = variable.name;
      draft.view.mode = variable.representation === "relative" ? "relative" : "absolute";
    });
  };
  const removeModel = (modelId: string) => {
    mutateConfig((draft) => {
      draft.models = draft.models.filter((model) => model.id !== modelId);
      if (draft.view.model === modelId) {
        draft.view.model = null;
        draft.view.parameter = null;
        draft.view.depth = null;
        draft.view.period = null;
        draft.view.mode = null;
      }
    });
  };
  const moveLayer = (index: number, delta: number) => {
    mutateConfig((draft) => {
      const target = index + delta;
      if (target < 0 || target >= draft.layers.length) return;
      const item = draft.layers[index];
      draft.layers[index] = draft.layers[target];
      draft.layers[target] = item;
    });
  };
  const toggleVisible = (layerId: string) => {
    mutateConfig((draft) => {
      const layer = draft.layers.find((item) => item.id === layerId);
      if (layer) layer.visible = !layer.visible;
    });
  };
  const removeLayer = (layerId: string) => {
    if (selectedLayerId === layerId) selectLayer(null);
    mutateConfig((draft) => {
      draft.layers = draft.layers.filter((layer) => layer.id !== layerId);
      if (draft.mask.stations === layerId) draft.mask.stations = null;
    });
  };
  return (
    <>
      <div className="sidebar-head">
        <div className="sidebar-head__title">
          <span className="sidebar-head__kicker">工作区</span>
          <h1>模型与图层</h1>
        </div>
        <button
          type="button"
          className="icon-button sidebar-collapse"
          aria-label="折叠模型面板"
          title="折叠模型面板"
          onClick={onCollapse}
        >
          <Icon name="panelLeft" size={15} />
        </button>
      </div>
      <div className="panel-scroll">
        <section className="panel-section">
          <div className="panel-heading">
            <h2>模型</h2>
            <button type="button" className="button button-small" onClick={onAddModel}>＋ 添加模型</button>
          </div>
          {project.models.length === 0 ? (
            <p className="hint">尚无模型。上传数据文件或用本地路径添加模型。</p>
          ) : (
            <ul className="model-list" aria-label="模型">
              {project.models.map((model) => {
                const active = config.view.model === model.id;
                const source = model.sources[0]?.path ?? "未知来源";
                return (
                  <li key={model.id} className={`model-card${active ? " is-active" : ""}`}>
                    <div className="model-card__row">
                      <button
                        type="button"
                        className="model-card__main"
                        aria-label={`选择模型 ${model.id}`}
                        aria-pressed={active}
                        title={`${model.name} · ${modelKindDescription(model)}`}
                        onClick={() => chooseModel(model.id)}
                      >
                        <span className="model-card__name">{model.name}</span>
                        <span className="model-card__meta">{modelLevelSummary(model)}</span>
                      </button>
                      <button
                        type="button"
                        className="icon-button tiny model-card__remove"
                        aria-label={`删除模型 ${model.id}`}
                        title="删除模型"
                        onClick={() => removeModel(model.id)}
                      >
                        ×
                      </button>
                    </div>
                    {active ? (
                      <details className="model-details">
                        <summary>模型详情</summary>
                        <dl className="model-facts">
                          <div><dt>ID</dt><dd>{model.id}</dd></div>
                          <div><dt>拓扑</dt><dd>{modelTopologyLabel(model.topology)}</dd></div>
                          <div><dt>轴</dt><dd>{model.dims.join(" · ")}</dd></div>
                          <div><dt>来源</dt><dd title={source}>{source}</dd></div>
                        </dl>
                        <div className="variable-chips" aria-label="模型变量">
                          {model.variables.map((variable) => (
                            <button
                              key={variable.name}
                              type="button"
                              className={`chip${config.view.parameter === variable.name ? " is-active" : ""}`}
                              aria-label={`选择变量 ${model.id}.${variable.name}`}
                              onClick={() => chooseVariable(model.id, variable.name)}
                            >
                              {variable.name}
                              <span className="chip__unit">{variable.units}</span>
                            </button>
                          ))}
                        </div>
                      </details>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        <section className="panel-section">
          <div className="panel-heading">
            <h2>图层</h2>
            <button type="button" className="button button-small" onClick={onAddLayer}>＋ 添加图层</button>
          </div>
          {config.layers.length === 0 ? (
            <p className="hint">没有图层。可以添加地形、海岸线、台站、断裂或地震。</p>
          ) : (
            <ul className="layer-list" aria-label="图层列表">
              {config.layers.map((layer, index) => {
                const status = statusById.get(layer.id)?.status ?? resourceStatusById.get(layer.id);
                return (
                  <li key={layer.id} className={`tree-item layer-item${selectedLayerId === layer.id ? " is-active" : ""}`}>
                    <input
                      type="checkbox"
                      aria-label={`切换图层 ${layer.id} 可见性`}
                      checked={layer.visible}
                      onChange={() => toggleVisible(layer.id)}
                    />
                    <button type="button" className="tree-item__main compact" aria-label={`选择图层 ${layer.id}`} onClick={() => selectLayer(layer.id)}>
                      <strong>{layer.name || layer.id}</strong>
                      <span className="layer-meta">
                        <span className="model-id">{layerTypeLabel(layer.type)}</span>
                        <span className={`layer-state${status === "available" ? " is-ok" : ""}`}>{layerStatusLabel(status)}</span>
                      </span>
                    </button>
                    <div className="layer-order">
                      <button type="button" className="icon-button tiny" aria-label={`上移图层 ${layer.id}`} disabled={index === 0} onClick={() => moveLayer(index, -1)}>↑</button>
                      <button type="button" className="icon-button tiny" aria-label={`下移图层 ${layer.id}`} disabled={index === config.layers.length - 1} onClick={() => moveLayer(index, 1)}>↓</button>
                      <button type="button" className="icon-button tiny" aria-label={`删除图层 ${layer.id}`} onClick={() => removeLayer(layer.id)}>×</button>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        <section className="panel-section" data-testid="geo-resources">
          <h2>地理资源</h2>
          <p className="hint">1:50m 基础地图已内置，断网可用；地形与 1:10m 可在右侧 Inspector 的“地图 → 地理图层”中按需获取并查看进度。</p>
          {project.resources.geographic.layers.map((layer) => (
            <p key={layer.id} className="resource-line">
              <span>{layer.name || layerTypeLabel(layer.type)}</span>
              <span className={layer.status === "available" ? "resource-ok" : "muted"}>
                {layer.status !== "available"
                  ? layerStatusLabel(layer.status)
                  : layer.category === "builtin" ? "内置 1:50m"
                    : layer.category === "custom" ? "本地文件"
                      : layer.category === "downloaded" ? "已验证缓存"
                        : "可用"}
              </span>
            </p>
          ))}
          {project.resources.geographic.layers.some((layer) => layer.status === "available" && layer.attribution) ? (
            <p className="hint attribution">
              {[...new Set(project.resources.geographic.layers.filter((layer) => layer.status === "available" && layer.attribution).map((layer) => layer.attribution))].join(" · ")}
            </p>
          ) : null}
        </section>

        <section className="panel-section project-section">
          <h2>工程信息</h2>
          <p className="project-region">区域：{formatRegion([...config.map.region])}</p>
          <p className="hint project-source" title={project.source.path ?? undefined}>{project.source.kind === "empty" ? "未保存的内存空工程" : project.source.path ?? "已保存"}</p>
          {project.warnings.length > 0 ? <p className="hint">{project.warnings.join("；")}</p> : null}
          {applyPhase === "error" ? <p className="hint">当前配置未通过验证；设置不会被丢弃，修正后可重试。</p> : null}
        </section>
      </div>
    </>
  );
}

function QuickBar() {
  const project = useWorkbench((state) => state.project);
  const config = useWorkbench((state) => state.config);
  const mutateConfig = useWorkbench((state) => state.mutateConfig);
  const sectionPick = useWorkbench((state) => state.sectionPick);
  const setSectionPick = useWorkbench((state) => state.setSectionPick);
  if (project === null || config === null) {
    return null;
  }
  const selectedModel = project.models.find((model) => model.id === config.view.model) ?? null;
  const selectedVariable = selectedModel?.variables.find((variable) => variable.name === config.view.parameter) ?? null;
  const levelAxis = selectedModel?.level_axis ?? null;
  const levelValues = selectedModel?.levels ?? [];
  const currentLevel = levelAxis === "depth" ? config.view.depth : levelAxis === "period" ? config.view.period : null;
  const notSelectable = selectedModel === null || selectedVariable === null;
  const selectModel = (id: string) => {
    if (!id) {
      mutateConfig((draft) => {
        draft.view.model = null;
        draft.view.parameter = null;
        draft.view.depth = null;
        draft.view.period = null;
        draft.view.mode = null;
      });
      return;
    }
    const model = project.models.find((item) => item.id === id);
    if (model === undefined) return;
    mutateConfig((draft) => {
      draft.view.model = model.id;
      const variable = model.variables[0];
      draft.view.parameter = variable?.name ?? null;
      draft.view.depth = model.level_axis === "depth" ? model.levels?.[0] ?? null : null;
      draft.view.period = model.level_axis === "period" ? model.levels?.[0] ?? null : null;
      draft.view.mode = variable?.representation === "relative" ? "relative" : "absolute";
      if (model.level_axis !== "depth" && draft.view.type !== "map") draft.view.type = "map";
    });
    setSectionPick(0);
  };
  const ensureSection = (draft: ProjectConfig) => {
    if (draft.section === null) draft.section = defaultSection(draft.map.region);
    return draft.section;
  };
  const canSection = levelAxis === "depth";
  const sectionModeReason = canSection
    ? undefined
    : "仅含深度轴的模型支持剖面与分屏；周期或二维模型只提供地图。";
  const setViewType = (type: ProjectConfig["view"]["type"]) => {
    if (type !== "map" && !canSection) return;
    mutateConfig((draft) => {
      draft.view.type = type;
      if (type !== "map") ensureSection(draft);
    });
    if (type === "map") setSectionPick(0);
  };
  const chooseLevel = (value: number | null, history?: "push" | "replace") => {
    if (value === null || !Number.isFinite(value)) return;
    mutateConfig(
      (draft) => {
        if (levelAxis === "depth") draft.view.depth = value;
        else if (levelAxis === "period") draft.view.period = value;
      },
      history ? { history } : undefined,
    );
  };
  const startPick = (stage: 0 | 1 | 2) => {
    if (stage === 0) {
      setSectionPick(0);
      return;
    }
    mutateConfig((draft) => { ensureSection(draft); });
    setSectionPick(stage);
  };
  return (
    <div className="quickbar" data-testid="quickbar">
      <div className="quickbar__row quickbar__row--primary">
        <label className="quick-field quick-field--model">
          <span className="quick-field__label">模型</span>
          <select
            aria-label="快速选择模型"
            value={config.view.model ?? ""}
            onChange={(event) => selectModel(event.target.value)}
          >
            <option value="">未选择模型</option>
            {project.models.map((model) => (
              <option key={model.id} value={model.id}>{model.name}</option>
            ))}
          </select>
        </label>
        <label className="quick-field quick-field--variable">
          <span className="quick-field__label">变量</span>
          <select
            aria-label="快速选择变量"
            disabled={selectedModel === null}
            value={config.view.parameter ?? ""}
            onChange={(event) => {
              const name = event.target.value;
              if (!name) return;
              const variable = selectedModel?.variables.find((item) => item.name === name);
              mutateConfig((draft) => {
                draft.view.parameter = name;
                draft.view.mode = variable?.representation === "relative" ? "relative" : "absolute";
              });
            }}
          >
            <option value="">未选择变量</option>
            {selectedModel?.variables.map((variable) => (
              <option key={variable.name} value={variable.name}>{variable.name}</option>
            ))}
          </select>
        </label>
        <div className="quick-segment quick-segment--mode" role="group" aria-label="绝对或相对">
          {(["absolute", "relative"] as const).map((mode) => (
            <button
              key={mode}
              type="button"
              aria-pressed={config.view.mode === mode}
              className={`segment-button${config.view.mode === mode ? " is-active" : ""}`}
              disabled={notSelectable || selectedVariable?.representation === "unknown"}
              onClick={() => mutateConfig((draft) => { draft.view.mode = mode; })}
              title={selectedVariable?.representation === "unknown" ? "表示形式未知：需在模型导入时声明绝对/相对语义" : undefined}
            >
              {mode === "absolute" ? "绝对值" : "相对值"}
            </button>
          ))}
        </div>
        <div className="quick-segment quick-segment--view" role="group" aria-label="工作区视图">
          {(["map", "section", "split"] as const).map((type) => (
            <button
              key={type}
              type="button"
              className={`segment-button${config.view.type === type ? " is-active" : ""}`}
              aria-pressed={config.view.type === type}
              disabled={type !== "map" && !canSection}
              title={type !== "map" ? sectionModeReason : undefined}
              onClick={() => setViewType(type)}
            >
              <Icon name={type === "map" ? "map" : type === "section" ? "section" : "split"} size={14} />
              <span>{type === "map" ? "地图" : type === "section" ? "剖面" : "分屏"}</span>
            </button>
          ))}
        </div>
      </div>
      <div className="quickbar__row quickbar__row--level">
        {levelAxis === "depth" || levelAxis === "period" ? (
          <LevelControl axis={levelAxis} levels={levelValues} value={currentLevel} onChange={chooseLevel} />
        ) : selectedModel !== null ? (
          <span className="quick-note quick-empty-level">二维模型 · 无层级</span>
        ) : (
          <span className="quick-note quick-empty-level">选择模型后显示深度 / 周期控制</span>
        )}
          <div className="quick-segment quick-segment--pick" role="group" aria-label="剖面端点选择">
            <button
              type="button"
              className={`segment-button${sectionPick === 1 ? " is-active" : ""}`}
              aria-pressed={sectionPick === 1}
              disabled={!canSection}
              title={sectionModeReason}
              onClick={() => startPick(sectionPick === 1 ? 0 : 1)}
            >
              选 A
            </button>
            <button
              type="button"
              className={`segment-button${sectionPick === 2 ? " is-active" : ""}`}
              aria-pressed={sectionPick === 2}
              disabled={!canSection}
              title={sectionModeReason}
              onClick={() => startPick(sectionPick === 2 ? 0 : 2)}
            >
              选 A′
            </button>
          </div>
          {sectionPick !== 0 ? (
            <span className="quick-note pickup-note" role="status">
              请在地图上点击选择 {sectionPick === 1 ? "A" : "A′"}（Esc 取消）
            </span>
          ) : null}
        {selectedModel !== null ? (
          <span className="quick-level-context">{modelKindDescription(selectedModel)}</span>
        ) : null}
      </div>
    </div>
  );
}

function CanvasArea({ onMapPick }: { onMapPick: (x: number, y: number) => void }) {
  const preview = useWorkbench((state) => state.preview);
  const sectionPreview = useWorkbench((state) => state.sectionPreview);
  const phase = useWorkbench((state) => state.phase);
  const error = useWorkbench((state) => state.error);
  const applyPhase = useWorkbench((state) => state.applyPhase);
  const applyError = useWorkbench((state) => state.applyError);
  const sectionError = useWorkbench((state) => state.sectionError);
  const config = useWorkbench((state) => state.config);
  const selection = useWorkbench((state) => state.selection);
  const queryPhase = useWorkbench((state) => state.queryPhase);
  const retryApply = useWorkbench((state) => state.retryApply);
  const load = useWorkbench((state) => state.load);
  const busy = applyPhase === "applying";
  const viewType = config?.view.type ?? "map";
  if (phase === "error" && preview === null) {
    return (
      <div className="canvas-empty" role="alert">
        <h2>无法载入工程</h2>
        <p>{error ?? "本地服务没有返回工程。"}</p>
        <button type="button" className="button" onClick={() => void load()}>重试</button>
      </div>
    );
  }
  if (preview === null || config === null) {
    return (
      <div className="canvas-empty" role="status">
        <span className="spinner" aria-hidden="true" />
        <h2>正在载入科研图件…</h2>
        <p>工程状态与预览来自本地服务，不需要联网。</p>
      </div>
    );
  }
  return (
    <div className="canvas-wrap">
      {applyError ? (
        <div className="banner banner-error" role="alert">
          <span>更新被拒绝：{applyError}</span>
          <button type="button" className="button button-small" onClick={() => void retryApply()}>重试</button>
        </div>
      ) : null}
      {sectionError ? (
        <div className="banner banner-error" role="alert">
          <span>剖面尚未生成：{sectionError}</span>
        </div>
      ) : null}
      {(preview.metadata.warnings ?? []).length > 0 ? (
        <div className="banner banner-warning" role="status">
          {preview.metadata.warnings.slice(0, 2).join("；")}
        </div>
      ) : null}
      <div className={`canvas-area is-${viewType}`} aria-busy={busy}>
        {busy ? <div className="canvas-busy" role="status"><span className="spinner" aria-hidden="true" /> 正在更新预览…</div> : null}
        {viewType === "map" || viewType === "split" ? (
          <div className="canvas-pane" data-testid="map-pane">
            <MapPreview preview={preview} selection={selection} queryPhase={queryPhase} onPick={onMapPick} busy={busy} />
          </div>
        ) : null}
        {viewType === "section" || viewType === "split" ? (
          <div className="canvas-pane" data-testid="section-pane">
            {sectionPreview !== null ? (
              <SectionView section={sectionPreview} busy={busy} />
            ) : (
              <div className="canvas-empty small" role="status">
                {sectionError ? "剖面不可用，请检查模型是否有 depth 轴以及端点。" : "正在等待剖面预览…"}
              </div>
            )}
          </div>
        ) : null}
      </div>
    </div>
  );
}

function StatusBar() {
  const project = useWorkbench((state) => state.project);
  const preview = useWorkbench((state) => state.preview);
  const phase = useWorkbench((state) => state.phase);
  const applyPhase = useWorkbench((state) => state.applyPhase);
  const selection = useWorkbench((state) => state.selection);
  const queryPhase = useWorkbench((state) => state.queryPhase);
  const queryError = useWorkbench((state) => state.queryError);
  const queryResult = useWorkbench((state) => state.queryResult);
  const sectionPick = useWorkbench((state) => state.sectionPick);
  const autoApply = useWorkbench((state) => state.autoApply);
  const setAutoApply = useWorkbench((state) => state.setAutoApply);
  const applyPending = useWorkbench((state) => state.applyPending);
  let coordinate = "在地图上单击以读取坐标";
  if (sectionPick !== 0) {
    coordinate = `正在用地图选择剖面 ${sectionPick === 1 ? "A" : "A′"}；Esc 取消`;
  } else if (queryPhase === "loading") {
    coordinate = "正在查询点位…";
  } else if (queryPhase === "ready" && selection !== null) {
    coordinate = formatCoordinates(selection.longitude, selection.latitude);
  } else if (queryPhase === "outside") {
    coordinate = "地图框外 · 无有效坐标";
  } else if (queryPhase === "error") {
    coordinate = `点位查询失败：${queryError ?? ""}`;
  }
  let valueText = "数值：—";
  if (queryResult !== null && queryPhase === "ready") {
    if (queryResult.value_status === "ok" && queryResult.value !== null) {
      const unit = preview?.metadata.scientific?.units ?? "";
      valueText = `数值：${queryResult.value.toPrecision(7)} ${unit} · ${queryResult.value_source === "node" ? "原始节点" : "插值"}`;
    } else if (queryResult.value_status === "unavailable") {
      valueText = "数值：无有效值（模型域/掩膜外）";
    } else if (queryResult.value_status === "no_model") {
      valueText = "数值：未选择模型";
    }
  }
  let service = "本地运行";
  if (phase !== "ready") service = phase === "error" ? "连接失败" : "连接中…";
  else if (applyPhase === "applying") service = "正在更新…";
  else if (applyPhase === "error") service = "配置有误";
  return (
    <footer className="statusbar">
      <span className={`status-dot ${phase === "ready" ? "status-dot-ok" : "status-dot-idle"}`} aria-hidden="true" />
      <span className="status-service">{service}</span>
      <span className="status-coordinate" data-testid="coordinate-readout" title={coordinate}>{coordinate}</span>
      <span className="status-value" data-testid="value-readout" title={valueText}>{valueText}</span>
      <span className="status-spacer" aria-hidden="true" />
      {applyPending ? (
        <span className="status-pending" data-testid="apply-state" role="status">
          {autoApply ? "正在更新…" : "待应用"}
        </span>
      ) : null}
      <span className="status-render" data-testid="render-status">
        {preview ? `rev ${preview.revision} · ${preview.metadata.image.width_px} × ${preview.metadata.image.height_px} px` : "未渲染"}
        {project?.source.unsaved ? " · 未保存" : ""}
      </span>
      <div className="apply-mode" role="group" aria-label="预览方式">
        <button
          type="button"
          className={autoApply ? "is-active" : ""}
          aria-pressed={autoApply}
          title="修改后自动更新预览"
          onClick={() => setAutoApply(true)}
        >
          实时预览
        </button>
        <button
          type="button"
          className={!autoApply ? "is-active" : ""}
          aria-pressed={!autoApply}
          title="修改不自动更新；点击顶栏“应用”后再渲染"
          onClick={() => setAutoApply(false)}
        >
          手动应用
        </button>
      </div>
    </footer>
  );
}

function ModelWizard({ onClose }: { onClose: () => void }) {
  const project = useWorkbench((state) => state.project);
  const mutateConfig = useWorkbench((state) => state.mutateConfig);
  const [format, setFormat] = useState<"table" | "netcdf" | "gmt_grd">("table");
  const [id, setId] = useState(`model-${(project?.models.length ?? 0) + 1}`);
  const [name, setName] = useState("");
  const [path, setPath] = useState("");
  const [header, setHeader] = useState(false);
  const [delimiter, setDelimiter] = useState("comma");
  const [columnsText, setColumnsText] = useState("");
  const [unitsText, setUnitsText] = useState("");
  const [representation, setRepresentation] = useState<"absolute" | "relative" | "unknown">("absolute");
  const [depthPositive, setDepthPositive] = useState<"down" | "up">("down");
  const [topology, setTopology] = useState<"auto" | "grid" | "scatter">("auto");
  const [variableMapText, setVariableMapText] = useState("");
  const [axisMapText, setAxisMapText] = useState("");
  const [inspection, setInspection] = useState<ModelInspectResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [inspectError, setInspectError] = useState<string | null>(null);

  const handleUpload = async (file: File) => {
    setBusy(true);
    setError(null);
    try {
      const uploaded = await uploadFile(file);
      setPath(uploaded.path);
      if (!name) setName(file.name.replace(/\.[^.]+$/, ""));
    } catch (uploadError) {
      setError(describeClientError(uploadError));
    } finally {
      setBusy(false);
    }
  };
  const inspect = async () => {
    setBusy(true);
    setInspectError(null);
    setInspection(null);
    try {
      const result = await inspectModel(path, format === "table" ? "table" : format);
      setInspection(result);
      if (result.kind === "table") {
        setHeader(result.header);
        setDelimiter(result.delimiter);
        setColumnsText(result.suggested_columns.join(", "));
      }
    } catch (inspectFailure) {
      setInspectError(describeClientError(inspectFailure));
    } finally {
      setBusy(false);
    }
  };
  const add = () => {
    setError(null);
    const unitMap = parseKeyValues(unitsText);
    const columns = columnsText.split(",").map((item) => item.trim()).filter(Boolean);
    const variableMap = parseKeyValues(variableMapText);
    const axisMap = parseKeyValues(axisMapText);
    const model: ModelConfig = {
      id: id.trim(),
      name: name.trim() || id.trim(),
      format,
      path: path.trim(),
      files: [],
      header,
      delimiter,
      columns: format === "table" && columns.length > 0 ? columns : null,
      comment: "#",
      missing_values: ["", "nan", "NaN", "NA", "N/A", "null"],
      topology,
      crs: "EPSG:4326",
      units: unitMap,
      representation,
      depth_positive: depthPositive,
      depth_datum: "unspecified",
      quantity: null,
      reference: null,
      variables: {},
      axis_map: axisMap,
      variable_map: variableMap,
    };
    mutateConfig((draft) => {
      draft.models.push(model);
    });
    onClose();
  };
  return (
    <Modal title="添加模型" onClose={onClose} wide>
      <p className="hint">不需要修改原始数据。先上传或填写本地路径，再检查文件。模型可按任意 ID/名称管理；可用的视图（周期、深度或二维）由数据坐标和声明单位决定，不从名称推断。</p>
      <div className="field-grid">
        <TextField label="模型 id" value={id} onCommit={setId} placeholder="任意 ID，例如 ant-rayleigh" />
        <TextField label="显示名称" value={name} onCommit={setName} placeholder="任意名称，例如 ANT Rayleigh 相速度" />
        <label className="field">
          <span>格式</span>
          <select aria-label="模型格式" value={format} onChange={(event) => setFormat(event.target.value as typeof format)}>
            <option value="table">table</option>
            <option value="netcdf">netcdf</option>
            <option value="gmt_grd">gmt_grd（NetCDF 型）</option>
          </select>
        </label>
      </div>
      <div className="field-grid">
        <TextField label="本地路径（相对工程目录）" value={path} onCommit={setPath} placeholder="data/model.csv" />
        <label className="upload-inline">
          <span>上传数据文件</span>
          <input
            type="file"
            aria-label="上传模型数据文件"
            disabled={busy}
            onChange={(event) => {
              const file = event.target.files?.[0];
              if (file) void handleUpload(file);
            }}
          />
        </label>
      </div>
      <div className="dialog-actions">
        <button type="button" className="button" onClick={() => void inspect()} disabled={busy || path.trim() === ""}>
          {busy ? "检查中…" : "检查文件"}
        </button>
        {inspectError ? <span className="error-text">{inspectError}</span> : null}
      </div>
      {inspection?.kind === "table" ? (
        <div className="inspect-preview">
          <p className="hint">检测：{inspection.header ? "有表头" : "无表头"} · {inspection.delimiter} · {inspection.columns.length} 列 · 以下为预览</p>
          <div className="preview-table-wrap">
            <table className="preview-table">
              <thead><tr>{inspection.columns.map((column) => <th key={column}>{column}</th>)}</tr></thead>
              <tbody>{inspection.preview.slice(0, 6).map((row, index) => <tr key={index}>{row.map((cell, cellIndex) => <td key={cellIndex}>{cell}</td>)}</tr>)}</tbody>
            </table>
          </div>
          <div className="field-grid">
            <label className="field checkbox">
              <input type="checkbox" checked={header} onChange={(event) => setHeader(event.target.checked)} />
              <span>有表头</span>
            </label>
            <label className="field">
              <span>分隔符</span>
              <select aria-label="表格分隔符" value={delimiter} onChange={(event) => setDelimiter(event.target.value)}>
                <option value="comma">逗号</option>
                <option value="whitespace">空白</option>
                <option value="tab">Tab</option>
                <option value=";">分号</option>
              </select>
            </label>
          </div>
          <TextField label="列映射（顺序，逗号分隔；可用 ignore）" value={columnsText} onCommit={setColumnsText} placeholder="longitude, latitude, depth, vs" />
        </div>
      ) : null}
      {inspection?.kind === "netcdf" ? (
        <div className="inspect-preview">
          <p className="hint">维度：{Object.entries(inspection.dimensions).map(([key, value]) => `${key}=${value}`).join(" · ")}</p>
          <p className="hint">变量：{inspection.variables.map((variable) => `${variable.name}[${variable.dims.join(",")}]`).join(" · ")}</p>
        </div>
      ) : null}
      {format === "table" ? null : (
        <div className="field-grid">
          <TextField label="变量映射（canonical=source，逗号分隔）" value={variableMapText} onCommit={setVariableMapText} placeholder="vs=velocity" />
          <TextField label="轴映射（canonical=source）" value={axisMapText} onCommit={setAxisMapText} placeholder="longitude=lon, latitude=lat, depth=depth" />
        </div>
      )}
      <div className="field-grid">
        <TextField label="单位（key=value，逗号/换行）" value={unitsText} onCommit={setUnitsText} placeholder="vs=km/s, depth=km" />
        <label className="field">
          <span>表示形式</span>
          <select aria-label="模型表示形式" value={representation} onChange={(event) => setRepresentation(event.target.value as typeof representation)}>
            <option value="absolute">absolute</option>
            <option value="relative">relative</option>
            <option value="unknown">unknown</option>
          </select>
        </label>
      </div>
      <div className="field-grid">
        {format === "table" ? (
          <>
            <label className="field">
              <span>拓扑</span>
              <select aria-label="模型拓扑" value={topology} onChange={(event) => setTopology(event.target.value as typeof topology)}>
                <option value="auto">auto</option>
                <option value="grid">grid（可缺节点）</option>
                <option value="scatter">scatter</option>
              </select>
            </label>
            <label className="field">
              <span>深度方向</span>
              <select aria-label="深度方向" value={depthPositive} onChange={(event) => setDepthPositive(event.target.value as typeof depthPositive)}>
                <option value="down">down（向下为正）</option>
                <option value="up">up（向上为正，读入取负）</option>
              </select>
            </label>
          </>
        ) : null}
      </div>
      {error ? <p className="error-text" role="alert">{error}</p> : null}
      <div className="dialog-actions end">
        <button type="button" className="button button-quiet" onClick={onClose}>取消</button>
        <button type="button" className="button" disabled={busy || !id.trim() || !name.trim() || !path.trim()} onClick={add}>添加模型</button>
      </div>
    </Modal>
  );
}

function LayerWizard({ onClose }: { onClose: () => void }) {
  const config = useWorkbench((state) => state.config);
  const mutateConfig = useWorkbench((state) => state.mutateConfig);
  const selectLayer = useWorkbench((state) => state.selectLayer);
  const [type, setType] = useState<LayerType>("station");
  const [adminLevel, setAdminLevel] = useState<"country" | "admin1">("country");
  const [id, setId] = useState(`layer-${(config?.layers.length ?? 0) + 1}`);
  const [path, setPath] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const builtinCapable = ["topography", "coastline", "land", "ocean", "lake", "boundary"].includes(type);
  const upload = async (file: File) => {
    setBusy(true);
    setError(null);
    try {
      const uploaded = await uploadFile(file);
      setPath(uploaded.path);
    } catch (uploadError) {
      setError(describeClientError(uploadError));
    } finally {
      setBusy(false);
    }
  };
  const add = () => {
    const trimmedPath = path.trim();
    if (!builtinCapable && !trimmedPath) {
      setError("此图层需要本地路径或上传文件。");
      return;
    }
    let layer: LayerConfig;
    const base = { id: id.trim(), name: null, visible: true, zorder: null };
    if (type === "station") {
      layer = { ...base, type, path: trimmedPath, header: true, delimiter: "comma", columns: null, comment: "#", missing_values: ["", "nan", "NaN", "NA", "N/A", "null"], color: "#0f766e", size: 5, alpha: 1, show_labels: false };
    } else if (type === "fault") {
      layer = { ...base, type, path: trimmedPath, format: "auto", color: GEO_STYLE_DEFAULTS.fault.color, linewidth: GEO_STYLE_DEFAULTS.fault.linewidth, linestyle: GEO_STYLE_DEFAULTS.fault.linestyle, halo: GEO_STYLE_DEFAULTS.fault.halo, alpha: 1 };
    } else if (type === "earthquake") {
      layer = { ...base, type, path: trimmedPath, header: true, delimiter: "comma", columns: null, comment: "#", missing_values: ["", "nan", "NaN", "NA", "N/A", "null"], color: "#b91c1c", size: 5, alpha: 1 };
    } else if (type === "topography") {
      layer = { ...base, type, source: trimmedPath ? "file" : "auto", path: trimmedPath || null, provider: null, colormap: GEO_STYLE_DEFAULTS.topography.colormap, reverse: false, alpha: 1, hillshade: true };
    } else if (type === "coastline") {
      layer = { ...base, type, source: trimmedPath ? "file" : "auto", path: trimmedPath || null, provider: null, resolution: "50m", color: GEO_STYLE_DEFAULTS.coastline.color, linewidth: GEO_STYLE_DEFAULTS.coastline.linewidth, linestyle: GEO_STYLE_DEFAULTS.coastline.linestyle, alpha: 1 };
    } else if (type === "land" || type === "ocean" || type === "lake") {
      layer = { ...base, type, source: trimmedPath ? "file" : "auto", path: trimmedPath || null, provider: null, resolution: "50m", color: areaColorDefault(type), alpha: 1 };
      if (type === "lake") {
        layer = { ...layer, edgecolor: GEO_STYLE_DEFAULTS.lake.edgecolor, linewidth: GEO_STYLE_DEFAULTS.lake.linewidth, linestyle: GEO_STYLE_DEFAULTS.lake.linestyle };
      }
    } else if (type === "boundary") {
      const boundaryStyle = boundaryStyleDefaults(adminLevel);
      layer = { ...base, type, admin_level: adminLevel, source: trimmedPath ? "file" : "auto", path: trimmedPath || null, provider: null, resolution: "50m", color: boundaryStyle.color, linewidth: boundaryStyle.linewidth, alpha: 1, linestyle: boundaryStyle.linestyle };
    } else {
      layer = { ...base, type, source: trimmedPath ? "file" : "auto", path: trimmedPath || null, provider: null };
    }
    mutateConfig((draft) => { draft.layers.push(layer); });
    selectLayer(layer.id);
    onClose();
  };
  return (
    <Modal title="添加图层" onClose={onClose}>
      <p className="hint">台站/断裂/地震/地形/海岸线都可本地引用或上传。资源只读，不会改写原文件。</p>
      <div className="field-grid">
        <label className="field"><span>类型</span>
          <select aria-label="新图层类型" value={type} onChange={(event) => setType(event.target.value as LayerType)}>
            <option value="station">station</option><option value="fault">fault</option><option value="earthquake">earthquake</option><option value="topography">topography</option><option value="coastline">coastline</option><option value="land">land</option><option value="ocean">ocean</option><option value="lake">lake</option><option value="boundary">boundary</option>
          </select>
        </label>
        {type === "boundary" ? (
          <label className="field"><span>行政层级</span>
            <select aria-label="新边界行政层级" value={adminLevel} onChange={(event) => setAdminLevel(event.target.value === "admin1" ? "admin1" : "country")}>
              <option value="country">国界</option><option value="admin1">一级行政区划</option>
            </select>
          </label>
        ) : null}
        <TextField label="图层 id" value={id} onCommit={setId} />
        <TextField label="路径（本地/上传）" value={path} onCommit={setPath} placeholder="data/stations.csv" />
        <label className="upload-inline"><span>上传图层文件</span><input type="file" aria-label="上传图层文件" disabled={busy} onChange={(event) => { const file = event.target.files?.[0]; if (file) void upload(file); }} /></label>
      </div>
      {builtinCapable ? <p className="hint">1:50m Natural Earth 图层留空路径即用内置数据；地形留空将在启用时按当前区域获取 ETOPO 2022（60″ 推荐）。</p> : null}
      {error ? <p className="error-text">{error}</p> : null}
      <div className="dialog-actions end">
        <button type="button" className="button button-quiet" onClick={onClose}>取消</button>
        <button type="button" className="button" disabled={busy || !id.trim()} onClick={add}>添加图层</button>
      </div>
    </Modal>
  );
}

function OpenDialog({ onClose }: { onClose: () => void }) {
  const openProject = useWorkbench((state) => state.openProject);
  const [path, setPath] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    setBusy(true);
    setError(null);
    await openProject(path.trim());
    const state = useWorkbench.getState();
    setBusy(false);
    if (state.phase === "error") setError(state.error ?? "无法打开工程。");
    else onClose();
  };
  return (
    <Modal title="打开工程" onClose={onClose}>
      <p className="hint">输入本机可访问的 seiscanvas.toml 路径（相对当前工程目录或绝对路径）。</p>
      <TextField label="工程文件路径" value={path} onCommit={setPath} placeholder="path/to/seiscanvas.toml" />
      {error ? <p className="error-text" role="alert">{error}</p> : null}
      <div className="dialog-actions end">
        <button type="button" className="button button-quiet" onClick={onClose}>取消</button>
        <button type="button" className="button" disabled={busy || !path.trim()} onClick={() => void submit()}>{busy ? "打开中…" : "打开"}</button>
      </div>
    </Modal>
  );
}

function SaveAsDialog({ onClose }: { onClose: () => void }) {
  const save = useWorkbench((state) => state.save);
  const [path, setPath] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [conflict, setConflict] = useState(false);
  const [busy, setBusy] = useState(false);
  const submit = async (overwrite: boolean) => {
    setBusy(true);
    setError(null);
    const result = await save(path.trim(), overwrite);
    setBusy(false);
    if (result.ok) {
      onClose();
      return;
    }
    if (result.conflict) setConflict(true);
    setError(result.error ?? "保存失败。");
  };
  return (
    <Modal title="另存为工程" onClose={onClose}>
      <p className="hint">相对路径以当前工程目录为基准；另存到其他目录会自动重写数据引用的相对路径。不会默默覆盖已有文件。</p>
      <TextField label="目标 TOML 路径" value={path} onCommit={setPath} placeholder="path/to/seiscanvas.toml" />
      {error ? <p className="error-text" role="alert">{error}</p> : null}
      <div className="dialog-actions end">
        <button type="button" className="button button-quiet" onClick={onClose}>取消</button>
        {conflict ? <button type="button" className="button button-danger" disabled={busy || !path.trim()} onClick={() => void submit(true)}>确认覆盖保存</button> : null}
        <button type="button" className="button" disabled={busy || !path.trim()} onClick={() => void submit(false)}>{busy ? "保存中…" : "保存"}</button>
      </div>
    </Modal>
  );
}

export default function App() {
  const project = useWorkbench((state) => state.project);
  const config = useWorkbench((state) => state.config);
  const phase = useWorkbench((state) => state.phase);
  const error = useWorkbench((state) => state.error);
  const dirty = useWorkbench((state) => state.dirty);
  const saving = useWorkbench((state) => state.saving);
  const history = useWorkbench((state) => state.history);
  const historyIndex = useWorkbench((state) => state.historyIndex);
  const theme = useWorkbench((state) => state.theme);
  const setTheme = useWorkbench((state) => state.setTheme);
  const undo = useWorkbench((state) => state.undo);
  const redo = useWorkbench((state) => state.redo);
  const load = useWorkbench((state) => state.load);
  const applyNow = useWorkbench((state) => state.applyNow);
  const setInspectorTab = useWorkbench((state) => state.setInspectorTab);
  const setSectionPick = useWorkbench((state) => state.setSectionPick);
  const sectionPick = useWorkbench((state) => state.sectionPick);
  const applyPending = useWorkbench((state) => state.applyPending);
  const mutateConfig = useWorkbench((state) => state.mutateConfig);
  const queryPixel = useWorkbench((state) => state.queryPixel);
  const [modal, setModal] = useState<ModalKind>(null);
  const [colormaps, setColormaps] = useState<ColormapDescriptor[]>([]);
  const [unresolved, setUnresolved] = useState<string[]>([]);
  const [leftWidth, setLeftWidth] = useState<number>(() => Number(window.localStorage.getItem("seiscanvas.leftWidth")) || 240);
  const [rightWidth, setRightWidth] = useState<number>(() => Number(window.localStorage.getItem("seiscanvas.rightWidth")) || 304);
  const [leftCollapsed, setLeftCollapsed] = useState(() => window.localStorage.getItem("seiscanvas.leftCollapsed") === "1");
  const [rightCollapsed, setRightCollapsed] = useState(() => window.localStorage.getItem("seiscanvas.rightCollapsed") === "1");
  const [systemDark, setSystemDark] = useState(false);
  const saveShortcut = useRef<(event: KeyboardEvent) => void>(() => undefined);

  const reloadColormaps = useCallback(async () => {
    try {
      const payload = await fetchColormaps();
      setColormaps([...payload.colormaps, ...(payload.imported ?? [])]);
      setUnresolved(payload.unresolved);
    } catch {
      // The rest of the workbench stays usable when the optional catalog fails.
    }
  }, []);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => { void reloadColormaps(); }, [reloadColormaps]);
  useEffect(() => {
    let active = true;
    let checking = false;
    const checkForExternalRevision = async () => {
      if (!active || checking || document.visibilityState === "hidden") return;
      const state = useWorkbench.getState();
      if (state.phase === "loading" || state.applyPending || state.applyPhase === "applying" || state.saving) return;
      checking = true;
      try {
        const { revision, reload_generation } = await fetchProjectRevision();
        const current = useWorkbench.getState();
        if (
          active
          && current.phase !== "loading"
          && !current.applyPending
          && current.applyPhase !== "applying"
          && !current.saving
          && current.project !== null
        ) {
          if (reload_generation !== current.project.reload_generation) {
            // Explicit CLI/open reload: replace config as well as previews.
            await current.load();
          } else if (current.preview !== null && revision !== current.preview.revision) {
            // Ordinary state revisions (save, resource cache arrival): refresh
            // records only; keep the config draft and its dirty state intact.
            await current.refreshPreview();
          }
        }
      } catch {
        // Revision watching is optional; a transient error must not disturb editing.
      } finally {
        checking = false;
      }
    };
    const timer = window.setInterval(() => void checkForExternalRevision(), 2000);
    document.addEventListener("visibilitychange", checkForExternalRevision);
    return () => {
      active = false;
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", checkForExternalRevision);
    };
  }, []);
  useEffect(() => {
    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const update = () => setSystemDark(media.matches);
    update();
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);
  const resolvedTheme = theme === "system" ? (systemDark ? "dark" : "light") : theme;
  useEffect(() => {
    document.documentElement.dataset.theme = resolvedTheme;
    window.localStorage.setItem("seiscanvas.theme", theme);
  }, [resolvedTheme, theme]);
  useEffect(() => {
    window.localStorage.setItem("seiscanvas.leftWidth", String(leftWidth));
    window.localStorage.setItem("seiscanvas.rightWidth", String(rightWidth));
    window.localStorage.setItem("seiscanvas.leftCollapsed", leftCollapsed ? "1" : "0");
    window.localStorage.setItem("seiscanvas.rightCollapsed", rightCollapsed ? "1" : "0");
  }, [leftWidth, rightWidth, leftCollapsed, rightCollapsed]);
  useEffect(() => {
    if (!dirty) return;
    const beforeUnload = (event: BeforeUnloadEvent) => {
      event.preventDefault();
      event.returnValue = "";
    };
    window.addEventListener("beforeunload", beforeUnload);
    return () => window.removeEventListener("beforeunload", beforeUnload);
  }, [dirty]);

  const saveOrAsk = useCallback(async () => {
    const state = useWorkbench.getState();
    if (state.config === null || state.saving) return;
    if (state.project?.source.path === null || state.project?.source.path === undefined) {
      setModal("save-as");
      return;
    }
    const result = await state.save(undefined, false);
    if (result.conflict) setModal("save-as");
  }, []);

  useEffect(() => {
    saveShortcut.current = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const editing =
        target !== null &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.tagName === "SELECT" ||
          target.isContentEditable);
      if (!editing && (event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "z") {
        event.preventDefault();
        const state = useWorkbench.getState();
        if (event.shiftKey) state.redo();
        else state.undo();
        return;
      }
      if (!editing && (event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "y") {
        event.preventDefault();
        useWorkbench.getState().redo();
        return;
      }
      if (event.key === "Escape") {
        setSectionPick(0);
        return;
      }
      if (!(event.metaKey || event.ctrlKey) || event.key.toLowerCase() !== "s") return;
      event.preventDefault();
      void saveOrAsk();
    };
    const listener = (event: KeyboardEvent) => saveShortcut.current(event);
    window.addEventListener("keydown", listener);
    return () => window.removeEventListener("keydown", listener);
  }, [saveOrAsk, setSectionPick]);

  const handleMapPick = async (x: number, y: number) => {
    const result = await queryPixel(x, y);
    if (sectionPick === 0 || !result || !result.in_map || result.longitude === null || result.latitude === null) {
      return;
    }
    const longitude = result.longitude;
    const latitude = result.latitude;
    mutateConfig((draft) => {
      if (draft.section === null) draft.section = defaultSection(draft.map.region);
      if (draft.section === null) return;
      if (sectionPick === 1) draft.section.start = [longitude, latitude];
      else draft.section.end = [longitude, latitude];
    });
    setSectionPick(sectionPick === 1 ? 2 : 0);
  };

  const startResize = (side: "left" | "right", event: ReactPointerEvent<HTMLDivElement>) => {
    if (side === "left" && leftCollapsed) return;
    if (side === "right" && rightCollapsed) return;
    event.preventDefault();
    const startX = event.clientX;
    const initial = side === "left" ? leftWidth : rightWidth;
    const onMove = (move: PointerEvent) => {
      const delta = move.clientX - startX;
      if (side === "left") setLeftWidth(Math.max(200, Math.min(360, initial + delta)));
        else setRightWidth(Math.max(250, Math.min(420, initial - delta)));
    };
    const onUp = () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
    };
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  };

  const cycleTheme = () => {
    const next: ThemeMode = theme === "system" ? "light" : theme === "light" ? "dark" : "system";
    setTheme(next);
  };
  const themeLabel = theme === "system" ? "主题：跟随系统" : theme === "light" ? "主题：浅色" : "主题：深色";
  const stageLabel = `v${APP_VERSION} · 工作台`;
  const projectName = config?.project.name ?? project?.project.name ?? "Untitled";
  const source = project?.source ?? null;
  const font = useWorkbench((state) => state.preview?.metadata.font ?? null);

  return (
    <div className="app-shell">
      <header className="titlebar">
        <div className="brand">
          <span className="brand-mark" aria-hidden="true">≋</span>
          <span className="brand-name">SeisCanvas</span>
          <span className="stage-chip">{stageLabel}</span>
        </div>
        <div className="project-context">
          <input
            className="project-name-input"
            aria-label="顶栏工程名"
            value={projectName}
            onChange={(event) => {
              const value = event.target.value;
              mutateConfig((draft) => { draft.project.name = value; });
            }}
          />
          <span className={`save-state ${dirty ? "is-dirty" : ""}`}>
            {dirty ? "● 未保存" : source?.kind === "empty" ? "未保存的空工程" : "已保存"}
          </span>
        </div>
        <div className="titlebar-actions">
          <button
            type="button"
            className="icon-button titlebar-icon"
            title="撤销"
            aria-label="撤销"
            disabled={historyIndex <= 0}
            onClick={undo}
          >
            <Icon name="undo" size={16} />
          </button>
          <button
            type="button"
            className="icon-button titlebar-icon"
            title="重做"
            aria-label="重做"
            disabled={historyIndex >= history.length - 1}
            onClick={redo}
          >
            <Icon name="redo" size={16} />
          </button>
          <span className="titlebar-divider" aria-hidden="true" />
          <button type="button" className="button titlebar-button" onClick={() => setModal("open")}>
            <Icon name="folder" size={15} />
            <span>打开</span>
          </button>
          <button type="button" className="button titlebar-button" onClick={() => setModal("save-as")}>另存为</button>
          <button
            type="button"
            className="button titlebar-button titlebar-button--primary"
            disabled={saving || phase !== "ready"}
            onClick={() => void saveOrAsk()}
          >
            <Icon name="save" size={15} />
            <span>保存</span>
          </button>
          <span className="titlebar-divider" aria-hidden="true" />
          <button
            type="button"
            className={`button titlebar-button${applyPending ? " is-attention" : ""}`}
            title="立即应用当前配置"
            disabled={phase !== "ready"}
            onClick={() => void applyNow()}
          >
            <Icon name="play" size={14} />
            <span>应用</span>
          </button>
          <button
            type="button"
            className="button titlebar-button"
            onClick={() => setInspectorTab("export")}
          >
            <Icon name="export" size={15} />
            <span>导出</span>
          </button>
          <button
            type="button"
            className="icon-button titlebar-icon"
            aria-label={themeLabel}
            title={themeLabel}
            onClick={cycleTheme}
          >
            <Icon name={theme === "light" ? "sun" : theme === "dark" ? "moon" : "monitor"} size={16} />
          </button>
        </div>
      </header>

      <main className={`workspace${leftCollapsed ? " left-collapsed" : ""}${rightCollapsed ? " right-collapsed" : ""}`}>
        {leftCollapsed ? (
          <PanelRail side="left" onExpand={() => setLeftCollapsed(false)} />
        ) : (
          <>
            <aside className="panel left-panel" aria-label="模型与图层" style={{ width: leftWidth }}>
              <LeftPanel
                onAddModel={() => setModal("model")}
                onAddLayer={() => setModal("layer")}
                onCollapse={() => setLeftCollapsed(true)}
              />
            </aside>
            <div
              className="resize-handle"
              role="separator"
              aria-orientation="vertical"
              aria-label="调整模型面板宽度"
              onPointerDown={(event) => startResize("left", event)}
            />
          </>
        )}
        <section className="center-pane">
          <QuickBar />
          <CanvasArea onMapPick={(x, y) => void handleMapPick(x, y)} />
          <StatusBar />
        </section>
        {rightCollapsed ? (
          <PanelRail side="right" onExpand={() => setRightCollapsed(false)} />
        ) : (
          <>
            <div
              className="resize-handle"
              role="separator"
              aria-orientation="vertical"
              aria-label="调整属性面板宽度"
              onPointerDown={(event) => startResize("right", event)}
            />
            <aside className="panel right-panel" aria-label="属性检查器" style={{ width: rightWidth }}>
              <Inspector
                colormaps={colormaps}
                unresolvedColormaps={unresolved}
                onCollapse={() => setRightCollapsed(true)}
                onColormapsChanged={reloadColormaps}
                onAddModel={() => setModal("model")}
              />
            </aside>
          </>
        )}
      </main>

      {font ? <span className="sr-only" data-testid="font-info">{font.substituted ? `${font.requested} → ${font.resolved}（替代）` : font.resolved}</span> : null}
      {error && phase !== "error" ? <div className="floating-error" role="alert">{error}</div> : null}
      {modal === "model" ? <ModelWizard onClose={() => setModal(null)} /> : null}
      {modal === "layer" ? <LayerWizard onClose={() => setModal(null)} /> : null}
      {modal === "open" ? <OpenDialog onClose={() => setModal(null)} /> : null}
      {modal === "save-as" ? <SaveAsDialog onClose={() => setModal(null)} /> : null}
    </div>
  );
}
