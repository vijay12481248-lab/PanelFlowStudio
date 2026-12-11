"""Wide-shot face guidance in motion prompts, and the video tool's schema."""
from engine.mcp.registry import registry as mcp_registry
from engine.original.shotspec import CharPose, ShotSpec, compose_motion_prompt
import engine.mcp.tools.chronoflow_tools  # noqa: F401 registers tools


def test_compose_motion_prompt_wide_shot_bokeh():
    spec = ShotSpec(
        shot="wide",
        camera="wide",
        characters=[CharPose(id="c1", action="walking forward", expression="determined", pose="walking")],
        mood="tense night cyberpunk",
    )
    pos, neg = compose_motion_prompt(spec, camera_direction="push_in")

    assert "shallow depth of field" in pos
    assert "soft background bokeh" in pos
    assert "melted face" in neg
    assert "blurry facial features" in neg
    assert "faceless pedestrians" in neg


def test_the_video_tool_offers_no_removed_options():
    tool = mcp_registry.get_tool("panelflow_chronoflow_generate_video")
    props = tool.input_schema["properties"]
    assert not {"face_refine", "upscale_mode", "ref_images"} & set(props)
    assert "minimax" not in (tool.description + str(props)).lower()
