import { invoke } from "@tauri-apps/api/core";
import { listen, type UnlistenFn } from "@tauri-apps/api/event";

export interface NativeExportScenePlan {
  id: string;
  source_image_path: string;
  next_image_path?: string | null;
  duration_sec: number;
  camera_preset: string;
  zoom_start: number;
  zoom_end: number;
  pan_x_start: number;
  pan_x_end: number;
  pan_y_start: number;
  pan_y_end: number;
  transition_type: number;
  transition_duration_sec: number;
}

export interface NativeExportJobParams {
  project_id: string;
  output_path: string;
  width: number;
  height: number;
  fps: number;
  bitrate_kbps: number;
  use_nvenc: boolean;
  audio_file_path?: string | null;
  scenes: NativeExportScenePlan[];
}

export interface NativeRenderProgressPayload {
  project_id: string;
  progress: number;
  current_frame: number;
  total_frames: number;
  status: string;
  error?: string | null;
}

/**
 * Triggers headless Rust GPU compositor export piped directly to FFmpeg NVENC
 */
export async function startNativeRenderJob(params: NativeExportJobParams): Promise<string> {
  return await invoke<string>("start_render_job_cmd", { params });
}

/**
 * Cancels an active background native render job
 */
export async function cancelNativeRenderJob(jobId: string): Promise<boolean> {
  return await invoke<boolean>("cancel_render_job_cmd", { jobId });
}

/**
 * Subscribes to real-time render progress events emitted by the native compositor
 */
export async function subscribeRenderProgress(
  callback: (payload: NativeRenderProgressPayload) => void
): Promise<UnlistenFn> {
  return await listen<NativeRenderProgressPayload>("render://progress", (event) => {
    callback(event.payload);
  });
}
