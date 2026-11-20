"""Reference picture for the r16 coffee-shop reel (and any video made from that script).

  python tools/reels/coffee_reference.py art     two variants (seeds A/B) -> output/reels/r16_coffee_phone/reference/ref_{a,b}.png
  python tools/reels/coffee_reference.py pick a  upscale the chosen variant to 1080x1920 -> reference/reference.png

Same Z-Image look as the reel's panels so a clip made from it matches the video. The model draws no text; nothing is added here.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from specs import NEGATIVE, STYLE  # noqa: E402
from spec_coffee import COFFEE, REFERENCE  # noqa: E402

OUT = ROOT / "output" / os.environ.get("REEL_OUT_DIR", "reels") / COFFEE["slug"] / "reference"
IMG_WF = os.environ.get("REEL_IMG_WORKFLOW", "zimage_turbo")
W, H = 1080, 1920


def stage_art() -> None:
    from engine.comfyui import ComfyUIClient, ComfyWorkflowRegistry
    from engine.comfyui.art import ArtEngine
    client = ComfyUIClient()
    engine = ArtEngine(client, ComfyWorkflowRegistry(client))
    prompt = f"{STYLE}. {COFFEE['palette']}. Characters: {COFFEE['chars']}. {REFERENCE}."
    for k, tag in enumerate("ab"):
        out = OUT / f"ref_{tag}.png"
        if out.exists() and out.stat().st_size:
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        art = engine.generate(prompt=prompt, negative_prompt=NEGATIVE, width=768, height=1344, seed=9500 + k,
                              prefix=f"reels/{COFFEE['slug']}_ref_{tag}", workflow_id=IMG_WF)
        out.write_bytes(art.png)
        print("reference art", out)


def stage_pick(tag: str) -> None:
    from PIL import Image
    src = OUT / f"ref_{tag}.png"
    if not src.exists():
        sys.exit(f"{src} missing: run the art stage first")
    im = Image.open(src).convert("RGB").resize((W, H), Image.LANCZOS)
    dest = OUT / "reference.png"
    im.save(dest, quality=95)
    print("reference", dest)


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in ("art", "pick"):
        sys.exit(__doc__)
    if sys.argv[1] == "art":
        stage_art()
    else:
        stage_pick(sys.argv[2] if len(sys.argv) > 2 else "a")
