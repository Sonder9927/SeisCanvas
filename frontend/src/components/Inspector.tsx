import { useEffect, useRef, useState } from "react";
import { describeClientError, fetchGeoDownloads, importColormap, startGeoDownload, uploadFile } from "../api";
import {
  layerStatusLabel,
  layerTypeLabel,
  maskMethodLabel,
  modeLabel,
  referenceMethodLabel,
  referenceRegionLabel,
  representationLabel,
  symmetricLabel,
  weightingLabel,
} from "../labels";
import { Icon } from "./Icon";
import { useWorkbench, type InspectorTab } from "../store";
import { colorbarInputStep, type ColorbarStepContext } from "../numericSteps";
import { areaColorDefault, boundaryStyleDefaults, boundaryStyleOnAdminLevelChange, GEO_STYLE_DEFAULTS, layerColorDefault, type GeoLineStyle } from "../geoStyles";
import type {
  ColormapDescriptor,
  GeoDownloadJob,
  LayerConfig,
  ProjectConfig,
  ProjectResponse,
  ReferenceConfig,
  SectionBandKey,
  SectionBandScaleInfo,
} from "../types";
import { NumberField, Switch, TextField } from "./fields";

interface InspectorProps {
  colormaps: ColormapDescriptor[];
  unresolvedColormaps: string[];
  onCollapse: () => void;
  onColormapsChanged?: () => Promise<void>;
  onAddModel?: () => void;
}

const TABS: { id: InspectorTab; label: string }[] = [
  { id: "color", label: "色标" },
  { id: "map", label: "地图" },
  { id: "data", label: "数据" },
  { id: "style", label: "样式" },
  { id: "export", label: "导出" },
];

function SectionBlock({
  title,
  children,
  hint,
}: {
  title: string;
  children: React.ReactNode;
  hint?: string;
}) {
  return (
    <section className="insp-section">
      <h3 className="group-title">{title}</h3>
      {hint ? <p className="hint">{hint}</p> : null}
      {children}
    </section>
  );
}

function LayerProperties() {
  const config = useWorkbench((state) => state.config);
  const selectedLayerId = useWorkbench((state) => state.selectedLayerId);
  const preview = useWorkbench((state) => state.preview);
  const mutateConfig = useWorkbench((state) => state.mutateConfig);
  const selectLayer = useWorkbench((state) => state.selectLayer);
  if (config === null || selectedLayerId === null) {
    return null;
  }
  const layer = config.layers.find((item) => item.id === selectedLayerId);
  if (layer === undefined) {
    return null;
  }
  const rendered = preview?.metadata.layers.find((item) => item.id === layer.id);
  const patch = (change: Partial<LayerConfig>) => {
    mutateConfig((draft) => {
      const target = draft.layers.find((item) => item.id === layer.id);
      if (target !== undefined) {
        Object.assign(target, change);
      }
    });
  };
  const pathNeeded = layer.type === "station" || layer.type === "fault" || layer.type === "earthquake";
  const boundaryDefaults = boundaryStyleDefaults(layer.admin_level === "admin1" ? "admin1" : "country");
  return (
    <section className="insp-group inspector-layer-context">
      <div className="layer-context-head">
        <div className="layer-context-title">
          <strong>{layer.name ?? layer.id}</strong>
          <span className="badge">{layerTypeLabel(layer.type)}</span>
        </div>
        <span className="muted">{layerStatusLabel(rendered?.status)}</span>
        <button type="button" className="link-button" onClick={() => selectLayer(null)}>
          取消选择
        </button>
      </div>
      <Switch
        label="显示图层"
        checked={layer.visible}
        onChange={(checked) => patch({ visible: checked })}
      />
      <div className="field-grid">
        <TextField
          label="图层名称"
          value={layer.name ?? ""}
          onCommit={(value) => patch({ name: value.trim() || null })}
        />
      </div>
      {layer.type === "topography" && (
        <>
          <div className="field-grid">
            <label className="field">
              <span>来源</span>
              <select
                aria-label="地形来源"
                value={layer.source ?? "auto"}
                onChange={(event) => patch({ source: event.target.value })}
              >
                <option value="auto">自动（缓存/无资源）</option>
                <option value="file">本地文件</option>
                <option value="cache">缓存</option>
              </select>
            </label>
            <TextField
              label="本地路径"
              value={layer.path ?? ""}
              onCommit={(value) => patch({ path: value.trim() || null })}
            />
            <TextField
              label="提供方"
              value={layer.provider ?? ""}
              onCommit={(value) => patch({ provider: value.trim() || null })}
            />
          </div>
          <div className="field-grid">
            <TextField
              label="地形色带"
              value={layer.colormap ?? "Greys"}
              onCommit={(value) => patch({ colormap: value.trim() || "Greys" })}
            />
            <label className="field checkbox">
              <input
                type="checkbox"
                checked={layer.reverse === true}
                onChange={(event) => patch({ reverse: event.target.checked })}
              />
              <span>反转</span>
            </label>
            <label className="field checkbox">
              <input
                type="checkbox"
                checked={layer.hillshade !== false}
                onChange={(event) => patch({ hillshade: event.target.checked })}
              />
              <span>阴影晕渲</span>
            </label>
            <NumberField
              label="不透明度"
              value={layer.alpha ?? 1}
              step={0.05}
              min={0}
              max={1}
              onCommit={(value) => patch({ alpha: value ?? 1 })}
            />
          </div>
        </>
      )}
      {layer.type === "coastline" && (
        <div className="field-grid">
          <label className="field">
            <span>来源</span>
            <select
              aria-label="海岸线来源"
              value={layer.source ?? "auto"}
              onChange={(event) => patch({ source: event.target.value })}
            >
              <option value="auto">自动（内置优先）</option>
              <option value="builtin">仅内置 1:50m</option>
              <option value="cache">仅缓存（Downloaded）</option>
              <option value="file">本地文件（Custom）</option>
            </select>
          </label>
          <TextField
            label="本地路径"
            value={layer.path ?? ""}
            onCommit={(value) => patch({ path: value.trim() || null })}
          />
          <label className="field">
            <span>分辨率</span>
            <select
              aria-label="海岸线分辨率"
              value={layer.resolution ?? "50m"}
              onChange={(event) => patch({ resolution: event.target.value })}
            >
              <option value="110m">1:110m</option>
              <option value="50m">1:50m</option>
              <option value="10m">1:10m</option>
            </select>
          </label>
          <TextField
            label="线色"
            value={layer.color ?? GEO_STYLE_DEFAULTS.coastline.color}
            onCommit={(value) => patch({ color: value.trim() || GEO_STYLE_DEFAULTS.coastline.color })}
          />
          <NumberField
            label="线宽"
            value={layer.linewidth ?? GEO_STYLE_DEFAULTS.coastline.linewidth}
            step={0.05}
            min={0.05}
            onCommit={(value) => patch({ linewidth: value ?? GEO_STYLE_DEFAULTS.coastline.linewidth })}
          />
          <label className="field">
            <span>线型</span>
            <select aria-label="海岸线线型" value={layer.linestyle ?? "solid"} onChange={(event) => patch({ linestyle: event.target.value as GeoLineStyle })}>
              <option value="solid">实线</option><option value="dashed">虚线</option><option value="dotted">点线</option>
            </select>
          </label>
        </div>
      )}
      {(layer.type === "land" || layer.type === "ocean" || layer.type === "lake") && (
        <div className="field-grid">
          <label className="field">
            <span>来源</span>
            <select aria-label="面图层来源" value={layer.source ?? "auto"} onChange={(event) => patch({ source: event.target.value })}>
              <option value="auto">自动（内置优先）</option>
              <option value="builtin">仅内置 1:50m</option>
              <option value="cache">仅缓存（Downloaded）</option>
              <option value="file">本地文件（Custom）</option>
            </select>
          </label>
          <TextField label="本地路径" value={layer.path ?? ""} onCommit={(value) => patch({ path: value.trim() || null })} />
          <label className="field">
            <span>分辨率</span>
            <select aria-label="面图层分辨率" value={layer.resolution ?? "50m"} onChange={(event) => patch({ resolution: event.target.value })}>
              <option value="50m">1:50m · 内置</option>
              <option value="10m">1:10m · 按需下载</option>
            </select>
          </label>
          <TextField label="颜色" value={layer.color ?? areaColorDefault(layer.type)} onCommit={(value) => patch({ color: value.trim() || areaColorDefault(layer.type) })} />
          <NumberField label="不透明度" value={layer.alpha ?? 1} step={0.05} min={0} max={1} onCommit={(value) => patch({ alpha: value ?? 1 })} />
          {layer.type === "lake" && (
            <>
              <TextField label="湖岸线颜色" value={layer.edgecolor ?? GEO_STYLE_DEFAULTS.lake.edgecolor} onCommit={(value) => patch({ edgecolor: value.trim() || GEO_STYLE_DEFAULTS.lake.edgecolor })} />
              <NumberField label="湖岸线宽" value={layer.linewidth ?? GEO_STYLE_DEFAULTS.lake.linewidth} step={0.05} min={0.05} onCommit={(value) => patch({ linewidth: value ?? GEO_STYLE_DEFAULTS.lake.linewidth })} />
              <label className="field">
                <span>湖岸线型</span>
                <select aria-label="湖泊边界线型" value={layer.linestyle ?? "solid"} onChange={(event) => patch({ linestyle: event.target.value as GeoLineStyle })}>
                  <option value="solid">实线</option><option value="dashed">虚线</option><option value="dotted">点线</option>
                </select>
              </label>
            </>
          )}
        </div>
      )}
      {layer.type === "boundary" && (
        <div className="field-grid">
          <label className="field">
            <span>来源</span>
            <select aria-label="边界图层来源" value={layer.source ?? "auto"} onChange={(event) => patch({ source: event.target.value })}>
              <option value="auto">自动（内置优先）</option>
              <option value="builtin">仅内置 1:50m</option>
              <option value="cache">仅缓存（Downloaded）</option>
              <option value="file">本地文件（Custom）</option>
            </select>
          </label>
          <label className="field">
            <span>行政层级</span>
            <select aria-label="边界行政层级" value={layer.admin_level === "admin1" ? "admin1" : "country"} onChange={(event) => patch(boundaryStyleOnAdminLevelChange(layer, event.target.value === "admin1" ? "admin1" : "country"))}>
              <option value="country">国界</option>
              <option value="admin1">一级行政区划</option>
            </select>
          </label>
          <label className="field">
            <span>分辨率</span>
            <select aria-label="边界图层分辨率" value={layer.resolution ?? "50m"} onChange={(event) => patch({ resolution: event.target.value })}>
              <option value="50m">1:50m · 内置</option>
              <option value="10m">1:10m · 按需下载</option>
            </select>
          </label>
          <TextField label="本地路径" value={layer.path ?? ""} onCommit={(value) => patch({ path: value.trim() || null })} />
          <TextField label="线色" value={layer.color ?? boundaryDefaults.color} onCommit={(value) => patch({ color: value.trim() || boundaryDefaults.color })} />
          <NumberField label="线宽" value={layer.linewidth ?? boundaryDefaults.linewidth} step={0.05} min={0.05} onCommit={(value) => patch({ linewidth: value ?? boundaryDefaults.linewidth })} />
          <label className="field">
            <span>线型</span>
            <select aria-label="边界线型" value={layer.linestyle ?? boundaryDefaults.linestyle} onChange={(event) => patch({ linestyle: event.target.value as GeoLineStyle })}>
              <option value="solid">实线</option><option value="dashed">虚线</option><option value="dotted">点线</option>
            </select>
          </label>
        </div>
      )}
      {(layer.type === "station" || layer.type === "earthquake" || layer.type === "fault") && (
        <div className="field-grid">
          <TextField
            label="本地路径"
            value={layer.path ?? ""}
            onCommit={(value) => patch({ path: value.trim() || null })}
          />
          <TextField
            label="颜色"
            value={layer.color ?? (layer.type === "fault" ? GEO_STYLE_DEFAULTS.fault.color : "#0f766e")}
            onCommit={(value) => patch({ color: value.trim() || (layer.type === "fault" ? GEO_STYLE_DEFAULTS.fault.color : "#0f766e") })}
          />
          {(layer.type === "station" || layer.type === "earthquake") && (
            <NumberField
              label="符号大小"
              value={layer.size ?? 5}
              min={0.2}
              onCommit={(value) => patch({ size: value ?? 5 })}
            />
          )}
          {layer.type === "fault" && (
            <>
              <NumberField
                label="线宽"
                value={layer.linewidth ?? GEO_STYLE_DEFAULTS.fault.linewidth}
                step={0.05}
                min={0.05}
                onCommit={(value) => patch({ linewidth: value ?? GEO_STYLE_DEFAULTS.fault.linewidth })}
              />
              <label className="field">
                <span>线型</span>
                <select aria-label="断裂线型" value={layer.linestyle ?? "solid"} onChange={(event) => patch({ linestyle: event.target.value as GeoLineStyle })}>
                  <option value="solid">实线</option><option value="dashed">虚线</option><option value="dotted">点线</option>
                </select>
              </label>
              <label className="field checkbox">
                <input
                  type="checkbox"
                  aria-label="断裂白色细描边"
                  checked={layer.halo === true}
                  onChange={(event) => patch({ halo: event.target.checked })}
                />
                <span>白色细描边（深色底可读性）</span>
              </label>
            </>
          )}
          {layer.type === "station" && (
            <label className="field checkbox">
              <input
                type="checkbox"
                checked={layer.show_labels === true}
                onChange={(event) => patch({ show_labels: event.target.checked })}
              />
              <span>显示站名</span>
            </label>
          )}
        </div>
      )}
      {pathNeeded && layer.path === undefined ? (
        <p className="hint">此图层需要本地路径。</p>
      ) : null}
      <details className="inspector-details">
        <summary>图层详情</summary>
        <dl className="facts">
          <div><dt>ID</dt><dd>{layer.id}</dd></div>
          <div><dt>类型</dt><dd>{layerTypeLabel(layer.type)}</dd></div>
          <div><dt>状态</dt><dd>{layerStatusLabel(rendered?.status)}</dd></div>
        </dl>
        <NumberField
          label="绘制顺序"
          value={layer.zorder ?? null}
          allowEmpty
          onCommit={(value) => patch({ zorder: value })}
        />
        {rendered?.detail ? <p className="hint">状态详情：{rendered.detail}</p> : null}
      </details>
    </section>
  );
}

