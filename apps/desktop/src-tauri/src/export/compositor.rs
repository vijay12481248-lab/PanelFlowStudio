// PanelFlow Studio — Headless Direct3D 12 / Vulkan GPU Compositor
// Compiles kenburns.wgsl headlessly and renders framebuffers with zero IPC memory overhead.

use std::borrow::Cow;
use std::sync::Arc;

pub const CAMERA_UNIFORMS_SIZE_BYTES: usize = 112;

#[repr(C)]
#[derive(Debug, Clone, Copy, serde::Serialize, serde::Deserialize)]
pub struct CameraUniforms {
    pub viewport_size: [f32; 2],
    pub source_size: [f32; 2],
    pub camera_center: [f32; 2],
    pub zoom: f32,
    pub rotation: f32,
    pub progress: f32,
    pub easing_type: u32,
    pub aspect_mode: u32,
    pub fill_policy: u32,
    pub source_crop: [f32; 4],
    pub backdrop_color: [f32; 4],
    pub backdrop_color_secondary: [f32; 4],
    pub blur_sigma: f32,
    pub transition_type: u32,
    pub transition_progress: f32,
    pub _padding: u32,
}

impl Default for CameraUniforms {
    fn default() -> Self {
        Self {
            viewport_size: [1920.0, 1080.0],
            source_size: [1920.0, 1080.0],
            camera_center: [0.5, 0.5],
            zoom: 1.0,
            rotation: 0.0,
            progress: 0.0,
            easing_type: 1, // SMOOTHSTEP
            aspect_mode: 0, // CONTAIN
            fill_policy: 1, // DUPLICATE_BLUR
            source_crop: [0.0, 0.0, 1.0, 1.0],
            backdrop_color: [0.05, 0.05, 0.07, 1.0],
            backdrop_color_secondary: [0.02, 0.02, 0.03, 1.0],
            blur_sigma: 18.0,
            transition_type: 0, // NONE
            transition_progress: 0.0,
            _padding: 0,
        }
    }
}

pub struct HeadlessCompositor {
    pub width: u32,
    pub height: u32,
    device: Arc<wgpu::Device>,
    queue: Arc<wgpu::Queue>,
    pipeline: wgpu::RenderPipeline,
    bind_group_layout: wgpu::BindGroupLayout,
    sampler: wgpu::Sampler,
    uniform_buffer: wgpu::Buffer,
    target_texture: wgpu::Texture,
    target_view: wgpu::TextureView,
    staging_buffer: wgpu::Buffer,
    padded_bytes_per_row: u32,
    dummy_texture: wgpu::Texture,
    _dummy_view: wgpu::TextureView,
}

