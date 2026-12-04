/**
 * PanelFlow Studio — Bidirectional WebGPU Motion & Timeline Data Contracts
 * Translates between VisualTimeline / VideoScene IR and WebGPU Camera Uniforms
 * Guarantees zero-drift rational frame synchronization across UI, Preview, and Export
 */

export interface RationalFrameRange {
  start_frame: number;
  end_frame: number;
  total_frames: number;
  fps: number;
  start_time_sec: number;
  end_time_sec: number;
}

export interface WebGPUCameraKeyframe {
  center_x: number;
  center_y: number;
  zoom: number;
  rotation_radians: number;
}

export interface WebGPUShotMotionPlan {
  shot_id: string;
  source_asset_id: string;
  frames: RationalFrameRange;
  camera_start: WebGPUCameraKeyframe;
  camera_end: WebGPUCameraKeyframe;
  easing: "LINEAR" | "SMOOTHSTEP" | "EASE_IN_OUT";
  aspect_mode: "CONTAIN" | "COVER";
  fill_policy: "SOLID_COLOR" | "DUPLICATE_BLUR" | "EDGE_STRETCH" | "GRADIENT";
  crop: [number, number, number, number]; // [x, y, width, height] normalized
}

/**
 * Maps continuous seconds [start, end] into half-open discrete rational frame intervals [start_frame, end_frame)
 * Guarantees that consecutive adjacent ranges partition the timeline with ZERO gaps and ZERO overlaps:
 * end_frame(i) === start_frame(i+1)
 */
export function timeRangeToRationalFrames(
  startTimeSec: number,
  endTimeSec: number,
  fps: number = 30
): RationalFrameRange {
  const safeFps = Math.max(1, Math.round(fps));
  const start_frame = Math.max(0, Math.round(startTimeSec * safeFps));
  const end_frame = Math.max(start_frame, Math.round(endTimeSec * safeFps));
  const total_frames = end_frame - start_frame;

  return {
    start_frame,
    end_frame,
    total_frames,
    fps: safeFps,
    start_time_sec: start_frame / safeFps,
    end_time_sec: end_frame / safeFps,
  };
}

/**
 * Maps a discrete global frame index to its fractional progress [0.0 .. 1.0] within a shot's frame range.
 */
export function frameToShotProgress(
  globalFrame: number,
  range: RationalFrameRange
): number {
  if (range.total_frames <= 1) return 1.0;
  if (globalFrame <= range.start_frame) return 0.0;
  if (globalFrame >= range.end_frame) return 1.0;
  return (globalFrame - range.start_frame) / (range.total_frames - 1);
}

/**
 * Interpolates subpixel camera center, zoom, and rotation at normalized progress t [0.0 .. 1.0].
 */
export function interpolateWebGPUCamera(
  start: WebGPUCameraKeyframe,
  end: WebGPUCameraKeyframe,
  progress: number
): WebGPUCameraKeyframe {
  const t = Math.min(1.0, Math.max(0.0, progress));
  return {
    center_x: start.center_x + (end.center_x - start.center_x) * t,
    center_y: start.center_y + (end.center_y - start.center_y) * t,
    zoom: start.zoom + (end.zoom - start.zoom) * t,
    rotation_radians: start.rotation_radians + (end.rotation_radians - start.rotation_radians) * t,
  };
}