function colorbarQuantity(
  config: ProjectConfig,
  project: ProjectResponse | null,
  modelId: string | null | undefined,
  variableName: string | null | undefined,
): string | null {
  if (!modelId || !variableName) return null;
  const summary = project?.models
    .find((model) => model.id === modelId)
    ?.variables.find((variable) => variable.name === variableName)
    ?.quantity;
  if (summary) return summary;
  const model = config.models.find((item) => item.id === modelId);
  return model?.variables[variableName]?.quantity ?? model?.quantity ?? null;
}

function SectionBandEditor({
  bandKey,
  band,
  colormaps,
  previewBand,
  stepContext,
}: {
  bandKey: SectionBandKey;
  band: ProjectConfig["colormap"];
  colormaps: ColormapDescriptor[];
  previewBand: SectionBandScaleInfo | null;
  stepContext: ColorbarStepContext;
}) {
  const mutateConfig = useWorkbench((state) => state.mutateConfig);
  const [tickError, setTickError] = useState<string | null>(null);
  const prefix = bandKey === "upper" ? "上区" : "下区";
  const update = (patch: Partial<ProjectConfig["colormap"]>) => {
    mutateConfig((draft) => {
      Object.assign(draft.section_color_scale[bandKey], patch);
    });
  };
  const chooseColor = (name: string) => {
    const item = colormaps.find((entry) => entry.name === name);
    if (item === undefined) return;
    if (item.source === "GMT CPT") {
      const id = item.cpt_id ?? item.sha256 ?? null;
      update({ name: item.name, cpt_id: id, cpt_path: id !== null ? null : item.source_path ?? null });
    } else {
      update({ name: item.name, cpt_id: null, cpt_path: null });
    }
  };
  const formatScale = (value: number | null | undefined) => {
    if (value === null || value === undefined) return "—";
    return value.toPrecision(5).replace(/\.?0+$/, "");
  };
  const rangeText = !previewBand
    ? "等待预览"
    : previewBand.vmin === null || previewBand.vmax === null
      ? "无有效样本"
      : `${formatScale(previewBand.vmin)} – ${formatScale(previewBand.vmax)}${previewBand.units ? ` ${previewBand.units}` : ""}`;
  const numericStep = colorbarInputStep({
    ...stepContext,
    units: previewBand?.units ?? stepContext.units ?? null,
    vmin: previewBand?.vmin ?? null,
    vmax: previewBand?.vmax ?? null,
  });
  const commitTicks = (value: string) => {
    const trimmed = value.trim();
    if (!trimmed) {
      setTickError(null);
      update({ ticks: null });
      return;
    }
    const parsed = trimmed.split(",").map((item) => Number(item.trim()));
    if (
      parsed.some((item) => !Number.isFinite(item)) ||
      parsed.some((item, index) => index > 0 && item <= parsed[index - 1])
    ) {
      setTickError("刻度必须是用逗号分隔的有限数字，并严格递增。");
      return;
    }
    setTickError(null);
    update({ ticks: parsed });
  };
  return (
    <div className="split-band" data-testid={`section-band-${bandKey}`}>
      <div className="split-band__title">
        <strong>{bandKey === "upper" ? "上区色标" : "下区色标"}</strong>
        <span className="hint">{bandKey === "upper" ? "浅部 / 地壳" : "深部 / 地幔"}</span>
      </div>
      <label className="field">
        <span>{prefix}色标</span>
        <select aria-label={`${prefix}色标`} value={band.name} onChange={(event) => chooseColor(event.target.value)}>
          {!colormaps.some((entry) => entry.name === band.name) ? (
            <option value={band.name}>{band.name}（当前，不可用）</option>
          ) : null}
          {colormaps.map((item) => (
            <option key={item.identifier} value={item.name}>
              {item.source === "GMT CPT" ? `CPT · ${item.name}` : item.name}
            </option>
          ))}
        </select>
      </label>
      <Switch label={`${prefix}反转色带`} checked={band.reverse} onChange={(checked) => update({ reverse: checked })} />
      <div className="field-grid">
        <label className="field">
          <span>范围模式</span>
          <select
            aria-label={`${prefix}范围模式`}
            value={band.range_mode}
            onChange={(event) => {
              const rangeMode = event.target.value as ProjectConfig["colormap"]["range_mode"];
              update({
                range_mode: rangeMode,
                range:
                  rangeMode === "fixed"
                    ? band.range ?? [previewBand?.vmin ?? 0, previewBand?.vmax ?? 1]
                    : null,
              });
            }}
          >
            <option value="auto">自动</option>
            <option value="minmax">有效值范围</option>
            <option value="percentile">百分位</option>
            <option value="fixed">手动范围</option>
          </select>
        </label>
        <Switch
          label={`${prefix}显示色条`}
          checked={band.show_colorbar}
          onChange={(checked) => update({ show_colorbar: checked })}
        />
      </div>
      {band.range_mode === "fixed" ? (
        <div className="field-grid">
          <NumberField
            label={bandKey === "upper" ? "上区最小值" : "下区最小值"}
            value={band.range?.[0] ?? null}
            step={numericStep}
            onCommit={(value) => value !== null && update({ range: [value, band.range?.[1] ?? value + 1] })}
          />
          <NumberField
            label={bandKey === "upper" ? "上区最大值" : "下区最大值"}
            value={band.range?.[1] ?? null}
            step={numericStep}
            onCommit={(value) => value !== null && update({ range: [band.range?.[0] ?? value - 1, value] })}
          />
        </div>
      ) : null}
      {band.range_mode === "percentile" ? (
        <div className="field-grid">
          <NumberField
            label={bandKey === "upper" ? "上区百分位下限" : "下区百分位下限"}
            value={band.percentile[0]}
            min={0}
            max={100}
            onCommit={(value) => value !== null && update({ percentile: [value, band.percentile[1]] })}
          />
          <NumberField
            label={bandKey === "upper" ? "上区百分位上限" : "下区百分位上限"}
            value={band.percentile[1]}
            min={0}
            max={100}
            onCommit={(value) => value !== null && update({ percentile: [band.percentile[0], value] })}
          />
        </div>
      ) : null}
      <p className="range-summary" data-testid={`${bandKey}-range`}>
        当前范围 <strong>{rangeText}</strong>
      </p>
      {previewBand ? (
        <p className="hint">
          有效 {previewBand.valid_values} · 缺测 {previewBand.missing_values} · 分区样本 {previewBand.sample_count}
        </p>
      ) : null}
      {band.show_colorbar ? (
        <>
          <TextField
            label={`${prefix}色条标签`}
            value={band.colorbar_label ?? ""}
            placeholder="自动：区域 · 变量（单位）"
            onCommit={(value) => update({ colorbar_label: value.trim() || null })}
          />
          <TextField
            label={`${prefix}色条刻度`}
            value={band.ticks?.join(", ") ?? ""}
            placeholder="自动；例如 -4, -2, 0, 2, 4"
            onCommit={commitTicks}
          />
          {tickError ? <p className="error-text" role="alert">{tickError}</p> : null}
        </>
      ) : null}
    </div>
  );
}

