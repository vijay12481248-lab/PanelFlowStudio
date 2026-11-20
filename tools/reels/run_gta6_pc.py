"""Run the ten 'GTA 6 is console-only' meme reels (r19-r28) without touching shared spec files.

  .venv\\Scripts\\python.exe tools/reels/run_gta6_pc.py batch       # all ten, stage by stage, resumable
  .venv\\Scripts\\python.exe tools/reels/run_gta6_pc.py tts|music|art|clips|assemble|status
  .venv\\Scripts\\python.exe tools/reels/run_gta6_pc.py thumbart|thumbcompose|publish|stage

Every stage appends the ten specs to specs.REELS at runtime and registers their thumbnails and
publish copy, so no other reel's configuration changes. Long stages are run with `python -u`
in the background; the pipeline never restarts ComfyUI or Ollama.
"""
import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
# One look across pictures and covers: Z-Image draws no stray text (owner 2026-11-17).
os.environ.setdefault("REEL_IMG_WORKFLOW", "zimage_turbo")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import specs  # noqa: E402
import thumbs  # noqa: E402
import publish  # noqa: E402
import make_reel  # noqa: E402
from spec_gta6_pc import COPY, FINAL, ONE_LINE, REELS, THUMBS  # noqa: E402

for _r in REELS:
    specs.REELS.append(_r)
    if _r.get("noref"):
        specs.NO_REF[_r["slug"]] = set(_r["noref"])
for _slug, _entry in THUMBS.items():
    thumbs.THUMBS[_slug] = _entry
    thumbs.FINAL[_slug] = FINAL[_slug]
thumbs.ONE_LINE.update(ONE_LINE)
publish.COPY.update(COPY)

SLUGS = [r["slug"] for r in REELS]
READY = ROOT / "output" / "reels" / "_READY_TO_UPLOAD"


def _publish():
    parts = ["# Titles, descriptions and tags - ten GTA 6 console-only meme reels\n"]
    for n, reel in enumerate(REELS, 1):
        _, md = publish.build(reel, COPY[reel["slug"]])
        dest = make_reel.rdir(reel, "PUBLISH.md")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(md, encoding="utf-8")
        parts.append(md.replace("# ", f"# {n}. ", 1))
        print("publish:", dest, flush=True)
    (READY / "GTA6_PC_PUBLISH_ALL.md").write_text("\n---\n\n".join(parts), encoding="utf-8")


def _stage():
    """Copy finished videos and chosen covers into the ready folder (a copy, never a move)."""
    READY.mkdir(parents=True, exist_ok=True)
    (READY / "thumbnails").mkdir(parents=True, exist_ok=True)
    for reel in REELS:
        slug = reel["slug"]
        src = make_reel.rdir(reel, f"{slug}.mp4")
        if make_reel.have(src):
            shutil.copy2(src, READY / f"{slug}.mp4")
        variant = FINAL[slug][0]
        cover = make_reel.rdir(reel, "thumb", f"thumb_{variant}.jpg")
        if make_reel.have(cover):
            shutil.copy2(cover, READY / "thumbnails" / f"{slug}.jpg")
        state = make_reel.reel_status(reel)
        print(f"staged {slug}: final {'yes' if state['final'] else 'NO'} cover {'yes' if make_reel.have(cover) else 'NO'}", flush=True)


def batch():
    for name in ("tts", "music", "art", "clips", "assemble", "thumbart", "thumbcompose"):
        print(f"\n===== STAGE {name} =====", flush=True)
        if name.startswith("thumb"):
            (thumbs.stage_art if name == "thumbart" else thumbs.stage_compose)(SLUGS)
        else:
            make_reel.STAGES[name](REELS)
    _publish()
    _stage()
    print("\n===== STATUS =====", flush=True)
    make_reel.stage_status(REELS)


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    cmd = sys.argv[1]
    if cmd == "batch":
        batch()
    elif cmd in make_reel.STAGES:
        make_reel.STAGES[cmd](REELS)
    elif cmd == "thumbart":
        thumbs.stage_art(SLUGS)
    elif cmd == "thumbcompose":
        thumbs.stage_compose(SLUGS)
    elif cmd == "publish":
        _publish()
    elif cmd == "stage":
        _stage()
    else:
        sys.exit(f"unknown command {cmd}\n{__doc__}")


if __name__ == "__main__":
    main()