impl HeadlessCompositor {
    pub fn new(width: u32, height: u32) -> Result<Self, String> {
        let instance = wgpu::Instance::default();

        let adapter = pollster::block_on(instance.request_adapter(&wgpu::RequestAdapterOptions {
            power_preference: wgpu::PowerPreference::HighPerformance,
            compatible_surface: None,
            force_fallback_adapter: false,
            apply_limit_buckets: false,
        }))
        .map_err(|e| format!("Headless GPU adapter request failed: {e:?}"))?;

        let (device, queue) = pollster::block_on(adapter.request_device(&wgpu::DeviceDescriptor {
            label: Some("PanelFlow Headless NVENC Compositor"),
            required_features: wgpu::Features::empty(),
            required_limits: wgpu::Limits::default(),
            memory_hints: wgpu::MemoryHints::Performance,
            ..Default::default()
        }))
        .map_err(|e| format!("Headless GPU device request failed: {e:?}"))?;

        let device = Arc::new(device);
        let queue = Arc::new(queue);

        // Load standalone kenburns.wgsl shader
        let shader_src = include_str!("../shaders/kenburns.wgsl");
        let shader_module = device.create_shader_module(wgpu::ShaderModuleDescriptor {
            label: Some("kenburns_shader"),
            source: wgpu::ShaderSource::Wgsl(Cow::Borrowed(shader_src)),
        });

        let bind_group_layout = device.create_bind_group_layout(&wgpu::BindGroupLayoutDescriptor {
            label: Some("kenburns_bind_group_layout"),
            entries: &[
                // Binding 0: CameraUniforms
                wgpu::BindGroupLayoutEntry {
                    binding: 0,
                    visibility: wgpu::ShaderStages::FRAGMENT,
                    ty: wgpu::BindingType::Buffer {
                        ty: wgpu::BufferBindingType::Uniform,
                        has_dynamic_offset: false,
                        min_binding_size: None,
                    },
                    count: None,
                },
                // Binding 1: source_texture
                wgpu::BindGroupLayoutEntry {
                    binding: 1,
                    visibility: wgpu::ShaderStages::FRAGMENT,
                    ty: wgpu::BindingType::Texture {
                        sample_type: wgpu::TextureSampleType::Float { filterable: true },
                        view_dimension: wgpu::TextureViewDimension::D2,
                        multisampled: false,
                    },
                    count: None,
                },
                // Binding 2: texture_sampler
                wgpu::BindGroupLayoutEntry {
                    binding: 2,
                    visibility: wgpu::ShaderStages::FRAGMENT,
                    ty: wgpu::BindingType::Sampler(wgpu::SamplerBindingType::Filtering),
                    count: None,
                },
                // Binding 3: transition_texture
                wgpu::BindGroupLayoutEntry {
                    binding: 3,
                    visibility: wgpu::ShaderStages::FRAGMENT,
                    ty: wgpu::BindingType::Texture {
                        sample_type: wgpu::TextureSampleType::Float { filterable: true },
                        view_dimension: wgpu::TextureViewDimension::D2,
                        multisampled: false,
                    },
                    count: None,
                },
            ],
        });

        let pipeline_layout = device.create_pipeline_layout(&wgpu::PipelineLayoutDescriptor {
            label: Some("kenburns_pipeline_layout"),
            bind_group_layouts: &[Some(&bind_group_layout)],
            immediate_size: 0,
        });

        let pipeline = device.create_render_pipeline(&wgpu::RenderPipelineDescriptor {
            label: Some("kenburns_pipeline"),
            layout: Some(&pipeline_layout),
            vertex: wgpu::VertexState {
                module: &shader_module,
                entry_point: Some("vs_main"),
                compilation_options: Default::default(),
                buffers: &[],
            },
            fragment: Some(wgpu::FragmentState {
                module: &shader_module,
                entry_point: Some("fs_main"),
                compilation_options: Default::default(),
                targets: &[Some(wgpu::ColorTargetState {
                    format: wgpu::TextureFormat::Rgba8Unorm,
                    blend: Some(wgpu::BlendState::ALPHA_BLENDING),
                    write_mask: wgpu::ColorWrites::ALL,
                })],
            }),
            primitive: wgpu::PrimitiveState {
                topology: wgpu::PrimitiveTopology::TriangleList,
                strip_index_format: None,
                front_face: wgpu::FrontFace::Ccw,
                cull_mode: None,
                unclipped_depth: false,
                polygon_mode: wgpu::PolygonMode::Fill,
                conservative: false,
            },
            depth_stencil: None,
            multisample: wgpu::MultisampleState::default(),
            multiview_mask: None,
            cache: None,
        });

        let sampler = device.create_sampler(&wgpu::SamplerDescriptor {
            label: Some("linear_sampler"),
            address_mode_u: wgpu::AddressMode::ClampToEdge,
            address_mode_v: wgpu::AddressMode::ClampToEdge,
            address_mode_w: wgpu::AddressMode::ClampToEdge,
            mag_filter: wgpu::FilterMode::Linear,
            min_filter: wgpu::FilterMode::Linear,
            mipmap_filter: wgpu::MipmapFilterMode::Linear,
            ..Default::default()
        });

        let uniform_buffer = device.create_buffer(&wgpu::BufferDescriptor {
            label: Some("uniform_buffer"),
            size: CAMERA_UNIFORMS_SIZE_BYTES as u64,
            usage: wgpu::BufferUsages::UNIFORM | wgpu::BufferUsages::COPY_DST,
            mapped_at_creation: false,
        });

        let target_texture = device.create_texture(&wgpu::TextureDescriptor {
            label: Some("target_render_texture"),
            size: wgpu::Extent3d {
                width,
                height,
                depth_or_array_layers: 1,
            },
            mip_level_count: 1,
            sample_count: 1,
            dimension: wgpu::TextureDimension::D2,
            format: wgpu::TextureFormat::Rgba8Unorm,
            usage: wgpu::TextureUsages::RENDER_ATTACHMENT | wgpu::TextureUsages::COPY_SRC,
            view_formats: &[],
        });
        let target_view = target_texture.create_view(&wgpu::TextureViewDescriptor::default());

        // Calculate 256-byte row alignment for buffer copy
        let unpadded_bytes_per_row = width * 4;
        let align = wgpu::COPY_BYTES_PER_ROW_ALIGNMENT;
        let padding = (align - (unpadded_bytes_per_row % align)) % align;
        let padded_bytes_per_row = unpadded_bytes_per_row + padding;
        let staging_buffer_size = (padded_bytes_per_row * height) as u64;

        let staging_buffer = device.create_buffer(&wgpu::BufferDescriptor {
            label: Some("staging_readback_buffer"),
            size: staging_buffer_size,
            usage: wgpu::BufferUsages::COPY_DST | wgpu::BufferUsages::MAP_READ,
            mapped_at_creation: false,
        });

        // 1x1 black dummy texture for when no transition image is active
        let dummy_texture = device.create_texture(&wgpu::TextureDescriptor {
            label: Some("dummy_1x1_black"),
            size: wgpu::Extent3d { width: 1, height: 1, depth_or_array_layers: 1 },
            mip_level_count: 1,
            sample_count: 1,
            dimension: wgpu::TextureDimension::D2,
            format: wgpu::TextureFormat::Rgba8Unorm,
            usage: wgpu::TextureUsages::TEXTURE_BINDING | wgpu::TextureUsages::COPY_DST,
            view_formats: &[],
        });
        queue.write_texture(
            dummy_texture.as_image_copy(),
            &[0, 0, 0, 255],
            wgpu::TexelCopyBufferLayout {
                offset: 0,
                bytes_per_row: Some(4),
                rows_per_image: Some(1),
            },
            wgpu::Extent3d { width: 1, height: 1, depth_or_array_layers: 1 },
        );
        let dummy_view = dummy_texture.create_view(&wgpu::TextureViewDescriptor::default());

        Ok(Self {
            width,
            height,
            device,
            queue,
            pipeline,
            bind_group_layout,
            sampler,
            uniform_buffer,
            target_texture,
            target_view,
            staging_buffer,
            padded_bytes_per_row,
            dummy_texture,
            _dummy_view: dummy_view,
        })
    }