function SectionColorScaleControls({
  colormaps,
  onAddModel,
}: Pick<InspectorProps, "colormaps" | "onAddModel">) {
  const config = useWorkbench((state) => state.config);
  const project = useWorkbench((state) => state.project);
  const sectionPreview = useWorkbench((state) => state.sectionPreview);
  const mutateConfig = useWorkbench((state) => state.mutateConfig);
  if (config === null || config.section === null || config.view.type === "map") {
    return null;
  }
  const scale = config.section_color_scale;
  const splitMode = scale.mode !== "uniform";
  // Keep the legacy split-view uniform layout byte-for-byte as dense as before;
  // configure split from the dedicated section view or reopen a saved split
  // project (then the task card returns in split view as well).
  if (config.view.type === "split" && !splitMode) {
    return null;
  }
  const sectionInfo = sectionPreview?.metadata.section ?? null;
  const sectionModelId = sectionInfo?.model_id ?? config.view.model;
  const sectionVariable = sectionInfo?.variable ?? config.view.parameter;
  const sectionStepContext: ColorbarStepContext = {
    quantity: colorbarQuantity(config, project, sectionModelId, sectionVariable),
    variable: sectionVariable,
    units: sectionInfo?.units ?? null,
    representation: sectionInfo?.representation ?? null,
    mode: sectionInfo?.mode ?? config.view.mode,
  };
  const depthValues = sectionInfo?.depths_km ?? [];
  const depthMin = depthValues.length > 0 ? Math.min(...depthValues) : null;
  const depthMax = depthValues.length > 0 ? Math.max(...depthValues) : null;
  const candidates = (project?.models ?? []).filter((model) => model.level_axis === null);
  const mohoSummary = project?.models.find((model) => model.id === scale.moho_model) ?? null;
  const mohoConfig = config.models.find((model) => model.id === scale.moho_model) ?? null;
  const mohoVariable = mohoSummary?.variables.find((variable) => variable.name === scale.moho_variable) ?? null;
  const setScale = (patch: Partial<ProjectConfig["section_color_scale"]>) => {
    mutateConfig((draft) => {
      Object.assign(draft.section_color_scale, patch);
    });
  };
  const setMode = (mode: ProjectConfig["section_color_scale"]["mode"]) => {
    mutateConfig((draft) => {
      const target = draft.section_color_scale;
      target.mode = mode;
      if (mode === "split_depth" && target.boundary_depth === null) {
        const depths = sectionInfo?.depths_km ?? [];
        const low = depths.length > 0 ? Math.min(...depths) : (draft.section?.depth_range?.[0] ?? 0);
        const high = depths.length > 0 ? Math.max(...depths) : (draft.section?.depth_range?.[1] ?? 100);
        if (high > low) target.boundary_depth = Number(((low + high) / 2).toFixed(3));
      }
      if (mode === "split_moho" && (!target.moho_model || !target.moho_variable)) {
        const first = candidates[0];
        if (first !== undefined) {
          target.moho_model = first.id;
          target.moho_variable = first.variables[0]?.name ?? null;
        }
      }
    });
  };
  const selectedModel = candidates.find((model) => model.id === scale.moho_model);
  const splitColorbarPosition =
    scale.upper.colorbar_position === scale.lower.colorbar_position
      ? scale.upper.colorbar_position
      : "mixed";
  const setSplitColorbarPosition = (
    position: ProjectConfig["colormap"]["colorbar_position"],
  ) => {
    mutateConfig((draft) => {
      draft.section_color_scale.upper.colorbar_position = position;
      draft.section_color_scale.lower.colorbar_position = position;
    });
  };
  const changeMohoModel = (id: string) => {
    mutateConfig((draft) => {
      draft.section_color_scale.moho_model = id || null;
      draft.section_color_scale.moho_variable =
        (project?.models.find((model) => model.id === id)?.variables[0]?.name) ?? null;
    });
  };
  return (
    <section className="insp-group section-split-scale" data-testid="section-color-scale">
      <h3 className="group-title">剖面分区色标</h3>
      <label className="field">
        <span>色标模式</span>
        <select
          aria-label="剖面色标模式"
          value={scale.mode}
          onChange={(event) => setMode(event.target.value as ProjectConfig["section_color_scale"]["mode"])}
        >
          <option value="uniform">统一色标</option>
          <option value="split_depth">固定深度分区</option>
          <option value="split_moho" disabled={candidates.length === 0}>Moho 分区</option>
        </select>
      </label>
      <p className="hint">
        {splitMode
          ? config.view.type === "split"
            ? "下方全局色标只用于地图；剖面使用本区域的独立双色标。"
            : "上下区使用本区域的独立双色标；分区只改变着色，不改变剖面样本。"
          : "统一色标只有一条色条，下方“色标方案/数值范围/色条”即该剖面单色标的设置；选择“固定深度分区”或“Moho 分区”后可设置双色条位置。"}
      </p>
      {candidates.length === 0 ? (
        <div className="inline-callout">
          尚无二维 Moho 模型。
          <button type="button" className="button button-small" onClick={onAddModel}>
            添加二维模型（Moho）
          </button>
        </div>
      ) : null}
      <label className="field">
        <span>双色条位置</span>
        <select
          aria-label="双色条位置"
          value={splitMode ? splitColorbarPosition : "uniform"}
          disabled={!splitMode}
          onChange={(event) =>
            setSplitColorbarPosition(
              event.target.value as ProjectConfig["colormap"]["colorbar_position"],
            )
          }
        >
          {!splitMode ? <option value="uniform">切换分区模式后可设置</option> : null}
          {splitMode && splitColorbarPosition === "mixed" ? (
            <option value="mixed" disabled>上下区不同（逐区设置）</option>
          ) : null}
          <option value="right">右侧并排（竖排）</option>
          <option value="left">左侧并排（竖排）</option>
          <option value="top">上方同排（水平）</option>
          <option value="bottom">下方同排（水平）</option>
        </select>
      </label>
      {splitMode ? (
        <>
          <p className="hint">
            上、下区共用此位置；选“下方同排（水平）”时两条色标位于剖面下方同一行。
          </p>
          {scale.mode === "split_depth" ? (
            <div className="section-split-boundary">
              <NumberField
                label="分界深度（km）"
                value={scale.boundary_depth}
                step={1}
                onCommit={(value) => value !== null && setScale({ boundary_depth: value })}
              />
              <p className="hint" data-testid="split-depth-range">
                有效剖面深度：{depthMin === null || depthMax === null ? "等待预览" : `${depthMin}–${depthMax} km`}。
                固定深度分区只是一条数值分界，不表示真实地壳–地幔边界。
              </p>
            </div>
          ) : null}
          {scale.mode === "split_moho" ? (
            <div className="section-split-moho" data-testid="moho-controls">
              {candidates.length === 0 ? (
                <p className="inline-callout inline-callout--warning" role="status">
                  请先添加二维 Moho 深度模型（longitude/latitude/depth 表或 NetCDF）。
                </p>
              ) : null}
              <label className="field">
                <span>Moho 模型</span>
                <select aria-label="Moho 模型" value={scale.moho_model ?? ""} onChange={(event) => changeMohoModel(event.target.value)}>
                  <option value="">未选择</option>
                  {candidates.map((model) => <option key={model.id} value={model.id}>{model.name}</option>)}
                </select>
              </label>
              {selectedModel ? (
                <label className="field">
                  <span>Moho 深度变量</span>
                  <select
                    aria-label="Moho 深度变量"
                    value={scale.moho_variable ?? ""}
                    onChange={(event) => setScale({ moho_variable: event.target.value || null })}
                  >
                    {selectedModel.variables.map((variable) => (
                      <option key={variable.name} value={variable.name}>{variable.name} ({variable.units})</option>
                    ))}
                  </select>
                </label>
              ) : null}
              {mohoConfig ? (
                <>
                  <p className="hint">
                    数据路径：<code>{mohoConfig.path}</code> · 深度单位：{mohoVariable?.units ?? "—"}
                  </p>
                  <div className="field-grid">
                    <TextField
                      label="Moho 深度基准"
                      value={mohoConfig.depth_datum}
                      onCommit={(value) => mutateConfig((draft) => {
                        const target = draft.models.find((model) => model.id === mohoConfig.id);
                        if (target) target.depth_datum = value.trim() || "unspecified";
                      })}
                    />
                    <label className="field">
                      <span>Moho 深度方向</span>
                      <select
                        aria-label="Moho 深度方向"
                        value={mohoConfig.depth_positive}
                        onChange={(event) => mutateConfig((draft) => {
                          const target = draft.models.find((model) => model.id === mohoConfig.id);
                          if (target) target.depth_positive = event.target.value as "down" | "up";
                        })}
                      >
                        <option value="down">向下为正</option>
                        <option value="up">向上为正</option>
                      </select>
                    </label>
                  </div>
                  <p className="hint">
                    基准须与速度模型一致；沿当前 A–A′ 的实际地理采样路径线性插值，覆盖范围外返回缺测，不用固定深度替代。
                  </p>
                </>
              ) : candidates.length > 0 ? <p className="hint">请选择 Moho 模型和深度变量。</p> : null}
            </div>
          ) : null}
          <div className="split-bands">
            {(["upper", "lower"] as const).map((bandKey) => (
              <SectionBandEditor
                key={bandKey}
                bandKey={bandKey}
                band={scale[bandKey]}
                colormaps={colormaps}
                previewBand={sectionPreview?.metadata.section_color_scale?.[bandKey] ?? null}
                stepContext={sectionStepContext}
              />
            ))}
          </div>
          <div className="split-boundary-style">
            <Switch label="显示分界线" checked={scale.boundary_visible} onChange={(checked) => setScale({ boundary_visible: checked })} />
            {scale.boundary_visible ? (
              <div className="field-grid field-grid--three">
                <TextField label="分界线颜色" value={scale.boundary_color} onCommit={(value) => setScale({ boundary_color: value.trim() || "#111827" })} />
                <NumberField label="分界线宽（pt）" value={scale.boundary_linewidth} min={0.1} max={5} step={0.1} onCommit={(value) => value !== null && setScale({ boundary_linewidth: value })} />
                <label className="field">
                  <span>分界线线型</span>
                  <select aria-label="分界线线型" value={scale.boundary_linestyle} onChange={(event) => setScale({ boundary_linestyle: event.target.value as GeoLineStyle as ProjectConfig["section_color_scale"]["boundary_linestyle"] })}>
                    <option value="solid">实线</option>
                    <option value="dashed">虚线</option>
                    <option value="dotted">点线</option>
                    <option value="dashdot">点划线</option>
                  </select>
                </label>
              </div>
            ) : null}
          </div>
          {sectionPreview?.metadata.section_color_scale ? (
            <p className="hint" data-testid="split-partition-status">
              {sectionPreview.metadata.section_color_scale.mode === "split_moho"
                ? `Moho 有效 ${sectionPreview.metadata.section_color_scale.boundary_valid_samples}/${sectionInfo?.samples ?? 0} 个采样点`
                : "固定深度分区已应用"}
              {sectionPreview.metadata.section_color_scale.unpartitioned_samples > 0
                ? ` · 无法分区 ${sectionPreview.metadata.section_color_scale.unpartitioned_samples} 个有效样本（斜线）`
                : ""}
            </p>
          ) : null}
          {sectionPreview?.metadata.section_color_scale?.warnings?.length ? (
            <p className="error-text" role="status">
              {sectionPreview.metadata.section_color_scale.warnings.join("；")}
            </p>
          ) : null}
        </>
      ) : null}
    </section>
  );
}

