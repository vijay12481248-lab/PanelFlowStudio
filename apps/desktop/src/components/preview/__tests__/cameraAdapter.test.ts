import test from "node:test";
import assert from "node:assert/strict";
import { computeSceneCameraParams } from "../cameraAdapter";
import { TransitionType } from "../../../shaders/uniforms";
import type { VideoScene } from "@panelflow/shared-types";

test("computeSceneCameraParams returns sensible defaults for null scene", () => {
  const params = computeSceneCameraParams(null, 0, 1920, 1080);
  assert.equal(params.centerX, 0.5);
  assert.equal(params.centerY, 0.5);
  assert.equal(params.zoom, 1.0);
  assert.equal(params.progress, 0.0);
  assert.equal(params.viewportWidth, 1920);
  assert.equal(params.viewportHeight, 1080);
});

test("computeSceneCameraParams calculates slow_zoom_in progress accurately", () => {
  const scene: VideoScene = {
    id: "sc-1",
    title: "Test Scene",
    sequence: 1,
    start_time_sec: 5.0,
    duration_sec: 4.0,
    camera: {
      preset: "slow_zoom_in",
      zoom_start: 1.0,
      zoom_end: 1.25,
      pan_x_start: 0,
      pan_x_end: 0,
      pan_y_start: 0,
      pan_y_end: 0,
    },
    layers: [],
  };

  // At start (5.0s)
  const atStart = computeSceneCameraParams(scene, 5.0, 1920, 1080);
  assert.equal(atStart.zoom, 1.0);
  assert.equal(atStart.progress, 0.0);

  // At midpoint (7.0s, 2s into 4s) -> progress = 0.5
  const atMid = computeSceneCameraParams(scene, 7.0, 1920, 1080);
  assert.equal(atMid.progress, 0.5);
  // smoothstep(0.5) = 0.5, zoom = 1.0 + (1.25 - 1.0)*0.5 = 1.125
  assert.ok(Math.abs(atMid.zoom - 1.125) < 1e-4);

  // At end (9.0s) -> progress = 1.0
  const atEnd = computeSceneCameraParams(scene, 9.0, 1920, 1080);
  assert.equal(atEnd.progress, 1.0);
  assert.equal(atEnd.zoom, 1.25);
});

test("computeSceneCameraParams handles transition in progress", () => {
  const scene: VideoScene = {
    id: "sc-2",
    title: "Transition Scene",
    sequence: 2,
    start_time_sec: 0.0,
    duration_sec: 5.0,
    transition_in: "cross_dissolve",
    transition_duration_sec: 1.0,
    layers: [],
  };

  const atStart = computeSceneCameraParams(scene, 0.0, 1920, 1080);
  assert.equal(atStart.transitionType, TransitionType.CROSS_DISSOLVE);
  assert.equal(atStart.transitionProgress, 1.0);

  const atHalfTrans = computeSceneCameraParams(scene, 0.5, 1920, 1080);
  assert.equal(atHalfTrans.transitionType, TransitionType.CROSS_DISSOLVE);
  assert.ok(Math.abs(atHalfTrans.transitionProgress - 0.5) < 1e-4);

  const afterTrans = computeSceneCameraParams(scene, 2.0, 1920, 1080);
  assert.equal(afterTrans.transitionType, TransitionType.NONE);
  assert.equal(afterTrans.transitionProgress, 0.0);
});
