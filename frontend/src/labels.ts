import type { ModelSummary } from "./types";

/** Human-facing labels derived from data structure, never from model names/methods. */
export function modelKindLabel(model: Pick<ModelSummary, "level_axis">): string {
  if (model.level_axis === "depth") return "深度模型";
  if (model.level_axis === "period") return "周期模型";
  return "二维模型";
}

export function modelKindDescription(model: Pick<ModelSummary, "level_axis">): string {
  if (model.level_axis === "depth") return "可切水平层、可做垂直剖面";
  if (model.level_axis === "period") return "可切周期层，仅支持地图";
  return "仅有经纬度，显示二维地图";
}

export function modelLevelSummary(
  model: Pick<ModelSummary, "level_axis" | "levels">,
): string {
  if (model.level_axis === null) return modelKindLabel(model);
  const count = model.levels?.length ?? 0;
  return `${modelKindLabel(model)} · ${count} 层`;
}

export function modelTopologyLabel(topology: string): string {
  return (
    { regular_grid: "规则网格", rectilinear_grid: "直角网格", scattered: "散点" }[topology] ??
    "网格"
  );
}

export function representationLabel(value: string | null | undefined): string {
  if (value === "absolute") return "绝对值";
  if (value === "relative") return "相对异常";
  if (value === "unknown") return "未知标量";
  return "未指定";
}

export function modeLabel(value: string | null | undefined): string {
  if (value === "absolute") return "绝对值";
  if (value === "relative") return "相对值";
  return "—";
}

export function maskMethodLabel(value: string | null | undefined): string {
  return (
    {
      auto: "自动",
      full: "全区域",
      valid_mask: "有效掩膜",
      station_hull: "台站凸包",
      polygon: "自定义多边形",
    }[value ?? "auto"] ?? "自定义"
  );
}

export function referenceMethodLabel(value: string | null | undefined): string {
  return value === "explicit" ? "显式参考" : "水平平均";
}

export function referenceRegionLabel(value: string | null | undefined): string {
  return (
    {
      auto: "自动选择",
      model: "模型全域",
      valid_mask: "有效掩膜",
      station_hull: "台站凸包",
      map_region: "地图范围",
    }[value ?? "auto"] ?? "自动选择"
  );
}

export function weightingLabel(value: string | null | undefined): string {
  return value === "arithmetic" ? "算术平均" : "面积加权";
}

export function rangeModeLabel(value: string | null | undefined): string {
  return (
    { auto: "自动", minmax: "有效值范围", percentile: "百分位", fixed: "手动范围" }[
      value ?? "auto"
    ] ?? "自动"
  );
}

export function scopeLabel(value: string | null | undefined): string {
  return value === "model" ? "整个模型" : "当前切片";
}

export function symmetricLabel(value: string | boolean | null | undefined): string {
  if (value === true || value === "true") return "是";
  if (value === false || value === "false") return "否";
  return "自动";
}

export function colorbarPositionLabel(value: string | null | undefined): string {
  return (
    { right: "右侧（竖排）", left: "左侧（竖排）", top: "上方（水平）", bottom: "下方（水平）" }[
      value ?? "right"
    ] ?? "右侧（竖排）"
  );
}

export function layerTypeLabel(value: string): string {
  return (
    {
      topography: "地形",
      coastline: "海岸线",
      land: "陆地",
      ocean: "海洋",
      lake: "湖泊",
      boundary: "国界/行政区划",
      station: "台站",
      fault: "断裂",
      earthquake: "地震",
    }[value] ?? "图层"
  );
}

export function layerStatusLabel(value: string | null | undefined): string {
  return (
    {
      available: "可用",
      unavailable: "未提供",
      error: "错误",
      rendered: "已绘制",
      not_rendered: "未绘制",
      skipped: "已跳过",
    }[value ?? ""] ?? "等待预览"
  );
}

export function referenceReasonLabel(value: string | null | undefined): string {
  return (
    {
      auto: "自动",
      explicit_reference_values: "显式参考值",
      station_hull: "台站凸包",
      valid_mask: "有效区域",
      map_region: "地图范围",
      full_model: "整个模型",
      model: "整个模型",
    }[value ?? ""] ?? "自动"
  );
}
