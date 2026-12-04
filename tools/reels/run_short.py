r"""Run one spec that is not in specs.REELS (generalised run_fever.py). Output goes to output/reels/<slug>/.

  .venv\Scripts\python.exe -u tools/reels/run_short.py <module> tts|music|art|syncvoices|clips|assemble|sound|lipcheck|thumbart|thumbcompose|publish|stage|status

<module> is a spec module that defines SPEC (or, for spec_gta6_fever_v2, FEVER_V2/THUMB_V2/FINAL_THUMB_V2/COPY_V2/THUMB_LOOK_V2: the module may name them
through a REGISTER dict {spec, thumb, final_thumb, copy, thumb_look}). GPU stages first wait until no other job uses the GPU (REEL_GATE=0 turns that off);
nothing is killed or restarted. Every stage is resumable. `sound` plans the sound effects per shot (tools/reels/sfx_plan.py) and writes cue_report.md/json.
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import importlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
os.environ.setdefault("REEL_IMG_WORKFLOW", "zimage_turbo")
os.environ.setdefault("PANELFLOW_COMFYUI_WORKFLOW_DIR", r"E:\VIJAY SEKAR\ComfyUI\workflow")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import make_reel  # noqa: E402
import publish  # noqa: E402
import specs  # noqa: E402
import thumbs  # noqa: E402

READY = ROOT / "output" / "reels" / "_READY_TO_UPLOAD"


def gpu_busy() -> str:
    try:
        q = json.loads(urllib.request.urlopen("http://127.0.0.1:8188/queue", timeout=5).read())
        if q.get("queue_running") or q.get("queue_pending"):
            return "ComfyUI has a job running"
    except Exception:
        pass
    try:
        util = int(subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"], capture_output=True, text=True).stdout.split()[0])
        if util > 25:
            return f"GPU at {util}%"
    except Exception:
        pass
    return ""


def wait_gpu(max_hours: float = 6.0) -> None:
    if os.environ.get("REEL_GATE") == "0":
        return
    t0, clear = time.time(), 0
    while time.time() - t0 < max_hours * 3600:
        why = gpu_busy()
        clear = 0 if why else clear + 1
        if clear >= 3:
            return
        time.sleep(15 if not why else 60)
        if why:
            print(f"waiting for the GPU: {why}", flush=True)
    sys.exit("gave up waiting for the GPU")


def register(modname: str) -> dict:
    reg = importlib.import_module(modname).REGISTER
    spec = reg["spec"]
    specs.REELS.append(spec)
    specs.NO_REF[spec["slug"]] = set(spec.get("noref", ()))
    thumbs.THUMBS[spec["slug"]] = reg["thumb"]
    thumbs.FINAL[spec["slug"]] = reg["final_thumb"]
    if reg.get("thumb_look"):
        thumbs.LOOKS[spec["slug"]] = reg["thumb_look"]
    publish.COPY[spec["slug"]] = reg["copy"]
    return reg


def stage_ready(spec: dict, final_thumb) -> None:
    READY.mkdir(parents=True, exist_ok=True)
    (READY / "thumbnails").mkdir(exist_ok=True)
    slug = spec["slug"]
    src = make_reel.rdir(spec, f"{slug}.mp4")
    if make_reel.have(src):
        shutil.copy2(src, READY / f"{slug}.mp4")
    cover = make_reel.rdir(spec, "thumb", f"thumb_{final_thumb[0]}.jpg")
    if make_reel.have(cover):
        shutil.copy2(cover, READY / "thumbnails" / f"{slug}.jpg")
    print("staged (a copy):", READY / f"{slug}.mp4")


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    reg = register(sys.argv[1])
    spec, cmd = reg["spec"], sys.argv[2]
    slug = spec["slug"]
    if cmd in ("tts", "music", "art", "clips", "thumbart"):
        wait_gpu()
    if cmd == "clips" and spec.get("lipsync"):          # speaking shots from their voice, the rest closed-mouth (tools/reels/lipsync.py)
        import lipsync
        lipsync.stage_clips(spec)
    elif cmd == "syncvoices":
        import lipsync
        lipsync.sync_voices(spec)
    elif cmd == "lipcheck":
        import lip_check
        d = make_reel.rdir(spec)
        rows = lip_check.check_reel(spec, d)
        (d / "lip_report.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
        print(json.dumps(rows, indent=1))
        print(lip_check.strip(spec, d, d / "lip_strip.jpg"))
        sys.exit(0 if all(r["ok"] for r in rows) else 1)
    elif cmd in make_reel.STAGES:
        make_reel.STAGES[cmd]([spec])
    elif cmd == "thumbart":
        thumbs.stage_art([slug])
    elif cmd == "thumbcompose":
        thumbs.stage_compose([slug])
    elif cmd == "sound":
        import sound_pass
        print(json.dumps(sound_pass.run(spec), indent=1))
    elif cmd == "publish":
        _, md = publish.build(spec, reg["copy"])
        dest = make_reel.rdir(spec, "PUBLISH.md")
        dest.write_text(md, encoding="utf-8")
        print("wrote", dest)
    elif cmd == "stage":
        stage_ready(spec, reg["final_thumb"])
    else:
        sys.exit(f"unknown command {cmd}\n{__doc__}")


if __name__ == "__main__":
    main()
