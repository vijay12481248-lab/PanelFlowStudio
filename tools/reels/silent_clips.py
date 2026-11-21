"""Re-render chosen narration-reel clips through H3 with a SILENT audio anchor (H3 skill: "if H3 invents speech in a silent shot, set the shot quiet").

  .venv\\Scripts\\python.exe -u tools/reels/silent_clips.py <out_dir_name> <slug> <scene ids, e.g. 1,4> [seed]

Why: on two-person scenes in the warm picture-book style H3 draws speech/thought bubbles with invented writing (Chinese or garbled English) even when the prompt says
"no text" (measured on r32-r36 of the GTA 6 launch batch: 13 of 50 clips). Same workflow as tools/reels/dialogue_shot.py (fastvideo_h3_film_voice), but the anchored
voice is a wav of zeros, so the model has no speech to illustrate. Writes <out_dir>/<slug>/clips/sN.mp4 only when that file is missing (move the old one away first).
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import soundfile as sf

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

SR = 24000
SECONDS = 5.17  # 124 frames at 24 fps, the length of the other clips (17k+5 frame grid)


def prompt(act: str) -> str:
    return ("For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.\n"
            f"integrated_multimodal_description: [Shot 1] {act.rstrip('.')}. The characters stay completely silent: mouths only smile, frown or open in surprise and nobody talks. "
            "The camera does a Static Shot. Single continuous take, 2D anime cartoon animation, smooth natural motion, consistent character appearance in every frame. "
            "The picture contains nothing that is not already drawn in the first frame: no text, no letters, no numbers, no subtitles, no captions, no speech bubbles, no thought bubbles, "
            "no writing anywhere.\n\noverall_soundscape: complete silence, no speech, no singing, no sound at all.\n\nnon_diegetic_music: none.")


def render(out_dir: Path, reel: dict, ids: list, seed: int = 7000) -> None:
    """Render the clips of `ids` (1-based scene numbers) that do not exist yet, each with a silent audio anchor."""
    from engine.comfyui import ComfyUIClient, ComfyWorkflowRegistry
    from engine.comfyui.art import ArtEngine
    from engine.comfyui.service import _history_videos
    from engine.original.animate import release_ollama
    from engine.original.film import _apply

    slug = reel["slug"]
    todo = [i for i in ids if not (out_dir / slug / "clips" / f"s{i}.mp4").exists()]
    if not todo:
        return
    client = ComfyUIClient()
    reg = ComfyWorkflowRegistry(client)
    wf_id = "fastvideo_h3_film_voice"
    pre = reg.preflight(wf_id)
    if not pre.get("ready"):
        sys.exit(f"{wf_id} not ready: {pre}")
    workflow, _ = reg.load(wf_id)
    slots = reg.metadata(wf_id)["patch_slots"]
    engine = ArtEngine(client, reg)
    release_ollama()
    silent = out_dir / "_silent_anchor.wav"
    sf.write(str(silent), np.zeros(int(SECONDS * SR), dtype=np.float32), SR, subtype="PCM_16")
    for i in todo:
        panel, clip = out_dir / slug / "panels" / f"s{i}.png", out_dir / slug / "clips" / f"s{i}.mp4"
        clip.parent.mkdir(parents=True, exist_ok=True)
        values = {"prompt": prompt(reel["scenes"][i - 1]["act"]), "seed": seed + i, "filename_prefix": f"video/silent_{slug}_{i}",
                  "reference_image": client.upload_image(panel), "duration": SECONDS, "voice_audio": client.upload_audio(silent)}
        raw, _, _ = engine.run(_apply(workflow, slots, values), timeout=1500.0, collect=_history_videos)
        clip.write_bytes(raw)
        print(f"{slug} s{i}: silent-anchored clip {len(raw) // 1024} KB", flush=True)


def main() -> None:
    import importlib
    import os
    spec = importlib.import_module(os.environ.get("REEL_SPEC", "spec_gta6_launch"))
    out_dir, slug = ROOT / "output" / sys.argv[1], sys.argv[2]
    ids = [int(x) for x in sys.argv[3].split(",")]
    seed = int(sys.argv[4]) if len(sys.argv) > 4 else 7000
    render(out_dir, next(r for r in spec.REELS if r["slug"] == slug), ids, seed)


if __name__ == "__main__":
    main()
