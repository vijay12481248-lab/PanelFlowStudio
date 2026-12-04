"""Tests for engine.original.motion_composer."""
import pytest
from engine.original.motion_composer import compose_scene_motion, compose_storyboard_motion


def test_compose_establishing_scene_motion():
    profile = compose_scene_motion(
        scene_id="s1",
        role="ESTABLISHING",
        camera_shot="wide",
        sequence_index=0,
        total_scenes=4,
    )
    assert profile["camera_preset"] in ("pan_left", "pan_right")
    assert profile["zoom_start"] == 1.15
    assert profile["zoom_end"] == 1.15
    assert profile["transition_type"] == "cross_dissolve"


def test_compose_action_scene_motion():
    profile = compose_scene_motion(
        scene_id="s2",
        role="ACTION",
        emotion="URGENT",
        sequence_index=1,
        total_scenes=4,
    )
    assert profile["camera_preset"] == "slow_zoom_in"
    assert profile["zoom_end"] >= 1.20
    assert profile["transition_type"] == "none"  # Hard cut for action


def test_compose_final_scene_motion():
    profile = compose_scene_motion(
        scene_id="s4",
        role="NARRATION_FOCUS",
        sequence_index=3,
        total_scenes=4,
    )
    assert profile["camera_preset"] == "slow_zoom_out"
    assert profile["transition_type"] == "fade_to_black"
    assert profile["transition_duration_sec"] >= 0.7


def test_compose_storyboard_motion_alternates_variety():
    scenes = [
        {"id": "1", "role": "ESTABLISHING", "camera_shot": "wide"},
        {"id": "2", "role": "NARRATION_FOCUS", "camera_shot": "medium"},
        {"id": "3", "role": "REACTION_CLOSEUP", "camera_shot": "close"},
        {"id": "4", "role": "CLIMAX", "emotion": "URGENT"},
        {"id": "5", "role": "NARRATION_FOCUS"},
    ]
    profiles = compose_storyboard_motion(scenes)
    assert len(profiles) == 5
    # The last scene should resolve to fade to black
    assert profiles[-1]["transition_type"] == "fade_to_black"
