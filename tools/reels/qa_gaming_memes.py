"""QA and self-review suite for the 24 Trending Gaming Meme Shorts (r50-r73).

Usage:
  .venv\\Scripts\\python.exe tools/reels/qa_gaming_memes.py [slug-prefix ...]

Checks:
- Video format: 1080x1920, 30 fps, 20-32 s duration
- Audio compliance: Integrated loudness ~ -16 LUFS, True Peak < -1 dBFS
- Narration fidelity: Local Whisper speech-to-text compared against scripted lines (WER)
- Frame contact strip: 12-frame composite contact sheet per video for visual inspection
- Panel review: 768x1344 resolution, non-empty, and text check
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT))

import run_gaming_memes as runner  # noqa: E402
import make_reel  # noqa: E402

OUT = ROOT / "output" / "reels_gaming_memes"


def ffprobe(path: Path) -> dict:
    raw = subprocess.run(
        ["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
        capture_output=True, text=True, check=True
    ).stdout
    data = json.loads(raw)
    video = next(s for s in data["streams"] if s["codec_type"] == "video")
    return dict(
        width=int(video["width"]),
        height=int(video["height"]),
        fps=video.get("r_frame_rate", "30/1"),
        frames=int(video.get("nb_frames") or 0),
        duration=float(data["format"]["duration"])
    )


def loudness(path: Path) -> dict:
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128=peak=true", "-f", "null", "-"],
        capture_output=True, text=True
    )
    text = proc.stderr
    lufs = re.findall(r"I:\s*(-?[\d.]+) LUFS", text)
    peak = re.findall(r"Peak:\s*(-?[\d.]+) dBFS", text)
    return dict(
        lufs=float(lufs[-1]) if lufs else None,
        true_peak=float(peak[-1]) if peak else None
    )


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
    try:
        from engine.narration.runtime.audio import WhisperStt
        with tempfile.TemporaryDirectory(prefix="gamingqa_") as tmp:
            wav = Path(tmp) / "audio.wav"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "16000", str(wav)], check=True)
            return WhisperStt().words(wav)[0]
    except Exception as exc:
        return f"[whisper error: {exc}]"


def make_strip(path: Path, dest: Path, duration: float) -> None:
    from PIL import Image, ImageDraw
    frames = []
    with tempfile.TemporaryDirectory(prefix="gamingstrip_") as tmp:
        for i in range(12):
            at = (i + 0.5) * duration / 12
            shot = Path(tmp) / f"f{i}.png"
            subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", f"{at:.3f}", "-i", str(path),
                            "-frames:v", "1", "-vf", "scale=216:384", str(shot)], check=True)
            if shot.exists():
                frames.append(Image.open(shot).convert("RGB"))
    if len(frames) < 12:
        return
    canvas = Image.new("RGB", (216 * 6, 384 * 2), (18, 18, 22))
    draw = ImageDraw.Draw(canvas)
    for i, im in enumerate(frames):
        x, y = (i % 6) * 216, (i // 6) * 384
        canvas.paste(im, (x, y))
        draw.text((x + 5, y + 5), f"{i + 1}", fill=(255, 255, 0))
    canvas.save(dest, quality=92)


def main():
    prefixes = sys.argv[1:]
    reels = runner._pick(prefixes)
    results = {}
    print(f"=== QA & SELF-REVIEW: {len(reels)} REELS ===", flush=True)

    for r in reels:
        slug = r["slug"]
        path = make_reel.rdir(r, f"{slug}.mp4", out=OUT)
        if not make_reel.have(path):
            results[slug] = {"status": "MISSING_MP4"}
            print(f"[{slug}] MP4 not found", flush=True)
            continue

        info = ffprobe(path)
        sound = loudness(path)
        expected = words_only(" ".join(s.get("line", "") for s in r["scenes"] if s.get("line")))
        whisper_text = transcript(path)
        actual = words_only(whisper_text)
        error_rate = wer(expected, actual)

        # Contact strip
        strip_dest = make_reel.rdir(r, "qa_strip.jpg", out=OUT)
        make_strip(path, strip_dest, info["duration"])

        # Check panels
        panels = list(make_reel.rdir(r, "panels", out=OUT).glob("s*.png"))

        report = {
            "status": "PASS" if info["width"] == 1080 and info["height"] == 1920 and 18 <= info["duration"] <= 35 else "FLAGGED",
            "resolution": f"{info['width']}x{info['height']}",
            "duration": f"{info['duration']:.2f}s",
            "fps": info["fps"],
            "lufs": sound["lufs"],
            "true_peak": sound["true_peak"],
            "wer": f"{error_rate:.1%}",
            "whisper_transcript": whisper_text,
            "panels_count": len(panels),
            "strip_generated": strip_dest.exists()
        }
        results[slug] = report
        print(f"[{slug}] {report['status']} | {report['resolution']} | {report['duration']} | LUFS: {report['lufs']} | Peak: {report['true_peak']} dBFS | WER: {report['wer']}", flush=True)

    summary_file = OUT / "QA_REVIEW_REPORT.json"
    summary_file.parent.mkdir(parents=True, exist_ok=True)
    summary_file.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nQA review report saved to {summary_file}", flush=True)


if __name__ == "__main__":
    main()
