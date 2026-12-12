"""Character-consistency probe: same character prompt x 3 seeds per on-disk model (no reference)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from engine.comfyui.art import ArtEngine  # noqa: E402

PROMPT = ("portrait of a cheerful chef character wearing a tall white chef hat and red neckerchief, "
          "holding a ladle, cartoon game art style, head and shoulders, plain cream background")

if __name__ == "__main__":
    engine = ArtEngine()
    out = Path(__file__).parent / "results" / "consistency_probe"
    out.mkdir(parents=True, exist_ok=True)
    for wf in ("zimage_turbo", "flux1_schnell"):
        for seed in (42, 43, 44):
            img = engine.generate(PROMPT, "", 1024, 1024, seed, f"cons_{wf}_{seed}", workflow_id=wf)
            dest = out / f"{wf}_s{seed}.png"
            dest.write_bytes(img.png)
            print("saved", dest, flush=True)
