"""MCP tools for unified Game Asset production (sprites, seamless tiles, multi-action I2V packs, ACE-Step BGM, Qwen3-TTS voices)."""
from __future__ import annotations

from typing import Any

from engine.mcp.client_bridge import bridge
from engine.mcp.registry import registry

LONG_JOB_S = 3600.0


@registry.tool(
    name="panelflow_game_asset_presets",
    description="List PanelFlow game asset presets (styles, sprite/tile/prop presets, and reusable animation actions).",
    input_schema={"type": "object", "properties": {}},
    domain="game_assets",
)
async def panelflow_game_asset_presets() -> dict[str, Any]:
    return await bridge.get("/api/game-assets/presets")


@registry.tool(
    name="panelflow_generate_game_still",
    description=(
        "Generate a commercial game still asset (character_sprite, enemy_sprite, npc_sprite, boss_sprite, prop, "
        "dialogue_portrait, tileset_ledge, tileset_fill, parallax_layer, ui_icon) using positive-only prompts and automatic VRAM preparation."
    ),
    input_schema={
        "type": "object",
        "properties": {
            "subject": {"type": "string", "description": "Positive description of the character, creature, prop, or tile"},
            "out_path": {"type": "string", "description": "Absolute path to write output PNG"},
            "asset_type": {"type": "string", "description": "Preset type (enemy_sprite, npc_sprite, tileset_ledge, tileset_fill, prop, etc.)"},
            "style": {"type": "string", "description": "Visual style preset (fantasy_handpainted, cel_anime, pixel_art, gothic_ink, watercolor)"},
            "workflow_id": {"type": "string", "enum": ["zimage_turbo", "hidream_i1_fast", "minimax_h3_image_edit"]},
            "width": {"type": "integer"},
            "height": {"type": "integer"},
            "seed": {"type": "integer"},
            "chroma_hex": {"type": "string"},
            "reference_image": {"type": "string"},
            "make_seamless": {"type": "boolean", "description": "Run horizontal loop-point crop search for seamless tilesets/ledges"},
        },
        "required": ["subject", "out_path"],
    },
    domain="game_assets",
)
async def panelflow_generate_game_still(**kwargs: Any) -> dict[str, Any]:
    return await bridge.post("/api/game-assets/generate-still", {k: v for k, v in kwargs.items() if v is not None}, timeout_s=LONG_JOB_S)


@registry.tool(
    name="panelflow_prepare_sprite_for_i2v",
    description="Flatten transparent sprite PNG onto pure chroma key backdrop with safe margins so Wan 2.1 I2V does not clip edges.",
    input_schema={
        "type": "object",
        "properties": {
            "picture": {"type": "string"},
            "out_path": {"type": "string"},
            "bg_hex": {"type": "string"},
            "padding_px": {"type": "integer"},
            "width": {"type": "integer"},
            "height": {"type": "integer"},
        },
        "required": ["picture", "out_path"],
    },
    domain="game_assets",
)
async def panelflow_prepare_sprite_for_i2v(**kwargs: Any) -> dict[str, Any]:
    return await bridge.post("/api/game-assets/prepare-i2v", {k: v for k, v in kwargs.items() if v is not None})


@registry.tool(
    name="panelflow_make_seamless_tile",
    description="Extract lowest-mismatch horizontal loop crop from a tile or platform strip (no crossfade ghosting).",
    input_schema={
        "type": "object",
        "properties": {
            "picture": {"type": "string"},
            "out_path": {"type": "string"},
            "crop_width": {"type": "integer"},
            "resize_width": {"type": "integer"},
            "resize_height": {"type": "integer"},
        },
        "required": ["picture", "out_path"],
    },
    domain="game_assets",
)
async def panelflow_make_seamless_tile(**kwargs: Any) -> dict[str, Any]:
    return await bridge.post("/api/game-assets/make-seamless-tile", {k: v for k, v in kwargs.items() if v is not None})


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
            "workflow": {"type": "string", "enum": ["wan21_14b_i2v_fast", "wan21_14b_i2v", "wan_animate_2"]},
            "driver": {"type": "string"},
            "pose_prompt": {"type": "string"},
        },
        "required": ["picture", "out_clip", "prompt", "seed"],
    },
    domain="game_assets",
)
async def panelflow_animate_image(
    picture: str,
    out_clip: str,
    prompt: str,
    seed: int,
    seconds: float = 3.6,
    width: int = 832,
    height: int = 480,
    workflow: str = "wan21_14b_i2v_fast",
    driver: str | None = None,
    pose_prompt: str | None = None,
) -> dict[str, Any]:
    payload = {
        "picture": picture,
        "out_clip": out_clip,
        "prompt": prompt,
        "seed": seed,
        "seconds": seconds,
        "width": width,
        "height": height,
        "workflow": workflow,
        "driver": driver,
        "pose_prompt": pose_prompt,
    }
    return await bridge.post("/api/game-assets/animate-image", payload, timeout_s=LONG_JOB_S)


@registry.tool(
    name="panelflow_animate_sprite_pack",
    description="Auto-pad a sprite PNG on chroma green and generate multi-state Wan 2.1 animation clips (idle, walk, attack, jump, hurt).",
    input_schema={
        "type": "object",
        "properties": {
            "picture": {"type": "string"},
            "out_dir": {"type": "string"},
            "actions": {"type": "array", "items": {"type": "string"}},
            "subject_desc": {"type": "string"},
            "seed_base": {"type": "integer"},
            "workflow": {"type": "string"},
            "seconds": {"type": "number"},
            "force": {"type": "boolean"},
        },
        "required": ["picture", "out_dir"],
    },
    domain="game_assets",
)
async def panelflow_animate_sprite_pack(**kwargs: Any) -> dict[str, Any]:
    return await bridge.post("/api/game-assets/animate-pack", {k: v for k, v in kwargs.items() if v is not None}, timeout_s=LONG_JOB_S)


@registry.tool(
    name="panelflow_generate_game_music",
    description="Generate local ACE-Step 1.5 game BGM music track with equal-power loop crossfading directly to WAV.",
    input_schema={
        "type": "object",
        "properties": {
            "cue_id": {"type": "string"},
            "out_wav": {"type": "string"},
            "prompt": {"type": "string"},
            "duration_sec": {"type": "number"},
            "bpm": {"type": "integer"},
            "key_scale": {"type": "string"},
            "seed": {"type": "integer"},
            "make_loopable": {"type": "boolean"},
        },
        "required": ["cue_id", "out_wav", "prompt"],
    },
    domain="game_assets",
)
async def panelflow_generate_game_music(**kwargs: Any) -> dict[str, Any]:
    return await bridge.post("/api/game-assets/generate-music", {k: v for k, v in kwargs.items() if v is not None}, timeout_s=LONG_JOB_S)


@registry.tool(
    name="panelflow_generate_game_dialogue",
    description="Batch-synthesize NPC dialogue lines via Qwen3-TTS or Kokoro cleanly into WAV files.",
    input_schema={
        "type": "object",
        "properties": {
            "lines": {"type": "array", "items": {"type": "object"}},
            "out_dir": {"type": "string"},
            "provider": {"type": "string", "enum": ["qwen3_tts", "kokoro"]},
            "speed": {"type": "number"},
        },
        "required": ["lines", "out_dir"],
    },
    domain="game_assets",
)
async def panelflow_generate_game_dialogue(**kwargs: Any) -> dict[str, Any]:
    return await bridge.post("/api/game-assets/generate-dialogue", {k: v for k, v in kwargs.items() if v is not None}, timeout_s=LONG_JOB_S)
