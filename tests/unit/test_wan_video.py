"""Wan 2.2 video graphs: lengths on the 4k+1 grid, first/last wiring, silent audio."""
import pytest

from engine.comfyui import ComfyWorkflowRegistry
from engine.comfyui import wan_video


def test_frames_sit_on_the_4k_plus_1_grid_and_stop_at_81():
    assert wan_video.wan_frames(2.0) == 33
    assert wan_video.wan_frames(3.6) == 57
    assert wan_video.wan_frames(5.17) == 81  # the old H3 chunk length still means one full Wan clip
    assert wan_video.wan_frames(0.1) == 5
    assert wan_video.wan_frames(None) == 81


def test_longer_than_one_clip_is_refused_not_cut():
    with pytest.raises(ValueError, match="split the shot"):
        wan_video.wan_frames(8.0)


def test_first_frame_graph():
    wid, graph, sha = wan_video.video_graph("a cat walks", width=832, height=480, seconds=2.0, seed=7, first="a.png")
    assert wid == wan_video.I2V_ID and len(sha) == 64
    assert graph["5"]["inputs"]["image"] == "a.png"
    assert graph["8"]["inputs"]["length"] == 33
    assert graph["17"]["class_type"] == "EmptyAudio"
    assert graph["17"]["inputs"]["duration"] == pytest.approx(33 / 16)
    assert graph["14"]["inputs"]["audio"] == ["17", 0]
    assert graph["11"]["inputs"]["noise_seed"] == 7
    assert graph["6"]["inputs"]["text"] == "a cat walks"


def test_first_and_last_graph():
    wid, graph, _ = wan_video.video_graph("turns", width=480, height=832, seconds=5.0, seed=1, first="a.png", last="b.png")
    assert wid == wan_video.FLF_ID
    assert graph["8"]["class_type"] == "WanFirstLastFrameToVideo"
    assert graph["8"]["inputs"]["start_image"] == ["5", 0]
    assert graph["8"]["inputs"]["end_image"] == ["16", 0]
    assert graph["16"]["inputs"]["image"] == "b.png"
    assert (graph["8"]["inputs"]["width"], graph["8"]["inputs"]["height"]) == (480, 832)


def test_last_only_graph_has_no_start_picture():
    _, graph, _ = wan_video.video_graph("lands", width=832, height=480, seconds=3.0, seed=1, last="b.png")
    assert "5" not in graph
    assert "start_image" not in graph["8"]["inputs"]


def test_a_graph_needs_a_picture():
    with pytest.raises(ValueError, match="picture"):
        wan_video.video_graph("x", width=832, height=480, seconds=2.0, seed=1)


def test_sizes_are_snapped_to_16():
    _, graph, _ = wan_video.video_graph("x", width=830, height=470, seconds=2.0, seed=1, first="a.png")
    assert (graph["8"]["inputs"]["width"], graph["8"]["inputs"]["height"]) == (832, 464)


@pytest.mark.parametrize("workflow_id", ["wan22_14b_i2v", "wan22_14b_i2v_fast", "wan22_14b_flf2v_fast"])
def test_registered_graphs_verify_and_take_a_length(workflow_id):
    registry = ComfyWorkflowRegistry()
    graph, _ = registry.load(workflow_id)
    assert "length" in registry.metadata(workflow_id)["patch_slots"]
    assert "EmptyAudio" in registry.metadata(workflow_id)["required_nodes"]


def test_a_saved_six_heading_prompt_reaches_wan_as_plain_description():
    old = ("subject_definitions:\n<Picture 1>: hero\n\nsummary:\nScene one\n\ndetailed_description:\nThe hero runs across the roof.\n\n"
           "overall_soundscape:\nWind.\n\nnon_diegetic_music:\nDrums.")
    assert wan_video.plain_prompt(old) == "The hero runs across the roof."
    assert wan_video.plain_prompt("summary:\nA ship sails out.\n\nretention_analysis:\nKeep the hull.") == "A ship sails out."
    assert wan_video.plain_prompt("A fox jumps: then lands.") == "A fox jumps: then lands."


def test_big_frames_are_scaled_to_what_the_card_holds_and_small_ones_are_kept():
    assert wan_video.video_size(1344, 768) == (832, 480)
    assert wan_video.video_size(768, 1344) == (480, 832)
    assert wan_video.video_size(512, 512) == (512, 512)
