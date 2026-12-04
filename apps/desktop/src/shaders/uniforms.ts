/**
 * PanelFlow Studio — Binary Uniform Buffer Serializer for WGSL Shaders
 * Strict 16-byte alignment matching WebGPU std140 layout and Rust #[repr(C)]
 * Total size: 112 bytes (7 x 16-byte chunks)
 */

export const CAMERA_UNIFORMS_SIZE_BYTES = 112;

export enum EasingType {
  LINEAR = 0,
  SMOOTHSTEP = 1,
  EASE_IN_OUT = 2,
}

export enum AspectMode {
  CONTAIN = 0,
  COVER = 1,
}

export enum FillPolicy {
  SOLID_COLOR = 0,
  DUPLICATE_BLUR = 1,
  EDGE_STRETCH = 2,
  GRADIENT = 3,
}

export enum TransitionType {
  NONE = 0,
  CROSS_DISSOLVE = 1,
  FADE_TO_BLACK = 2,
  SLIDE_IN = 3,
}

export interface CameraUniformParams {
  viewportWidth: number;
  viewportHeight: number;
  sourceWidth: number;
  sourceHeight: number;
  centerX: number;
  centerY: number;
  zoom: number;
  rotationRadians?: number;
  progress?: number;
  easing?: EasingType;
  aspectMode?: AspectMode;
  fillPolicy?: FillPolicy;
  cropX?: number;
  cropY?: number;
  cropWidth?: number;
  cropHeight?: number;
  backdropColor?: [number, number, number, number]; // RGBA [0.0 .. 1.0]
  backdropColorSecondary?: [number, number, number, number]; // RGBA [0.0 .. 1.0]
  blurSigma?: number;
  transitionType?: TransitionType;
  transitionProgress?: number;
}

/**
 * Encodes camera and composition parameters into a 112-byte ArrayBuffer
 * exactly matching the WebGPU `CameraUniforms` struct layout in `kenburns.wgsl`.
 */
export function encodeCameraUniforms(
  params: CameraUniformParams,
  existingBuffer?: ArrayBuffer
): { buffer: ArrayBuffer; floatView: Float32Array; uintView: Uint32Array } {
  const buffer = existingBuffer || new ArrayBuffer(CAMERA_UNIFORMS_SIZE_BYTES);
  const floatView = new Float32Array(buffer);
  const uintView = new Uint32Array(buffer);

  // Offset 0: viewport_size (vec2<f32>) -> floats 0, 1
  floatView[0] = Math.max(1, params.viewportWidth);
  floatView[1] = Math.max(1, params.viewportHeight);

  // Offset 8: source_size (vec2<f32>) -> floats 2, 3
  floatView[2] = Math.max(1, params.sourceWidth);
  floatView[3] = Math.max(1, params.sourceHeight);

  // Offset 16: camera_center (vec2<f32>) -> floats 4, 5
  floatView[4] = params.centerX ?? 0.5;
  floatView[5] = params.centerY ?? 0.5;

  // Offset 24: zoom (f32) -> float 6
  floatView[6] = Math.max(0.001, params.zoom ?? 1.0);

  // Offset 28: rotation (f32) -> float 7
  floatView[7] = params.rotationRadians ?? 0.0;

  // Offset 32: progress (f32) -> float 8
  floatView[8] = Math.min(1.0, Math.max(0.0, params.progress ?? 0.0));

  // Offset 36: easing_type (u32) -> uint 9
  uintView[9] = params.easing ?? EasingType.SMOOTHSTEP;

  // Offset 40: aspect_mode (u32) -> uint 10
  uintView[10] = params.aspectMode ?? AspectMode.CONTAIN;

  // Offset 44: fill_policy (u32) -> uint 11
  uintView[11] = params.fillPolicy ?? FillPolicy.DUPLICATE_BLUR;

  // Offset 48: source_crop (vec4<f32>) -> floats 12, 13, 14, 15
  floatView[12] = params.cropX ?? 0.0;
  floatView[13] = params.cropY ?? 0.0;
  floatView[14] = params.cropWidth ?? 1.0;
  floatView[15] = params.cropHeight ?? 1.0;

  // Offset 64: backdrop_color (vec4<f32>) -> floats 16, 17, 18, 19
  const primary = params.backdropColor ?? [0.05, 0.05, 0.05, 1.0];
  floatView[16] = primary[0];
  floatView[17] = primary[1];
  floatView[18] = primary[2];
  floatView[19] = primary[3];

  // Offset 80: backdrop_color_secondary (vec4<f32>) -> floats 20, 21, 22, 23
  const secondary = params.backdropColorSecondary ?? [0.01, 0.01, 0.01, 1.0];
  floatView[20] = secondary[0];
  floatView[21] = secondary[1];
  floatView[22] = secondary[2];
  floatView[23] = secondary[3];

  // Offset 96: blur_sigma (f32) -> float 24
  floatView[24] = params.blurSigma ?? 0.025;

  // Offset 100: transition_type (u32) -> uint 25
  uintView[25] = params.transitionType ?? TransitionType.NONE;

  // Offset 104: transition_progress (f32) -> float 26
  floatView[26] = Math.min(1.0, Math.max(0.0, params.transitionProgress ?? 0.0));

  // Offset 108: _padding (u32) -> uint 27
  uintView[27] = 0;

  return { buffer, floatView, uintView };
}
