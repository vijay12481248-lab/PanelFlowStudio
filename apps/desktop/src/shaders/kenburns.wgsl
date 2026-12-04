// PanelFlow Studio — Standalone Portable Ken Burns Motion & Compositing Shader
// WGSL (WebGPU Shading Language) — Strict 16-byte aligned Uniform Buffer Layout
// Compatible with both In-WebView2 WebGPU and Native Rust wgpu (Milestone 5)

struct CameraUniforms {
    // Offset 0 (size 8): Viewport dimensions in physical pixels [width, height]
    viewport_size: vec2<f32>,
    // Offset 8 (size 8): Source asset dimensions in pixels [width, height]
    source_size: vec2<f32>,
    
    // Offset 16 (size 8): Normalized camera center [center_x, center_y] (0.5, 0.5 = center)
    camera_center: vec2<f32>,
    // Offset 24 (size 4): Zoom scale factor (>= 1.0)
    zoom: f32,
    // Offset 28 (size 4): Rotation angle in radians
    rotation: f32,
    
    // Offset 32 (size 4): Normalized motion progress [0.0 .. 1.0]
    progress: f32,
    // Offset 36 (size 4): Easing enum (0 = LINEAR, 1 = SMOOTHSTEP, 2 = EASE_IN_OUT)
    easing_type: u32,
    // Offset 40 (size 4): Aspect fit mode (0 = CONTAIN, 1 = COVER)
    aspect_mode: u32,
    // Offset 44 (size 4): Fill policy (0 = SOLID_COLOR, 1 = DUPLICATE_BLUR, 2 = EDGE_STRETCH, 3 = GRADIENT)
    fill_policy: u32,
    
    // Offset 48 (size 16): Source crop rect in normalized coordinates: [x, y, width, height]
    source_crop: vec4<f32>,
    
    // Offset 64 (size 16): Backdrop primary color (RGBA)
    backdrop_color: vec4<f32>,
    
    // Offset 80 (size 16): Backdrop secondary gradient color (RGBA)
    backdrop_color_secondary: vec4<f32>,
    
    // Offset 96 (size 4): Blur intensity / sigma normalized to canvas height
    blur_sigma: f32,
    // Offset 100 (size 4): Transition type (0 = NONE, 1 = CROSS_DISSOLVE, 2 = FADE_TO_BLACK, 3 = SLIDE_IN)
    transition_type: u32,
    // Offset 104 (size 4): Transition progress [0.0 .. 1.0]
    transition_progress: f32,
    // Offset 108 (size 4): 16-byte alignment padding
    _padding: u32,
    // Total struct size = 112 bytes (7 * 16 bytes)
};

@group(0) @binding(0) var<uniform> uniforms: CameraUniforms;
@group(0) @binding(1) var source_texture: texture_2d<f32>;
@group(0) @binding(2) var texture_sampler: sampler;
@group(0) @binding(3) var transition_texture: texture_2d<f32>;

struct VertexOutput {
    @builtin(position) position: vec4<f32>,
    @location(0) uv: vec2<f32>,
};

// Fullscreen triangle covering clip-space [-1, 1] without vertex buffer overhead
@vertex
fn vs_main(@builtin(vertex_index) vertex_index: u32) -> VertexOutput {
    var out: VertexOutput;
    let x = f32((vertex_index << 1u) & 2u);
    let y = f32(vertex_index & 2u);
    out.position = vec4<f32>(x * 2.0 - 1.0, y * -2.0 + 1.0, 0.0, 1.0);
    out.uv = vec2<f32>(x, y);
    return out;
}

// Rational easing curves implemented mathematically
fn evaluate_easing(t: f32, easing_type: u32) -> f32 {
    let clamped_t = clamp(t, 0.0, 1.0);
    switch (easing_type) {
        case 1u: {
            // SMOOTHSTEP: 3t^2 - 2t^3
            return clamped_t * clamped_t * (3.0 - 2.0 * clamped_t);
        }
        case 2u: {
            // EASE_IN_OUT (Sine curve): 0.5 * (1 - cos(pi * t))
            let pi = 3.14159265358979323846;
            return 0.5 * (1.0 - cos(pi * clamped_t));
        }
        default: {
            // LINEAR
            return clamped_t;
        }
    }
}

