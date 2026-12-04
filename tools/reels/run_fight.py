r"""Run one narration cut of the original anime fight reel (tools/reels/spec_fight.py) without touching shared specs.

  .venv\Scripts\python.exe -u tools/reels/run_fight.py v1 tts|music|art|clips|assemble|status|stage
  .venv\Scripts\python.exe -u tools/reels/run_fight.py v1 thumbart|thumbcompose|publish

v1 = hype commentator (r19_fight_hype), v2 = inner monologue (r20_fight_mono), v3 = captions only (r21_fight_silent).

All three cuts share ONE visual spine: the 10 stills and 6 H3 clips are rendered once for the first cut and copied into the
other two, so the GPU draws the fight a single time and only the voice, score, captions and cuts differ. Every stage is
resumable and skips files that already exist. `assemble` uses tools/reels/cine.py (cine=True), not make_reel.
"""
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
os.environ.setdefault("REEL_IMG_WORKFLOW", "zimage_turbo")   # the owner's reel default: one look, no stray text
os.environ.setdefault("PANELFLOW_COMFYUI_WORKFLOW_DIR", r"E:\VIJAY SEKAR\ComfyUI\workflow")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import make_reel  # noqa: E402
import publish  # noqa: E402
import specs  # noqa: E402
import thumbs  # noqa: E402
from spec_fight import REGISTERS, SLUGS  # noqa: E402

READY = ROOT / "output" / "reels" / "_READY_TO_UPLOAD"
VISUAL_DIRS = ("panels", "clips")
# v1 draws the shared spine. The other cuts only ever copy FROM it: with an unordered search, deleting one still from v1 and re-running
# `art` had the stale copy from v2 written back into v1, so the redraw silently never happened (measured).
SPINE = SLUGS["v1"]


def reuse_visuals(spec: dict) -> None:
    """Copy the stills and clips of the spine cut into this one (same spine, so no redraw). The spine itself is never filled from another cut."""
    if spec["slug"] == SPINE:
        return
    target = make_reel.rdir(spec)
    src = make_reel.OUT / SPINE
    if not (src / "panels" / "s1.png").exists():
        return
    copied = 0
    for sub in VISUAL_DIRS:
        (target / sub).mkdir(parents=True, exist_ok=True)
        for f in sorted((src / sub).glob("s*.*")):
            dst = target / sub / f.name
            if not make_reel.have(dst):
                shutil.copy2(f, dst)
                copied += 1
    if copied:
        print(f"visuals: reused {copied} file(s) from {SPINE}")


def stage_assemble(spec: dict) -> None:
    import cine
    cine.build(spec, 1.0, False)


def stage_ready(spec: dict) -> None:
    READY.mkdir(parents=True, exist_ok=True)
    (READY / "thumbnails").mkdir(exist_ok=True)
    slug = spec["slug"]
    src = make_reel.rdir(spec, f"{slug}.mp4")
    if make_reel.have(src):
        shutil.copy2(src, READY / f"{slug}.mp4")
    cover = make_reel.rdir(spec, "thumb", f"thumb_{REGISTERS[spec['v']]['final_thumb'][0]}.jpg")
    if make_reel.have(cover):
        shutil.copy2(cover, READY / "thumbnails" / f"{slug}.jpg")
    print("staged (a copy):", READY / f"{slug}.mp4")


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    v, cmd = sys.argv[1], sys.argv[2]
    if v not in REGISTERS:
        sys.exit(f"unknown cut {v!r}\n{__doc__}")
    reg = REGISTERS[v]
    spec = reg["spec"]
    spec["v"] = v
    specs.REELS.append(spec)
    specs.NO_REF[spec["slug"]] = set()
    thumbs.THUMBS[spec["slug"]] = reg["thumb"]
    thumbs.FINAL[spec["slug"]] = reg["final_thumb"]
    thumbs.LOOKS[spec["slug"]] = reg["thumb_look"]
    publish.COPY[spec["slug"]] = reg["copy"]

    if cmd in ("art", "clips", "assemble"):
        reuse_visuals(spec)
    if cmd in make_reel.STAGES and cmd != "assemble":
        make_reel.STAGES[cmd]([spec])
    elif cmd == "assemble":
        stage_assemble(spec)
    elif cmd == "thumbart":
        thumbs.stage_art([spec["slug"]])
    elif cmd == "thumbcompose":
        thumbs.stage_compose([spec["slug"]])
    elif cmd == "publish":
        _, md = publish.build(spec, reg["copy"])
        dest = make_reel.rdir(spec, "PUBLISH.md")
        dest.write_text(md, encoding="utf-8")
        print("wrote", dest)
    elif cmd == "stage":
        stage_ready(spec)
    else:
        sys.exit(f"unknown stage {cmd}\n{__doc__}")


if __name__ == "__main__":
    main()
