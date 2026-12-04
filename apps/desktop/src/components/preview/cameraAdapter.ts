import type { VideoScene } from "@panelflow/shared-types";
import {
  type CameraUniformParams,
  EasingType,
  AspectMode,
  FillPolicy,
  TransitionType,
} from "../../shaders/uniforms";

/**
 * Computes strict std140 CameraUniformParams for the WebGPU viewport renderer from a VideoScene and current playhead time.
 */
export function computeSceneCameraParams(
  scene: VideoScene | null | undefined,
  playheadSec: number,
  viewportWidth: number,
  viewportHeight: number,
  sourceWidth: number = 1920,
  sourceHeight: number = 1080
): CameraUniformParams {
  if (!scene) {
    return {
      viewportWidth: Math.max(1, viewportWidth),
      viewportHeight: Math.max(1, viewportHeight),
      sourceWidth: Math.max(1, sourceWidth),
      sourceHeight: Math.max(1, sourceHeight),
      centerX: 0.5,
      centerY: 0.5,
      zoom: 1.0,
      rotationRadians: 0.0,
      progress: 0.0,
      easing: EasingType.SMOOTHSTEP,
      aspectMode: AspectMode.CONTAIN,
      fillPolicy: FillPolicy.DUPLICATE_BLUR,
      backdropColor: [0.05, 0.05, 0.07, 1.0],
      backdropColorSecondary: [0.02, 0.02, 0.03, 1.0],
      blurSigma: 18.0,
      transitionType: TransitionType.NONE,
      transitionProgress: 0.0,
    };
  }

  const duration = Math.max(0.1, scene.duration_sec);
  const elapsed = Math.max(0, playheadSec - (scene.start_time_sec ?? 0));
  const rawProgress = Math.min(1.0, Math.max(0.0, elapsed / duration));

  // Determine Camera Motion Preset
  let fromX = 0.5;
  let fromY = 0.5;
  let fromZoom = 1.0;
  let toX = 0.5;
  let toY = 0.5;
  let toZoom = 1.0;

  const camPreset = scene.camera?.preset || "static";
  switch (camPreset) {
    case "slow_zoom_in":
      fromZoom = 1.0;
      toZoom = 1.25;
      break;
    case "slow_zoom_out":
      fromZoom = 1.25;
      toZoom = 1.0;
      break;
    case "pan_left":
      fromX = 0.4;
      toX = 0.6;
      fromZoom = 1.15;
      toZoom = 1.15;
      break;
    case "pan_right":
      fromX = 0.6;
      toX = 0.4;
      fromZoom = 1.15;
      toZoom = 1.15;
      break;
    case "pan_up":
      fromY = 0.6;
      toY = 0.4;
      fromZoom = 1.15;
      toZoom = 1.15;
      break;
    case "pan_down":
      fromY = 0.4;
      toY = 0.6;
      fromZoom = 1.15;
      toZoom = 1.15;
      break;
    case "diagonal_pan":
      fromX = 0.45;
      fromY = 0.45;
      fromZoom = 1.1;
      toX = 0.55;
      toY = 0.55;
      toZoom = 1.2;
      break;
    case "custom":
      if (scene.camera) {
        fromZoom = scene.camera.zoom_start ?? 1.0;
        toZoom = scene.camera.zoom_end ?? 1.0;
        fromX = 0.5 + (scene.camera.pan_x_start ?? 0) / 100.0;
        toX = 0.5 + (scene.camera.pan_x_end ?? 0) / 100.0;
        fromY = 0.5 + (scene.camera.pan_y_start ?? 0) / 100.0;
        toY = 0.5 + (scene.camera.pan_y_end ?? 0) / 100.0;
      }
      break;
    default:
      fromZoom = 1.0;
      toZoom = 1.0;
      break;
  }

  // Smoothstep interpolation for current camera frame
  const t = rawProgress;
  const smoothT = t * t * (3.0 - 2.0 * t);
  const currentCenterX = fromX + (toX - fromX) * smoothT;
  const currentCenterY = fromY + (toY - fromY) * smoothT;
  const currentZoom = fromZoom + (toZoom - fromZoom) * smoothT;

  // Transition mapping
  let transitionType: TransitionType = TransitionType.NONE;
  let transitionProgress = 0.0;
  const transIn = scene.transition_in || "none";
  const transDuration = scene.transition_duration_sec ?? 0.5;

  if (transIn !== "none" && elapsed < transDuration) {
    transitionProgress = 1.0 - Math.min(1.0, elapsed / transDuration);
    if (transIn === "cross_dissolve" || transIn === "dissolve" || transIn === "fade") {
      transitionType = TransitionType.CROSS_DISSOLVE;
    } else if (transIn === "fade_to_black" || transIn === "fade_from_black") {
      transitionType = TransitionType.FADE_TO_BLACK;
    } else if (transIn === "wipe_left" || transIn === "wipe_right") {
      transitionType = TransitionType.SLIDE_IN;
    }
  }

  return {
    viewportWidth: Math.max(1, viewportWidth),
    viewportHeight: Math.max(1, viewportHeight),
    sourceWidth: Math.max(1, sourceWidth),
    sourceHeight: Math.max(1, sourceHeight),
    centerX: currentCenterX,
    centerY: currentCenterY,
    zoom: currentZoom,
    rotationRadians: 0.0,
    progress: rawProgress,
    easing: EasingType.SMOOTHSTEP,
    aspectMode: AspectMode.CONTAIN,
    fillPolicy: FillPolicy.DUPLICATE_BLUR,
    backdropColor: [0.05, 0.05, 0.07, 1.0],
    backdropColorSecondary: [0.02, 0.02, 0.03, 1.0],
    blurSigma: 18.0,
    transitionType,
    transitionProgress,
  };
}
