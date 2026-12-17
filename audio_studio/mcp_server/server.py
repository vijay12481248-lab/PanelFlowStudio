"""panotour-audio-mcp — official MCP Python SDK server (spec §4).

Transports: stdio (default, for local IDE/CLI agents) and streamable-http
(--transport streamable-http --port 8766, for multi-agent orchestration).
All 11 tools from the spec contract are registered; generation goes through the
serial GPU queue in engines/base.py.
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

# Allow running as `python -m audio_studio.mcp_server.server` from repo root.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from mcp.server.fastmcp import FastMCP  # noqa: E402

from audio_studio.mcp_server import tools_editing, tools_generation, tools_mixing, tools_qa_manifest  # noqa: E402

logging.basicConfig(level=logging.INFO, stream=sys.stderr)
logger = logging.getLogger("panelflow.audio_mcp")

mcp = FastMCP("panotour-audio-mcp")


@mcp.tool()
async def inspect_project_audio(filter_bus: str | None = None, filter_tag: str | None = None, asset_id: str | None = None) -> dict:
    """Read the audio manifest: asset versions and QA status."""
    return tools_qa_manifest.inspect_project_audio(filter_bus, filter_tag, asset_id)


@mcp.tool()
async def generate_sfx(prompt: str, duration_sec: float = 5.0, layer_role: str = "oneshot", variations: int = 3, seed: int | None = None, engine: str | None = None) -> dict:
    """Synthesize raw SFX/foley layers. layer_role: oneshot|transient|body|tail|ambience."""
    return await tools_generation.generate_sfx(prompt, duration_sec, layer_role, variations, seed, engine)


@mcp.tool()
async def generate_music(prompt: str, duration_sec: float = 30.0, bpm: int | None = None, musical_key: str | None = None, lora_style_id: str | None = None, seed: int | None = None) -> dict:
    """Synthesize music via ACE-Step 1.5 (default)."""
    return await tools_generation.generate_music(prompt, duration_sec, bpm, musical_key, lora_style_id, seed)


@mcp.tool()
async def generate_voice(text: str, voice_profile_id: str, language: str = "en", seed: int | None = None) -> dict:
    """Generate character dialogue with a voice profile (Voicebox)."""
    return await tools_generation.generate_voice(text, voice_profile_id, language, seed)


@mcp.tool()
async def edit_voice_expression(source_file: str, emotion: str | None = None, style: str | None = None, paralinguistic_tags: list[str] | None = None) -> dict:
    """Edit emotion/style/paralinguistics on an existing voice clip (Step-Audio-EditX)."""
    return tools_editing.edit_voice_expression(source_file, emotion, style, paralinguistic_tags)


@mcp.tool()
async def separate_stems(source_file: str, model: str = "htdemucs") -> dict:
    """Split music into drums/bass/vocals/other stems via Demucs (optional extra + local checkpoint)."""
    return tools_editing.separate_stems(source_file, model)


@mcp.tool()
async def edit_audio_clip(source_file: str, operations: list[dict], output_name: str | None = None) -> dict:
    """Apply deterministic DSP ops: trim_silence, fade, eq, highpass, lowpass, pitch_semitones, speed_ratio, gain_db, compress, reverb_ir, make_seamless_loop, de_click, remove_dc, master."""
    return tools_editing.edit_audio_clip(source_file, operations, output_name)


@mcp.tool()
async def layer_and_mix(layers: list[dict], output_name: str, shared_reverb_ir: str | None = None, wet_mix: float = 0.12, sample_rate: int = 48000) -> dict:
    """Combine layers [{file, offset_ms, gain_db, pan}] with shared room reverb into one mix."""
    return tools_mixing.layer_and_mix(layers, output_name, shared_reverb_ir, wet_mix, sample_rate)


@mcp.tool()
async def master_and_export(source_file: str, bus: str, formats: list[str] | None = None, sample_rate: int = 48000) -> dict:
    """Master to the bus LUFS target with true-peak limiting and export wav/ogg/mp3. bus: sfx|ui|voice|bgm|ambience."""
    return tools_mixing.master_and_export(source_file, bus, formats, sample_rate)


@mcp.tool()
async def evaluate_audio_qc(audio_file: str, intended_prompt: str = "", bus: str = "sfx", must_loop: bool = False) -> dict:
    """Run acoustic + optional CLAP semantic QC gates for a bus profile."""
    return tools_qa_manifest.evaluate_audio_qc_tool(audio_file, intended_prompt, bus, must_loop)


@mcp.tool()
async def update_audio_asset(asset_id: str, mastered_files: list[str], recipe_path: str | None, qc_report: dict, status: str, bus: str = "sfx", description: str = "", must_loop: bool = False, tags: list[str] | None = None, sources: list[dict] | None = None) -> dict:
    """Commit/version an asset in audio_manifest.json (non-destructive; license-audits sources)."""
    return tools_qa_manifest.update_audio_asset(asset_id, mastered_files, recipe_path, qc_report, status, bus, description, must_loop, tags, sources)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="panotour-audio-mcp", description=__doc__)
    parser.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8766)
    args = parser.parse_args(argv)
    if args.transport == "streamable-http":
        mcp.settings.host = args.host
        mcp.settings.port = args.port
        mcp.run(transport="streamable-http")
    else:
        mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
