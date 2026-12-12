"""Prompt-wording sensitivity: same pose workflow/poses, prompt WITHOUT the word 'skeleton'.

The main pose suite prompt says 'reference skeleton pose', which may prime literal bone
characters on every stack (observed). This probe re-runs 5 poses on sdxl_pose with neutral
wording to separate prompt priming from stack capability.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_benchmark import HERE, Runner, free_comfyui  # noqa: E402

NEUTRAL = ("full-body 2D game character sprite of a young adventurer with a red scarf and brass goggles, "
           "cel-shaded game art, plain light grey background, body positioned exactly as in the control image")
POSES = ["p01_t_pose", "p02_cross_arms", "p05_kick_high", "p08_lunge", "p13_boxing_guard"]

if __name__ == "__main__":
    workflow_id = sys.argv[1] if len(sys.argv) > 1 else "sdxl_pose"
    out = HERE / "results" / f"sensitivity_{workflow_id}"
    runner = Runner(out)
    free_comfyui(runner.client)
    if runner.ready(workflow_id):
        for pose_id in POSES:
            runner.run_one(workflow_id, pose_id, prompt=NEUTRAL, seed=1234,
                           pose=HERE / "assets" / "poses" / f"{pose_id}.png", control_weight=1.0)
    runner.manifest.close()
    print("done")