function ColorPanel({
  colormaps,
  unresolvedColormaps,
  onColormapsChanged,
  onAddModel,
}: Pick<InspectorProps, "colormaps" | "unresolvedColormaps" | "onColormapsChanged" | "onAddModel">) {
  const config = useWorkbench((state) => state.config);
  const project = useWorkbench((state) => state.project);
  const preview = useWorkbench((state) => state.preview);
  const sectionPreview = useWorkbench((state) => state.sectionPreview);
  const mutateConfig = useWorkbench((state) => state.mutateConfig);
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [tickError, setTickError] = useState<string | null>(null);
  const [cptBusy, setCptBusy] = useState(false);
  const [cptError, setCptError] = useState<string | null>(null);
  const [cptMessage, setCptMessage] = useState<string | null>(null);
  if (config === null) {
    return null;
  }
  const colormap = config.colormap;
  const isDedicatedSectionSplit =
    config.view.type === "section" && config.section_color_scale.mode !== "uniform";
  const scale = preview?.metadata.scientific?.color_scale ?? null;
  const sectionInfo = sectionPreview?.metadata.section ?? null;
  const sectionScale = sectionPreview?.metadata.color_scale ?? null;
  const useSectionScale = config.view.type !== "map"
    && config.section_color_scale.mode === "uniform"
    && sectionInfo !== null;
  const stepModelId = useSectionScale
    ? sectionInfo.model_id
    : preview?.metadata.scientific?.model_id ?? config.view.model;
  const stepVariable = useSectionScale
    ? sectionInfo.variable
    : preview?.metadata.scientific?.variable ?? config.view.parameter;
  const colorbarContext: ColorbarStepContext = {
    quantity: colorbarQuantity(config, project, stepModelId, stepVariable),
    variable: stepVariable,
    units: useSectionScale
      ? sectionScale?.units ?? sectionInfo?.units ?? null
      : scale?.units ?? preview?.metadata.scientific?.units ?? null,
    representation: useSectionScale
      ? sectionInfo.representation
      : preview?.metadata.scientific?.representation ?? null,
    mode: useSectionScale ? sectionInfo.mode : preview?.metadata.scientific?.mode ?? null,
    vmin: useSectionScale ? sectionScale?.vmin ?? null : scale?.vmin ?? null,
    vmax: useSectionScale ? sectionScale?.vmax ?? null : scale?.vmax ?? null,
  };
  const colorbarStep = colorbarInputStep(colorbarContext);
  const current = colormaps.find((item) => item.name === colormap.name);
  const isCpt = current?.source === "GMT CPT" || colormap.cpt_path !== null || colormap.cpt_id !== null;
  const gradient = current?.swatch && current.swatch.length > 1
    ? `linear-gradient(90deg, ${current.swatch.join(",")})`
    : "linear-gradient(90deg, var(--panel-soft), var(--accent))";
  const missingColor = !isCpt && current === undefined && unresolvedColormaps.includes(colormap.name);
  const setColor = (patch: Partial<ProjectConfig["colormap"]>) => {
    mutateConfig((draft) => {
      Object.assign(draft.colormap, patch);
    });
  };
  const usable = colormaps.filter(
    (item) => item.source !== "GMT CPT" || item.source_path !== null && item.source_path !== undefined,
  );
  const needle = query.trim().toLocaleLowerCase();
  const visible = needle === ""
    ? usable
    : usable.filter((item) => item.name.toLocaleLowerCase().includes(needle));
  const builtin = visible.filter((item) => item.source !== "GMT CPT");
  const imported = visible.filter((item) => item.source === "GMT CPT");
  const choose = (item: ColormapDescriptor) => {
    if (item.source === "GMT CPT") {
      const id = item.cpt_id ?? item.sha256 ?? null;
      setColor({
        name: item.name,
        cpt_id: id,
        cpt_path: id !== null ? null : item.source_path ?? null,
      });
    } else {
      setColor({ name: item.name, cpt_id: null, cpt_path: null });
    }
    setOpen(false);
    setQuery("");
  };
  const formatScale = (value: number | null | undefined) => {
    if (value === null || value === undefined) return "—";
    return value.toPrecision(5).replace(/\.?0+$/, "");
  };
  const scaleUnit = scale?.units ?? preview?.metadata.scientific?.units ?? "";
  const rangeText = scale
    ? scale.vmin === null
      ? "无有效样本"
      : `${formatScale(scale.vmin)} – ${formatScale(scale.vmax)}${scaleUnit ? ` ${scaleUnit}` : ""}`
    : "等待预览";
  const cptFileName =
    colormap.cpt_path?.split(/[\\/]/).pop() ?? (colormap.cpt_id ? "工程色标库" : null);
  const missingStoredCpt = colormap.cpt_id !== null && current === undefined;
  const showRange = colormap.range_mode !== "fixed";
  const showCenter = showRange && colormap.symmetric !== false;
  const commitTicks = (value: string) => {
    const trimmed = value.trim();
    if (!trimmed) {
      setTickError(null);
      setColor({ ticks: null });
      return;
    }
    const parsed = trimmed.split(",").map((item) => Number(item.trim()));
    if (
      parsed.some((item) => !Number.isFinite(item)) ||
      parsed.some((item, index) => index > 0 && item <= parsed[index - 1])
    ) {
      setTickError("刻度必须是用逗号分隔的有限数字，并严格递增。");
      return;
    }
    setTickError(null);
    setColor({ ticks: parsed });
  };
  return (
    <div className="inspector-body inspector-color" data-testid="inspector-color">
      {!isDedicatedSectionSplit && missingColor ? (
        <div className="inline-callout inline-callout--warning" role="alert">
          当前工程使用了尚未提供的色标 <strong>{colormap.name}</strong>。请选择可用色标，或导入其原始 CPT；现有配置未被替换。
        </div>
      ) : null}
      {!isDedicatedSectionSplit && missingStoredCpt ? (
        <div className="inline-callout inline-callout--warning" role="alert">
          当前工程引用的已保存 CPT 在色标库中不可用（<code>{colormap.cpt_id?.slice(0, 12)}…</code>）。请重新导入原 CPT 或选择有效色标；不会自动替换。
        </div>
      ) : null}
      <SectionColorScaleControls colormaps={colormaps} onAddModel={onAddModel} />

      {isDedicatedSectionSplit ? (
        <p className="hint" data-testid="section-only-colorbar-note">
          当前是专用剖面视图，已隐藏地图/水平切片的色标设置；需要调整时请切到“地图”或“分屏”视图。
        </p>
      ) : null}

      {!isDedicatedSectionSplit ? (
        <>
      <section className="insp-group insp-group--first">
        <h3 className="group-title">色标方案</h3>
        <div className="cmap-picker">
          <button
            type="button"
            className="cmap-trigger"
            aria-label="选择色标"
            aria-haspopup="listbox"
            aria-expanded={open}
            onClick={() => setOpen((value) => !value)}
          >
            <span className="cmap-gradient" style={{ background: gradient }} />
            <span className="cmap-trigger__label">{isCpt ? `CPT · ${colormap.name}` : colormap.name}</span>
            <Icon name="chevronDown" size={14} />
          </button>
          {open ? (
            <div className="cmap-menu-shell">
              <input
                className="cmap-search"
                type="search"
                aria-label="搜索色标"
                placeholder="搜索色标…"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
              />
              <div className="cmap-menu" role="listbox" aria-label="色标列表">
                {builtin.length > 0 ? <p className="cmap-group-label">内置色标</p> : null}
                {builtin.map((item) => (
                  <button
                    key={item.identifier}
                    type="button"
                    role="option"
                    aria-selected={item.name === colormap.name}
                    className={`cmap-option${item.name === colormap.name ? " is-active" : ""}`}
                    onClick={() => choose(item)}
                  >
                    <span className="cmap-gradient" style={{ background: `linear-gradient(90deg, ${item.swatch.join(",")})` }} />
                    <span>{item.name}</span>
                  </button>
                ))}
                {imported.length > 0 ? <p className="cmap-group-label">已导入 CPT</p> : null}
                {imported.map((item) => (
                  <button
                    key={item.identifier}
                    type="button"
                    role="option"
                    aria-selected={item.name === colormap.name && isCpt}
                    className={`cmap-option${item.name === colormap.name && isCpt ? " is-active" : ""}`}
                    onClick={() => choose(item)}
                  >
                    <span className="cmap-gradient" style={{ background: `linear-gradient(90deg, ${item.swatch.join(",")})` }} />
                    <span>{item.name}</span>
                    <span className="cmap-option__tag" aria-hidden="true">CPT</span>
                  </button>
                ))}
                {visible.length === 0 ? <p className="hint">没有匹配的色标。</p> : null}
              </div>
            </div>
          ) : null}
        </div>
        <Switch label="反转色带" checked={colormap.reverse} onChange={(checked) => setColor({ reverse: checked })} />
      </section>

      <section className="insp-group">
        <h3 className="group-title">数值范围</h3>
        <div className="field-grid">
          <label className="field">
            <span>范围模式</span>
            <select
              aria-label="色标范围模式"
              value={colormap.range_mode}
              onChange={(event) => {
                const mode = event.target.value as ProjectConfig["colormap"]["range_mode"];
                mutateConfig((draft) => {
                  draft.colormap.range_mode = mode;
                  if (mode === "fixed") {
                    draft.colormap.range = draft.colormap.range ?? [scale?.vmin ?? 0, scale?.vmax ?? 1];
                  } else {
                    draft.colormap.range = null;
                  }
                });
              }}
            >
              <option value="auto">自动</option>
              <option value="minmax">有效值范围</option>
              <option value="percentile">百分位</option>
              <option value="fixed">手动范围</option>
            </select>
          </label>
          <label className="field">
            <span>统计范围</span>
            <select
              aria-label="色标统计域"
              value={colormap.scope}
              onChange={(event) => setColor({ scope: event.target.value as "current_slice" | "model" })}
            >
              <option value="current_slice">当前切片</option>
              <option value="model">整个模型</option>
            </select>
          </label>
        </div>
        {colormap.range_mode === "fixed" ? (
          <div className="field-grid">
            <NumberField
              label="最小值"
              value={colormap.range?.[0] ?? null}
              step={colorbarStep}
              onCommit={(value) => {
                if (value !== null) setColor({ range: [value, colormap.range?.[1] ?? value + 1] });
              }}
            />
            <NumberField
              label="最大值"
              value={colormap.range?.[1] ?? null}
              step={colorbarStep}
              onCommit={(value) => {
                if (value !== null) setColor({ range: [colormap.range?.[0] ?? value - 1, value] });
              }}
            />
          </div>
        ) : null}
        {colormap.range_mode === "percentile" ? (
          <div className="field-grid">
            <NumberField
              label="百分位下限"
              value={colormap.percentile[0]}
              min={0}
              max={100}
              onCommit={(value) => value !== null && setColor({ percentile: [value, colormap.percentile[1]] })}
            />
            <NumberField
              label="百分位上限"
              value={colormap.percentile[1]}
              min={0}
              max={100}
              onCommit={(value) => value !== null && setColor({ percentile: [colormap.percentile[0], value] })}
            />
          </div>
        ) : null}
        {showRange ? (
          <>
            <label className="field">
              <span>关于中心值对称</span>
              <select
                aria-label="对称范围"
                value={String(colormap.symmetric)}
                onChange={(event) => {
                  const value = event.target.value;
                  setColor({ symmetric: value === "auto" ? "auto" : value === "true" });
                }}
              >
                <option value="auto">自动</option>
                <option value="true">是</option>
                <option value="false">否</option>
              </select>
            </label>
            {showCenter ? (
              <NumberField
                label="中心值"
                value={colormap.center}
                step={colorbarStep}
                allowEmpty
                onCommit={(value) => setColor({ center: value })}
              />
            ) : null}
          </>
        ) : null}
        <p className="range-summary" data-testid="current-range">
          当前范围 <strong>{rangeText}</strong>
        </p>
        <p className="hint">
          箭头步长按当前变量、单位与范围自动选择；可直接输入任意合法精度。色标范围与色条刻度分别设置，不按步长取整。
        </p>
      </section>

      <section className="insp-group">
        <h3 className="group-title">色条</h3>
        <Switch
          label="显示色条"
          checked={colormap.show_colorbar}
          onChange={(checked) => setColor({ show_colorbar: checked })}
        />
        {colormap.show_colorbar ? (
          <>
            <label className="field">
              <span>位置</span>
              <select
                aria-label="色条位置"
                value={colormap.colorbar_position}
                onChange={(event) =>
                  setColor({
                    colorbar_position: event.target.value as "right" | "left" | "top" | "bottom",
                  })
                }
              >
                <option value="right">右侧（竖排）</option>
                <option value="left">左侧（竖排）</option>
                <option value="top">上方（水平）</option>
                <option value="bottom">下方（水平）</option>
              </select>
            </label>
            <TextField
              label="标签"
              value={colormap.colorbar_label ?? ""}
              placeholder="自动：变量（单位）"
              onCommit={(value) => setColor({ colorbar_label: value.trim() || null })}
            />
            <TextField
              label="色条刻度"
              value={colormap.ticks?.join(", ") ?? ""}
              placeholder="自动；例如 -4, -2, 0, 2, 4"
              onCommit={commitTicks}
            />
            {tickError ? <p className="error-text" role="alert">{tickError}</p> : null}
          </>
        ) : null}
      </section>

        </>
      ) : null}

      <section className="insp-group">
        <h3 className="group-title">自定义色标</h3>
        <input
          id="cpt-upload-input"
          className="sr-only"
          type="file"
          accept=".cpt,.CPT,text/plain"
          aria-label="导入 CPT 文件"
          onChange={async (event) => {
            const input = event.currentTarget;
            const file = input.files?.[0];
            if (!file) return;
            setCptBusy(true);
            setCptError(null);
            setCptMessage(null);
            try {
              const uploaded = await uploadFile(file);
              const imported = await importColormap({ path: uploaded.path });
              await onColormapsChanged?.();
              setColor({
                name: imported.colormap.name,
                cpt_id: imported.colormap.cpt_id ?? null,
                cpt_path:
                  imported.deduplicated && imported.duplicate_of?.kind === "builtin"
                    ? null
                    : uploaded.path,
              });
              setCptMessage(
                imported.deduplicated
                  ? imported.duplicate_of?.kind === "builtin"
                    ? `与内置色标 ${imported.duplicate_of.name} 完全相同，已自动沿用。`
                    : `与已导入 CPT ${imported.duplicate_of?.name ?? ""} 色带相同，已复用该色标。`
                  : `已导入 ${file.name}。`,
              );
            } catch (error) {
              setCptError(describeClientError(error));
            } finally {
              setCptBusy(false);
              input.value = "";
            }
          }}
        />
        <div className="cpt-upload-row">
          <label htmlFor="cpt-upload-input" className={`button button-quiet cpt-upload-button${cptBusy ? " is-busy" : ""}`}>
            {cptBusy ? "导入中…" : "导入 CPT"}
          </label>
          {cptFileName ? <span className="cpt-file" title={cptFileName}>{cptFileName}</span> : <span className="muted">未选择文件</span>}
        </div>
        {cptMessage ? <p className="inline-note" role="status">{cptMessage}</p> : null}
        {cptError ? <p className="error-text" role="alert">CPT 导入失败：{cptError}</p> : null}
      </section>

      {!isDedicatedSectionSplit ? (
      <details className="inspector-details">
        <summary>范围与数据详情</summary>
        {scale ? (
          <dl className="facts">
            <div><dt>有效 / 缺测</dt><dd>{scale.valid_values} / {scale.missing_values}</dd></div>
            <div><dt>低于范围</dt><dd>{scale.clamped_low}</dd></div>
            <div><dt>高于范围</dt><dd>{scale.clamped_high}</dd></div>
            <div><dt>对称范围</dt><dd>{symmetricLabel(scale.symmetric)}</dd></div>
          </dl>
        ) : (
          <p className="hint">当前没有可用的数值范围。</p>
        )}
      </details>
      ) : null}
    </div>
  );
}

