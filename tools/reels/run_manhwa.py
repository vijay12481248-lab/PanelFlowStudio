r"""Run the original manhwa-recap short (tools/reels/spec_manhwa.py) end to end.

  .venv\Scripts\python.exe -u tools/reels/run_manhwa.py tts|music|art|clips|assemble|thumbart|thumbcompose|publish|stage|status

GPU stages first wait until no other job uses the GPU (ComfyUI queue empty and the card idle); REEL_GATE=0 turns the wait off.
Every stage is resumable and skips files that already exist. `assemble` uses tools/reels/cine.py (cine=True), not make_reel.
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
os.environ.setdefault("REEL_IMG_WORKFLOW", "zimage_turbo")
os.environ.setdefault("PANELFLOW_COMFYUI_WORKFLOW_DIR", r"E:\VIJAY SEKAR\ComfyUI\workflow")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import make_reel  # noqa: E402
import publish  # noqa: E402
import specs  # noqa: E402
import thumbs  # noqa: E402
from spec_manhwa import REGISTER  # noqa: E402

SPEC = REGISTER["spec"]
specs.REELS.append(SPEC)
specs.NO_REF[SPEC["slug"]] = set(SPEC.get("noref", ()))
thumbs.THUMBS[SPEC["slug"]] = REGISTER["thumb"]
thumbs.FINAL[SPEC["slug"]] = REGISTER["final_thumb"]
thumbs.LOOKS[SPEC["slug"]] = REGISTER["thumb_look"]
publish.COPY[SPEC["slug"]] = REGISTER["copy"]
READY = ROOT / "output" / "reels" / "_READY_TO_UPLOAD"


def gpu_busy() -> str:
    try:
        q = json.loads(urllib.request.urlopen("http://127.0.0.1:8188/queue", timeout=5).read())
        if q.get("queue_running") or q.get("queue_pending"):
            return "ComfyUI has a job running"
    except Exception:
        pass
    try:
        util = int(subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu", "--format=csv,noheader,nounits"],
                                  capture_output=True, text=True).stdout.split()[0])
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
    slug = SPEC["slug"]
    src = make_reel.rdir(SPEC, f"{slug}.mp4")
    if make_reel.have(src):
        shutil.copy2(src, READY / f"{slug}.mp4")
    cover = make_reel.rdir(SPEC, "thumb", f"thumb_{REGISTER['final_thumb'][0]}.jpg")
    if make_reel.have(cover):
        shutil.copy2(cover, READY / "thumbnails" / f"{slug}.jpg")
    print("staged (a copy):", READY / f"{slug}.mp4")


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    cmd = sys.argv[1]
    if cmd in ("tts", "music", "art", "clips", "thumbart"):
        wait_gpu()
    if cmd in make_reel.STAGES and cmd != "assemble":
        make_reel.STAGES[cmd]([SPEC])
    elif cmd == "assemble":
        import cine
        allow_stills = ("--stills" in sys.argv[1:]) or os.environ.get("REEL_STILLS") == "1"
        cine.build(SPEC, 1.0, allow_stills)
    elif cmd == "assemble-stills":
        import cine
        cine.build(SPEC, 1.0, True)
    elif cmd in ("music-video", "music-video-nocap"):
        # Stills only + ACE-Step 1.5 score only: no narration, no sound-effect bus, word-by-word captions tell the story.
        import cine
        import sfx_plan
        from spec_manhwa import music_only_spec
        sfx_plan.plan_shots = lambda shots, total, merge_ms=80, cine=False: sfx_plan.Plan(total=total)
        if cmd == "music-video-nocap":  # no burned hook / captions: picture + score only
            empty_ass = (
                "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n\n"
                "[V4+ Styles]\nFormat: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,"
                "Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\n"
                "Style: Cap,Impact,96,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,1,0,1,9,3,2,60,60,420,1\n\n"
                "[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n"
            )
            cine.build_ass = lambda r, plan: empty_ass
        cine.build(music_only_spec(), 1.0, True)
    elif cmd == "thumbart":
        thumbs.stage_art([SPEC["slug"]])
    elif cmd == "thumbcompose":
        thumbs.stage_compose([SPEC["slug"]])
    elif cmd == "publish":
        _, md = publish.build(SPEC, REGISTER["copy"])
        dest = make_reel.rdir(SPEC, "PUBLISH.md")
        dest.write_text(md, encoding="utf-8")
        print("wrote", dest)
    elif cmd == "stage":
        stage_ready()
    else:
        sys.exit(f"unknown command {cmd}\n{__doc__}")


if __name__ == "__main__":
    main()
