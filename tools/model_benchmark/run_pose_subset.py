"""Run the pose suite for a single workflow (used for sdxl_pose after zimage_base_pose was aborted)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_benchmark import HERE, POSE_PROMPT, Runner, free_comfyui  # noqa: E402

if __name__ == "__main__":
    workflow_id = sys.argv[1]
    out = Path(sys.argv[2])
    runner = Runner(out)
    free_comfyui(runner.client)
    import json
    poses = json.loads((HERE / "poses.json").read_text(encoding="utf-8"))["poses"]
    if runner.ready(workflow_id):
        for pose in poses:
            runner.run_one(workflow_id, pose["id"], prompt=POSE_PROMPT, seed=1234,
                           pose=HERE / "assets" / "poses" / f"{pose['id']}.png", control_weight=1.0)
    runner.manifest.close()
    print("done")
