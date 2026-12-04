"""QA the three anime-fight cuts on the real mp4 files.

  .venv\\Scripts\\python.exe tools/reels/qa_fight.py [v1 v2 v3]

Same checks as qa_gta6_launch.py: 1080x1920 / 30 fps / 20-32 s, integrated loudness and true peak,
Whisper transcript against the scripted lines (skipped for the caption-only cut), and a 12-frame strip.
Nothing here judges the fight, the mix or the voices by ear - that stays with the owner.
"""
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))

import make_reel  # noqa: E402
import specs  # noqa: E402
from spec_fight import REGISTERS, SLUGS  # noqa: E402

OUT = ROOT / "output" / "reels"
LOGS = OUT / "_logs"


def ffprobe(path: Path) -> dict:
    raw = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    data = json.loads(raw)
    video = next(s for s in data["streams"] if s["codec_type"] == "video")
    return dict(width=video["width"], height=video["height"], fps=video.get("r_frame_rate", ""),
                duration=float(data["format"]["duration"]))


def loudness(path: Path) -> dict:
    proc = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-"],
                          capture_output=True, text=True)
    lufs = re.findall(r"I:\s*(-?[\d.]+) LUFS", proc.stderr)
    peak = re.findall(r"Peak:\s*(-?[\d.]+) dBFS", proc.stderr)
    return dict(lufs=float(lufs[-1]) if lufs else None, true_peak=float(peak[-1]) if peak else None)


def words_only(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower().replace("’", "'"))


def wer(expected: list[str], actual: list[str]) -> float:
    if not expected:
        return 0.0
    prev = list(range(len(actual) + 1))
    for i, want in enumerate(expected, 1):
        cur = [i] + [0] * len(actual)
        for j, got in enumerate(actual, 1):
            cur[j] = min(cur[j - 1] + 1, prev[j] + 1, prev[j - 1] + (want != got))
        prev = cur
    return prev[-1] / len(expected)


def transcript(path: Path) -> str:
    from engine.narration.runtime.audio import WhisperStt
    with tempfile.TemporaryDirectory(prefix="fightqa_") as tmp:
        wav = Path(tmp) / "audio.wav"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "16000", str(wav)], check=True)
        return WhisperStt().words(wav)[0]


def strip(path: Path, dest: Path, duration: float) -> None:
    from PIL import Image, ImageDraw
    frames = []
    with tempfile.TemporaryDirectory(prefix="fightstrip_") as tmp:
        for i in range(12):
            at = (i + 0.5) * duration / 12
            shot = Path(tmp) / f"f{i}.png"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{at:.3f}", "-i", str(path), "-frames:v", "1",
                            "-vf", "scale=216:384", str(shot)], check=True)
            frames.append(Image.open(shot).convert("RGB"))
    canvas = Image.new("RGB", (216 * 6, 384 * 2), (18, 18, 22))
    draw = ImageDraw.Draw(canvas)
    for i, im in enumerate(frames):
        x, y = (i % 6) * 216, (i // 6) * 384
        canvas.paste(im, (x, y))
        draw.text((x + 5, y + 5), f"{i + 1}", fill=(255, 255, 0))
    canvas.save(dest, quality=92)


def main():
    picks = sys.argv[1:] or list(SLUGS)
    results = {}
    for v in picks:
        reg = REGISTERS[v]
        reel = dict(reg["spec"])
        reel["v"] = v
        specs.REELS.append(reel)
        slug = reel["slug"]
        path = make_reel.rdir(reel, f"{slug}.mp4")
        if not make_reel.have(path):
            results[slug] = {"error": "missing final mp4"}
            print(slug, "MISSING", flush=True)
            continue
        info, sound = ffprobe(path), loudness(path)
        spoken = " ".join(s.get("line") or "" for s in reel["scenes"])
        error = None
        if spoken.strip():
            error = round(wer(words_only(spoken), words_only(transcript(path))), 3)
        sheet = LOGS / f"qa_{slug}.jpg"
        LOGS.mkdir(parents=True, exist_ok=True)
        strip(path, sheet, info["duration"])
        results[slug] = dict(**info, **sound, wer=error, strip=str(sheet))
        print(f"{slug:20s} {info['width']}x{info['height']} {info['fps']} {info['duration']:.1f}s "
              f"lufs={sound['lufs']} peak={sound['true_peak']} wer={error}", flush=True)
    dest = LOGS / "FIGHT_QA.json"
    dest.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print("wrote", dest)


if __name__ == "__main__":
    main()
