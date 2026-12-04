import React, { useRef, useEffect, useState, useCallback } from "react";
import { kenburnsShader } from "../../shaders/kenburnsShaderSource";
import {
  encodeCameraUniforms,
  CAMERA_UNIFORMS_SIZE_BYTES,
  type CameraUniformParams,
} from "../../shaders/uniforms";

export interface WebGPUViewportProps {
  params: CameraUniformParams;
  sourceImage: HTMLImageElement | ImageBitmap | null;
  transitionImage?: HTMLImageElement | ImageBitmap | null;
  className?: string;
  onError?: (error: Error) => void;
  onReady?: () => void;
}

export const WebGPUViewport: React.FC<WebGPUViewportProps> = ({
  params,
  sourceImage,
  transitionImage,
  className = "",
  onError,
  onReady,
}) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [isSupported, setIsSupported] = useState<boolean>(true);
  const [initError, setInitError] = useState<string | null>(null);

  // WebGPU Context & GPU handles
  const gpuContextRef = useRef<{
    device: GPUDevice;
    context: any;
    pipeline: GPURenderPipeline;
    uniformBuffer: GPUBuffer;
    sampler: GPUSampler;
    format: GPUTextureFormat;
    sourceTexture: GPUTexture | null;
    transitionTexture: GPUTexture | null;
    dummyTexture: GPUTexture;
    bindGroup: GPUBindGroup | null;
  } | null>(null);

  const rawUniformBufferRef = useRef<ArrayBuffer>(new ArrayBuffer(CAMERA_UNIFORMS_SIZE_BYTES));

  // Initialize WebGPU Device & Pipelines
  useEffect(() => {
    let active = true;

    async function initWebGPU() {
      if (typeof navigator === "undefined" || !("gpu" in navigator)) {
        setIsSupported(false);
        const err = new Error("WebGPU is not supported by this browser/runtime environment.");
        setInitError(err.message);
        onError?.(err);
        return;
      }

      try {
        const adapter = await navigator.gpu.requestAdapter({
          powerPreference: "high-performance",
        });

        if (!adapter) {
          throw new Error("Failed to acquire high-performance GPU adapter.");
        }

        const device = await adapter.requestDevice();

        if (!active || !canvasRef.current) return;

        const context = (canvasRef.current.getContext("webgpu") as unknown) as GPUCanvasContext | null;
        if (!context) {
          throw new Error("Unable to acquire WebGPU canvas context.");
        }

        const format = navigator.gpu.getPreferredCanvasFormat();
        context.configure({
          device,
          format,
          alphaMode: "premultiplied",
        });

        // Compile standalone WGSL shader module
        const shaderModule = device.createShaderModule({
          label: "PanelFlow KenBurns Motion Shader",
          code: kenburnsShader,
        });

        // Strict 112-byte uniform buffer
        const uniformBuffer = device.createBuffer({
          label: "CameraUniforms Buffer",
          size: CAMERA_UNIFORMS_SIZE_BYTES,
          usage: GPUBufferUsage.UNIFORM | GPUBufferUsage.COPY_DST,
        });

        // Bilinear texture sampler
        const sampler = device.createSampler({
          label: "Bilinear Texture Sampler",
          magFilter: "linear",
          minFilter: "linear",
        });

        // 1x1 black fallback texture for transition binding
        const dummyTexture = device.createTexture({
          label: "Dummy Fallback Texture",
          size: [1, 1, 1],
          format: "rgba8unorm",
          usage: GPUTextureUsage.TEXTURE_BINDING | GPUTextureUsage.COPY_DST,
        });

        const pipeline = device.createRenderPipeline({
          label: "KenBurns Render Pipeline",
          layout: "auto",
          vertex: {
            module: shaderModule,
            entryPoint: "vs_main",
          },
          fragment: {
            module: shaderModule,
            entryPoint: "fs_main",
            targets: [{ format }],
          },
          primitive: {
            topology: "triangle-list",
          },
        });

        // Listen for device loss
        device.lost.then((info) => {
          console.warn("[WebGPUViewport] Device lost:", info.message);
          if (active) {
            gpuContextRef.current = null;
            initWebGPU();
          }
        });

        gpuContextRef.current = {
          device,
          context,
          pipeline,
          uniformBuffer,
          sampler,
          format,
          sourceTexture: null,
          transitionTexture: null,
          dummyTexture,
          bindGroup: null,
        };

        setIsSupported(true);
        setInitError(null);
        onReady?.();
      } catch (err: any) {
        if (!active) return;
        setIsSupported(false);
        setInitError(err.message || String(err));
        onError?.(err);
      }
    }

    initWebGPU();

    return () => {
      active = false;
      const ctx = gpuContextRef.current;
      if (ctx) {
        ctx.uniformBuffer.destroy();
        ctx.dummyTexture.destroy();
        ctx.sourceTexture?.destroy();
        ctx.transitionTexture?.destroy();
        ctx.device.destroy();
        gpuContextRef.current = null;
      }
    };
  }, [onError, onReady]);

  // Upload or update source image texture
  useEffect(() => {
    const gpu = gpuContextRef.current;
    if (!gpu || !sourceImage) return;

    const width = "naturalWidth" in sourceImage ? sourceImage.naturalWidth : sourceImage.width;
    const height = "naturalHeight" in sourceImage ? sourceImage.naturalHeight : sourceImage.height;

    if (width <= 0 || height <= 0) return;

    try {
      gpu.sourceTexture?.destroy();
      const texture = gpu.device.createTexture({
        label: "Source Manga Panel Texture",
        size: [width, height, 1],
        format: "rgba8unorm",
        usage:
          GPUTextureUsage.TEXTURE_BINDING |
          GPUTextureUsage.COPY_DST |
          GPUTextureUsage.RENDER_ATTACHMENT,
      });

      gpu.device.queue.copyExternalImageToTexture(
        { source: sourceImage },
        { texture },
        [width, height]
      );

      gpu.sourceTexture = texture;
      gpu.bindGroup = null; // Invalidate bind group to recreate with new texture
    } catch (e) {
      console.error("[WebGPUViewport] Failed to upload source texture:", e);
    }
  }, [sourceImage]);

  // Upload or update transition image texture
  useEffect(() => {
    const gpu = gpuContextRef.current;
    if (!gpu || !transitionImage) return;

    const width = "naturalWidth" in transitionImage ? transitionImage.naturalWidth : transitionImage.width;
    const height = "naturalHeight" in transitionImage ? transitionImage.naturalHeight : transitionImage.height;

    if (width <= 0 || height <= 0) return;

    try {
      gpu.transitionTexture?.destroy();
      const texture = gpu.device.createTexture({
        label: "Transition Manga Panel Texture",
        size: [width, height, 1],
        format: "rgba8unorm",
        usage:
          GPUTextureUsage.TEXTURE_BINDING |
          GPUTextureUsage.COPY_DST |
          GPUTextureUsage.RENDER_ATTACHMENT,
      });

      gpu.device.queue.copyExternalImageToTexture(
        { source: transitionImage },
        { texture },
        [width, height]
      );

      gpu.transitionTexture = texture;
      gpu.bindGroup = null;
    } catch (e) {
      console.error("[WebGPUViewport] Failed to upload transition texture:", e);
    }
  }, [transitionImage]);

  // Render Pass Execution
  const renderFrame = useCallback(() => {
    const gpu = gpuContextRef.current;
    if (!gpu || !canvasRef.current) return;

    const currentTexture = gpu.sourceTexture || gpu.dummyTexture;
    const activeTransition = gpu.transitionTexture || gpu.dummyTexture;

    // Recreate bind group if invalidated
    if (!gpu.bindGroup) {
      gpu.bindGroup = gpu.device.createBindGroup({
        label: "KenBurns Render BindGroup",
        layout: gpu.pipeline.getBindGroupLayout(0),
        entries: [
          { binding: 0, resource: { buffer: gpu.uniformBuffer } },
          { binding: 1, resource: currentTexture.createView() },
          { binding: 2, resource: gpu.sampler },
          { binding: 3, resource: activeTransition.createView() },
        ],
      });
    }

    // Strict 112-byte uniform write
    const { floatView } = encodeCameraUniforms(params, rawUniformBufferRef.current);
    gpu.device.queue.writeBuffer(gpu.uniformBuffer, 0, floatView);

    // Command encoding
    const commandEncoder = gpu.device.createCommandEncoder({
      label: "KenBurns Frame CommandEncoder",
    });

    const textureView = gpu.context.getCurrentTexture().createView();
    const renderPass = commandEncoder.beginRenderPass({
      label: "KenBurns Viewport RenderPass",
      colorAttachments: [
        {
          view: textureView,
          clearValue: { r: 0.0, g: 0.0, b: 0.0, a: 1.0 },
          loadOp: "clear",
          storeOp: "store",
        },
      ],
    });

    renderPass.setPipeline(gpu.pipeline);
    renderPass.setBindGroup(0, gpu.bindGroup);
    // Draw 3 vertices for fullscreen triangle
    renderPass.draw(3, 1, 0, 0);
    renderPass.end();

    gpu.device.queue.submit([commandEncoder.finish()]);
  }, [params]);

  // Trigger render on param change or animation frame
  useEffect(() => {
    let animId: number;
    const renderLoop = () => {
      renderFrame();
    };
    animId = requestAnimationFrame(renderLoop);
    return () => cancelAnimationFrame(animId);
  }, [renderFrame]);

  if (!isSupported) {
    return (
      <div
        className={`flex flex-col items-center justify-center p-6 bg-neutral-900 border border-neutral-800 text-neutral-300 rounded ${className}`}
        style={{ width: params.viewportWidth || 640, height: params.viewportHeight || 360 }}
      >
        <span className="text-amber-400 font-medium mb-1">WebGPU Acceleration Unavailable</span>
        <p className="text-xs text-neutral-400 text-center max-w-sm">
          {initError || "Your graphics driver does not support Direct3D 12 WebGPU in this WebView."}
        </p>
      </div>
    );
  }

  return (
    <canvas
      ref={canvasRef}
      width={params.viewportWidth || 1920}
      height={params.viewportHeight || 1080}
      className={`block w-full h-full object-contain ${className}`}
      style={{
        aspectRatio: `${params.viewportWidth || 16}/${params.viewportHeight || 9}`,
      }}
    />
  );
};
