import { AspectMode } from "../../shaders/uniforms";

export interface CameraBoundsLimits {
  minCenterX: number;
  maxCenterX: number;
  minCenterY: number;
  maxCenterY: number;
  isCoveredWithoutBleed: boolean;
}

export interface ClampedCameraResult {
  clampedCenterX: number;
  clampedCenterY: number;
  clampedZoom: number;
  limits: CameraBoundsLimits;
}

/**
 * Calculates valid camera center boundaries [minX, maxX, minY, maxY]
 * to prevent empty canvas margins or unintended edge bleed during pan/zoom.
 */
export function calculateCameraBounds(
  sourceWidth: number,
  sourceHeight: number,
  viewportWidth: number,
  viewportHeight: number,
  zoom: number,
  aspectMode: AspectMode = AspectMode.CONTAIN
): CameraBoundsLimits {
  const safeZoom = Math.max(0.01, zoom);
  const srcW = Math.max(1, sourceWidth);
  const srcH = Math.max(1, sourceHeight);
  const vpW = Math.max(1, viewportWidth);
  const vpH = Math.max(1, viewportHeight);

  const srcAspect = srcW / srcH;
  const vpAspect = vpW / vpH;

  let scaleX = 1.0;
  let scaleY = 1.0;

  if (aspectMode === AspectMode.COVER) {
    if (vpAspect > srcAspect) {
      scaleY = srcAspect / vpAspect;
    } else {
      scaleX = vpAspect / srcAspect;
    }
  } else {
    // CONTAIN
    if (vpAspect > srcAspect) {
      scaleX = vpAspect / srcAspect;
    } else {
      scaleY = srcAspect / vpAspect;
    }
  }

  // Half-width in normalized source UV space visible through viewport at current zoom
  const halfVisibleUvX = (0.5 / safeZoom) * scaleX;
  const halfVisibleUvY = (0.5 / safeZoom) * scaleY;

  // If visible UV half-extent is <= 0.5, we have room to pan without exposing borders
  const canPanX = halfVisibleUvX <= 0.5;
  const canPanY = halfVisibleUvY <= 0.5;

  const minCenterX = canPanX ? halfVisibleUvX : 0.5;
  const maxCenterX = canPanX ? 1.0 - halfVisibleUvX : 0.5;
  const minCenterY = canPanY ? halfVisibleUvY : 0.5;
  const maxCenterY = canPanY ? 1.0 - halfVisibleUvY : 0.5;

  return {
    minCenterX: Math.min(minCenterX, maxCenterX),
    maxCenterX: Math.max(minCenterX, maxCenterX),
    minCenterY: Math.min(minCenterY, maxCenterY),
    maxCenterY: Math.max(minCenterY, maxCenterY),
    isCoveredWithoutBleed: canPanX && canPanY,
  };
}

/**
 * Validates and clamps proposed camera coordinates [centerX, centerY, zoom]
 * to guarantee strict subpixel containment and avoid letterbox/pillarbox bleed.
 */
export function clampCameraToBounds(
  proposedCenterX: number,
  proposedCenterY: number,
  proposedZoom: number,
  sourceWidth: number,
  sourceHeight: number,
  viewportWidth: number,
  viewportHeight: number,
  aspectMode: AspectMode = AspectMode.CONTAIN,
  minAllowedZoom: number = 1.0
): ClampedCameraResult {
  const safeZoom = Math.max(minAllowedZoom, proposedZoom);
  const limits = calculateCameraBounds(
    sourceWidth,
    sourceHeight,
    viewportWidth,
    viewportHeight,
    safeZoom,
    aspectMode
  );

  const clampedCenterX = Math.max(
    limits.minCenterX,
    Math.min(limits.maxCenterX, proposedCenterX)
  );
  const clampedCenterY = Math.max(
    limits.minCenterY,
    Math.min(limits.maxCenterY, proposedCenterY)
  );

  return {
    clampedCenterX: Math.round(clampedCenterX * 10000) / 10000,
    clampedCenterY: Math.round(clampedCenterY * 10000) / 10000,
    clampedZoom: Math.round(safeZoom * 10000) / 10000,
    limits,
  };
}
