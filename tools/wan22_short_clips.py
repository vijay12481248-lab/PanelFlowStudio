"""Three vertical Wan 2.2 clips on one funny idea: researching trending topics at 2 a.m.

Stills come from MiniMax-H3-Image (scene 1 text to image, scenes 2-3 reference scene 1 so the
protagonist stays the same). Clips come from the approved `wan22_5b_i2v` graph at 480x832.
Every stage is timed and resumable (an existing still or clip is reused).

  .venv\\Scripts\\python.exe tools\\wan22_short_clips.py stills|clips|assemble|all
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

from engine.comfyui import ComfyUIClient, ComfyWorkflowRegistry
from engine.comfyui.art import ART_WORKFLOW_ID, ArtEngine, _patch_workflow
from engine.comfyui.service import _history_videos
from engine.original.animate import release_ollama

OUT = Path("output/wan22_shorts")
STILL_W, STILL_H = 768, 1344
CLIP_W, CLIP_H = 704, 1280  # 0.55 aspect, next to Wan 2.2's native 1280x704: portrait at native scale, not a squashed 480p
CLIP_FRAMES = 121  # 5.04 s at 24 fps: 81 frames at this size read as a still picture (measured 2026-12-04)
VIDEO_WORKFLOW = "wan22_5b_i2v"
# Still images use Z-Image Turbo (the approved default text to image). MiniMax-H3-Image and
# Qwen Image 2.1 are not used: their licences do not allow this use.
STILL_WORKFLOW = ART_WORKFLOW_ID

STYLE = "flat 2D cartoon doodle, thick clean outlines, bold flat colours, simple shapes"
HERO = "a scrawny young man with messy black hair, round glasses and an oversized yellow hoodie"

CONCEPT = [
    {
        "slug": "s1_hook",
        "still": (f"Late night living room, {HERO} sits cross-legged on the floor in the dark, face lit blue by the phone he "
                  f"holds close, wide bloodshot eyes, empty coffee cups and crumbs around him on the rug, a sleepy cat on the "
                  f"sofa behind him. {STYLE}"),
        "act": ("He scrolls the phone rapidly with his thumb, his head bobbing, then he jolts upright and rubs his eyes. "
                "The cat's tail flicks once."),
        "neg": "static frozen frame, blur, extra fingers, warped face, text, letters, camera zoom, camera pan, melting lines",
    },
    {
        "slug": "s2_wall",
        "still": (f"{HERO} stands in front of a living-room wall completely covered, floor to ceiling, in hundreds of blank "
                  f"yellow sticky notes in a dense grid, a few plain paper charts with rising arrows drawn in marker pinned "
                  f"among them, one blank note stuck to his forehead, a tall stack of blank papers on the table beside him, "
                  f"a potted plant in the corner. {STYLE}"),
        "act": "He reaches up and presses one sticky note onto the crowded wall.",
        "neg": "static frozen frame, blur, extra fingers, warped face, text, letters, camera zoom, camera pan, melting lines",
    },
    {
        "slug": "s3_payoff",
        "still": (f"{HERO} proudly presents a big whiteboard with a hand-drawn rising arrow and a doodle of a cat on it, a "
                  f"laptop open on the table with a cat sitting on the keyboard, his chin up and one hand on his hip, blank "
                  f"sticky notes scattered around. {STYLE}"),
        "act": "He taps the whiteboard twice with one finger and smiles proudly, the cat on the laptop flicking its tail.",
        "neg": "static frozen frame, blur, extra fingers, warped face, text, letters, camera zoom, camera pan, melting lines",
    },
]


def _engines():
    client = ComfyUIClient()
    registry = ComfyWorkflowRegistry(client)
    return client, registry, ArtEngine(client, registry)


def make_stills(force: bool = False) -> list[Path]:
    client, _, engine = _engines()
    paths = []
    for i, scene in enumerate(CONCEPT, 1):
        out = OUT / "stills" / f"{scene['slug']}.png"
        paths.append(out)
        if out.exists() and not force:
            print(f"[skip] still {out.name} exists")
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        t0 = time.monotonic()
        art = engine.generate(scene["still"], "", STILL_W, STILL_H, seed=1000 + i,
                              prefix=f"wan22_short_{scene['slug']}", workflow_id=STILL_WORKFLOW, timeout=600)
        out.write_bytes(art.png)
        print(f"[still] {out.name} {art.width}x{art.height} {time.monotonic() - t0:.1f} s ({art.workflow_id})", flush=True)
    return paths


def make_clips(force: bool = False, only: str | None = None) -> list[Path]:
    client = ComfyUIClient()
    registry = ComfyWorkflowRegistry(client)
    pre = registry.preflight(VIDEO_WORKFLOW)
    if not pre["ready"]:
        raise SystemExit(f"preflight failed: nodes={pre['missing_nodes']} models={pre['missing_models']}")
    workflow, sha = registry.load(VIDEO_WORKFLOW)
    slots = registry.metadata(VIDEO_WORKFLOW)["patch_slots"]
    engine = ArtEngine(client, registry)
    release_ollama()
    paths = []
    for i, scene in enumerate(CONCEPT, 1):
        still = OUT / "stills" / f"{scene['slug']}.png"
        out = OUT / "clips" / f"{scene['slug']}.mp4"
        paths.append(out)
        if only and scene["slug"] != only:
            continue
        if out.exists() and not force:
            print(f"[skip] clip {out.name} exists")
            continue
        if not still.exists():
            raise SystemExit(f"still missing: {still} (run the stills stage first)")
        out.parent.mkdir(parents=True, exist_ok=True)
        t0 = time.monotonic()
        patched = _patch_workflow(workflow, slots, scene["act"], scene["neg"], CLIP_W, CLIP_H, 2000 + i,
                                  f"video/wan22_short_{scene['slug']}", reference_image=client.upload_image(still))
        # frame count is not an approved patch slot: the graph is ours, and 81 keeps the clip short (see CLIP_FRAMES)
        for node in patched.values():
            if node.get("class_type") == "Wan22ImageToVideoLatent":
                node["inputs"]["length"] = CLIP_FRAMES
        raw, prompt_id, _ = engine.run(patched, timeout=2400, collect=_history_videos)
        out.write_bytes(raw)
        print(f"[clip ] {out.name} {len(raw) / 1024 / 1024:.2f} MB {time.monotonic() - t0:.1f} s "
              f"(prompt {prompt_id[:8]}, sha {sha[:8]})", flush=True)
    return paths


def assemble() -> Path:
    clips = [OUT / "clips" / f"{s['slug']}.mp4" for s in CONCEPT]
    missing = [str(c) for c in clips if not c.exists()]
    if missing:
        raise SystemExit(f"clips missing: {missing}")
    listing = OUT / "concat.txt"
    listing.write_text("".join(f"file '{c.resolve().as_posix()}'\n" for c in clips), encoding="utf-8")
    final = OUT / "trend_research_15s.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
                    "-vf", f"scale=1080:{int(1080 * CLIP_H / CLIP_W / 2) * 2}:flags=lanczos,"
                           f"pad=1080:1920:0:{(1920 - int(1080 * CLIP_H / CLIP_W / 2) * 2) // 2}:black",
                    "-r", "24", "-c:v", "libx264", "-crf", "19", "-pix_fmt", "yuv420p",
                    "-movflags", "+faststart", str(final)], check=True)
    print(f"[join ] {final} ({final.stat().st_size / 1024 / 1024:.2f} MB)")
    return final


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Wan 2.2 vertical clip test: researching trending topics")
    p.add_argument("stage", choices=["stills", "clips", "assemble", "all"])
    p.add_argument("--force", action="store_true", help="redo items that already exist")
    p.add_argument("--only", help="one scene slug (e.g. s1_hook)")
    args = p.parse_args(argv)
    started = time.monotonic()
    if args.stage in ("stills", "all"):
        make_stills(args.force)
    if args.stage in ("clips", "all"):
        make_clips(args.force, args.only)
    if args.stage in ("assemble", "all"):
        assemble()
    print(f"[total ] {time.monotonic() - started:.1f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