const GEO_LAYER_TYPES = new Set(["topography", "coastline", "land", "ocean", "lake", "boundary"]);
const GEO_VECTOR_TYPES = new Set(["coastline", "land", "ocean", "lake", "boundary"]);

function vectorProviderId(layer: LayerConfig): string | null {
  if (layer.type === "coastline") return "natural_earth_coastline_10m";
  if (layer.type === "land") return "natural_earth_land_10m";
  if (layer.type === "ocean") return "natural_earth_ocean_10m";
  if (layer.type === "lake") return "natural_earth_lake_10m";
  if (layer.type === "boundary") {
    return layer.admin_level === "admin1"
      ? "natural_earth_boundary_admin1_10m"
      : "natural_earth_boundary_country_10m";
  }
  return null;
}

function formatGeoBytes(value: number): string {
  if (value < 1024 * 1024) return `${Math.round(value / 1024)} KB`;
  return `${(value / (1024 * 1024)).toFixed(1)} MB`;
}

function MapGeographyPanel() {
  const config = useWorkbench((state) => state.config);
  const project = useWorkbench((state) => state.project);
  const mutateConfig = useWorkbench((state) => state.mutateConfig);
  const selectLayer = useWorkbench((state) => state.selectLayer);
  const [jobs, setJobs] = useState<GeoDownloadJob[]>([]);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const doneSeen = useRef<Set<string>>(new Set());
  const firstPoll = useRef(true);

  useEffect(() => {
    let cancelled = false;
    let inFlight = false;
    const tick = async () => {
      if (inFlight || cancelled) return;
      inFlight = true;
      try {
        const response = await fetchGeoDownloads();
        if (cancelled) return;
        const done = response.jobs.filter((job) => job.status === "done");
        if (firstPoll.current) {
          done.forEach((job) => doneSeen.current.add(job.id));
          firstPoll.current = false;
        } else {
          const fresh = done.filter((job) => !doneSeen.current.has(job.id));
          fresh.forEach((job) => doneSeen.current.add(job.id));
          if (fresh.length > 0) {
            const state = useWorkbench.getState();
            if (state.dirty) await state.applyNow();
            else await state.load();
          }
        }
        if (!cancelled) setJobs(response.jobs);
      } catch {
        // Geographic downloads never block editing; a later poll retries the status call.
      } finally {
        inFlight = false;
      }
    };
    void tick();
    const timer = window.setInterval(() => void tick(), 1000);
    return () => {
      cancelled = true;
      window.clearInterval(timer);
    };
  }, []);

  if (config === null || project === null) return null;
  const geographic = project.resources.geographic.layers;
  const resourceById = new Map(geographic.map((item) => [item.id, item]));
  const geoLayers = config.layers.filter((layer) => GEO_LAYER_TYPES.has(layer.type));
  const patch = (layerId: string, change: Partial<LayerConfig>) => {
    mutateConfig((draft) => {
      const target = draft.layers.find((layer) => layer.id === layerId);
      if (target !== undefined) Object.assign(target, change);
    });
  };
  const start = async (providerId: string, bounds: [number, number, number, number] | null) => {
    setDownloadError(null);
    try {
      const response = await startGeoDownload(providerId, bounds);
      setJobs((previous) => [
        ...previous.filter((job) => !response.jobs.some((next) => next.id === job.id)),
        ...response.jobs,
      ]);
    } catch (error) {
      setDownloadError(describeClientError(error));
    }
  };
  const latestJob = (providerId: string) =>
    [...jobs].reverse().find((job) => job.provider_id === providerId) ?? null;
  const bounds: [number, number, number, number] = [config.map.region[0], config.map.region[1], config.map.region[2], config.map.region[3]];

  return (
    <SectionBlock
      title="地理图层"
      hint="1:50m Natural Earth 基础地图随安装包内置，断网即可用；1:10m 与 ETOPO 按需下载到跨项目缓存。"
    >
      <div data-testid="map-geography" className="geo-map-panel">
        {geoLayers.length === 0 ? <p className="hint">当前没有地理图层。可在左侧“添加图层”重新加入。</p> : null}
        {geoLayers.map((layer) => {
          const resource = resourceById.get(layer.id);
          const isVector = GEO_VECTOR_TYPES.has(layer.type);
          const boundaryDefaults = boundaryStyleDefaults(layer.admin_level === "admin1" ? "admin1" : "country");
          const lineDefault = layer.type === "lake"
            ? GEO_STYLE_DEFAULTS.lake
            : layer.type === "coastline" ? GEO_STYLE_DEFAULTS.coastline : boundaryDefaults;
          const colorValue = String(layer.type === "topography"
            ? layer.colormap ?? GEO_STYLE_DEFAULTS.topography.colormap
            : layer.color ?? layerColorDefault(layer));
          const providerId = layer.type === "topography"
            ? layer.provider || "etopo_2022_surface_60s"
            : layer.resolution === "10m" ? vectorProviderId(layer) : null;
          const job = providerId === null ? null : latestJob(providerId);
          const active = job !== null && ["queued", "downloading", "validating"].includes(job.status);
          const percentage = job?.bytes_total ? Math.min(100, Math.round((job.bytes_received / job.bytes_total) * 100)) : null;
          return (
            <div className="geo-map-card" key={layer.id} data-testid={`geo-layer-${layer.id}`}>
              <div className="geo-map-head">
                <label className="geo-map-title">
                  <input
                    type="checkbox"
                    aria-label={`${layer.id} 地理图层可见`}
                    checked={layer.visible}
                    onChange={(event) => patch(layer.id, { visible: event.target.checked })}
                  />
                  <strong>{layer.name || layerTypeLabel(layer.type)}</strong>
                </label>
                <button type="button" className="link-button" onClick={() => selectLayer(layer.id)}>编辑</button>
              </div>
              <div className="field-grid two">
                <label className="field">
                  <span>数据来源</span>
                  <select
                    aria-label={`${layer.id} 数据来源`}
                    value={layer.source ?? "auto"}
                    onChange={(event) => patch(layer.id, { source: event.target.value })}
                  >
                    <option value="auto">自动（内置优先）</option>
                    {isVector ? <option value="builtin">仅内置 1:50m</option> : null}
                    <option value="cache">仅缓存（Downloaded）</option>
                    <option value="file">本地文件（Custom）</option>
                  </select>
                </label>
                {isVector ? (
                  <label className="field">
                    <span>分辨率</span>
                    <select
                      aria-label={`${layer.id} 分辨率`}
                      value={layer.resolution ?? "50m"}
                      onChange={(event) => patch(layer.id, { resolution: event.target.value })}
                    >
                      <option value="50m">1:50m · 内置</option>
                      <option value="10m">1:10m · 按需下载</option>
                    </select>
                  </label>
                ) : (
                  <label className="field">
                    <span>地形数据源</span>
                    <select
                      aria-label={`${layer.id} 地形数据源`}
                      value={layer.provider ?? ""}
                      onChange={(event) => patch(layer.id, { provider: event.target.value || null })}
                    >
                      <option value="">ETOPO 2022 · 60″（推荐）</option>
                      <option value="etopo_2022_surface_60s">ETOPO 2022 · 60″</option>
                      <option value="etopo_2022_surface_15s">ETOPO 2022 · 15″</option>
                    </select>
                  </label>
                )}
              </div>
              {layer.type === "boundary" ? (
                <div className="field-grid two">
                  <label className="field">
                    <span>行政层级</span>
                    <select
                      aria-label={`${layer.id} 行政层级`}
                      value={layer.admin_level === "admin1" ? "admin1" : "country"}
                      onChange={(event) => patch(layer.id, boundaryStyleOnAdminLevelChange(layer, event.target.value === "admin1" ? "admin1" : "country"))}
                    >
                      <option value="country">国界</option>
                      <option value="admin1">一级行政区划</option>
                    </select>
                  </label>
                </div>
              ) : null}
              <div className="field-grid two">
                <label className="field">
                  <span>{layer.type === "topography" ? "地形色带" : layer.type === "lake" ? "填充颜色" : "颜色"}</span>
                  <input
                    aria-label={`${layer.id} ${layer.type === "topography" ? "地形色带" : "颜色"}`}
                    type="text"
                    value={colorValue}
                    onChange={(event) => patch(
                      layer.id,
                      layer.type === "topography"
                        ? { colormap: event.target.value }
                        : { color: event.target.value },
                    )}
                  />
                </label>
                {layer.type === "coastline" || layer.type === "boundary" ? (
                  <label className="field">
                    <span>线宽 pt</span>
                    <input
                      aria-label={`${layer.id} 线宽`}
                      type="number"
                      min={0.05}
                      max={10}
                      step={0.05}
                      value={layer.linewidth ?? lineDefault.linewidth}
                      onChange={(event) => patch(layer.id, { linewidth: Number(event.target.value) })}
                    />
                  </label>
                ) : null}
              </div>
              {layer.type === "lake" ? (
                <>
                  <div className="field-grid two">
                    <label className="field">
                      <span>湖岸线颜色</span>
                      <input
                        aria-label={`${layer.id} 湖岸线颜色`}
                        type="text"
                        value={String(layer.edgecolor ?? GEO_STYLE_DEFAULTS.lake.edgecolor)}
                        onChange={(event) => patch(layer.id, { edgecolor: event.target.value })}
                      />
                    </label>
                    <label className="field">
                      <span>湖岸线宽 pt</span>
                      <input
                        aria-label={`${layer.id} 湖岸线宽`}
                        type="number"
                        min={0.05}
                        max={10}
                        step={0.05}
                        value={layer.linewidth ?? GEO_STYLE_DEFAULTS.lake.linewidth}
                        onChange={(event) => patch(layer.id, { linewidth: Number(event.target.value) })}
                      />
                    </label>
                  </div>
                </>
              ) : null}
              {layer.type === "coastline" || layer.type === "boundary" || layer.type === "lake" ? (
                <label className="field">
                  <span>{layer.type === "lake" ? "湖岸线型" : "线型"}</span>
                  <select
                    aria-label={`${layer.id} ${layer.type === "lake" ? "湖岸线型" : "线型"}`}
                    value={layer.linestyle ?? (layer.type === "boundary" ? boundaryDefaults.linestyle : "solid")}
                    onChange={(event) => patch(layer.id, { linestyle: event.target.value as GeoLineStyle })}
                  >
                    <option value="solid">实线</option><option value="dashed">虚线</option><option value="dotted">点线</option>
                  </select>
                </label>
              ) : null}
              <div className="geo-map-foot">
                <span className={`layer-state${resource?.status === "available" ? " is-ok" : ""}`}>
                  {resource?.category === "builtin" ? "内置 1:50m" : resource?.category === "downloaded" ? "已验证缓存" : resource?.category === "custom" ? "本地文件" : layerStatusLabel(resource?.status)}
                </span>
                {providerId !== null ? (
                  <button type="button" className="button button-small" disabled={active} onClick={() => void start(providerId, layer.type === "topography" ? bounds : null)}>
                    {active ? "获取中…" : layer.type === "topography" ? "获取当前区域地形" : "下载 1:10m"}
                  </button>
                ) : null}
              </div>
              {job?.status === "error" ? (
                <div className="geo-download-message">
                  <p className="error-text" role="alert">下载失败：{job.error_message ?? job.error_code}。基础地图仍可用。</p>
                  {job.retryable ? <button type="button" className="link-button" onClick={() => void start(job.provider_id, job.bounds)}>重试</button> : null}
                </div>
              ) : null}
              {active ? (
                <p className="hint geo-progress" role="status">
                  下载中 {formatGeoBytes(job!.bytes_received)}{job!.bytes_total ? ` / ${formatGeoBytes(job!.bytes_total)} · ${percentage}%` : ""}
                </p>
              ) : null}
            </div>
          );
        })}
        {downloadError ? <p className="error-text" role="alert">{downloadError}</p> : null}
        <details className="inspector-details">
          <summary>资源来源与许可</summary>
          {geographic.filter((item) => item.attribution).map((item) => (
            <p className="hint" key={item.id}>
              {item.id} · {item.category === "builtin" ? "Natural Earth 1:50m · 内置" : item.category === "downloaded" ? "已缓存" : "自定义"} · {item.attribution}
              {item.resolution ? ` · ${item.resolution}` : ""}
            </p>
          ))}
        </details>
      </div>
    </SectionBlock>
  );
}

