"""Live End-to-End Generation on Host GPU (Option 2).

Executes the complete 3-Tier Showrunner (Prompt Director -> Director -> Scriptwriter),
compiles production asset contracts, and drives the real host hardware:
1. Qwen3-TTS / Kokoro narration synthesis with voice cloning.
2. ComfyUI ArtEngine (HiDream-I1 Fast or Z-Image Turbo) on RTX 5060 Ti.
3. Audio-visual alignment audit and output packaging.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from engine.comfyui import ComfyUIClient, ComfyWorkflowRegistry
from engine.comfyui.art import ArtEngine, ART_WORKFLOW_ID, ZIMAGE_WORKFLOW_ID
from engine.script_director.collab import ScriptDirectorCollaborator
from engine.script_director.adapters import screenplay_to_reel_spec
from engine.script_director.models import TargetFormat

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("live_generation")

VOICE_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "PanelFlow Studio" / "voice_references"
QWEN_PY = Path(os.environ.get("PANELFLOW_QWEN3_TTS_PYTHON", r"D:\Tools\Qwen3-TTS\.venv\Scripts\python.exe"))
QWEN_RUNNER = Path(os.environ.get("PANELFLOW_QWEN3_TTS_RUNNER", r"D:\Tools\Qwen3-TTS\runner.py"))


def run_live_pipeline(
    raw_copy: str,
    target_format: str = "vertical_reel_short",
    genre: str = "sci_fi",
    image_workflow: str = "zimage_turbo",
    output_dir: Path | None = None,
) -> dict:
    start_time = time.monotonic()
    out_dir = output_dir or (ROOT / "output" / "live_generation" / f"run_{int(time.time())}")
    out_dir.mkdir(parents=True, exist_ok=True)

    logger.info("================================================================================")
    logger.info("STEP 1: RUNNING AUTONOMOUS 3-TIER SHOWRUNNER (7-TURN BILATERAL COLLABORATION)")
    logger.info("================================================================================")
    logger.info("Input Concept: %s", raw_copy)
    logger.info("Target Format: %s | Image Workflow: %s", target_format, image_workflow)

    collab = ScriptDirectorCollaborator()
    pkg = collab.collaborate(
        raw_copy=raw_copy,
        target_format=target_format,
        genre=genre,
        target_duration_s=30.0,
    )

    # Save initial artifacts
    screenplay_txt = out_dir / "screenplay.txt"
    screenplay_txt.write_text(pkg.screenplay.formatted_courier_text, encoding="utf-8")
    fountain_file = out_dir / "screenplay.fountain"
    fountain_file.write_text(pkg.screenplay.fountain_text, encoding="utf-8")
    deck_md = out_dir / "presentation.md"
    deck_md.write_text(pkg.executive_presentation_markdown, encoding="utf-8")
    bundle_json = out_dir / "compiled_bundle.json"
    bundle_json.write_text(json.dumps(pkg.compiled_bundle, indent=2), encoding="utf-8")

    logger.info("Directorial Brief: '%s' - %s", pkg.directorial_brief.title, pkg.directorial_brief.high_concept)
    logger.info("Screenplay Scenes: %d | Blueprint Shots: %d", len(pkg.screenplay.scenes), len(pkg.shot_blueprint))

    logger.info("================================================================================")
    logger.info("STEP 2: SYNTHESIZING NARRATION VIA HOST VOICE CLONING (QWEN3-TTS)")
    logger.info("================================================================================")
    audio_dir = out_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)

    tts_results = []
    # Pick default reference voice
    ref_voice = VOICE_DIR / "aria_female.wav"
    if not ref_voice.exists():
        candidates = list(VOICE_DIR.glob("*.wav"))
        if candidates:
            ref_voice = candidates[0]

    shots_data = (pkg.compiled_bundle or {}).get("shots", [])
    for idx, shot in enumerate(shots_data, 1):
        audio_info = shot.get("audio", {})
        line = audio_info.get("spoken_line", "")
        word_count = audio_info.get("word_count", 0)
        wps_pace = audio_info.get("wps_pace", 0.0)
        target_wav = audio_dir / f"shot_{idx}.wav"
        logger.info("Shot %d Spoken Line (%d words, %.2f WPS): \"%s\"", idx, word_count, wps_pace, line)

        if target_wav.exists() and target_wav.stat().st_size > 0:
            logger.info("  -> Audio already exists: %s (%d bytes)", target_wav.name, target_wav.stat().st_size)
            tts_results.append({
                "shot": idx,
                "file": str(target_wav),
                "size_bytes": target_wav.stat().st_size,
                "elapsed_s": 0.0,
                "success": True,
            })
            continue

        if QWEN_PY.exists() and QWEN_RUNNER.exists() and ref_voice.exists():
            tts_cmd = [
                str(QWEN_PY),
                str(QWEN_RUNNER),
                "synth",
                "--text",
                line,
                "--output",
                str(target_wav),
                "--ref-audio",
                str(ref_voice),
                "--language",
                "English",
            ]
            t0 = time.monotonic()
            proc = subprocess.run(tts_cmd, capture_output=True, text=True)
            elapsed = time.monotonic() - t0
            if proc.returncode == 0 and target_wav.exists() and target_wav.stat().st_size > 0:
                logger.info("  -> Synthesized in %.2fs: %s (%d bytes)", elapsed, target_wav.name, target_wav.stat().st_size)
                tts_results.append({
                    "shot": idx,
                    "file": str(target_wav),
                    "size_bytes": target_wav.stat().st_size,
                    "elapsed_s": elapsed,
                    "success": True,
                })
            else:
                logger.warning("  -> TTS failed: %s", proc.stderr.strip() or proc.stdout.strip())
                tts_results.append({"shot": idx, "success": False, "error": proc.stderr})
        else:
            logger.warning("  -> Qwen3-TTS or voice ref missing, skipping voice synthesis")
            break

    logger.info("================================================================================")
    logger.info("STEP 3: RENDERING PRODUCTION KEYFRAME ON HOST GPU VIA COMFYUI ARTENGINE")
    logger.info("================================================================================")
    client = ComfyUIClient()
    reg = ComfyWorkflowRegistry(client)
    art_engine = ArtEngine(client, reg)

    # Use first compiled shot for live keyframe generation
    first_shot = shots_data[0] if shots_data else {}
    img_info = first_shot.get("image", {})
    img_prompt = img_info.get("positive_prompt", pkg.shot_blueprint[0].image_prompt)
    res = img_info.get("resolution", (768, 1344))
    res_w, res_h = res[0], res[1]

    logger.info("Engine: ComfyUI (127.0.0.1:8188) on CUDA RTX 5060 Ti")
    logger.info("Workflow: %s", image_workflow)
    logger.info("Resolution: %dx%d", res_w, res_h)
    logger.info("Positive Prompt: %s", img_prompt)

    img_dir = out_dir / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    target_png = img_dir / f"keyframe_{image_workflow}_shot1.png"

    t0 = time.monotonic()
    art_image = art_engine.generate(
        prompt=img_prompt,
        negative_prompt="",
        width=res_w,
        height=res_h,
        seed=4242,
        prefix=f"script_director_{pkg.package_id[:8]}",
        workflow_id=image_workflow,
        timeout=300.0,
    )
    art_elapsed = time.monotonic() - t0

    target_png.write_bytes(art_image.png)
    logger.info("  -> Drawn on GPU in %.1fs: %s (%dx%d, %d bytes)",
                art_elapsed, target_png.name, art_image.width, art_image.height, len(art_image.png))

    logger.info("================================================================================")
    logger.info("STEP 4: GENERATING PIPELINE ADAPTERS & REEL SPEC")
    logger.info("================================================================================")
    reel_spec = screenplay_to_reel_spec(pkg)
    reel_spec_json = out_dir / "reel_spec.json"
    reel_spec_json.write_text(json.dumps(reel_spec, indent=2), encoding="utf-8")
    logger.info("Reel Spec: Slug='%s', Title='%s', Voice='%s', Music='%s'",
                reel_spec["slug"], reel_spec["title"], reel_spec["voice"], reel_spec["music"])

    total_time = time.monotonic() - start_time
    summary = {
        "status": "success",
        "package_id": pkg.package_id,
        "title": pkg.directorial_brief.title,
        "duration_s": total_time,
        "art_generation": {
            "workflow": image_workflow,
            "file": str(target_png),
            "resolution": [art_image.width, art_image.height],
            "size_bytes": len(art_image.png),
            "render_seconds": art_elapsed,
        },
        "tts_results": tts_results,
        "output_directory": str(out_dir),
    }

    summary_file = out_dir / "live_run_summary.json"
    summary_file.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    logger.info("================================================================================")
    logger.info("LIVE GENERATION RUN COMPLETED IN %.1fs! OUTPUTS PERSISTED TO: %s", total_time, out_dir)
    logger.info("================================================================================")

    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Live End-to-End Generation on Host GPU")
    parser.add_argument("--prompt", type=str, default="A solitary astronaut on Mars at sunset discovers a strange glowing crystal inside an ancient crater")
    parser.add_argument("--format", type=str, default="vertical_reel_short")
    parser.add_argument("--genre", type=str, default="sci_fi")
    parser.add_argument("--workflow", type=str, default="zimage_turbo", choices=["zimage_turbo", "hidream_i1_fast"])
    parser.add_argument("--out-dir", type=str, default=None, help="Directory to save artifacts and reuse existing audio")
    args = parser.parse_args()

    run_live_pipeline(
        raw_copy=args.prompt,
        target_format=args.format,
        genre=args.genre,
        image_workflow=args.workflow,
        output_dir=Path(args.out_dir) if args.out_dir else None,
    )
