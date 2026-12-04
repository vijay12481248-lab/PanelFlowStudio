// PanelFlow Studio — AI Motion & Programmatic Editing Contracts

export type AIMotionRole =
  | "ESTABLISHING"
  | "ACTION"
  | "REACTION_CLOSEUP"
  | "NARRATION_FOCUS"
  | "TRANSITION"
  | "CLIMAX"
  | "DIALOGUE";

export interface AIMotionSceneInput {
  id: string;
  role?: AIMotionRole | string;
  camera_shot?: "wide" | "close" | "medium" | "extreme_close" | "over_shoulder" | string;
  emotion?: string;
  dialogue_text?: string;
  duration_sec: number;
  sequence_index: number;
  total_scenes: number;
  aspect_ratio?: "16:9" | "9:16";
}

export interface AIMotionProfile {
  scene_id: string;
  camera_preset: "static" | "slow_zoom_in" | "slow_zoom_out" | "pan_left" | "pan_right" | "pan_up" | "pan_down" | "custom";
  zoom_start: number;
  zoom_end: number;
  pan_x_start: number;
  pan_x_end: number;
  pan_y_start: number;
  pan_y_end: number;
  easing: "smoothstep" | "ease_in_out" | "linear";
  transition_type: "none" | "cross_dissolve" | "fade_to_black" | "slide_in";
  transition_duration_sec: number;
  reasoning: string;
}

export interface TimelineReconciliationResult<T> {
  merged: T;
  conflicts: {
    entity_id: string;
    entity_type: "scene" | "layer" | "narration" | "audio";
    field: string;
    user_value: any;
    incoming_value: any;
    resolution: "user_preserved" | "incoming_applied";
  }[];
}