function MapPanel() {
  const config = useWorkbench((state) => state.config);
  const mutateConfig = useWorkbench((state) => state.mutateConfig);
  if (config === null) {
    return null;
  }
  const map = config.map;
  const section = config.section;
  const setRegion = (index: number, value: number | null) => {
    if (value === null) {
      return;
    }
    mutateConfig((draft) => {
      draft.map.region[index] = value;
    });
  };
  return (
    <div className="inspector-body" data-testid="inspector-map">
      <SectionBlock title="区域与投影" hint="区域顺序：西、东、南、北；投影锁定真实纵横比。">
        <div className="field-grid two">
          <NumberField label="西经度" value={map.region[0]} onCommit={(value) => setRegion(0, value)} />
          <NumberField label="东经度" value={map.region[1]} onCommit={(value) => setRegion(1, value)} />
          <NumberField label="南纬度" value={map.region[2]} onCommit={(value) => setRegion(2, value)} />
          <NumberField label="北纬度" value={map.region[3]} onCommit={(value) => setRegion(3, value)} />
        </div>
        <div className="field-grid">
          <label className="field">
            <span>投影</span>
            <select
              aria-label="地图投影"
              value={map.projection}
              onChange={(event) => {
                mutateConfig((draft) => {
                  draft.map.projection = event.target.value as ProjectConfig["map"]["projection"];
                });
              }}
            >
              <option value="mercator">Mercator · EPSG:3395</option>
              <option value="plate_carree">Plate Carrée</option>
              <option value="lambert_conformal">Lambert Conformal</option>
              <option value="orthographic">Orthographic</option>
            </select>
          </label>
          {map.projection === "lambert_conformal" ? (
            <>
              <NumberField
                label="标准纬线 1"
                value={map.standard_parallels?.[0] ?? null}
                onCommit={(value) =>
                  value !== null &&
                  mutateConfig((draft) => {
                    draft.map.standard_parallels = [value, map.standard_parallels?.[1] ?? value + 1];
                  })
                }
              />
              <NumberField
                label="标准纬线 2"
                value={map.standard_parallels?.[1] ?? null}
                onCommit={(value) =>
                  value !== null &&
                  mutateConfig((draft) => {
                    draft.map.standard_parallels = [map.standard_parallels?.[0] ?? value - 1, value];
                  })
                }
              />
            </>
          ) : null}
          {map.projection === "lambert_conformal" || map.projection === "orthographic" ? (
            <>
              <NumberField
                label="中央经度"
                value={map.central_longitude}
                allowEmpty
                onCommit={(value) =>
                  mutateConfig((draft) => {
                    draft.map.central_longitude = value;
                  })
                }
              />
              <NumberField
                label="中央纬度"
                value={map.central_latitude}
                allowEmpty
                onCommit={(value) =>
                  mutateConfig((draft) => {
                    draft.map.central_latitude = value;
                  })
                }
              />
            </>
          ) : null}
        </div>
      </SectionBlock>
      <MapGeographyPanel />
      <SectionBlock title="剖面端点" hint="A → A′ 的顺序决定距离轴方向；可在画布上方用“选 A / 选 A′”交互设置。">
        {section === null ? (
          <p className="hint">当前没有 [section]。在画布上方选 Section/Split，或用“选 A”按钮创建。</p>
        ) : (
          <>
            <div className="field-grid two">
              <NumberField
                label="A 经度"
                value={section.start[0]}
                onCommit={(value) =>
                  value !== null &&
                  mutateConfig((draft) => {
                    if (draft.section !== null) draft.section.start[0] = value;
                  })
                }
              />
              <NumberField
                label="A 纬度"
                value={section.start[1]}
                onCommit={(value) =>
                  value !== null &&
                  mutateConfig((draft) => {
                    if (draft.section !== null) draft.section.start[1] = value;
                  })
                }
              />
              <NumberField
                label="A′ 经度"
                value={section.end[0]}
                onCommit={(value) =>
                  value !== null &&
                  mutateConfig((draft) => {
                    if (draft.section !== null) draft.section.end[0] = value;
                  })
                }
              />
              <NumberField
                label="A′ 纬度"
                value={section.end[1]}
                onCommit={(value) =>
                  value !== null &&
                  mutateConfig((draft) => {
                    if (draft.section !== null) draft.section.end[1] = value;
                  })
                }
              />
            </div>
            <div className="field-grid">
              <NumberField
                label="深度范围下限"
                value={section.depth_range?.[0] ?? null}
                allowEmpty
                onCommit={(value) =>
                  mutateConfig((draft) => {
                    if (draft.section === null) return;
                    if (value === null) draft.section.depth_range = null;
                    else draft.section.depth_range = [value, draft.section.depth_range?.[1] ?? value + 1];
                  })
                }
              />
              <NumberField
                label="深度范围上限"
                value={section.depth_range?.[1] ?? null}
                allowEmpty
                onCommit={(value) =>
                  mutateConfig((draft) => {
                    if (draft.section === null) return;
                    draft.section.depth_range = value === null ? null : [draft.section.depth_range?.[0] ?? value - 1, value];
                  })
                }
              />
              <NumberField
                label="采样数"
                value={section.samples}
                min={2}
                max={10001}
                step={1}
                onCommit={(value) => value !== null && mutateConfig((draft) => {
                  if (draft.section !== null) draft.section.samples = Math.round(value);
                })}
              />
            </div>
          </>
        )}
      </SectionBlock>
    </div>
  );
}

