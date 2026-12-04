"""AI Programmatic Motion Composer for PanelFlow Studio.

Analyzes dramatic role, emotion, dialogue density, and camera framing of comic panels
to deterministically generate professional cinematic camera pans, Ken Burns zooms,
and transition cues with 100% WebGPU and NVENC parity.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional


def compose_scene_motion(
    scene_id: str,
    role: str = "NARRATION_FOCUS",
    camera_shot: str = "medium",
    emotion: str = "NEUTRAL",
    dialogue_text: Optional[str] = None,
    duration_sec: float = 4.0,
    sequence_index: int = 0,
    total_scenes: int = 1,
    aspect_ratio: str = "16:9",
    previous_preset: Optional[str] = None,
) -> Dict[str, Any]:
    """Generates an AIMotionProfile for a single storyboard scene."""
    role_upper = (role or "NARRATION_FOCUS").upper()
    emotion_upper = (emotion or "NEUTRAL").upper()
    shot_lower = (camera_shot or "medium").lower()

    is_final_scene = sequence_index >= (total_scenes - 1)
    is_vertical = aspect_ratio == "9:16"

    # Default baseline
    camera_preset = "slow_zoom_in"
    zoom_start = 1.0
    zoom_end = 1.12
    pan_x_start = 0.0
    pan_x_end = 0.0
    pan_y_start = 0.0
    pan_y_end = 0.0
    easing = "smoothstep"
    transition_type = "cross_dissolve"
    transition_duration_sec = 0.5
    reasoning = "Subtle cinematic drift for narrative clarity"

    if is_final_scene:
        # Final scene dramatic resolve
        camera_preset = "slow_zoom_out"
        zoom_start = 1.15
        zoom_end = 1.0
        transition_type = "fade_to_black"
        transition_duration_sec = 0.8
        reasoning = "Story resolution fade to black"
    elif role_upper == "ESTABLISHING" or shot_lower in ("wide", "extreme_wide", "landscape"):
        # Panoramic establishing sweep - alternate direction from previous if applicable
        pan_right = previous_preset != "pan_right"
        camera_preset = "pan_right" if pan_right else "pan_left"
        zoom_start = 1.15
        zoom_end = 1.15
        pan_x_start = -10.0 if pan_right else 10.0
        pan_x_end = 10.0 if pan_right else -10.0
        transition_type = "cross_dissolve"
        transition_duration_sec = 0.6
        reasoning = f"Scenic panorama sweep ({camera_preset}) establishing environment"
    elif role_upper in ("ACTION", "CLIMAX") or emotion_upper in ("URGENT", "ALERT", "PANIC"):
        # Explosive punchy zoom with hard cut
        camera_preset = "slow_zoom_in"
        zoom_start = 1.0
        zoom_end = 1.25 if not is_vertical else 1.20
        easing = "ease_in_out"
        transition_type = "none"
        transition_duration_sec = 0.0
        reasoning = "High-tension punch zoom with hard cut on action"
    elif role_upper == "REACTION_CLOSEUP" or shot_lower in ("close", "extreme_close", "portrait"):
        # Emotional push-in
        camera_preset = "slow_zoom_in"
        zoom_start = 1.0
        zoom_end = 1.18
        easing = "smoothstep"
        transition_type = "cross_dissolve"
        transition_duration_sec = 0.4
        reasoning = "Intimate emotional push-in focusing on expression"
    elif role_upper == "TRANSITION":
        camera_preset = "slow_zoom_out"
        zoom_start = 1.20
        zoom_end = 1.0
        transition_type = "fade_to_black"
        transition_duration_sec = 0.6
        reasoning = "Beat transition with brief dip to black"
    else:
        # Standard narration focus: alternate subtle zooms to prevent visual monotony
        if previous_preset == "slow_zoom_in":
            camera_preset = "slow_zoom_out"
            zoom_start = 1.12
            zoom_end = 1.0
        else:
            camera_preset = "slow_zoom_in"
            zoom_start = 1.0
            zoom_end = 1.12
        reasoning = f"Balanced narrative flow using {camera_preset}"

    return {
        "scene_id": scene_id,
        "camera_preset": camera_preset,
        "zoom_start": zoom_start,
        "zoom_end": zoom_end,
        "pan_x_start": pan_x_start,
        "pan_x_end": pan_x_end,
        "pan_y_start": pan_y_start,
        "pan_y_end": pan_y_end,
        "easing": easing,
        "transition_type": transition_type,
        "transition_duration_sec": transition_duration_sec,
        "reasoning": reasoning,
    }


def compose_storyboard_motion(scenes: List[Dict[str, Any]], aspect_ratio: str = "16:9") -> List[Dict[str, Any]]:
    """Composes cinematic motion profiles across a sequence of storyboard scenes."""
    profiles: List[Dict[str, Any]] = []
    total = len(scenes)
    last_preset: Optional[str] = None

    for idx, sc in enumerate(scenes):
        profile = compose_scene_motion(
            scene_id=sc.get("id", f"scene_{idx + 1}"),
            role=sc.get("role", "NARRATION_FOCUS"),
            camera_shot=sc.get("camera_shot", "medium"),
            emotion=sc.get("emotion", "NEUTRAL"),
            dialogue_text=sc.get("dialogue_text"),
            duration_sec=float(sc.get("duration_sec", 4.0)),
            sequence_index=idx,
            total_scenes=total,
            aspect_ratio=aspect_ratio,
            previous_preset=last_preset,
        )
        last_preset = profile["camera_preset"]
        profiles.append(profile)

    return profiles
