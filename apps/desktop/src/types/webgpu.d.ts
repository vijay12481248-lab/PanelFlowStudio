/**
 * PanelFlow Studio — Ambient WebGPU Types for WebView2 & React Preview
 */

declare module "*.wgsl?raw" {
  const shaderSource: string;
  export default shaderSource;
}

declare module "*.wgsl" {
  const shaderSource: string;
  export default shaderSource;
}

interface NavigatorGPU {
  readonly gpu: GPU;
}

interface Navigator extends NavigatorGPU {}

interface GPU {
  requestAdapter(options?: GPURequestAdapterOptions): Promise<GPUAdapter | null>;
  getPreferredCanvasFormat(): GPUTextureFormat;
}

interface GPURequestAdapterOptions {
  powerPreference?: "low-power" | "high-performance";
  forceFallbackAdapter?: boolean;
}

interface GPUAdapter {
  requestDevice(descriptor?: GPUDeviceDescriptor): Promise<GPUDevice>;
}

interface GPUDeviceDescriptor {
  label?: string;
  requiredFeatures?: string[];
}

interface GPUDevice {
  readonly queue: GPUQueue;
  createShaderModule(descriptor: { code: string; label?: string }): GPUShaderModule;
  createRenderPipeline(descriptor: any): GPURenderPipeline;
  createBuffer(descriptor: { size: number; usage: number; label?: string }): GPUBuffer;
  createTexture(descriptor: any): GPUTexture;
  createSampler(descriptor?: any): GPUSampler;
  createBindGroup(descriptor: any): GPUBindGroup;
  createCommandEncoder(descriptor?: any): GPUCommandEncoder;
  destroy(): void;
  readonly lost: Promise<{ reason: string; message: string }>;
}

interface GPUQueue {
  writeBuffer(
    buffer: GPUBuffer,
    bufferOffset: number,
    data: BufferSource | ArrayBufferView,
    dataOffset?: number,
    size?: number
  ): void;
  copyExternalImageToTexture(
    source: { source: ImageBitmap | HTMLImageElement | HTMLCanvasElement },
    destination: { texture: GPUTexture; origin?: number[] },
    copySize: number[]
  ): void;
  submit(commandBuffers: GPUCommandBuffer[]): void;
}

interface GPUBuffer {
  destroy(): void;
}

interface GPUTexture {
  createView(descriptor?: any): GPUTextureView;
  destroy(): void;
}

interface GPUTextureView {}
interface GPUSampler {}
interface GPUBindGroup {}
interface GPUShaderModule {}
interface GPURenderPipeline {
  getBindGroupLayout(index: number): any;
}

interface GPUCommandEncoder {
  beginRenderPass(descriptor: any): GPURenderPassEncoder;
  finish(): GPUCommandBuffer;
}

interface GPURenderPassEncoder {
  setPipeline(pipeline: GPURenderPipeline): void;
  setBindGroup(index: number, bindGroup: GPUBindGroup): void;
  draw(vertexCount: number, instanceCount?: number, firstVertex?: number, firstInstance?: number): void;
  end(): void;
}

interface GPUCanvasContext {
  configure(descriptor: {
    device: GPUDevice;
    format: GPUTextureFormat;
    alphaMode?: "opaque" | "premultiplied";
  }): void;
  getCurrentTexture(): GPUTexture;
}

interface HTMLCanvasElement {
  getContext(contextId: "webgpu"): GPUCanvasContext | null;
}


type GPUTextureFormat =
  | "rgba8unorm"
  | "rgba8unorm-srgb"
  | "bgra8unorm"
  | "bgra8unorm-srgb"
  | "rgba16float";

declare const GPUBufferUsage: {
  readonly MAP_READ: number;
  readonly MAP_WRITE: number;
  readonly COPY_SRC: number;
  readonly COPY_DST: number;
  readonly INDEX: number;
  readonly VERTEX: number;
  readonly UNIFORM: number;
  readonly STORAGE: number;
  readonly INDIRECT: number;
  readonly QUERY_RESOLVE: number;
};

declare const GPUTextureUsage: {
  readonly COPY_SRC: number;
  readonly COPY_DST: number;
  readonly TEXTURE_BINDING: number;
  readonly STORAGE_BINDING: number;
  readonly RENDER_ATTACHMENT: number;
};