function defaultReference(): ReferenceConfig {
  return {
    method: "horizontal_mean",
    region: "auto",
    weighting: "area_weighted",
    stations: null,
    value: null,
    values: null,
    path: null,
    variable: null,
    units: null,
    level_units: null,
  };
}

function DataPanel() {
  const config = useWorkbench((state) => state.config);
  const preview = useWorkbench((state) => state.preview);
  const project = useWorkbench((state) => state.project);
  const mutateConfig = useWorkbench((state) => state.mutateConfig);
  if (config === null) {
    return null;
  }
  const modelConfig = config.models.find((model) => model.id === config.view.model);
  const stationLayers = config.layers.filter((layer) => layer.type === "station");
  const reference =
    modelConfig?.variables[config.view.parameter ?? ""]?.reference ??
    modelConfig?.reference ??
    null;
  const summary = preview?.metadata.scientific ?? null;
  const modelName = project?.models.find((model) => model.id === summary?.model_id)?.name ?? summary?.model_id ?? "未选择模型";
  const setRef = (change: Partial<ReferenceConfig>) => {
    mutateConfig((draft) => {
      const target = draft.models.find((model) => model.id === draft.view.model);
      if (target === undefined) return;
      const current = target.reference ?? defaultReference();
      target.reference = { ...current, ...change };
    });
  };
  const changeInterpSpacing = (value: string) => {
    const trimmed = value.trim();
    mutateConfig((draft) => {
      if (trimmed === "auto") {
        draft.interpolation.spacing = "auto";
        return;
      }
      const parsed = Number(trimmed);
      if (Number.isFinite(parsed) && parsed > 0) {
        draft.interpolation.spacing = parsed;
      }
    });
  };
  return (
    <div className="inspector-body" data-testid="inspector-data">
      <section className="insp-section insp-group--first">
        <h3 className="group-title">当前数据</h3>
        {summary ? (
          <dl className="facts compact">
            <div><dt>模型 / 变量</dt><dd>{modelName} / {summary.variable}</dd></div>
            <div>
              <dt>层级</dt>
              <dd>
                {summary.level === null
                  ? "二维模型 · 无层级"
                  : `${summary.level_axis === "depth" ? "深度" : "周期"} ${summary.level} ${summary.level_axis === "depth" ? "km" : "s"}${summary.level_interpolated ? " · 插值层" : " · 原生层"}`}
              </dd>
            </div>
            <div><dt>表示</dt><dd>{representationLabel(summary.representation)} · {modeLabel(summary.mode)}</dd></div>
            <div><dt>显示掩膜</dt><dd>{maskMethodLabel(summary.mask_method_used)}</dd></div>
          </dl>
        ) : <p className="hint">当前没有选中模型变量。</p>}
      </section>
      <section className="insp-section">
        <h3 className="group-title">插值与显示</h3>
        <div className="field-grid">
          <label className="field">
            <span>插值方法</span>
            <select
              aria-label="插值方法"
              value={config.interpolation.method}
              onChange={(event) => {
                const method = event.target.value as ProjectConfig["interpolation"]["method"];
                mutateConfig((draft) => {
                  draft.interpolation.method = method;
                });
              }}
            >
              <option value="linear">线性</option>
              <option value="nearest">最近邻</option>
              <option value="none">不插值</option>
            </select>
          </label>
          <TextField
            label="显示采样间距"
            value={String(config.interpolation.spacing)}
            placeholder="自动，或度数"
            onCommit={changeInterpSpacing}
          />
          <label className="field">
            <span>显示掩膜</span>
            <select
              aria-label="显示掩膜方法"
              value={config.mask.method}
              onChange={(event) => {
                const method = event.target.value as ProjectConfig["mask"]["method"];
                mutateConfig((draft) => {
                  draft.mask.method = method;
                });
              }}
            >
              <option value="auto">自动</option>
              <option value="full">全区域</option>
              <option value="valid_mask">有效掩膜</option>
              <option value="station_hull">台站凸包</option>
            </select>
          </label>
          <label className="field">
            <span>掩膜台站集合</span>
            <select
              aria-label="掩膜台站集合"
              value={config.mask.stations ?? ""}
              onChange={(event) => {
                const value = event.target.value || null;
                mutateConfig((draft) => {
                  draft.mask.stations = value;
                });
              }}
            >
              <option value="">（无）</option>
              {stationLayers.map((layer) => (
                <option key={layer.id} value={layer.id}>{layer.id}</option>
              ))}
            </select>
          </label>
        </div>
      </section>
      <section className="insp-section">
        <h3 className="group-title">参考速度</h3>
        <p className="hint">参考只基于原始模型和指定区域；缩放、色标与显示掩膜不会改变它。</p>
        {reference === null ? (
          <button
            type="button"
            className="button button-quiet"
            onClick={() => {
              mutateConfig((draft) => {
                const target = draft.models.find((model) => model.id === draft.view.model);
                if (target !== undefined) {
                  target.reference = defaultReference();
                }
              });
            }}
          >
            添加参考规则
          </button>
        ) : (
          <>
            <div className="field-grid">
              <label className="field">
                <span>参考方法</span>
                <select
                  aria-label="参考方法"
                  value={reference.method}
                  onChange={(event) => {
                    const method = event.target.value as ReferenceConfig["method"];
                    setRef(method === "horizontal_mean" ? { method, value: null, values: null, path: null, variable: null, units: null, level_units: null } : { method, value: reference.value ?? 0, values: null });
                  }}
                >
                  <option value="horizontal_mean">水平平均</option>
                  <option value="explicit">显式参考</option>
                </select>
              </label>
              {reference.method === "horizontal_mean" ? (
                <>
                  <label className="field">
                    <span>参考区域</span>
                    <select
                      aria-label="参考区域"
                      value={reference.region}
                      onChange={(event) => setRef({ region: event.target.value as ReferenceConfig["region"] })}
                    >
                      <option value="auto">自动选择</option>
                      <option value="model">模型全域</option>
                      <option value="valid_mask">有效掩膜</option>
                      <option value="station_hull">台站凸包</option>
                      <option value="map_region">地图范围</option>
                    </select>
                  </label>
                  <label className="field">
                    <span>加权</span>
                    <select
                      aria-label="参考加权"
                      value={reference.weighting}
                      onChange={(event) => setRef({ weighting: event.target.value as ReferenceConfig["weighting"] })}
                    >
                      <option value="area_weighted">面积加权</option>
                      <option value="arithmetic">算术平均</option>
                    </select>
                  </label>
                  <label className="field">
                    <span>参考台站集合</span>
                    <select
                      aria-label="参考台站集合"
                      value={reference.stations ?? ""}
                      onChange={(event) => setRef({ stations: event.target.value || null })}
                    >
                      <option value="">（无）</option>
                      {stationLayers.map((layer) => (
                        <option key={layer.id} value={layer.id}>{layer.id}</option>
                      ))}
                    </select>
                  </label>
                </>
              ) : (
                <>
                  <NumberField
                    label="显式参考值（标量）"
                    value={reference.value}
                    allowEmpty
                    onCommit={(value) => setRef({ value, values: null })}
                  />
                  <p className="hint">层级值或文件来源可在 TOML 中配置。</p>
                </>
              )}
              <button
                type="button"
                className="link-button"
                onClick={() => {
                  mutateConfig((draft) => {
                    const target = draft.models.find((model) => model.id === draft.view.model);
                    if (target !== undefined) {
                      target.reference = null;
                    }
                  });
                }}
              >
                移除参考规则
              </button>
            </div>
          </>
        )}
        {summary?.reference ? (
          <details className="inspector-details">
            <summary>当前参考计算摘要</summary>
            <p className="hint">
              {referenceMethodLabel(summary.reference.method)} · {referenceRegionLabel(summary.reference.region_used)} · {weightingLabel(summary.reference.weighting)} · {summary.reference.units}
            </p>
            <p className="hint">
              Vref：{summary.reference.values.map((value) => value.toPrecision(6)).join(" / ")}
              {summary.reference.station_ids.length > 0 ? ` · 台站 ${summary.reference.station_ids.join(", ")}` : ""}
            </p>
            {summary.reference.notes.length > 0 ? <p className="hint">{summary.reference.notes.join("；")}</p> : null}
          </details>
        ) : null}
      </section>
    </div>
  );
}

