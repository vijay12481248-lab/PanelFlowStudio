"""MCP tools for game assets (Inkbound and other games)."""
from __future__ import annotations

from typing import Any

from engine.mcp.client_bridge import bridge
from engine.mcp.registry import registry

LONG_JOB_S = 3600.0


@registry.tool(
    name="panelflow_animate_image",
    description=(
        "Animate ONE picture into a short clip with Wan 2.1 Image-to-Video (wan21_14b_i2v, Apache-2.0, safe for commercial games), or copy "
        "the motion of a driving clip onto it with Wan Animate 2 (workflow wan_animate_2 + driver). "
        "The picture is the first frame; write the motion plainly and positively (e.g. 'the frog breathes slowly in place, the camera does not move'). "
        "For sprite sources draw the character on a plain flat green background, then key it with ChromaSprite."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "picture": {"type": "string", "description": "Absolute path of the first-frame picture"},
            "out_clip": {"type": "string", "description": "Absolute path of the .mp4 to write"},
            "prompt": {"type": "string", "description": "Motion prompt"},
            "seed": {"type": "integer", "description": "Seed (fixed seed = repeatable clip)"},
            "seconds": {"type": "number", "description": "Clip length 1-8 s (default 3.6)"},
            "width": {"type": "integer", "description": "Frame width (default 832)"},
            "height": {"type": "integer", "description": "Frame height (default 480)"},
            "workflow": {"type": "string", "enum": ["wan21_14b_i2v_fast", "wan21_14b_i2v", "wan_animate_2"],
                         "description": "wan21_14b_i2v_fast (default: + lightx2v 4-step LoRA, 49 frames), wan21_14b_i2v (20 steps, 81 frames, "
                                        "~30 min here) or wan_animate_2 (motion transfer, 6 steps, 81 frames: needs `driver`; `prompt` then "
                                        "describes looks only)"},
            "driver": {"type": "string", "description": "wan_animate_2 only: absolute path of the driving clip whose motion is copied"},
            "pose_prompt": {"type": "string", "description": "wan_animate_2 only: the motion in the driving clip, named plainly "
                                                             "(e.g. 'a person walking in place')"},
        },
        "required": ["picture", "out_clip", "prompt", "seed"],
    },
    domain="game_assets",
)
async def panelflow_animate_image(picture: str, out_clip: str, prompt: str, seed: int, seconds: float = 3.6,
                                  width: int = 832, height: int = 480, workflow: str = "wan21_14b_i2v_fast", driver: str | None = None,
                                  pose_prompt: str | None = None) -> dict[str, Any]:
    payload = {"picture": picture, "out_clip": out_clip, "prompt": prompt, "seed": seed, "seconds": seconds, "width": width, "height": height,
               "workflow": workflow, "driver": driver, "pose_prompt": pose_prompt}
    return await bridge.post("/api/game-assets/animate-image", payload, timeout_s=LONG_JOB_S)
