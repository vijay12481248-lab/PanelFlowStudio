"""Real-data smoke run for the Wan 2.2 5B graphs (one clip, timed, probed).

Verifies on real data, as AGENTS.md asks: pushes the approved graph through ComfyUI, saves
the clip and reports duration, resolution and wall time.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

from engine.comfyui import ComfyUIClient, ComfyWorkflowRegistry
from engine.comfyui.art import ArtEngine, _patch_workflow
from engine.comfyui.service import _history_videos
from engine.original.prompt import UNIVERSAL_VIDEO_NEGATIVE_PROMPT

WORKFLOWS = {"i2v": "wan22_5b_i2v", "t2v": "wan22_5b_t2v"}


def probe(path: Path) -> str:
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "stream=width,height,r_frame_rate,nb_frames,codec_name",
             "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1", str(path)],
            capture_output=True, text=True, check=True).stdout
        return " ".join(out.split())
    except (OSError, subprocess.CalledProcessError) as exc:
        return f"ffprobe unavailable ({exc})"


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Wan 2.2 5B smoke run")
    p.add_argument("--mode", choices=sorted(WORKFLOWS), default="i2v")
    p.add_argument("--image", type=Path, help="first frame (required for i2v)")
    p.add_argument("--prompt", default="the subject breathes and turns slightly, natural cloth and hair motion, smooth cinematic motion")
    p.add_argument("--width", type=int, default=832)
    p.add_argument("--height", type=int, default=480)
    p.add_argument("--seed", type=int, default=20261204)
    p.add_argument("--out", type=Path, default=Path("output/wan22_smoke.mp4"))
    p.add_argument("--timeout", type=float, default=3600.0)
    args = p.parse_args(argv)

    client = ComfyUIClient()
    registry = ComfyWorkflowRegistry(client)
    workflow_id = WORKFLOWS[args.mode]
    pre = registry.preflight(workflow_id)
    print(f"preflight {workflow_id}: ready={pre['ready']} missing_nodes={pre['missing_nodes']} "
          f"missing_models={pre['missing_models']}")
    if not pre["ready"]:
        return 1

    workflow, sha = registry.load(workflow_id)
    slots = registry.metadata(workflow_id)["patch_slots"]
    engine = ArtEngine(client, registry)
    reference = None
    if args.mode == "i2v":
        if not args.image or not args.image.is_file():
            print("i2v needs an existing --image")
            return 2
        reference = client.upload_image(args.image)

    started = time.monotonic()
    patched = _patch_workflow(workflow, slots, args.prompt, UNIVERSAL_VIDEO_NEGATIVE_PROMPT,
                              args.width, args.height, args.seed, "video/wan22_smoke", reference_image=reference)
    raw, prompt_id, ref = engine.run(patched, timeout=args.timeout, collect=_history_videos)
    elapsed = time.monotonic() - started
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_bytes(raw)
    print(f"clip: {args.out} ({len(raw)/1024/1024:.2f} MB)")
    print(f"wall time: {elapsed:.1f} s | prompt_id {prompt_id} | workflow sha {sha[:12]} | output {ref}")
    print("probe:", probe(args.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
