"""Strength sweep probe: sdxl_pose p02 neutral prompt at control_weight 0.7 / 1.5."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_benchmark import HERE, Runner, free_comfyui  # noqa: E402
from sensitivity_probe import NEUTRAL  # noqa: E402

if __name__ == "__main__":
    out = HERE / "results" / "strength_probe"
    runner = Runner(out)
    free_comfyui(runner.client)
    for w in (0.7, 1.5):
        runner.run_one("sdxl_pose", f"p02_cross_arms_w{w}", prompt=NEUTRAL, seed=1234,
                       pose=HERE / "assets" / "poses" / "p02_cross_arms.png", control_weight=w)
    runner.manifest.close()
    print("done")
