"""Black-frame and freeze-hold scan for the ten GTA 6 launch reels (real mp4 files)."""
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "reels_gta6_launch"
QA = OUT / "GTA6_LAUNCH_QA.json"


def ffmpeg_scan(path: Path) -> dict:
    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-i", str(path),
           "-vf", "blackdetect=d=0.1:pix_th=0.10,freezedetect=n=-60dB:d=3",
           "-an", "-f", "null", "-"]
    text = subprocess.run(cmd, capture_output=True, text=True).stderr
    blacks = re.findall(r"black_start:(\S+) black_end:(\S+) black_duration:(\S+)", text)
    freezes = re.findall(r"freeze_start: (\S+) freeze_duration: (\S+)", text)
    return {"black_events": len(blacks), "freeze_over_3s": len(freezes)}


def main() -> None:
    data = json.loads(QA.read_text(encoding="utf-8"))
    for slug, row in data.items():
        path = OUT / slug / f"{slug}.mp4"
        if not path.exists():
            row["frame_scan"] = {"error": "missing mp4"}
            continue
        row["frame_scan"] = ffmpeg_scan(path)
        s = row["frame_scan"]
        print(f"{slug:24s} black={s['black_events']} freeze>3s={s['freeze_over_3s']}", flush=True)
    QA.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    print("updated", QA)


if __name__ == "__main__":
    main()
