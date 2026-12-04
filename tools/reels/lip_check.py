r"""Mouth-state check for reels: does the drawn character's mouth move when - and only when - that character speaks?

  .venv\Scripts\python.exe tools/reels/lip_check.py <spec module:VAR | slug> [--strip out.jpg]

The reel pipeline lays a voice over clips; a clip made without the voice (silent H3) invents its own mouth motion, so a mouth can move on a line
the on-screen character does not speak (a phone voice, a narrator) or stay frozen on one it does. This module measures the mouth from real frames:

  * `mouth_series(video, ...)`   per-frame "open mouth" fraction: pixels with the dark-red / pink colours of an open cartoon mouth (inside, tongue)
                                 in the mouth zone below the headset / face anchor. Cartoon-specific and deliberately simple: it needs a drawn mouth
                                 with a dark interior (the gamer_boy look has one); a closed mouth is a thin line and reads about 0.
  * `speech_envelope(wav)`       voice activity per frame (RMS, 30 fps).
  * `judge_shot(...)`            speaker rule + measurements -> verdict per shot: a shot where the on-screen character speaks must show a mouth that
                                 opens and closes with the voice (correlation, activity while speaking, closed in silence); a shot whose voice is someone
                                 else's (phone, narrator) must keep the mouth closed the whole shot. Frozen picture while speech continues is flagged.

Not a lip-sync quality measure: it says the mouth moves with the sound or does not, never that the shapes are right. Look at the strip too.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import cv2
import numpy as np

FPS = 30
OPEN_DELTA = 0.03          # a frame is 'open' when its mouth signal is this far above the shot's own closed baseline (10th percentile)
OPEN_ACTIVITY_MIN = 0.35   # fraction of speaking frames where the mouth reads open, at least (speak shot)
CLOSED_MAX_SHARE = 0.08    # share of frames of a "closed" shot with an open mouth
HELD_OPEN_BASE = 0.14      # a baseline this high means the mouth is held open the whole shot
SYNC_CORR_MIN = 0.25       # correlation between mouth openness and voice envelope (speak shot)


# ------------------------------------------------------------------ measuring
def _anchor_box(frame_bgr: np.ndarray) -> tuple[int, int, int, int] | None:
    """Bounding box (x0, y0, x1, y1) of the character's face: the highest of the large skin-coloured blobs (hands are lower, the face is on top).

    Flat cartoon skin is peach; eyes and mouth are holes in the blob, closed first so they sit inside the box. Returns None when no skin blob is found."""
    hsv = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2HSV)
    mask = cv2.inRange(hsv, (3, 40, 120), (24, 200, 255))      # peach, lit or shaded; the beige floor is lower-saturated and excluded by size below
    k = max(3, int(frame_bgr.shape[1] * 0.012) | 1)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((k, k), np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((2 * k + 1, 2 * k + 1), np.uint8))
    n, lab, stats, cents = cv2.connectedComponentsWithStats(mask)
    if n <= 1:
        return None
    areas = [(stats[j, cv2.CC_STAT_AREA], j) for j in range(1, n)
             if stats[j, cv2.CC_STAT_WIDTH] < 0.6 * mask.shape[1] and stats[j, cv2.CC_STAT_AREA] < 0.12 * mask.size]   # floors and walls are not faces
    if not areas:
        return None
    top = max(a for a, _ in areas)
    large = [j for a, j in areas if a >= 0.35 * top and a > 0.002 * mask.size]
    if not large:
        return None
    dark = (hsv[..., 2] < 70)                                   # hair and outlines
    def hair_above(j: int) -> float:                            # a face has dark hair just above it; a window, a hand or a floor patch does not
        x, y, w, h = (int(stats[j, c]) for c in (cv2.CC_STAT_LEFT, cv2.CC_STAT_TOP, cv2.CC_STAT_WIDTH, cv2.CC_STAT_HEIGHT))
        band = dark[max(0, y - int(0.4 * h)):y + int(0.1 * h), x:x + w]
        return float(band.mean()) if band.size else 0.0
    j = max(large, key=lambda j: (round(hair_above(j), 1), -cents[j][1]))
    x, y, w, h = (int(stats[j, c]) for c in (cv2.CC_STAT_LEFT, cv2.CC_STAT_TOP, cv2.CC_STAT_WIDTH, cv2.CC_STAT_HEIGHT))
    h = min(h, int(1.15 * w))     # a neck or hoodie collar joined to the blob must not stretch the face downward
    return x, y, x + w, y + h


def mouth_zone(box: tuple[int, int, int, int]) -> tuple[int, int, int, int]:
    """The part of the face box where the mouth is: the middle of the lower half."""
    x0, y0, x1, y1 = box
    w, h = x1 - x0, y1 - y0
    return int(x0 + 0.2 * w), int(y0 + 0.5 * h), int(x1 - 0.2 * w), int(y1 + 0.04 * h)


def open_fraction(frame_bgr: np.ndarray, zone: tuple[int, int, int, int]) -> float:
    """Mouth-opening signal of one frame: share of the mouth zone that is open-mouth interior (dark red, pink tongue) or teeth.

    Absolute values differ per drawing (a grin shows teeth with the mouth shut); `judge_shot` therefore compares each frame with the shot's own
    closed baseline (10th percentile) instead of using a fixed level."""
    x0, y0, x1, y1 = zone
    crop = frame_bgr[max(0, y0):max(0, y1), max(0, x0):max(0, x1)]
    if crop.size == 0:
        return 0.0
    b, g, r = (crop[..., k].astype(np.int16) for k in range(3))
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    v, sat = hsv[..., 2].astype(np.int16), hsv[..., 1].astype(np.int16)
    maroon = (r > 50) & (r - g > 25) & (r - b > 10) & (v < 150)
    tongue = (r > 150) & (g < 125) & (r - g > 80)
    teeth = (v > 225) & (sat < 35)
    return float((maroon | tongue | teeth).mean())


def mouth_series(video: Path, t0: float = 0.0, t1: float | None = None, scale: float = 0.5) -> tuple[np.ndarray, list[dict]]:
    """Open-mouth fraction per frame of video[t0:t1], plus per-frame boxes. The anchor box is the median over the clip (the camera is static)."""
    cap = cv2.VideoCapture(str(video))
    fps = cap.get(cv2.CAP_PROP_FPS) or FPS
    frames = []
    while True:
        ok, f = cap.read()
        if not ok:
            break
        frames.append(cv2.resize(f, None, fx=scale, fy=scale) if scale != 1 else f)
    cap.release()
    a, b = int(round(t0 * fps)), int(round((t1 if t1 is not None else len(frames) / fps) * fps))
    frames = frames[a:b]
    boxes = [_anchor_box(f) for f in frames]
    ok = [bx for bx in boxes if bx]
    if not ok:
        return np.zeros(len(frames)), []
    med = tuple(int(np.median([bx[k] for bx in ok])) for k in range(4))
    out, info = [], []
    for f, bx in zip(frames, boxes):
        zone = mouth_zone(bx if bx and abs(bx[0] - med[0]) < 0.25 * (med[2] - med[0]) else med)   # follow the head, fall back to the median
        out.append(open_fraction(f, zone))
        info.append({"zone": zone})
    return np.array(out), info


def speech_envelope(wav: np.ndarray, sr: int, n_frames: int, fps: int = FPS) -> np.ndarray:
    """RMS of the voice per video frame."""
    hop = sr // fps
    env = np.array([float(np.sqrt(np.mean(wav[i * hop:(i + 1) * hop] ** 2))) if i * hop < wav.size else 0.0 for i in range(n_frames)])
    return env


# ------------------------------------------------------------------ the rule
def speaker_mode(scene: dict, reel: dict) -> str:
    """'speak' when the character drawn in the shot is the one talking, 'closed' for a phone voice or narrator (their mouth stays shut).

    Deterministic: a scene's line is spoken by its `voice` (default: the reel's voice). The reel's `on_screen_voice` names the voice that belongs to
    the drawn character (default: the reel's voice). A scene may override with `mouth`: "speak" | "closed". A scene with no line is "closed"."""
    if scene.get("mouth") in ("speak", "closed"):
        return scene["mouth"]
    if not str(scene.get("line", "")).strip():
        return "closed"
    on_screen = reel.get("on_screen_voice", reel.get("voice"))
    return "speak" if scene.get("voice", reel.get("voice")) == on_screen and not scene.get("voiceover") else "closed"


SPEAK_VERBS = re.compile(r"\b(says?|speaks?|speaking|talks?|talking|shouts?|yells?|screams?|sings?|whispers?|mouth (opens?|moves?)|lips move)\b", re.I)
IN_MOUTH = re.compile(r"(\b(in|into|between)\s+(his|her|their|the)\s+(mouth|teeth|lips)\b|sticking out of (his|her|their|the) mouth|covers? (his|her|their) mouth|hand over (his|her|their) mouth)", re.I)


def spec_problems(reel: dict) -> list[str]:
    """Deterministic checks on the spec text, before any GPU time: who speaks in each shot and whether that is possible in the picture."""
    bad = []
    for i, s in enumerate(reel.get("scenes", []), 1):
        if not str(s.get("line", "")).strip():
            continue
        mode = speaker_mode(s, reel)
        text = f"{s.get('img', '')} {s.get('act', '')}"
        if mode == "speak" and IN_MOUTH.search(text):
            bad.append(f"scene {i}: the speaker's mouth is occupied in the picture ({IN_MOUTH.search(text).group(0)!r}); the lips cannot sync to the line")
        if mode == "closed" and SPEAK_VERBS.search(s.get("act", "")):
            bad.append(f"scene {i}: the line is not this character's voice but the action says he speaks ({SPEAK_VERBS.search(s['act']).group(0)!r})")
        if s.get("mouth") == "speak" and s.get("voice", reel.get("voice")) != reel.get("on_screen_voice", reel.get("voice")):
            bad.append(f"scene {i}: marked mouth=speak but the voice is not the on-screen character's")
    return bad


def judge_shot(mode: str, mouth: np.ndarray, env: np.ndarray, speech_end_frame: int | None = None, clip_frames: int | None = None) -> dict:
    """Verdict for one shot from its mouth series and voice envelope (same length). `clip_frames`: real frames the clip has; frames after it are a held still."""
    n = min(len(mouth), len(env))
    mouth, env = mouth[:n], env[:n]
    speaking = env > 0.02
    base = float(np.percentile(mouth, 10)) if n else 0.0
    open_ = mouth > base + OPEN_DELTA
    res = {"mode": mode, "frames": n, "open_share": round(float(open_.mean()), 3) if n else 0.0, "baseline": round(base, 3), "problems": []}
    if base > HELD_OPEN_BASE:
        res["problems"].append("mouth held open the whole shot")
    if clip_frames is not None and speech_end_frame is not None and clip_frames < speech_end_frame - 3:
        res["problems"].append(f"picture frozen for {(speech_end_frame - clip_frames) / FPS:.1f} s while the voice is still speaking")
    if mode == "closed":
        if open_.mean() > CLOSED_MAX_SHARE:
            res["problems"].append(f"mouth open in {open_.mean() * 100:.0f}% of the frames but the voice is not this character's")
    else:
        sp = int(speaking.sum())
        if sp >= 6:
            act = float(open_[speaking].mean())
            res["open_while_speaking"] = round(act, 3)
            res["open_while_silent"] = round(float(open_[~speaking].mean()), 3) if (~speaking).any() else 0.0
            corr = float(np.corrcoef(mouth, env)[0, 1]) if mouth.std() > 1e-6 and env.std() > 1e-6 else 0.0
            res["sync_corr"] = round(corr, 3)
            if act < OPEN_ACTIVITY_MIN:
                res["problems"].append(f"mouth open in only {act * 100:.0f}% of the speaking frames (the voice has no mouth moving with it)")
            if corr < SYNC_CORR_MIN:
                res["problems"].append(f"mouth openness does not follow the voice (correlation {corr:.2f})")
    res["ok"] = not res["problems"]
    return res


# ------------------------------------------------------------------ whole reel
def check_reel(reel: dict, d: Path, voice_off: float = 0.12) -> list[dict]:
    """One verdict per scene of a built reel (reads seg/sN.mp4, audio/sN.wav, timing.json)."""
    import soundfile as sf
    timing = json.loads((d / "timing.json").read_text(encoding="utf-8"))
    rows = []
    for i, s in enumerate(reel["scenes"], 1):
        seg = d / "seg" / f"s{i}.mp4"
        clip = d / "clips" / f"s{i}.mp4"
        v, sr = sf.read(str(d / "audio" / f"s{i}.wav"), dtype="float32")
        v = v.mean(axis=1) if v.ndim > 1 else v
        off = 0.0 if (d / "audio" / f"s{i}.sync.json").exists() else float(s.get("voice_offset", voice_off))
        series, _ = mouth_series(seg)
        n = len(series)
        full = np.zeros(int(round(n / FPS * sr)) + sr, dtype=np.float32)
        a = int(round(off * sr))
        full[a:a + v.size] = v[:max(0, full.size - a)]
        env = speech_envelope(full, sr, n)
        cap = cv2.VideoCapture(str(clip))
        clip_frames = int(round((cap.get(cv2.CAP_PROP_FRAME_COUNT) / max(cap.get(cv2.CAP_PROP_FPS), 1)) * FPS))
        cap.release()
        speech_end = int(round((off + v.size / sr) * FPS))
        mode = speaker_mode(s, reel)
        row = judge_shot(mode, series, env, speech_end_frame=speech_end, clip_frames=clip_frames)
        row.update(scene=i, voice=s.get("voice", reel.get("voice")), line=s.get("line", ""), start=round(timing["starts"][i - 1], 2),
                   scene_sec=round(n / FPS, 2), clip_sec=round(clip_frames / FPS, 2), synced=(d / "audio" / f"s{i}.sync.json").exists())
        wtp = d / "audio" / f"s{i}.wtimes.json"
        if wtp.exists():
            wt = json.loads(wtp.read_text(encoding="utf-8"))
            if wt:
                row["speech_from"], row["speech_to"] = round(row["start"] + off + wt[0][0], 2), round(row["start"] + off + wt[-1][1], 2)
        rows.append(row)
    return rows


def table_md(rows: list[dict], title: str) -> str:
    """Markdown table of the verdicts: one line per spoken line - speaker, words, where it is spoken, the shot, the mouth measurement, the verdict."""
    out = [f"# {title}", "", "| shot | voice | mouth rule | words | speech (s) | shot (s) | clip | frozen | mouth open while speaking / silent | follows voice (corr) | verdict |",
           "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        sp = f"{r.get('speech_from', '?')}-{r.get('speech_to', '?')}"
        shot = f"{r['start']}-{round(r['start'] + r['scene_sec'], 2)}"
        frozen = max(0.0, (r.get("speech_to", r["start"]) - r["start"]) - r["clip_sec"]) if "speech_to" in r else 0.0
        mouth = f"{r['open_while_speaking'] * 100:.0f}% / {r['open_while_silent'] * 100:.0f}%" if "open_while_speaking" in r else f"open {r['open_share'] * 100:.0f}% of frames"
        corr = r.get("sync_corr", "-")
        out.append(f"| {r['scene']} | {r['voice']} | {r['mode']}{' (synced clip)' if r.get('synced') else ''} | {r['line']} | {sp} | {shot} | {r['clip_sec']} s | {frozen:.1f} s | {mouth} | {corr} | "
                   + ("OK" if r["ok"] else "; ".join(r["problems"])) + " |")
    return "\n".join(out) + "\n"


def strip(reel: dict, d: Path, out: Path, voice_off: float = 0.12) -> Path:
    """Labelled frames at word onsets (W) and in silences (S) of every scene, full-height face crops side by side."""
    import soundfile as sf
    from PIL import Image, ImageDraw
    tiles = []
    for i, s in enumerate(reel["scenes"], 1):
        cap = cv2.VideoCapture(str(d / "seg" / f"s{i}.mp4"))
        frames = []
        while True:
            ok, f = cap.read()
            if not ok:
                break
            frames.append(f)
        cap.release()
        wt = json.loads((d / "audio" / f"s{i}.wtimes.json").read_text(encoding="utf-8")) if (d / "audio" / f"s{i}.wtimes.json").exists() else []
        off = 0.0 if (d / "audio" / f"s{i}.sync.json").exists() else float(s.get("voice_offset", voice_off))
        picks = [("W", off + w[0] + 0.05) for w in wt[:: max(1, len(wt) // 4)]][:4] + [("S", len(frames) / FPS - 0.2)]
        for tag, t in picks:
            k = min(len(frames) - 1, max(0, int(round(t * FPS))))
            bx = _anchor_box(cv2.resize(frames[k], None, fx=0.5, fy=0.5))
            f = frames[k]
            if bx:
                x0, y0, x1, y1 = (int(c * 2) for c in bx)
                w = x1 - x0
                crop = f[max(0, y0 - int(0.1 * w)):y0 + int(1.2 * w), max(0, x0 - int(0.1 * w)):x1 + int(0.1 * w)]
            else:
                crop = f[: f.shape[0] // 3]
            im = Image.fromarray(cv2.cvtColor(cv2.resize(crop, (240, 240)), cv2.COLOR_BGR2RGB))
            ImageDraw.Draw(im).rectangle((0, 0, 110, 14), fill="black")
            ImageDraw.Draw(im).text((2, 1), f"s{i} {tag} {t:.1f}s {mode_of(s, reel)[0]}", fill="white")
            tiles.append(im)
    cols = 5
    rows = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * 244, rows * 244), "#202020")
    for k, im in enumerate(tiles):
        sheet.paste(im, ((k % cols) * 244 + 2, (k // cols) * 244 + 2))
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out, quality=90)
    return out


def mode_of(s: dict, reel: dict) -> str:
    return speaker_mode(s, reel)


if __name__ == "__main__":
    import importlib

    HERE = Path(__file__).resolve().parent
    sys.path.insert(0, str(HERE))
    sys.path.insert(0, str(HERE.parents[1]))
    import make_reel as mr
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        sys.exit(__doc__)
    if ":" in args[0]:
        mod, var = args[0].split(":")
        reel = getattr(importlib.import_module(mod), var)
    else:
        reel = mr.load_reel(args[0])
    d = mr.rdir(reel)
    rows = check_reel(reel, d)
    print(json.dumps(rows, indent=1))
    if "--strip" in sys.argv:
        print(strip(reel, d, Path(sys.argv[sys.argv.index("--strip") + 1])))
    sys.exit(0 if all(r["ok"] for r in rows) else 1)
