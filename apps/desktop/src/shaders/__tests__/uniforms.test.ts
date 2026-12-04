import { describe, it } from "node:test";
import assert from "node:assert/strict";
import {
  encodeCameraUniforms,
  CAMERA_UNIFORMS_SIZE_BYTES,
  EasingType,
  AspectMode,
  FillPolicy,
  TransitionType,
} from "../uniforms.ts";

describe("CameraUniforms Byte Layout", () => {
  it("allocates exactly 112 bytes with 16-byte alignment", () => {
    assert.equal(CAMERA_UNIFORMS_SIZE_BYTES, 112);
    assert.equal(CAMERA_UNIFORMS_SIZE_BYTES % 16, 0);

    const { buffer, floatView, uintView } = encodeCameraUniforms({
      viewportWidth: 1920,
      viewportHeight: 1080,
      sourceWidth: 2048,
      sourceHeight: 3072,
      centerX: 0.55,
      centerY: 0.45,
      zoom: 1.25,
      rotationRadians: 0.1,
      progress: 0.75,
      easing: EasingType.EASE_IN_OUT,
      aspectMode: AspectMode.COVER,
      fillPolicy: FillPolicy.DUPLICATE_BLUR,
      cropX: 0.1,
      cropY: 0.1,
      cropWidth: 0.8,
      cropHeight: 0.8,
      backdropColor: [1.0, 0.5, 0.25, 1.0],
      backdropColorSecondary: [0.1, 0.2, 0.3, 1.0],
      blurSigma: 0.05,
      transitionType: TransitionType.CROSS_DISSOLVE,
      transitionProgress: 0.5,
    });

    assert.equal(buffer.byteLength, 112);

    // Viewport dimensions
    assert.equal(floatView[0], 1920);
    assert.equal(floatView[1], 1080);

    // Source dimensions
    assert.equal(floatView[2], 2048);
    assert.equal(floatView[3], 3072);

    // Camera Center
    assert.ok(Math.abs(floatView[4] - 0.55) < 1e-4);
    assert.ok(Math.abs(floatView[5] - 0.45) < 1e-4);

    // Zoom & Rotation
    assert.ok(Math.abs(floatView[6] - 1.25) < 1e-4);
    assert.ok(Math.abs(floatView[7] - 0.1) < 1e-4);

    // Progress & Easing
    assert.ok(Math.abs(floatView[8] - 0.75) < 1e-4);
    assert.equal(uintView[9], EasingType.EASE_IN_OUT);

    // Aspect & Fill
    assert.equal(uintView[10], AspectMode.COVER);
    assert.equal(uintView[11], FillPolicy.DUPLICATE_BLUR);

    // Crop
    assert.ok(Math.abs(floatView[12] - 0.1) < 1e-4);
    assert.ok(Math.abs(floatView[13] - 0.1) < 1e-4);
    assert.ok(Math.abs(floatView[14] - 0.8) < 1e-4);
    assert.ok(Math.abs(floatView[15] - 0.8) < 1e-4);

    // Backdrop colors
    assert.equal(floatView[16], 1.0);
    assert.equal(floatView[17], 0.5);
    assert.equal(floatView[18], 0.25);
    assert.equal(floatView[19], 1.0);

    assert.ok(Math.abs(floatView[20] - 0.1) < 1e-4);
    assert.ok(Math.abs(floatView[21] - 0.2) < 1e-4);
    assert.ok(Math.abs(floatView[22] - 0.3) < 1e-4);
    assert.equal(floatView[23], 1.0);

    // Blur sigma
    assert.ok(Math.abs(floatView[24] - 0.05) < 1e-4);

    // Transition
    assert.equal(uintView[25], TransitionType.CROSS_DISSOLVE);
    assert.ok(Math.abs(floatView[26] - 0.5) < 1e-4);

    // Padding
    assert.equal(uintView[27], 0);
  });
});
