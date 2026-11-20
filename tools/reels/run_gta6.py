"""Run the GTA 6 reaction reel (r18) without editing the shared reel spec files.

  .venv\\Scripts\\python.exe tools/reels/run_gta6.py tts|music|art|clips|assemble|status
  .venv\\Scripts\\python.exe tools/reels/run_gta6.py thumbart|thumbcompose
  .venv\\Scripts\\python.exe tools/reels/run_gta6.py publish

Appends the spec to specs.REELS at runtime (the same mechanism as run_lunch.py), so no other reel's configuration changes.
Stages are resumable: each skips files that already exist.
"""
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import specs  # noqa: E402
from spec_gta6 import COPY, FINAL_THUMB, GTA6, THUMB  # noqa: E402

specs.REELS.append(GTA6)


def main():
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    stage = sys.argv[1]
    if stage in {"tts", "music", "art", "clips", "assemble", "status"}:
        import make_reel
        make_reel.STAGES[stage]([GTA6])
    elif stage in {"thumbart", "thumbcompose"}:
        import thumbs
        thumbs.THUMBS[GTA6["slug"]] = THUMB
        thumbs.FINAL[GTA6["slug"]] = FINAL_THUMB
        (thumbs.stage_art if stage == "thumbart" else thumbs.stage_compose)([GTA6["slug"]])
    elif stage == "publish":
        import publish
        _, md = publish.build(GTA6, COPY)
        dest = publish.ROOT / "output" / "reels" / GTA6["slug"] / "PUBLISH.md"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(md, encoding="utf-8")
        print("wrote", dest)
    else:
        sys.exit(f"unknown stage {stage}\n{__doc__}")


if __name__ == "__main__":
    main()
