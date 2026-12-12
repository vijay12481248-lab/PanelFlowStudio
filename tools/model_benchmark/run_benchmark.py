"""PanelFlow image-model benchmark runner (measurement only; never a production path).

Suites:
  smoke  one prompt per workflow (workflow validation against live ComfyUI)
  t2i    prompts.json (game-art prompts) x text-to-image candidate workflows, fixed seed/size
  pose   poses.json skeletons x pose-control workflows (pre-rendered pose PNGs, fixed prompt/seed)
  edit   instruction/img2img edits on generated sources x edit workflows

Every run logs elapsed wall time, peak VRAM (nvidia-smi sampler), cold/warm flag and the exact
patched parameters to manifest.jsonl next to the saved PNGs. Workflows whose weights are not
downloaded yet are skipped with the preflight reason (so the suite is runnable mid-download).

Usage (from repo root):
  .venv\\Scripts\\python.exe tools\\model_benchmark\\run_benchmark.py --suite smoke
  .venv\\Scripts\\python.exe tools\\model_benchmark\\run_benchmark.py --suite t2i --limit 3
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).parent
REPO = HERE.parents[1]
sys.path.insert(0, str(REPO))

from engine.comfyui import ComfyUIClient, ComfyWorkflowRegistry  # noqa: E402
from engine.comfyui.art import ArtEngine, _patch_workflow  # noqa: E402

POSE_PROMPT = ("full-body 2D game character sprite of a young adventurer with a red scarf and brass goggles, "
               "cel-shaded game art, plain light grey background, body exactly in the reference skeleton pose")
T2I_WORKFLOWS = ["zimage_turbo", "zimage_base", "flux1_schnell", "flux2_klein_4b", "sdxl_base"]
POSE_WORKFLOWS = ["zimage_turbo_pose", "zimage_base_pose", "sdxl_pose"]
EDIT_WORKFLOWS = ["zimage_edit", "flux2_klein_4b_ref", "qwen_image_edit_2509"]


class VramSampler:
    def __init__(self):
        self.peak_mb = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def _run(self):
        while not self._stop.is_set():
            try:
                out = subprocess.run(
                    ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                    capture_output=True, text=True, timeout=5)
                used = int(out.stdout.strip().splitlines()[0])
                self.peak_mb = max(self.peak_mb, used)
            except Exception:
                pass
            self._stop.wait(0.4)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._stop.set()


def free_comfyui(client: ComfyUIClient) -> None:
    try:
        import urllib.request
        req = urllib.request.Request(
            client.base_url + "free", data=b'{"unload_models": true, "free_memory": true}',
            headers={"Content-Type": "application/json"}, method="POST")
        urllib.request.urlopen(req, timeout=30).read()
    except Exception as exc:  # noqa: BLE001
        print(f"  [warn] /free failed: {exc}")


class Runner:
    def __init__(self, out_dir: Path):
        self.client = ComfyUIClient()
        self.registry = ComfyWorkflowRegistry(self.client)
        self.engine = ArtEngine(self.client, self.registry)
        self.out_dir = out_dir
        self.out_dir.mkdir(parents=True, exist_ok=True)
        self.manifest = open(out_dir / "manifest.jsonl", "a", encoding="utf-8")
        self.seen_workflows: set[str] = set()

    def log(self, entry: dict) -> None:
        self.manifest.write(json.dumps(entry) + "\n")
        self.manifest.flush()
        status = entry.get("status")
        print(f"  [{status}] {entry.get('workflow')}/{entry.get('task')} "
              f"{entry.get('elapsed_s', '')}s peak={entry.get('peak_vram_mb', '')}MB", flush=True)

    def run_one(self, workflow_id: str, task: str, *, prompt: str, negative: str | None = "",
                width: int = 1024, height: int = 1024, seed: int = 42,
                reference: Path | None = None, pose: Path | None = None,
                control_weight: float | None = None, timeout: float = 3600.0) -> dict:
        entry: dict = {"workflow": workflow_id, "task": task, "seed": seed, "prompt": prompt,
                       "width": width, "height": height, "control_weight": control_weight,
                       "cold": workflow_id not in self.seen_workflows, "ts": time.strftime("%Y-%m-%dT%H:%M:%S")}
        try:
            workflow, _sha = self.registry.load(workflow_id)
            slots = self.registry.metadata(workflow_id)["patch_slots"]
            values: dict = {}
            if reference is not None:
                values["reference_image"] = self.client.upload_image(reference)
            if pose is not None:
                values["pose_image"] = self.client.upload_image(pose)
            patched = _patch_workflow(
                workflow, slots, prompt, negative, width, height, seed,
                prefix=f"bench_{workflow_id}_{task}",
                reference_image=values.get("reference_image"),
                pose_image=values.get("pose_image"),
                control_weight=control_weight,
            )
            sampler = VramSampler()
            start = time.monotonic()
            with sampler:
                raw, prompt_id, _ref = self.engine.run(patched, timeout=timeout)
            entry["elapsed_s"] = round(time.monotonic() - start, 2)
            entry["peak_vram_mb"] = sampler.peak_mb
            entry["prompt_id"] = prompt_id
            dest_dir = self.out_dir / workflow_id
            dest_dir.mkdir(exist_ok=True)
            dest = dest_dir / f"{task}_s{seed}.png"
            dest.write_bytes(raw)
            entry["file"] = str(dest.relative_to(self.out_dir))
            entry["status"] = "ok"
        except Exception as exc:  # noqa: BLE001 - a failed generation is a benchmark result, not a crash
            entry["status"] = "error"
            entry["error"] = f"{type(exc).__name__}: {exc}"
            entry.setdefault("elapsed_s", round(time.monotonic() - start, 2) if 'start' in dir() else None)
        self.seen_workflows.add(workflow_id)
        self.log(entry)
        return entry

    def ready(self, workflow_id: str) -> bool:
        preflight = self.registry.preflight(workflow_id)
        if not preflight["ready"]:
            print(f"SKIP {workflow_id}: comfy={preflight.get('comfy_online')} "
                  f"missing_models={preflight['missing_models']} missing_nodes={preflight['missing_nodes']}")
            self.log({"workflow": workflow_id, "task": "-", "status": "skipped_not_ready",
                      "missing_models": preflight["missing_models"], "missing_nodes": preflight["missing_nodes"]})
            return False
        return True


def suite_smoke(runner: Runner) -> None:
    for wf in T2I_WORKFLOWS + POSE_WORKFLOWS + EDIT_WORKFLOWS:
        if not runner.ready(wf):
            continue
        kwargs: dict = {}
        if "pose" in wf:
            kwargs["pose"] = HERE / "assets" / "poses" / "p01_t_pose.png"
            kwargs["control_weight"] = 1.0
        if "edit" in wf or wf.endswith("_ref"):
            kwargs["reference"] = HERE / "assets" / "smoke_source.png"
        runner.run_one(wf, "smoke", prompt="side-view 2D platformer hero with red scarf, cel-shaded, plain background, full body",
                       width=768, height=768, seed=7, **kwargs)


def suite_t2i(runner: Runner, limit: int | None) -> None:
    data = json.loads((HERE / "prompts.json").read_text(encoding="utf-8"))
    prompts = data["prompts"][:limit] if limit else data["prompts"]
    for wf in T2I_WORKFLOWS:
        if not runner.ready(wf):
            continue
        for p in prompts:
            runner.run_one(wf, p["id"], prompt=p["prompt"], negative=data.get("negative", ""), seed=42)


def suite_pose(runner: Runner, limit: int | None) -> None:
    data = json.loads((HERE / "poses.json").read_text(encoding="utf-8"))
    poses = data["poses"][:limit] if limit else data["poses"]
    for wf in POSE_WORKFLOWS:
        if not runner.ready(wf):
            continue
        for pose in poses:
            runner.run_one(wf, pose["id"], prompt=POSE_PROMPT, seed=1234,
                           pose=HERE / "assets" / "poses" / f"{pose['id']}.png", control_weight=1.0)


def make_sources(runner: Runner) -> dict[str, Path]:
    """Generate the shared edit sources with the production model (recorded in the same manifest)."""
    from PIL import Image, ImageDraw
    src_dir = runner.out_dir / "_sources"
    src_dir.mkdir(exist_ok=True)
    chef = src_dir / "chef.png"
    hero = src_dir / "hero.png"
    if not chef.exists():
        runner.run_one("zimage_turbo", "edit_source_chef",
                       prompt="portrait of a cheerful chef wearing a tall white chef hat and red neckerchief, holding a ladle, cartoon game art style, head and shoulders, plain cream background",
                       seed=42)
        # run_one saved under zimage_turbo/; copy to sources
        saved = runner.out_dir / "zimage_turbo" / "edit_source_chef_s42.png"
        if saved.exists():
            chef.write_bytes(saved.read_bytes())
    if not hero.exists():
        runner.run_one("zimage_turbo", "edit_source_hero",
                       prompt="side-view 2D platformer game character, young adventurer with red scarf and brass goggles standing, cel-shaded game art, plain light background, full body",
                       seed=42)
        saved = runner.out_dir / "zimage_turbo" / "edit_source_hero_s42.png"
        if saved.exists():
            hero.write_bytes(saved.read_bytes())
    damaged = src_dir / "hero_damaged.png"
    if hero.exists() and not damaged.exists():
        img = Image.open(hero).convert("RGB")
        draw = ImageDraw.Draw(img)
        w, h = img.size
        draw.rectangle([0, int(h * 0.72), w, h], fill=(0, 0, 0))  # erase lower legs/feet
        img.save(damaged)
    return {"chef": chef, "hero": hero, "hero_damaged": damaged}


# task_id -> (source_key, instruction_prompt, img2img_finished_picture_prompt)
EDIT_TASKS = [
    ("e1_remove_ladle", "chef",
     "Remove the ladle from the chef's hand. Keep the face, hat, clothes and background exactly the same.",
     "cheerful chef portrait, tall white chef hat, red neckerchief, empty hands, smiling, plain cream background, cartoon game art"),
    ("e2_change_clothes", "chef",
     "Change the chef's white jacket into a green apron worn over a yellow shirt. Keep the same face, hat, pose and background.",
     "cheerful chef portrait, tall white chef hat, green apron over yellow shirt, holding a ladle, plain cream background, cartoon game art"),
    ("e3_change_background", "hero",
     "Replace the plain background with a sunset beach with palm trees and ocean waves. Keep the character exactly the same.",
     "side-view 2D platformer adventurer with red scarf and brass goggles on a sunset beach with palm trees, cel-shaded game art, full body"),
    ("e4_replace_scarf", "hero",
     "Replace the red scarf with a flowing blue cape. Keep the character, pose and background exactly the same.",
     "side-view 2D platformer adventurer with flowing blue cape and brass goggles, plain light background, cel-shaded game art, full body"),
    ("e5_repair_legs", "hero_damaged",
     "Restore the missing lower legs and boots naturally so the character is complete. Keep everything else the same.",
     "side-view 2D platformer adventurer with red scarf and brass goggles standing, complete legs and boots, plain light background, cel-shaded game art, full body"),
    ("e6_pose_wave", "chef",
     "Show the same chef character in full body, waving cheerfully with one hand raised, side view. Keep the same face, hat and outfit.",
     "full-body side-view cheerful chef character waving with raised hand, tall white chef hat, red neckerchief, plain cream background, cartoon game art"),
]


def suite_edit(runner: Runner, limit: int | None) -> None:
    sources = make_sources(runner)
    tasks = EDIT_TASKS[:limit] if limit else EDIT_TASKS
    for wf in EDIT_WORKFLOWS:
        if not runner.ready(wf):
            continue
        for task_id, src_key, instruction, finished in tasks:
            prompt = finished if wf == "zimage_edit" else instruction
            runner.run_one(wf, task_id, prompt=prompt, seed=99, reference=sources[src_key])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--suite", choices=["smoke", "t2i", "pose", "edit"], required=True)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--out", type=Path, default=None)
    args = ap.parse_args()

    out = args.out or (HERE / "results" / f"{time.strftime('%Y%m%d_%H%M%S')}_{args.suite}")
    runner = Runner(out)
    print(f"output: {out}")
    free_comfyui(runner.client)
    if args.suite == "smoke":
        # a tiny reference source for edit workflows
        src = HERE / "assets" / "smoke_source.png"
        if not src.exists():
            from PIL import Image
            src.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (512, 512), (200, 180, 160)).save(src)
        suite_smoke(runner)
    elif args.suite == "t2i":
        suite_t2i(runner, args.limit)
    elif args.suite == "pose":
        suite_pose(runner, args.limit)
    else:
        suite_edit(runner, args.limit)
    runner.manifest.close()
    print("done")
    return 0


if __name__ == "__main__":
    sys.exit(main())
