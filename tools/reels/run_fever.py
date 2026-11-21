r"""Run the r39 'GTA 6 Fever' short without touching shared spec files; output goes to output/reels/r39_gta6_fever/.

  .venv\Scripts\python.exe -u tools/reels/run_fever.py tts|music|art|clips|assemble|sound|thumbart|thumbcompose|publish|stage|status

GPU stages (tts, music, art, clips, thumbart) first wait until no other job uses the GPU (ComfyUI queue empty and the card idle), because other sessions
share this machine; they never kill or restart anything. REEL_GATE=0 turns the wait off. Every stage is resumable. `sound` plans the sound effects per shot
(tools/reels/sfx_plan.py), writes cue_report.md/json and re-burns the final mp4 with them.
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
os.environ.setdefault("REEL_IMG_WORKFLOW", "zimage_turbo")      # Z-Image draws no stray text (owner 2026-11-17); the channel's current look
os.environ.setdefault("PANELFLOW_COMFYUI_WORKFLOW_DIR", r"E:\VIJAY SEKAR\ComfyUI\workflow")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import make_reel  # noqa: E402
import publish  # noqa: E402
import specs  # noqa: E402
import thumbs  # noqa: E402
from spec_gta6_fever import COPY, FEVER, FINAL_THUMB, THUMB  # noqa: E402

specs.REELS.append(FEVER)
specs.NO_REF[FEVER["slug"]] = set(FEVER["noref"])
thumbs.THUMBS[FEVER["slug"]] = THUMB
thumbs.FINAL[FEVER["slug"]] = FINAL_THUMB
publish.COPY[FEVER["slug"]] = COPY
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
        if not why:
            time.sleep(15)
        else:
            print(f"waiting for the GPU: {why}", flush=True)
            time.sleep(60)
    sys.exit("gave up waiting for the GPU")


def stage_ready() -> None:
    READY.mkdir(parents=True, exist_ok=True)
    (READY / "thumbnails").mkdir(exist_ok=True)
    slug = FEVER["slug"]
    for name in (f"{slug}.mp4",):
        src = make_reel.rdir(FEVER, name)
        if make_reel.have(src):
            shutil.copy2(src, READY / name)
    cover = make_reel.rdir(FEVER, "thumb", f"thumb_{FINAL_THUMB[0]}.jpg")
    if make_reel.have(cover):
        shutil.copy2(cover, READY / "thumbnails" / f"{slug}.jpg")
    print("staged (a copy):", READY / f"{slug}.mp4")


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    cmd, slug = sys.argv[1], FEVER["slug"]
    if cmd in ("tts", "music", "art", "clips", "thumbart"):
        wait_gpu()
    if cmd in make_reel.STAGES:
        make_reel.STAGES[cmd]([FEVER])
    elif cmd == "thumbart":
        thumbs.stage_art([slug])
    elif cmd == "thumbcompose":
        thumbs.stage_compose([slug])
    elif cmd == "sound":
        import sound_pass
        print(json.dumps(sound_pass.run(FEVER), indent=1))
    elif cmd == "publish":
        _, md = publish.build(FEVER, COPY)
        dest = make_reel.rdir(FEVER, "PUBLISH.md")
        dest.write_text(md, encoding="utf-8")
        print("wrote", dest)
    elif cmd == "stage":
        stage_ready()
    else:
        sys.exit(f"unknown command {cmd}\n{__doc__}")


if __name__ == "__main__":
    main()
