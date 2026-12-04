// PanelFlow Studio — WGSL Ken Burns Motion & Compositing Shader Source
// Generated from standalone portable kenburns.wgsl for Universal WebGPU and Node/Vite runtimes

export const kenburnsShader = `// PanelFlow Studio — Standalone Portable Ken Burns Motion & Compositing Shader
// WGSL (WebGPU Shading Language) — Strict 16-byte aligned Uniform Buffer Layout
// Compatible with both In-WebView2 WebGPU and Native Rust wgpu (Milestone 5)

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
        case 1u: {
            return clamped_t * clamped_t * (3.0 - 2.0 * clamped_t);
        }
        case 2u: {
            let pi = 3.14159265358979323846;
            return 0.5 * (1.0 - cos(pi * clamped_t));
        }
        default: {
            return clamped_t;
        }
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
    let rotated = vec2<f32>(
        coord.x * cos_r - coord.y * sin_r,
        coord.x * sin_r + coord.y * cos_r
    );

    let effective_zoom = max(uniforms.zoom, 0.001);
    let zoomed = rotated / effective_zoom;

    let crop_origin = uniforms.source_crop.xy;
    let crop_dim = uniforms.source_crop.zw;
    let center = uniforms.camera_center;

    let local_uv = zoomed + center;
    let final_uv = crop_origin + local_uv * crop_dim;
    return final_uv;
}

fn sample_blurred_backdrop(uv: vec2<f32>) -> vec4<f32> {
    var color = vec4<f32>(0.0);
    let sigma = max(uniforms.blur_sigma, 0.005);
    let offsets = array<vec2<f32>, 9>(
        vec2<f32>(-1.0, -1.0), vec2<f32>(0.0, -1.0), vec2<f32>(1.0, -1.0),
        vec2<f32>(-1.0,  0.0), vec2<f32>(0.0,  0.0), vec2<f32>(1.0,  0.0),
        vec2<f32>(-1.0,  1.0), vec2<f32>(0.0,  1.0), vec2<f32>(1.0,  1.0)
    );
    let weights = array<f32, 9>(
        0.075, 0.125, 0.075,
        0.125, 0.200, 0.125,
        0.075, 0.125, 0.075
    );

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
            case 1u: {
                final_color = sample_blurred_backdrop(in.uv);
            }
            case 2u: {
                let clamped_uv = clamp(src_uv, crop_min, crop_max);
                final_color = textureSample(source_texture, texture_sampler, clamped_uv);
            }
            case 3u: {
                final_color = mix(uniforms.backdrop_color, uniforms.backdrop_color_secondary, in.uv.y);
            }
            default: {
                final_color = uniforms.backdrop_color;
            }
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