    /// Renders a single frame to RGBA bytes ready for zero-copy piping to FFmpeg stdin
    pub fn render_frame(
        &mut self,
        uniforms: &CameraUniforms,
        source_rgba: &[u8],
        src_w: u32,
        src_h: u32,
        transition_rgba: Option<(&[u8], u32, u32)>,
    ) -> Result<Vec<u8>, String> {
        // 1. Upload Uniforms
        let uniform_slice: &[u8] = unsafe {
            std::slice::from_raw_parts(
                uniforms as *const CameraUniforms as *const u8,
                CAMERA_UNIFORMS_SIZE_BYTES,
            )
        };
        self.queue.write_buffer(&self.uniform_buffer, 0, uniform_slice);

        // 2. Upload Source Texture
        let source_texture = self.device.create_texture(&wgpu::TextureDescriptor {
            label: Some("source_frame_texture"),
            size: wgpu::Extent3d { width: src_w, height: src_h, depth_or_array_layers: 1 },
            mip_level_count: 1,
            sample_count: 1,
            dimension: wgpu::TextureDimension::D2,
            format: wgpu::TextureFormat::Rgba8Unorm,
            usage: wgpu::TextureUsages::TEXTURE_BINDING | wgpu::TextureUsages::COPY_DST,
            view_formats: &[],
        });
        self.queue.write_texture(
            source_texture.as_image_copy(),
            source_rgba,
            wgpu::TexelCopyBufferLayout {
                offset: 0,
                bytes_per_row: Some(src_w * 4),
                rows_per_image: Some(src_h),
            },
            wgpu::Extent3d { width: src_w, height: src_h, depth_or_array_layers: 1 },
        );
        let source_view = source_texture.create_view(&wgpu::TextureViewDescriptor::default());

        // 3. Upload Transition Texture (or fallback to dummy)
        let (transition_tex_hold, transition_view) = if let Some((t_bytes, t_w, t_h)) = transition_rgba {
            let tex = self.device.create_texture(&wgpu::TextureDescriptor {
                label: Some("transition_frame_texture"),
                size: wgpu::Extent3d { width: t_w, height: t_h, depth_or_array_layers: 1 },
                mip_level_count: 1,
                sample_count: 1,
                dimension: wgpu::TextureDimension::D2,
                format: wgpu::TextureFormat::Rgba8Unorm,
                usage: wgpu::TextureUsages::TEXTURE_BINDING | wgpu::TextureUsages::COPY_DST,
                view_formats: &[],
            });
            self.queue.write_texture(
                tex.as_image_copy(),
                t_bytes,
                wgpu::TexelCopyBufferLayout {
                    offset: 0,
                    bytes_per_row: Some(t_w * 4),
                    rows_per_image: Some(t_h),
                },
                wgpu::Extent3d { width: t_w, height: t_h, depth_or_array_layers: 1 },
            );
            let view = tex.create_view(&wgpu::TextureViewDescriptor::default());
            (Some(tex), view)
        } else {
            (None, self.dummy_texture.create_view(&wgpu::TextureViewDescriptor::default()))
        };

        // 4. Create Bind Group
        let bind_group = self.device.create_bind_group(&wgpu::BindGroupDescriptor {
            label: Some("kenburns_bind_group"),
            layout: &self.bind_group_layout,
            entries: &[
                wgpu::BindGroupEntry {
                    binding: 0,
                    resource: self.uniform_buffer.as_entire_binding(),
                },
                wgpu::BindGroupEntry {
                    binding: 1,
                    resource: wgpu::BindingResource::TextureView(&source_view),
                },
                wgpu::BindGroupEntry {
                    binding: 2,
                    resource: wgpu::BindingResource::Sampler(&self.sampler),
                },
                wgpu::BindGroupEntry {
                    binding: 3,
                    resource: wgpu::BindingResource::TextureView(&transition_view),
                },
            ],
        });

        // 5. Execute Fullscreen Render Pass
        let mut encoder = self.device.create_command_encoder(&wgpu::CommandEncoderDescriptor {
            label: Some("kenburns_render_encoder"),
        });

        {
            let mut pass = encoder.begin_render_pass(&wgpu::RenderPassDescriptor {
                label: Some("kenburns_pass"),
                color_attachments: &[Some(wgpu::RenderPassColorAttachment {
                    view: &self.target_view,
                    depth_slice: None,
                    resolve_target: None,
                    ops: wgpu::Operations {
                        load: wgpu::LoadOp::Clear(wgpu::Color::BLACK),
                        store: wgpu::StoreOp::Store,
                    },
                })],
                depth_stencil_attachment: None,
                timestamp_writes: None,
                occlusion_query_set: None,
                multiview_mask: None,
            });

            pass.set_pipeline(&self.pipeline);
            pass.set_bind_group(0, &bind_group, &[]);
            pass.draw(0..3, 0..1);
        }

        // 6. Copy Target Texture to Staging Buffer
        encoder.copy_texture_to_buffer(
            self.target_texture.as_image_copy(),
            wgpu::TexelCopyBufferInfo {
                buffer: &self.staging_buffer,
                layout: wgpu::TexelCopyBufferLayout {
                    offset: 0,
                    bytes_per_row: Some(self.padded_bytes_per_row),
                    rows_per_image: Some(self.height),
                },
            },
            wgpu::Extent3d {
                width: self.width,
                height: self.height,
                depth_or_array_layers: 1,
            },
        );

        self.queue.submit(std::iter::once(encoder.finish()));

        // 7. Read Back Mapped Buffer & Strip Row Padding
        let buffer_slice = self.staging_buffer.slice(..);
        let (sender, receiver) = std::sync::mpsc::channel();
        buffer_slice.map_async(wgpu::MapMode::Read, move |res| {
            let _ = sender.send(res);
        });

        // Poll device until buffer is mapped
        let _ = self.device.poll(wgpu::PollType::Wait {
            submission_index: None,
            timeout: None,
        });

        receiver
            .recv()
            .map_err(|e| format!("Buffer map channel error: {e:?}"))?
            .map_err(|e| format!("Buffer map async error: {e:?}"))?;

        let mapped_data = buffer_slice
            .get_mapped_range()
            .map_err(|e| format!("Failed to get mapped range: {e:?}"))?;
        let unpadded_bytes_per_row = (self.width * 4) as usize;
        let padded_bytes_per_row = self.padded_bytes_per_row as usize;
        let mut unpadded_rgba = Vec::with_capacity((self.width * self.height * 4) as usize);

        for row in 0..self.height as usize {
            let start = row * padded_bytes_per_row;
            let end = start + unpadded_bytes_per_row;
            unpadded_rgba.extend_from_slice(&mapped_data[start..end]);
        }

        drop(mapped_data);
        self.staging_buffer.unmap();
        drop(transition_tex_hold);

        Ok(unpadded_rgba)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_camera_uniforms_size_and_alignment() {
        assert_eq!(
            std::mem::size_of::<CameraUniforms>(),
            112,
            "CameraUniforms must be strictly 112 bytes for std140 WebGPU alignment"
        );
        assert_eq!(
            std::mem::size_of::<CameraUniforms>() % 16,
            0,
            "CameraUniforms must be a multiple of 16 bytes"
        );
    }

    #[test]
    fn test_headless_compositor_render_offscreen() {
        // Attempt creating a headless compositor (skips on CI environments without GPU)
        if let Ok(mut comp) = HeadlessCompositor::new(64, 64) {
            let uniforms = CameraUniforms::default();
            let red_pixels = vec![255, 0, 0, 255,  255, 0, 0, 255,
                                  255, 0, 0, 255,  255, 0, 0, 255]; // 2x2 red
            let res = comp.render_frame(&uniforms, &red_pixels, 2, 2, None);
            assert!(res.is_ok(), "Offscreen render must succeed: {:?}", res.err());
            let frame = res.unwrap();
            assert_eq!(frame.len(), 64 * 64 * 4, "Must output exact 64x64 RGBA byte buffer");
        }
    }

    #[test]
    fn test_headless_compositor_1080p_render_benchmark() {
        if let Ok(mut comp) = HeadlessCompositor::new(1920, 1080) {
            let uniforms = CameraUniforms::default();
            let red_pixels = vec![255, 0, 0, 255,  255, 0, 0, 255,
                                  255, 0, 0, 255,  255, 0, 0, 255];
            let start = std::time::Instant::now();
            let res = comp.render_frame(&uniforms, &red_pixels, 2, 2, None);
            let elapsed = start.elapsed();
            assert!(res.is_ok(), "1080p render must succeed: {:?}", res.err());
            let frame = res.unwrap();
            assert_eq!(frame.len(), 1920 * 1080 * 4);
            println!("[Benchmark] 1080p offscreen render pass took: {:?}", elapsed);
        }
    }

    #[test]
    fn test_headless_compositor_4k_render_benchmark() {
        if let Ok(mut comp) = HeadlessCompositor::new(3840, 2160) {
            let uniforms = CameraUniforms::default();
            let red_pixels = vec![255, 0, 0, 255,  255, 0, 0, 255,
                                  255, 0, 0, 255,  255, 0, 0, 255];
            let start = std::time::Instant::now();
            let res = comp.render_frame(&uniforms, &red_pixels, 2, 2, None);
            let elapsed = start.elapsed();
            assert!(res.is_ok(), "4K render must succeed: {:?}", res.err());
            let frame = res.unwrap();
            assert_eq!(frame.len(), 3840 * 2160 * 4);
            println!("[Benchmark] 4K offscreen render pass took: {:?}", elapsed);
        }
    }
}
