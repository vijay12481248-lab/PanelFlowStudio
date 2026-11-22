"""Test GTA 6 Character Consistency and Authentic Rockstar Loading Screen Art Style.

Tests 2 consecutive shots of the same character (Marcus) using:
1. Authentic GTA 6 Rockstar loading screen art style (strictly NO anime words).
2. Verbatim invariant character anchor (hair, stubble, clothes, build).
3. Consistent base seed.
"""
from __future__ import annotations

import logging
import time
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from engine.comfyui import ComfyUIClient, ComfyWorkflowRegistry
from engine.comfyui.art import ArtEngine

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("gta6_consistency")

GTA6_STYLE = (
    "Grand Theft Auto VI official loading screen concept art, Rockstar Games promotional artwork, "
    "stylized digital illustration, bold graphic novel linework, gritty realistic human proportions, "
    "hyper-saturated Miami Vice sunset lighting with warm golden rim light, deep magenta and turquoise neon accents, "
    "sharp digital painting, Vice City street culture aesthetic, 8k keyframe"
)

# Invariant character description repeated verbatim in every single shot
MARCUS_ANCHOR = (
    "the exact same young man named Marcus: 22 years old, athletic build, short textured dark taper fade haircut, "
    "sharp jawline with light beard stubble, intense dark brown eyes, wearing an open turquoise Miami floral resort shirt "
    "over a white ribbed tank top, silver chain necklace"
)

SHOTS = [
    {
        "id": "shot1_bedroom",
        "action": "sitting on a modern sofa in a Vice City apartment at midnight holding a black game controller, glowing TV casting cyan light, wide excited smile",
    },
    {
        "id": "shot2_shock",
        "action": "standing in his Vice City apartment in bright morning sunlight, holding a smartphone to his ear with one hand, shocked wide-eyed expression looking out the window",
    },
]

def main():
    client = ComfyUIClient()
    reg = ComfyWorkflowRegistry(client)
    art_engine = ArtEngine(client, reg)

    out_dir = ROOT / "output" / "test_gta6_consistency"
    out_dir.mkdir(parents=True, exist_ok=True)

    base_seed = 8888

    for i, s in enumerate(SHOTS, 1):
        prompt = f"{GTA6_STYLE}. Characters: {MARCUS_ANCHOR}. Scene: {s['action']}."
        logger.info("Rendering %s with prompt: %s", s['id'], prompt[:140] + "...")
        t0 = time.monotonic()
        img = art_engine.generate(
            prompt=prompt,
            negative_prompt="anime, manga, cartoon doodle, stickman, 3d render, extra limbs, deformed fingers, low quality, blurry",
            width=768,
            height=1344,
            seed=base_seed,  # locked base seed for character feature consistency
            prefix=f"gta6_consistency_{s['id']}",
            workflow_id="zimage_turbo",
            timeout=300.0,
        )
        elapsed = time.monotonic() - t0
        target = out_dir / f"{s['id']}.png"
        target.write_bytes(img.png)
        logger.info("  -> Saved %s in %.1fs (%d bytes)", target.name, elapsed, len(img.png))

if __name__ == "__main__":
    main()
