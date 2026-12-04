import { describe, it } from "node:test";
import assert from "node:assert/strict";
import {
  timeRangeToRationalFrames,
  frameToShotProgress,
  interpolateWebGPUCamera,
} from "../motion_contracts.ts";

describe("WebGPU Motion Contracts", () => {
  it("computes exact half-open rational frame ranges with zero gaps", () => {
    // Shot 1: [0.0s .. 4.5s] at 30 fps -> frames [0 .. 135)
    const shot1 = timeRangeToRationalFrames(0.0, 4.5, 30);
    assert.equal(shot1.start_frame, 0);
    assert.equal(shot1.end_frame, 135);
    assert.equal(shot1.total_frames, 135);

    // Shot 2: [4.5s .. 10.2s] at 30 fps -> frames [135 .. 306)
    const shot2 = timeRangeToRationalFrames(4.5, 10.2, 30);
    assert.equal(shot2.start_frame, 135);
    assert.equal(shot2.end_frame, 306);
    assert.equal(shot2.total_frames, 171);

    // Assert zero gaps and zero overlaps
    assert.equal(shot1.end_frame, shot2.start_frame);
  });

  it("calculates accurate fractional frame progress", () => {
    const range = timeRangeToRationalFrames(0.0, 1.0, 30); // 30 frames: [0 .. 30), span = 29
    assert.equal(frameToShotProgress(0, range), 0.0);
    assert.equal(frameToShotProgress(29, range), 1.0);
    assert.equal(frameToShotProgress(35, range), 1.0);
    assert.equal(frameToShotProgress(-5, range), 0.0);

    const mid = frameToShotProgress(14.5, range);
    assert.ok(Math.abs(mid - 0.5) < 1e-4);
  });

  it("smoothly interpolates subpixel camera keyframes", () => {
    const start = { center_x: 0.5, center_y: 0.5, zoom: 1.0, rotation_radians: 0.0 };
    const end = { center_x: 0.7, center_y: 0.3, zoom: 1.4, rotation_radians: 0.2 };

    const mid = interpolateWebGPUCamera(start, end, 0.5);
    assert.ok(Math.abs(mid.center_x - 0.6) < 1e-4);
    assert.ok(Math.abs(mid.center_y - 0.4) < 1e-4);
    assert.ok(Math.abs(mid.zoom - 1.2) < 1e-4);
    assert.ok(Math.abs(mid.rotation_radians - 0.1) < 1e-4);
  });
});
