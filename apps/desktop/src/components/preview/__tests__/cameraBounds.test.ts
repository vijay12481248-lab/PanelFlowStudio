import test from "node:test";
import assert from "node:assert/strict";
import { calculateCameraBounds, clampCameraToBounds } from "../cameraBounds";
import { AspectMode } from "../../../shaders/uniforms";

test("calculateCameraBounds locks center at 0.5 when zoom is 1.0 in CONTAIN mode", () => {
  const bounds = calculateCameraBounds(1920, 1080, 1920, 1080, 1.0, AspectMode.CONTAIN);
  assert.equal(bounds.minCenterX, 0.5);
  assert.equal(bounds.maxCenterX, 0.5);
  assert.equal(bounds.minCenterY, 0.5);
  assert.equal(bounds.maxCenterY, 0.5);
  assert.equal(bounds.isCoveredWithoutBleed, true);
});

test("calculateCameraBounds allows panning within [0.25, 0.75] when zoom is 2.0", () => {
  const bounds = calculateCameraBounds(1920, 1080, 1920, 1080, 2.0, AspectMode.CONTAIN);
  assert.equal(bounds.minCenterX, 0.25);
  assert.equal(bounds.maxCenterX, 0.75);
  assert.equal(bounds.minCenterY, 0.25);
  assert.equal(bounds.maxCenterY, 0.75);
  assert.equal(bounds.isCoveredWithoutBleed, true);
});

test("clampCameraToBounds clamps out-of-bounds coordinates to valid limits", () => {
  const result = clampCameraToBounds(
    0.95, // Proposed too far right
    0.05, // Proposed too far top
    2.0,
    1920,
    1080,
    1920,
    1080,
    AspectMode.CONTAIN
  );

  assert.equal(result.clampedCenterX, 0.75);
  assert.equal(result.clampedCenterY, 0.25);
  assert.equal(result.clampedZoom, 2.0);
});

test("calculateCameraBounds handles 9:16 vertical mobile aspect ratio with COVER", () => {
  // Viewport: 1080 x 1920 (9:16 vertical)
  // Source: 2048 x 3072 (2:3 manga page)
  const bounds = calculateCameraBounds(2048, 3072, 1080, 1920, 1.2, AspectMode.COVER);
  assert.ok(bounds.minCenterX <= bounds.maxCenterX);
  assert.ok(bounds.minCenterY <= bounds.maxCenterY);
  assert.ok(bounds.minCenterX >= 0.0 && bounds.maxCenterX <= 1.0);
  assert.ok(bounds.minCenterY >= 0.0 && bounds.maxCenterY <= 1.0);
});
