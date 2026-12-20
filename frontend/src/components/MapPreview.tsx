import { useEffect, useLayoutEffect, useMemo, useRef, useState, type PointerEvent } from "react";
import {
  clientPointToNaturalPixel,
  fitContain,
  isWithinImage,
  type Size,
} from "../geometry";
import { formatRegion } from "../format";
import type { PreviewResponse } from "../types";
import type { QueryPhase, SelectedCoordinate } from "../store";
import { Icon } from "./Icon";

interface MapPreviewProps {
  preview: PreviewResponse;
  selection: SelectedCoordinate | null;
  queryPhase: QueryPhase;
  onPick: (pixelX: number, pixelY: number) => void;
  busy?: boolean;
}

function useElementSize() {
  const ref = useRef<HTMLDivElement | null>(null);
  const [size, setSize] = useState<Size>({ width: 0, height: 0 });
  useLayoutEffect(() => {
    const element = ref.current;
    if (element === null) {
      return;
    }
    const measure = () => {
      const rect = element.getBoundingClientRect();
      setSize((previous) =>
        previous.width === rect.width && previous.height === rect.height
          ? previous
          : { width: rect.width, height: rect.height },
      );
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  return [ref, size] as const;
}

export function MapPreview({ preview, selection, queryPhase, onPick, busy = false }: MapPreviewProps) {
  const [fitRef, size] = useElementSize();
  const { image, axes_bbox_px: axesBbox, map_bounds: bounds } = preview.metadata;
  const fit = useMemo(
    () => fitContain(size.width, size.height, image.width_px, image.height_px),
    [size, image.height_px, image.width_px],
  );
  const [zoom, setZoom] = useState(1);
  const [translation, setTranslation] = useState({ x: 0, y: 0 });
  const [panMode, setPanMode] = useState(false);
  const drag = useRef<{ pointerId: number; startX: number; startY: number; baseX: number; baseY: number; moved: boolean } | null>(null);

  const geometryKey = useMemo(
    () =>
      [
        preview.metadata.projection.definition,
        bounds.west,
        bounds.east,
        bounds.south,
        bounds.north,
      ].join("|"),
    [preview.metadata.projection.definition, bounds.west, bounds.east, bounds.south, bounds.north],
  );

  useEffect(() => {
    setZoom(1);
    setTranslation({ x: 0, y: 0 });
    setPanMode(false);
    drag.current = null;
  }, [geometryKey]);

  // Pull translated content back when a zoom-out leaves it outside the
  // available travel range.
  useEffect(() => {
    const maxX = Math.max(0, (fit.width * zoom - size.width) / 2);
    const maxY = Math.max(0, (fit.height * zoom - size.height) / 2);
    setTranslation((current) => {
      const x = Math.max(-maxX, Math.min(maxX, current.x));
      const y = Math.max(-maxY, Math.min(maxY, current.y));
      return x === current.x && y === current.y ? current : { x, y };
    });
  }, [fit.width, fit.height, size.width, size.height, zoom]);

  const zoomBy = (factor: number) => {
    const next = Math.min(8, Math.max(1, zoom * factor));
    setZoom(next);
    if (next === 1) {
      setTranslation({ x: 0, y: 0 });
      setPanMode(false);
    }
  };
  const fitAgain = () => {
    setZoom(1);
    setTranslation({ x: 0, y: 0 });
    setPanMode(false);
    drag.current = null;
  };

  const handlePointerDown = (event: PointerEvent<HTMLDivElement>) => {
    if (!panMode || zoom <= 1 || !event.isPrimary || event.button !== 0) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    drag.current = {
      pointerId: event.pointerId,
      startX: event.clientX,
      startY: event.clientY,
      baseX: translation.x,
      baseY: translation.y,
      moved: false,
    };
    event.preventDefault();
  };
  const handlePointerMove = (event: PointerEvent<HTMLDivElement>) => {
    const current = drag.current;
    if (current === null || current.pointerId !== event.pointerId) return;
    const dx = event.clientX - current.startX;
    const dy = event.clientY - current.startY;
    if (Math.abs(dx) + Math.abs(dy) > 2) current.moved = true;
    setTranslation({ x: current.baseX + dx, y: current.baseY + dy });
  };
  const handlePointerUp = (event: PointerEvent<HTMLDivElement>) => {
    const current = drag.current;
    if (current !== null) {
      drag.current = null;
      if (current.moved) return;
    }
    if (!event.isPrimary || event.button !== 0) {
      return;
    }
    const rect = event.currentTarget.getBoundingClientRect();
    if (rect.width <= 0 || rect.height <= 0) {
      return;
    }
    const pixel = clientPointToNaturalPixel(
      event.clientX,
      event.clientY,
      { left: rect.left, top: rect.top, width: rect.width, height: rect.height },
      image.width_px,
      image.height_px,
    );
    if (isWithinImage(pixel, image.width_px, image.height_px)) {
      onPick(pixel.x, pixel.y);
    }
  };

  const selectionStyle =
    selection === null
      ? undefined
      : {
          left: `${(selection.pixelX / image.width_px) * 100}%`,
          top: `${(selection.pixelY / image.height_px) * 100}%`,
        };

  return (
    <div className={`map-fit${panMode && zoom > 1 ? " is-pan" : ""}`} ref={fitRef} data-testid="map-fit">
      {fit.width > 0 && fit.height > 0 ? (
        <>
          <div className="map-zoom-controls" role="group" aria-label="地图平移与缩放">
            <button type="button" className="map-zoom-button" aria-label="放大" title="放大" disabled={zoom >= 8} onClick={() => zoomBy(1.25)}><Icon name="zoomIn" size={14} /></button>
            <button type="button" className="map-zoom-button" aria-label="缩小" title="缩小" disabled={zoom <= 1} onClick={() => zoomBy(0.8)}><Icon name="zoomOut" size={14} /></button>
            <button type="button" className="map-zoom-button" aria-label="适合区域" title="适合区域" disabled={zoom === 1 && translation.x === 0 && translation.y === 0} onClick={fitAgain}><Icon name="fit" size={14} /></button>
            <button type="button" className={`map-zoom-button${panMode ? " is-active" : ""}`} aria-label="平移" title="平移" aria-pressed={panMode} disabled={zoom <= 1} onClick={() => setPanMode((value) => !value)}><Icon name="move" size={14} /></button>
          </div>
          <div
            className={`map-figure${queryPhase === "loading" ? " is-querying" : ""}${busy ? " is-busy" : ""}${panMode && zoom > 1 ? " is-pan" : ""}`}
          data-testid="map-figure"
          data-render-id={preview.render_id}
          data-zoom={zoom}
          style={{
            left: `${fit.left}px`,
            top: `${fit.top}px`,
            width: `${fit.width}px`,
            height: `${fit.height}px`,
            transform: `translate(${translation.x}px, ${translation.y}px) scale(${zoom})`,
          }}
          onPointerDown={handlePointerDown}
          onPointerMove={handlePointerMove}
          onPointerUp={handlePointerUp}
          onPointerCancel={() => { drag.current = null; }}
        >
          <img
            className="map-figure__image"
            data-testid="preview-image"
            src={preview.image_url}
            width={image.width_px}
            height={image.height_px}
            draggable={false}
            alt={`SeisCanvas 地图预览：${formatRegion([
              bounds.west,
              bounds.east,
              bounds.south,
              bounds.north,
            ])}`}
          />
          {selection !== null && selectionStyle !== undefined ? (
            <span
              className="selection-marker"
              data-testid="selection-marker"
              style={selectionStyle}
              aria-hidden="true"
            >
              <span className="selection-marker__dot" />
            </span>
          ) : null}
          <span
            className="map-figure__a11y"
            data-testid="axes-bounds"
            data-left={axesBbox.left}
            data-top={axesBbox.top}
            data-right={axesBbox.right}
            data-bottom={axesBbox.bottom}
          />
          </div>
        </>
      ) : null}
    </div>
  );
}
