"""Screen finished H3 clips for stray writing (speech bubbles, invented letters) with the project's one-judge text check.

  .venv\\Scripts\\python.exe -u tools/reels/scan_clip_text.py <out_dir_name> [slug-prefix ...]     e.g. reels_gta6_launch r32 r33

Five frames per clip (one per second) go to the qwen3.5:9b judge from engine/original/anatomy/text_check.py (whole frame + zoomed top band).
A clip is FLAGGED when any frame gets a yes. The judge is a screen, not a verdict: it was measured at 12/12 text pictures caught but 3/18 clean ones
flagged, so look at every flagged clip yourself. Result: <out_dir>/_clip_text_scan.json. Needs ComfyUI's models freed first (done here).
"""
from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

TIMES = (0.4, 1.5, 2.6, 3.7, 4.8)


def frame_png(clip: Path, t: float) -> bytes:
    return subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t}", "-i", str(clip), "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"],
                          capture_output=True, check=True).stdout


async def main() -> None:
    from engine.llm.registry import llm_registry
    from engine.original.anatomy.text_check import free_comfyui, has_stray_text
    from engine.original.judges import OllamaJudge

    out_dir = ROOT / "output" / sys.argv[1]
    prefixes = sys.argv[2:]
    free_comfyui()
    judge = OllamaJudge(llm_registry.get_ollama_provider())
    result: dict = {}
    for reel in sorted(p for p in out_dir.iterdir() if (p / "clips").is_dir() and (not prefixes or any(p.name.startswith(x) for x in prefixes))):
        for clip in sorted((reel / "clips").glob("s*.mp4")):
            answers = [await has_stray_text(judge, frame_png(clip, t)) for t in TIMES]
            flagged = True in answers
            result[f"{reel.name}/{clip.name}"] = dict(frames=answers, flagged=flagged)
            print(f"{reel.name}/{clip.name}: {'FLAGGED' if flagged else 'clean'}  {answers}", flush=True)
    (out_dir / "_clip_text_scan.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
    bad = [k for k, v in result.items() if v["flagged"]]
    print(f"\n{len(bad)} of {len(result)} clips flagged: {bad}", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
