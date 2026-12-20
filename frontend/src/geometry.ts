// Pure geometry for mapping a browser pointer to the original PNG pixel grid.
// CSS pixel sizes (getBoundingClientRect) already account for browser zoom and
// devicePixelRatio; this code must never multiply by window.devicePixelRatio.

export interface Size {
  width: number;
  height: number;
}

export interface Rect {
  left: number;
  top: number;
  width: number;
  height: number;
}

export interface PixelPoint {
  x: number;
  y: number;
}

export interface AxesBBox {
  left: number;
  top: number;
  right: number;
  bottom: number;
}

const EMPTY_RECT: Rect = { left: 0, top: 0, width: 0, height: 0 };

/**
 * Fit a content rectangle inside a container while preserving aspect ratio,
 * centred in the container. The returned coordinates are relative to the
 * container; any remainder is letterbox/pillarbox space.
 */
export function fitContain(
  containerWidth: number,
  containerHeight: number,
  contentWidth: number,
  contentHeight: number,
): Rect {
  if (
    !(containerWidth > 0) ||
    !(containerHeight > 0) ||
    !(contentWidth > 0) ||
    !(contentHeight > 0) ||
    !Number.isFinite(containerWidth) ||
    !Number.isFinite(containerHeight) ||
    !Number.isFinite(contentWidth) ||
    !Number.isFinite(contentHeight)
  ) {
    return EMPTY_RECT;
  }
  const scale = Math.min(containerWidth / contentWidth, containerHeight / contentHeight);
  const width = contentWidth * scale;
  const height = contentHeight * scale;
  return {
    left: (containerWidth - width) / 2,
    top: (containerHeight - height) / 2,
    width,
    height,
  };
}

/**
 * Map a pointer coordinate (clientX/clientY in CSS pixels) to original image
 * pixels, using the displayed image rectangle from getBoundingClientRect().
 * The PNG pixel grid has its origin at the top-left corner.
 */
export function clientPointToNaturalPixel(
  clientX: number,
  clientY: number,
  imageRect: Rect,
  naturalWidth: number,
  naturalHeight: number,
): PixelPoint {
  if (!(imageRect.width > 0) || !(imageRect.height > 0)) {
    throw new Error("The displayed image has no size.");
  }
  if (!(naturalWidth > 0) || !(naturalHeight > 0)) {
    throw new Error("The natural image size is invalid.");
  }
  return {
    x: ((clientX - imageRect.left) / imageRect.width) * naturalWidth,
    y: ((clientY - imageRect.top) / imageRect.height) * naturalHeight,
  };
}

/** Inverse of clientPointToNaturalPixel for a displayed image rectangle. */
export function naturalPixelToClientPoint(
  pixel: PixelPoint,
  imageRect: Rect,
  naturalWidth: number,
  naturalHeight: number,
): PixelPoint {
  if (!(imageRect.width > 0) || !(imageRect.height > 0)) {
    throw new Error("The displayed image has no size.");
  }
  if (!(naturalWidth > 0) || !(naturalHeight > 0)) {
    throw new Error("The natural image size is invalid.");
  }
  return {
    x: imageRect.left + (pixel.x / naturalWidth) * imageRect.width,
    y: imageRect.top + (pixel.y / naturalHeight) * imageRect.height,
  };
}

export function isWithinImage(
  pixel: PixelPoint,
  naturalWidth: number,
  naturalHeight: number,
): boolean {
  return pixel.x >= 0 && pixel.y >= 0 && pixel.x <= naturalWidth && pixel.y <= naturalHeight;
}

/** Inclusive check: the axes edge is part of the rendered map. */
export function pixelInAxes(pixel: PixelPoint, bbox: AxesBBox): boolean {
  return (
    pixel.x >= bbox.left && pixel.x <= bbox.right && pixel.y >= bbox.top && pixel.y <= bbox.bottom
  );
}