// Subpixel camera transform matrix calculation
fn calculate_source_uv(viewport_uv: vec2<f32>, eased_progress: f32) -> vec2<f32> {
    let vp_aspect = uniforms.viewport_size.x / max(uniforms.viewport_size.y, 1.0);
    let src_w = max(uniforms.source_size.x * uniforms.source_crop.z, 1.0);
    let src_h = max(uniforms.source_size.y * uniforms.source_crop.w, 1.0);
    let src_aspect = src_w / src_h;

    // Viewport-relative coordinates centered at origin [-0.5 .. 0.5]
    var coord = viewport_uv - vec2<f32>(0.5, 0.5);

    // Correct for aspect ratio differences between viewport and asset
    if (uniforms.aspect_mode == 0u) {
        // CONTAIN (Letterbox / Pillarbox)
        if (vp_aspect > src_aspect) {
            coord.x = coord.x * (vp_aspect / src_aspect);
        } else {
            coord.y = coord.y * (src_aspect / vp_aspect);
        }
    } else {
        // COVER (Fill bleed)
        if (vp_aspect > src_aspect) {
            coord.y = coord.y * (src_aspect / vp_aspect);
        } else {
            coord.x = coord.x * (vp_aspect / src_aspect);
        }
    }

    // Apply 2D camera rotation
    let rad = uniforms.rotation;
    let cos_r = cos(rad);
    let sin_r = sin(rad);
    let rotated = vec2<f32>(
        coord.x * cos_r - coord.y * sin_r,
        coord.x * sin_r + coord.y * cos_r
    );

    // Apply camera zoom (scaling about center)
    let effective_zoom = max(uniforms.zoom, 0.001);
    let zoomed = rotated / effective_zoom;

    // Translate to normalized source crop coordinates
    let crop_origin = uniforms.source_crop.xy;
    let crop_dim = uniforms.source_crop.zw;
    let center = uniforms.camera_center;

    let local_uv = zoomed + center;
    let final_uv = crop_origin + local_uv * crop_dim;
    return final_uv;
}

// Multi-tap duplicate blur for pillarbox/letterbox background fill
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

    // Check if current fragment falls within illustrated panel bounds
    let inside_source = src_uv.x >= crop_min.x && src_uv.x <= crop_max.x &&
                        src_uv.y >= crop_min.y && src_uv.y <= crop_max.y;

    if (inside_source) {
        // High-fidelity filtered texture sample
        final_color = textureSample(source_texture, texture_sampler, src_uv);
    } else {
        // Background fill policy execution
        switch (uniforms.fill_policy) {
            case 1u: {
                // DUPLICATE_BLUR (Panel backdrop fill)
                final_color = sample_blurred_backdrop(in.uv);
            }
            case 2u: {
                // EDGE_STRETCH
                let clamped_uv = clamp(src_uv, crop_min, crop_max);
                final_color = textureSample(source_texture, texture_sampler, clamped_uv);
            }
            case 3u: {
                // GRADIENT (Vertical linear interpolation between primary and secondary colors)
                final_color = mix(uniforms.backdrop_color, uniforms.backdrop_color_secondary, in.uv.y);
            }
            default: {
                // SOLID_COLOR
                final_color = uniforms.backdrop_color;
            }
        }
    }

    // Post-process transitions
    if (uniforms.transition_type == 1u) {
        // CROSS_DISSOLVE
        let t_color = textureSample(transition_texture, texture_sampler, in.uv);
        final_color = mix(final_color, t_color, uniforms.transition_progress);
    } else if (uniforms.transition_type == 2u) {
        // FADE_TO_BLACK
        let black = vec4<f32>(0.0, 0.0, 0.0, 1.0);
        final_color = mix(final_color, black, uniforms.transition_progress);
    } else if (uniforms.transition_type == 3u) {
        // SLIDE_IN (Horizontal wipe)
        if (in.uv.x < uniforms.transition_progress) {
            final_color = textureSample(transition_texture, texture_sampler, in.uv);
        }
    }

    return final_color;
}
