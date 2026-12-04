// PanelFlow Studio — Zero-IPC Streaming Pipeline to FFmpeg NVENC
// Streams rendered offscreen RGBA framebuffers directly into child ffmpeg stdin via OS anonymous pipe.

use std::io::Write;
use std::path::Path;
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use serde::{Deserialize, Serialize};

use super::compositor::{CameraUniforms, HeadlessCompositor};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ExportScenePlan {
    pub id: String,
    pub source_image_path: String,
    pub next_image_path: Option<String>,
    pub duration_sec: f32,
    pub camera_preset: String,
    pub zoom_start: f32,
    pub zoom_end: f32,
    pub pan_x_start: f32,
    pub pan_x_end: f32,
    pub pan_y_start: f32,
    pub pan_y_end: f32,
    pub transition_type: u32,
    pub transition_duration_sec: f32,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct ExportJobParams {
    pub project_id: String,
    pub output_path: String,
    pub width: u32,
    pub height: u32,
    pub fps: u32,
    pub bitrate_kbps: u32,
    pub use_nvenc: bool,
    pub audio_file_path: Option<String>,
    pub scenes: Vec<ExportScenePlan>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RenderProgressPayload {
    pub project_id: String,
    pub progress: f32,
    pub current_frame: u64,
    pub total_frames: u64,
    pub status: String,
    pub error: Option<String>,
}

pub struct FfmpegNvencStreamer {
    child: Child,
    stdin: ChildStdin,
}

impl FfmpegNvencStreamer {
    pub fn spawn(
        output_path: &Path,
        width: u32,
        height: u32,
        fps: u32,
        bitrate_kbps: u32,
        use_nvenc: bool,
        audio_path: Option<&Path>,
    ) -> Result<Self, String> {
        let mut cmd = Command::new("ffmpeg");

        // Overwrite output
        cmd.arg("-y");

        // Raw video input stream from stdin
        cmd.arg("-f").arg("rawvideo")
            .arg("-pix_fmt").arg("rgba")
            .arg("-s").arg(format!("{width}x{height}"))
            .arg("-r").arg(fps.to_string())
            .arg("-i").arg("-"); // STDIN

        // Optional Audio input
        if let Some(audio) = audio_path {
            if audio.exists() {
                cmd.arg("-i").arg(audio);
            }
        }

        // Hardware NVENC or x264 fallback
        if use_nvenc {
            cmd.arg("-c:v").arg("h264_nvenc")
                .arg("-preset").arg("p4")
                .arg("-b:v").arg(format!("{bitrate_kbps}k"))
                .arg("-pix_fmt").arg("yuv420p");
        } else {
            cmd.arg("-c:v").arg("libx264")
                .arg("-preset").arg("medium")
                .arg("-b:v").arg(format!("{bitrate_kbps}k"))
                .arg("-pix_fmt").arg("yuv420p");
        }

        if audio_path.is_some() {
            cmd.arg("-c:a").arg("aac")
                .arg("-b:a").arg("192k")
                .arg("-shortest");
        }

        cmd.arg(output_path);

        cmd.stdin(Stdio::piped())
            .stdout(Stdio::null())
            .stderr(Stdio::piped());

        let mut child = cmd.spawn().map_err(|e| format!("Failed to spawn ffmpeg: {e:?}"))?;
        let stdin = child.stdin.take().ok_or("Failed to capture ffmpeg stdin")?;

        Ok(Self { child, stdin })
    }

    /// Pushes uncompressed RGBA frame directly into ffmpeg stdin with ZERO Tauri IPC memory copy
    pub fn push_frame(&mut self, rgba_frame: &[u8]) -> Result<(), String> {
        self.stdin
            .write_all(rgba_frame)
            .map_err(|e| format!("Failed to write frame to ffmpeg stdin: {e:?}"))
    }

    pub fn finish(mut self) -> Result<(), String> {
        drop(self.stdin); // Close stdin to signal EOF to ffmpeg
        let status = self
            .child
            .wait()
            .map_err(|e| format!("FFmpeg execution error: {e:?}"))?;

        if !status.success() {
            return Err(format!("FFmpeg exited with non-zero status: {status}"));
        }
        Ok(())
    }
}

/// Helper to load an image file from disk and return (rgba_bytes, width, height)
fn load_image_rgba(path: &Path) -> Result<(Vec<u8>, u32, u32), String> {
    let img = image::open(path).map_err(|e| format!("Failed to open image at {path:?}: {e:?}"))?;
    let rgba = img.to_rgba8();
    let (w, h) = rgba.dimensions();
    Ok((rgba.into_raw(), w, h))
}

/// Executes full video composition export using native Headless wgpu and FFmpeg NVENC
pub fn render_video_export<F>(
    params: ExportJobParams,
    cancel_flag: Arc<AtomicBool>,
    mut on_progress: F,
) -> Result<(), String>
where
    F: FnMut(RenderProgressPayload),
{
    let fps = params.fps.max(1);
    let mut total_frames: u64 = 0;
    for scene in &params.scenes {
        let frames = (scene.duration_sec.max(0.1) * fps as f32).round() as u64;
        total_frames += frames.max(1);
    }

    if total_frames == 0 {
        return Err("No frames to render: empty scene list".to_string());
    }

    // 1. Initialize Headless GPU Compositor
    let mut compositor = HeadlessCompositor::new(params.width, params.height)?;

    // 2. Spawn FFmpeg NVENC Child Streamer
    let output_path = Path::new(&params.output_path);
    let audio_path = params.audio_file_path.as_deref().map(Path::new);

    let mut streamer = FfmpegNvencStreamer::spawn(
        output_path,
        params.width,
        params.height,
        params.fps,
        params.bitrate_kbps,
        params.use_nvenc,
        audio_path,
    )?;

    let mut global_frame_index: u64 = 0;

    // 3. Render each scene
    for (s_idx, scene) in params.scenes.iter().enumerate() {
        if cancel_flag.load(Ordering::Relaxed) {
            return Err("Export cancelled by user".to_string());
        }

        let scene_frames = ((scene.duration_sec.max(0.1) * fps as f32).round() as u64).max(1);

        // Load primary scene image
        let (src_rgba, src_w, src_h) = load_image_rgba(Path::new(&scene.source_image_path))?;

        // Load transition image if applicable
        let trans_loaded = if let Some(ref next_path) = scene.next_image_path {
            load_image_rgba(Path::new(next_path)).ok()
        } else {
            None
        };

        for f in 0..scene_frames {
            if cancel_flag.load(Ordering::Relaxed) {
                return Err("Export cancelled by user".to_string());
            }

            let progress = if scene_frames > 1 {
                f as f32 / (scene_frames - 1) as f32
            } else {
                0.0
            };

            // Calculate lerped camera values
            let zoom = scene.zoom_start + (scene.zoom_end - scene.zoom_start) * progress;
            let pan_x = (scene.pan_x_start + (scene.pan_x_end - scene.pan_x_start) * progress) / 100.0;
            let pan_y = (scene.pan_y_start + (scene.pan_y_end - scene.pan_y_start) * progress) / 100.0;

            // Transition progress (active in the tail window of duration scene.transition_duration_sec)
            let transition_progress = if scene.transition_type > 0 && scene.transition_duration_sec > 0.0 {
                let trans_start_sec = (scene.duration_sec - scene.transition_duration_sec).max(0.0);
                let current_time_sec = f as f32 / fps as f32;
                if current_time_sec >= trans_start_sec {
                    ((current_time_sec - trans_start_sec) / scene.transition_duration_sec).min(1.0)
                } else {
                    0.0
                }
            } else {
                0.0
            };

            let uniforms = CameraUniforms {
                viewport_size: [params.width as f32, params.height as f32],
                source_size: [src_w as f32, src_h as f32],
                camera_center: [0.5 + pan_x, 0.5 + pan_y],
                zoom,
                rotation: 0.0,
                progress,
                easing_type: 1, // SMOOTHSTEP
                aspect_mode: 0, // CONTAIN
                fill_policy: 1, // DUPLICATE_BLUR
                source_crop: [0.0, 0.0, 1.0, 1.0],
                backdrop_color: [0.05, 0.05, 0.07, 1.0],
                backdrop_color_secondary: [0.02, 0.02, 0.03, 1.0],
                blur_sigma: 18.0,
                transition_type: scene.transition_type,
                transition_progress,
                _padding: 0,
            };

            let trans_param = trans_loaded.as_ref().map(|(bytes, w, h)| (bytes.as_slice(), *w, *h));

            // Offscreen GPU Render with standalone kenburns.wgsl
            let rendered_frame = compositor.render_frame(
                &uniforms,
                &src_rgba,
                src_w,
                src_h,
                trans_param,
            )?;

            // Stream directly into FFmpeg stdin with zero Tauri IPC memory copy
            streamer.push_frame(&rendered_frame)?;

            global_frame_index += 1;

            if global_frame_index % 15 == 0 || global_frame_index == total_frames {
                on_progress(RenderProgressPayload {
                    project_id: params.project_id.clone(),
                    progress: global_frame_index as f32 / total_frames as f32,
                    current_frame: global_frame_index,
                    total_frames,
                    status: format!("Rendering scene {}/{} (frame {})", s_idx + 1, params.scenes.len(), global_frame_index),
                    error: None,
                });
            }
        }
    }

    // 4. Finalize FFmpeg video muxing
    streamer.finish()?;

    on_progress(RenderProgressPayload {
        project_id: params.project_id.clone(),
        progress: 1.0,
        current_frame: total_frames,
        total_frames,
        status: "Render completed successfully".to_string(),
        error: None,
    });

    Ok(())
}
