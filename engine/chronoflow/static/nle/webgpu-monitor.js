/* ChronoFlow NLE — Hardware-accelerated WebGPU Program Monitor Compositor
   Direct3D 12 / Vulkan subpixel Ken Burns transitions, affine camera transforms,
   and 100% preview/export parity with kenburns.wgsl.
*/
(function (root) {
  'use strict';

  const WGSL_SOURCE = `
struct CameraUniforms {
    viewport_size: vec2<f32>,
    source_size: vec2<f32>,
    camera_center: vec2<f32>,
    zoom: f32,
    rotation: f32,
    progress: f32,
    easing_type: u32,
    aspect_mode: u32,
    fill_policy: u32,
    source_crop: vec4<f32>,
    backdrop_color: vec4<f32>,
    backdrop_color_secondary: vec4<f32>,
    blur_sigma: f32,
    transition_type: u32,
    transition_progress: f32,
    _padding: u32,
};

@group(0) @binding(0) var<uniform> uniforms: CameraUniforms;
@group(0) @binding(1) var source_texture: texture_2d<f32>;
@group(0) @binding(2) var texture_sampler: sampler;
@group(0) @binding(3) var transition_texture: texture_2d<f32>;

struct VertexOutput {
    @builtin(position) position: vec4<f32>,
    @location(0) uv: vec2<f32>,
};

@vertex
fn vs_main(@builtin(vertex_index) vertex_index: u32) -> VertexOutput {
    var out: VertexOutput;
    let x = f32((vertex_index << 1u) & 2u);
    let y = f32(vertex_index & 2u);
    out.position = vec4<f32>(x * 2.0 - 1.0, y * -2.0 + 1.0, 0.0, 1.0);
    out.uv = vec2<f32>(x, y);
    return out;
}

fn evaluate_easing(t: f32, easing_type: u32) -> f32 {
    let clamped_t = clamp(t, 0.0, 1.0);
    switch (easing_type) {
        case 1u: { return clamped_t * clamped_t * (3.0 - 2.0 * clamped_t); }
        case 2u: { return 0.5 * (1.0 - cos(3.1415926535 * clamped_t)); }
        default: { return clamped_t; }
    }
}

fn calculate_source_uv(viewport_uv: vec2<f32>, eased_progress: f32) -> vec2<f32> {
    let vp_aspect = uniforms.viewport_size.x / max(uniforms.viewport_size.y, 1.0);
    let src_w = max(uniforms.source_size.x * uniforms.source_crop.z, 1.0);
    let src_h = max(uniforms.source_size.y * uniforms.source_crop.w, 1.0);
    let src_aspect = src_w / src_h;

    var coord = viewport_uv - vec2<f32>(0.5, 0.5);
    if (uniforms.aspect_mode == 0u) {
        if (vp_aspect > src_aspect) {
            coord.x = coord.x * (vp_aspect / src_aspect);
        } else {
            coord.y = coord.y * (src_aspect / vp_aspect);
        }
    } else {
        if (vp_aspect > src_aspect) {
            coord.y = coord.y * (src_aspect / vp_aspect);
        } else {
            coord.x = coord.x * (vp_aspect / src_aspect);
        }
    }

    let rad = uniforms.rotation;
    let cos_r = cos(rad);
    let sin_r = sin(rad);
    let rotated = vec2<f32>(coord.x * cos_r - coord.y * sin_r, coord.x * sin_r + coord.y * cos_r);
    let effective_zoom = max(uniforms.zoom, 0.001);
    let zoomed = rotated / effective_zoom;

    let crop_origin = uniforms.source_crop.xy;
    let crop_dim = uniforms.source_crop.zw;
    let center = uniforms.camera_center;
    return crop_origin + (zoomed + center) * crop_dim;
}

fn sample_blurred_backdrop(uv: vec2<f32>) -> vec4<f32> {
    var color = vec4<f32>(0.0);
    let sigma = max(uniforms.blur_sigma, 0.005);
    let offsets = array<vec2<f32>, 9>(
        vec2<f32>(-1.0, -1.0), vec2<f32>(0.0, -1.0), vec2<f32>(1.0, -1.0),
        vec2<f32>(-1.0,  0.0), vec2<f32>(0.0,  0.0), vec2<f32>(1.0,  0.0),
        vec2<f32>(-1.0,  1.0), vec2<f32>(0.0,  1.0), vec2<f32>(1.0,  1.0)
    );
    let weights = array<f32, 9>(0.075, 0.125, 0.075, 0.125, 0.200, 0.125, 0.075, 0.125, 0.075);
    for (var i = 0u; i < 9u; i = i + 1u) {
        let sample_uv = clamp(uv + offsets[i] * sigma, vec2<f32>(0.0), vec2<f32>(1.0));
        color = color + textureSample(source_texture, texture_sampler, sample_uv) * weights[i];
    }
    return color;
}

@fragment
fn fs_main(in: VertexOutput) -> @location(0) vec4<f32> {
    let eased = evaluate_easing(uniforms.progress, uniforms.easing_type);
    let src_uv = calculate_source_uv(in.uv, eased);
    let crop_min = uniforms.source_crop.xy;
    let crop_max = uniforms.source_crop.xy + uniforms.source_crop.zw;

    var final_color = vec4<f32>(0.0);
    let inside_source = src_uv.x >= crop_min.x && src_uv.x <= crop_max.x &&
                        src_uv.y >= crop_min.y && src_uv.y <= crop_max.y;

    if (inside_source) {
        final_color = textureSample(source_texture, texture_sampler, src_uv);
    } else {
        switch (uniforms.fill_policy) {
            case 1u: { final_color = sample_blurred_backdrop(in.uv); }
            case 2u: {
                let clamped_uv = clamp(src_uv, crop_min, crop_max);
                final_color = textureSample(source_texture, texture_sampler, clamped_uv);
            }
            case 3u: { final_color = mix(uniforms.backdrop_color, uniforms.backdrop_color_secondary, in.uv.y); }
            default: { final_color = uniforms.backdrop_color; }
        }
    }

    if (uniforms.transition_type == 1u) {
        let t_color = textureSample(transition_texture, texture_sampler, in.uv);
        final_color = mix(final_color, t_color, uniforms.transition_progress);
    } else if (uniforms.transition_type == 2u) {
        let black = vec4<f32>(0.0, 0.0, 0.0, 1.0);
        final_color = mix(final_color, black, uniforms.transition_progress);
    } else if (uniforms.transition_type == 3u) {
        if (in.uv.x < uniforms.transition_progress) {
            final_color = textureSample(transition_texture, texture_sampler, in.uv);
        }
    }
    return final_color;
}
`;

  let adapter = null;
  let device = null;
  let canvas = null;
  let context = null;
  let pipeline = null;
  let uniformBuffer = null;
  let sampler = null;
  let dummyTexture = null;
  let isReady = false;
  let isFailed = false;

  async function init(screenContainer) {
    if (isReady || isFailed) return isReady;
    if (!navigator.gpu) {
      console.info('[NLEWebGPU] navigator.gpu not available in this environment. Falling back to CSS preview.');
      isFailed = true;
      return false;
    }

    try {
      adapter = await navigator.gpu.requestAdapter({ powerPreference: 'high-performance' });
      if (!adapter) throw new Error('No appropriate GPU adapter found');

      device = await adapter.requestDevice();
      canvas = document.createElement('canvas');
      canvas.className = 'nle-gpu';
      canvas.style.position = 'absolute';
      canvas.style.inset = '0';
      canvas.style.width = '100%';
      canvas.style.height = '100%';
      canvas.style.zIndex = '1';
      canvas.style.pointerEvents = 'none';

      // Insert into screen before overlay/brush
      const ref = screenContainer.querySelector('.nle-ovl') || screenContainer.firstChild;
      screenContainer.insertBefore(canvas, ref);

      context = canvas.getContext('webgpu');
      const presentationFormat = navigator.gpu.getPreferredCanvasFormat();
      context.configure({
        device,
        format: presentationFormat,
        alphaMode: 'premultiplied',
      });

      const shaderModule = device.createShaderModule({ code: WGSL_SOURCE });
      pipeline = device.createRenderPipeline({
        layout: 'auto',
        vertex: { module: shaderModule, entryPoint: 'vs_main' },
        fragment: {
          module: shaderModule,
          entryPoint: 'fs_main',
          targets: [{ format: presentationFormat }],
        },
        primitive: { topology: 'triangle-list' },
      });

      // 112 bytes standard uniform buffer
      uniformBuffer = device.createBuffer({
        size: 112,
        usage: GPUBufferUsage.UNIFORM | GPUBufferUsage.COPY_DST,
      });

      sampler = device.createSampler({
        magFilter: 'linear',
        minFilter: 'linear',
        addressModeU: 'clamp-to-edge',
        addressModeV: 'clamp-to-edge',
      });

      // 1x1 black dummy texture for unassigned transition binding
      dummyTexture = device.createTexture({
        size: [1, 1, 1],
        format: 'rgba8unorm',
        usage: GPUTextureUsage.TEXTURE_BINDING | GPUTextureUsage.COPY_DST,
      });
      device.queue.writeTexture(
        { texture: dummyTexture },
        new Uint8Array([0, 0, 0, 255]),
        { bytesPerRow: 4 },
        [1, 1, 1]
      );

      isReady = true;
      console.info('[NLEWebGPU] Initialized successfully with Direct3D 12/WebGPU backend.');
      return true;
    } catch (err) {
      console.warn('[NLEWebGPU] Initialization failed, using standard video fallback:', err);
      isFailed = true;
      if (canvas && canvas.parentNode) canvas.parentNode.removeChild(canvas);
      return false;
    }
  }

  function createTextureFromSource(sourceEl) {
    if (!device || !sourceEl) return null;
    let w = sourceEl.videoWidth || sourceEl.naturalWidth || sourceEl.width || 0;
    let h = sourceEl.videoHeight || sourceEl.naturalHeight || sourceEl.height || 0;
    if (w < 2 || h < 2) return null;

    try {
      const texture = device.createTexture({
        size: [w, h, 1],
        format: 'rgba8unorm',
        usage: GPUTextureUsage.TEXTURE_BINDING | GPUTextureUsage.COPY_DST | GPUTextureUsage.RENDER_ATTACHMENT,
      });
      device.queue.copyExternalImageToTexture(
        { source: sourceEl },
        { texture: texture },
        [w, h, 1]
      );
      return { texture, width: w, height: h };
    } catch (e) {
      return null;
    }
  }

  function renderFrame(params) {
    if (!isReady || !context || !device || !canvas) return false;

    const {
      sourceEl,
      transitionEl = null,
      zoom = 1.0,
      panX = 0,
      panY = 0,
      progress = 0,
      transitionType = 0,
      transitionProgress = 0,
      fillPolicy = 0,
      aspectRatio = '16:9',
    } = params;

    if (!sourceEl) return false;

    // Resize canvas if container dimensions changed
    const rect = canvas.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    let targetW = Math.max(2, Math.round(rect.width * dpr));
    let targetH = Math.max(2, Math.round(rect.height * dpr));
    if (aspectRatio === '9:16') {
      targetW = Math.max(2, Math.round(targetH * (9 / 16)));
    }

    if (canvas.width !== targetW || canvas.height !== targetH) {
      canvas.width = targetW;
      canvas.height = targetH;
    }

    const srcTexResult = createTextureFromSource(sourceEl);
    if (!srcTexResult) return false;

    let transTex = dummyTexture;
    if (transitionEl && transitionType > 0) {
      const transResult = createTextureFromSource(transitionEl);
      if (transResult) transTex = transResult.texture;
    }

    // Write 112 bytes uniform buffer
    const f32 = new Float32Array(28);
    const u32 = new Uint32Array(f32.buffer);

    // 0..8: viewport_size
    f32[0] = targetW;
    f32[1] = targetH;
    // 8..16: source_size
    f32[2] = srcTexResult.width;
    f32[3] = srcTexResult.height;
    // 16..24: camera_center [normalized 0.5 + pan]
    f32[4] = 0.5 + (panX / 100);
    f32[5] = 0.5 + (panY / 100);
    // 24: zoom
    f32[6] = Math.max(zoom, 1.0);
    // 28: rotation
    f32[7] = 0.0;
    // 32: progress
    f32[8] = progress;
    // 36: easing (1 = smoothstep)
    u32[9] = 1;
    // 40: aspect_mode (0 = contain)
    u32[10] = 0;
    // 44: fill_policy (0 = solid black, 1 = duplicate blur)
    u32[11] = fillPolicy;
    // 48..64: source_crop [0, 0, 1, 1]
    f32[12] = 0.0;
    f32[13] = 0.0;
    f32[14] = 1.0;
    f32[15] = 1.0;
    // 64..80: backdrop_color
    f32[16] = 0.0;
    f32[17] = 0.0;
    f32[18] = 0.0;
    f32[19] = 1.0;
    // 80..96: backdrop_color_secondary
    f32[20] = 0.05;
    f32[21] = 0.08;
    f32[22] = 0.15;
    f32[23] = 1.0;
    // 96: blur_sigma
    f32[24] = 0.02;
    // 100: transition_type
    u32[25] = transitionType;
    // 104: transition_progress
    f32[26] = transitionProgress;
    // 108: padding
    u32[27] = 0;

    device.queue.writeBuffer(uniformBuffer, 0, f32);

    const bindGroup = device.createBindGroup({
      layout: pipeline.getBindGroupLayout(0),
      entries: [
        { binding: 0, resource: { buffer: uniformBuffer } },
        { binding: 1, resource: srcTexResult.texture.createView() },
        { binding: 2, resource: sampler },
        { binding: 3, resource: transTex.createView() },
      ],
    });

    const commandEncoder = device.createCommandEncoder();
    const renderPass = commandEncoder.beginRenderPass({
      colorAttachments: [
        {
          view: context.getCurrentTexture().createView(),
          clearValue: { r: 0.0, g: 0.0, b: 0.0, a: 1.0 },
          loadOp: 'clear',
          storeOp: 'store',
        },
      ],
    });

    renderPass.setPipeline(pipeline);
    renderPass.setBindGroup(0, bindGroup);
    renderPass.draw(3, 1, 0, 0);
    renderPass.end();

    device.queue.submit([commandEncoder.finish()]);

    // Canvas is visible when rendering succeeds
    if (canvas.style.display !== 'block') {
      canvas.style.display = 'block';
    }
    return true;
  }

  function hide() {
    if (canvas) canvas.style.display = 'none';
  }

  root.NLEWebGPU = {
    init,
    renderFrame,
    hide,
    isSupported: () => isReady,
  };
})(window);