function StylePanel() {
  const config = useWorkbench((state) => state.config);
  const preview = useWorkbench((state) => state.preview);
  const mutateConfig = useWorkbench((state) => state.mutateConfig);
  if (config === null) {
    return null;
  }
  const style = config.style;
  const widthUnit = config.layout.width_unit;
  const widthValue = widthUnit === "cm" ? config.layout.width_cm : config.layout.width_cm / 2.54;
  const image = preview?.metadata.image;
  const heightCm = image ? (image.height_px / image.dpi) * 2.54 : null;
  const resolvedFont = preview?.metadata.font;
  const setStyleNumber = (
    key: Exclude<keyof ProjectConfig["style"], "font_family" | "background" | "show_minor_ticks">,
    value: number | null,
  ) => {
    if (value !== null) mutateConfig((draft) => { draft.style[key] = value; });
  };
  const sizeField = (
    label: string,
    key: Exclude<keyof ProjectConfig["style"], "font_family" | "background" | "show_minor_ticks">,
    min: number,
    max: number,
    step = 0.5,
  ) => (
    <NumberField
      label={label}
      value={style[key] as number}
      min={min}
      max={max}
      step={step}
      onCommit={(value) => setStyleNumber(key, value)}
    />
  );
  const lineField = (
    label: string,
    key: Exclude<keyof ProjectConfig["style"], "font_family" | "background" | "show_minor_ticks">,
    min: number,
    max: number,
    step = 0.05,
  ) => (
    <NumberField
      label={label}
      value={style[key] as number}
      min={min}
      max={max}
      step={step}
      onCommit={(value) => setStyleNumber(key, value)}
    />
  );
  return (
    <div className="inspector-body" data-testid="inspector-style">
      <SectionBlock
        title="Publication Style"
        hint="默认采用常见 AGU 期刊图件的字号与线宽体系（非期刊强制规范）。字号单位 pt 指最终物理图件；预览 DPI 只改变像素分辨率。"
      >
        <div className="field-grid">
          <TextField
            label="字体族"
            value={style.font_family}
            onCommit={(value) => mutateConfig((draft) => { draft.style.font_family = value.trim() || "Helvetica"; })}
          />
          <div className="field publication-font-state">
            <span>实际使用字体</span>
            <span className="font-state-value" data-testid="resolved-font">
              {resolvedFont ? resolvedFont.resolved : "等待预览"}
            </span>
            {resolvedFont?.substituted ? (
              <span className="hint">未找到 {resolvedFont.requested}，按 Helvetica → Arial → Liberation Sans → DejaVu Sans 替代。</span>
            ) : null}
          </div>
        </div>
        <div className="field-grid field-grid--three">
          {sizeField("基础字号", "font_size", 6, 24)}
          {sizeField("坐标轴标签字号", "axis_label_size", 6, 24)}
          {sizeField("坐标刻度字号", "tick_label_size", 5, 24)}
          {sizeField("色条标签字号", "colorbar_label_size", 6, 24)}
          {sizeField("色条刻度字号", "colorbar_tick_size", 5, 24)}
          {sizeField("地理注记字号", "annotation_size", 5, 24)}
          {sizeField("图内标题字号", "title_size", 6, 30)}
        </div>
      </SectionBlock>
      <SectionBlock title="图框、刻度与网格">
        <div className="field-grid field-grid--three">
          {lineField("坐标轴线宽", "axis_line_width", 0.2, 3)}
          {lineField("主刻度线宽", "major_tick_width", 0.1, 2)}
          {lineField("次刻度线宽", "minor_tick_width", 0.1, 1.5)}
          {lineField("主刻度长度", "major_tick_length", 0.5, 10)}
          {lineField("次刻度长度", "minor_tick_length", 0, 8)}
          {lineField("网格线宽", "grid_line_width", 0, 2)}
          {lineField("网格不透明度", "grid_alpha", 0, 1)}
          {lineField("刻度标签间距", "tick_label_pad", 0, 20, 0.5)}
          {lineField("轴标签间距", "axis_label_pad", 0, 30, 0.5)}
          <NumberField
            label="每轴主刻度数"
            value={style.tick_target}
            min={3}
            max={10}
            step={1}
            onCommit={(value) => value !== null && mutateConfig((draft) => { draft.style.tick_target = Math.round(value); })}
          />
        </div>
        <Switch
          label="显示次刻度"
          checked={style.show_minor_ticks}
          onChange={(checked) => mutateConfig((draft) => { draft.style.show_minor_ticks = checked; })}
        />
      </SectionBlock>
      <details className="inspector-details">
        <summary>色条、标题与剖面细线</summary>
        <div className="field-grid field-grid--three">
          {lineField("色条外框线宽", "colorbar_outline_width", 0, 2)}
          {lineField("色条宽度（cm）", "colorbar_width_cm", 0.1, 2, 0.01)}
          {lineField("色条长度比例", "colorbar_length_ratio", 0.2, 1, 0.01)}
          {lineField("色条间距（cm）", "colorbar_gap_cm", 0, 2, 0.01)}
          {lineField("色条标签间距", "colorbar_label_pad", 0, 30, 0.5)}
          {lineField("标题间距", "title_pad", 0, 30, 0.5)}
          {lineField("剖面路径线宽", "section_line_width", 0.3, 5)}
          {lineField("剖面端点大小", "section_marker_size", 4, 100, 1)}
        </div>
      </details>
      <SectionBlock
        title="图件物理尺寸"
        hint="宽度按物理单位存储，高度由投影或剖面本身的比例自动推导；不会随网页缩放变化。"
      >
        <div className="field-grid">
          <label className="field">
            <span>宽度单位</span>
            <select
              aria-label="图件宽度单位"
              value={widthUnit}
              onChange={(event) => mutateConfig((draft) => {
                draft.layout.width_unit = event.target.value === "inch" ? "inch" : "cm";
              })}
            >
              <option value="cm">cm</option>
              <option value="inch">inch</option>
            </select>
          </label>
          <NumberField
            label={`图件宽度（${widthUnit === "cm" ? "cm" : "inch"}）`}
            value={widthValue}
            min={widthUnit === "cm" ? 8 : 8 / 2.54}
            max={widthUnit === "cm" ? 45 : 45 / 2.54}
            step={widthUnit === "cm" ? 0.5 : 0.1}
            onCommit={(value) => {
              if (value === null) return;
              const widthCm = widthUnit === "cm" ? value : value * 2.54;
              mutateConfig((draft) => { draft.layout.width_cm = widthCm; });
            }}
          />
        </div>
        <p className="hint" data-testid="figure-size">
          当前画布：{config.layout.width_cm.toFixed(1)} × {heightCm === null ? "—" : heightCm.toFixed(1)} cm
          {image ? `（${image.width_px} × ${image.height_px} px @ ${image.dpi} DPI 预览）` : ""}
        </p>
        <div className="field-grid">
          <TextField
            label="图件背景"
            value={style.background}
            onCommit={(value) => mutateConfig((draft) => { draft.style.background = value.trim() || "white"; })}
          />
        </div>
      </SectionBlock>
      <SectionBlock title="剖面纵横比">
        {config.section ? (
          <div className="field-grid">
            <TextField
              label="剖面纵横比"
              value={String(config.section.aspect)}
              onCommit={(value) => {
                const trimmed = value.trim();
                mutateConfig((draft) => {
                  if (draft.section === null) return;
                  if (trimmed === "auto") {
                    draft.section.aspect = "auto";
                    return;
                  }
                  const parsed = Number(trimmed);
                  if (Number.isFinite(parsed) && parsed > 0) draft.section.aspect = parsed;
                });
              }}
            />
          </div>
        ) : <p className="hint">当前项目没有剖面配置。</p>}
      </SectionBlock>
    </div>
  );
}

function ExportPanel() {
  const config = useWorkbench((state) => state.config);
  const viewType = useWorkbench((state) => state.project?.view.type ?? "map");
  const exportResult = useWorkbench((state) => state.exportResult);
  const exportError = useWorkbench((state) => state.exportError);
  const exportCurrent = useWorkbench((state) => state.exportCurrent);
  const mutateConfig = useWorkbench((state) => state.mutateConfig);
  const [target, setTarget] = useState<"map" | "section">(viewType === "section" ? "section" : "map");
  if (config === null) {
    return null;
  }
  return (
    <div className="inspector-body" data-testid="inspector-export">
      <SectionBlock title="导出科研图件" hint="导出与当前预览共用同一绘图引擎与 Publication Style；优先推荐 PDF（矢量、嵌入字体）。PNG 默认 300 DPI，高质量可用 600 DPI 或自定义。">
        <div className="field-grid">
          <label className="field">
            <span>导出目标</span>
            <select aria-label="导出目标" value={target} onChange={(event) => setTarget(event.target.value as "map" | "section")}>
              <option value="map">地图</option>
              <option value="section">剖面</option>
            </select>
          </label>
          <label className="field">
            <span>导出格式</span>
            <select
              aria-label="导出格式"
              value={config.export.format}
              onChange={(event) => mutateConfig((draft) => { draft.export.format = event.target.value as ProjectConfig["export"]["format"]; })}
            >
              <option value="pdf">PDF</option>
              <option value="png">PNG</option>
              <option value="svg">SVG</option>
            </select>
          </label>
          <NumberField
            label="导出 DPI"
            value={config.export.dpi}
            min={72}
            max={1200}
            step={1}
            onCommit={(value) => value !== null && mutateConfig((draft) => { draft.export.dpi = Math.round(value); })}
          />
          <TextField
            label="导出目录"
            value={config.export.directory}
            onCommit={(value) => mutateConfig((draft) => { draft.export.directory = value.trim() || "figures"; })}
          />
        </div>
        <div className="dpi-presets" aria-label="位图 DPI 预设">
          <span className="hint">位图分辨率</span>
          {[300, 600].map((dpi) => (
            <button
              key={dpi}
              type="button"
              className={`button button-small${config.export.dpi === dpi ? " is-selected" : ""}`}
              aria-pressed={config.export.dpi === dpi}
              onClick={() => mutateConfig((draft) => { draft.export.dpi = dpi; })}
            >
              {dpi} DPI{dpi === 600 ? " · 高质量" : " · 默认"}
            </button>
          ))}
        </div>
        <button
          type="button"
          className="button"
          disabled={config.view.model === null && target === "section"}
          onClick={() => void exportCurrent(target)}
        >
          导出 {target === "map" ? "地图" : "剖面"}（{config.export.format.toUpperCase()}）
        </button>
        {exportError ? <p className="error-text" role="alert">{exportError}</p> : null}
        {exportResult ? (
          <div className="export-result" data-testid="export-result">
            <p className="hint">已写入 {exportResult.relative_path} · {exportResult.bytes} B · {exportResult.dpi} DPI</p>
            <a href={exportResult.download_url} download={exportResult.filename}>下载 {exportResult.filename}</a>
          </div>
        ) : null}
      </SectionBlock>
    </div>
  );
}

export function Inspector({
  colormaps,
  unresolvedColormaps,
  onCollapse,
  onColormapsChanged,
  onAddModel,
}: InspectorProps) {
  const tab = useWorkbench((state) => state.inspectorTab);
  const setInspectorTab = useWorkbench((state) => state.setInspectorTab);
  const summary = useWorkbench((state) => state.preview?.metadata.scientific ?? null);
  const config = useWorkbench((state) => state.config);
  const activeModelName =
    config?.models.find((model) => model.id === summary?.model_id)?.name ?? summary?.model_id;
  const context = summary === null ? "未选择模型" : `${activeModelName} / ${summary.variable}`;
  return (
    <div className="inspector">
      <div className="inspector-top">
        <div className="inspector-head">
          <div className="inspector-head__title">
            <span className="eyebrow">属性</span>
            <span className="inspector-context" title={context}>{context}</span>
          </div>
          <button
            type="button"
            className="icon-button sidebar-collapse"
            aria-label="折叠属性面板"
            title="折叠属性面板"
            onClick={onCollapse}
          >
            <Icon name="panelRight" size={15} />
          </button>
        </div>
        <div className="tabs" role="tablist" aria-label="属性分类">
          {TABS.map((item) => (
            <button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={tab === item.id}
              className={`tab${tab === item.id ? " is-active" : ""}`}
              onClick={() => setInspectorTab(item.id)}
            >
              {item.label}
            </button>
          ))}
        </div>
      </div>
      <div className="inspector-scroll">
        <LayerProperties />
        {tab === "color" ? (
          <ColorPanel
            colormaps={colormaps}
            unresolvedColormaps={unresolvedColormaps}
            onColormapsChanged={onColormapsChanged}
            onAddModel={onAddModel}
          />
        ) : null}
        {tab === "map" ? <MapPanel /> : null}
        {tab === "data" ? <DataPanel /> : null}
        {tab === "style" ? <StylePanel /> : null}
        {tab === "export" ? <ExportPanel /> : null}
      </div>
    </div>
  );
}
