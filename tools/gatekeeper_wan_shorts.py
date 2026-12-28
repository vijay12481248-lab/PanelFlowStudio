"""Funny Wan 2.2 shorts from Gatekeeper chapter 1 panels (image-to-video), v2.

Fixes vs v1 (from the frame-by-frame review):
- stills are clean panel crops with baked bubbles/SFX/watermarks inpainted out
  (page_09 has no bubble at all; page_15/16 bubbles and SFX strokes removed),
  whole figures in frame, chosen so the motion asked for is actually visible;
- prompts ask only for small achievable motion (knees crawl, wave/shake, door rattle);
- assembly keeps the native 16 fps (no 16->24 duplication), proper lanczos upscale
  + unsharp, burned-in caption cards, and a synthesized SFX/music mix mastered
  to -14 LUFS (two-pass loudnorm). 41 frames @ 480x832 measured ~65 s/clip.

  .venv\\Scripts\\python.exe tools\\gatekeeper_wan_shorts.py stills|clips|assemble|all
"""
from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import os as _os
_os.environ.setdefault("PANELFLOW_COMFYUI_WORKFLOW_DIR", r"E:\\VIJAY SEKAR\\ComfyUI\\workflow")
from engine.comfyui import ComfyUIClient, ComfyWorkflowRegistry
from engine.comfyui.art import ArtEngine, _patch_workflow
from engine.comfyui.service import _history_videos
from engine.original.animate import release_ollama

ROOT = Path(__file__).resolve().parents[1]
WS = ROOT / "manhua_reviews" / "gatekeeper_ch1"
OUT = ROOT / "output" / "gatekeeper_shorts"
CLIP_W, CLIP_H = 480, 832
CLIP_FRAMES = 41
FPS = 16
SEG_DUR = CLIP_FRAMES / FPS  # 2.5625
NEG = ("static frozen frame, blur, extra fingers, warped face, text, letters, "
       "camera zoom, camera pan, melting lines, scary horror mood, speech bubble")

CONCEPT = [
    {
        "slug": "crawl_door",
        "page": "page_09.webp",
        "box": (35, 0, 745, 1225),
        "caption": ["He stepped through the door...", "ON HIS KNEES"],
        "act": ("Shen Ye scrambles forward on his knees through the doorway into the dark corridor, "
                "patting the cracked floor cautiously with one open hand, body rocking side to side "
                "with each knee shuffle, comedic cautious crawling, small slow motion."),
    },
    {
        "slug": "spider_wave",
        "page": "page_15.webp",
        "box": (140, 0, 655, 885),
        "caption": ["SORRY TO BOTHER YOU!", "HAVE A NICE DAY! BYE!"],
        "act": ("Completely static camera. Shen Ye waves his raised hand frantically and shakes "
                "in panic in place, the giant skeletal spider bobbing slightly behind him, "
                "nobody approaches the camera, exaggerated funny panic, small movements only."),
    },
    {
        "slug": "door_slam",
        "page": "page_16.webp",
        "box": (240, 0, 800, 970),
        "caption": ["POV: the door does NOT", "want to stay shut"],
        "act": ("Completely static camera. Shen Ye pushes on the door handle with both hands "
                "holding the metal door shut, the door rattling slightly, his body trembling "
                "with panicked effort, small funny struggle, nobody moves toward camera."),
    },
]

# repair masks per page: (kind, data) — polygon point lists / rects to inpaint
REPAIRS = {
    "page_09.webp": [("rect", (610, 650, 800, 740))],  # faint Tencent watermark
    "page_15.webp": [
        ("poly", [(520, 545), (650, 520), (760, 555), (745, 715), (620, 770), (525, 725)]),  # GWNNWAA bubble
        ("poly", [(565, 440), (595, 545), (545, 545)]),  # bubble tail spike
        ("rect", (610, 0, 800, 48)),  # watermark
        ("rect", (0, 790, 210, 860)),  # blurred Nightsup bar at panel bottom-left
        ("shade", (600, 590, 660, 800)),  # darken bright inpaint smear at bubble's left edge
    ],
    "page_16.webp": [
        ("rect", (645, 915, 800, 975)),  # watermark bottom-right (SFX glyph/stroke handled by clone-fill below)
    ],
}


def _repair(im: Image.Image, page: str) -> Image.Image:
    import cv2
    import numpy as np

    arr = cv2.cvtColor(np.asarray(im.convert("RGB")), cv2.COLOR_RGB2BGR)
    if page == "page_16.webp":
        # Fill the SFX glyph + diagonal stroke zone left of Shen Ye with flat curtain shading
        # (Telea smears there and Wan turns the smear into a ghost figure; clone-fill slices him).
        import numpy as _np
        h = arr.shape[0]
        top = _np.array([74, 62, 52], float)      # BGR curtain, top
        mid = _np.array([92, 78, 66], float)      # BGR curtain, middle
        bed = _np.array([182, 168, 152], float)   # BGR bed sheet, bottom
        for y in range(h):
            if y < 200:
                x1, col = 345, top
            elif y < 850:
                x1, col = 290, top + (mid - top) * ((y - 200) / 650.0)
            else:
                x1, col = 290, mid + (bed - mid) * min((y - 850) / 120.0, 1.0)
            for x in range(150, x1):
                a = min((x - 150) / 25.0, (x1 - x) / 25.0, 1.0)
                a = max(min(a, 1.0), 0.0)
                fold = 0.93 + 0.07 * math.sin(x * 0.32 + y * 0.004)
                arr[y, x] = (arr[y, x] * (1 - a) + col * fold * a).astype(_np.uint8)
    shades = []
    for kind, data in REPAIRS.get(page, []):
        if kind == "shade":
            shades.append(data)
            continue
        mask = np.zeros(arr.shape[:2], np.uint8)
        if kind == "rect":
            x0, y0, x1, y1 = data
            cv2.rectangle(mask, (x0, y0), (x1, y1), 255, -1)
        else:
            cv2.fillPoly(mask, [np.array(data, np.int32)], 255)
        arr = cv2.inpaint(arr, mask, 10, cv2.INPAINT_TELEA)
    for x0, y0, x1, y1 in shades:  # feathered dark wash (BGR of slate ~ (62,74,86) RGB)
        for x in range(max(0, x0 - 25), min(arr.shape[1], x1)):
            a = min(max((x - (x0 - 25)) / 30.0, 0.0), 1.0) * 0.92
            arr[y0:y1, x] = (arr[y0:y1, x] * (1 - a) + np.array([86, 74, 62]) * a).astype(np.uint8)
    return Image.fromarray(cv2.cvtColor(arr, cv2.COLOR_BGR2RGB))


def make_stills(force=False):
    paths = []
    for sc in CONCEPT:
        out = OUT / "stills" / f"{sc['slug']}.png"
        paths.append(out)
        if out.exists() and not force:
            print(f"[skip] still {out.name} exists")
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        im = Image.open(WS / "pages" / sc["page"]).convert("RGB")
        im = _repair(im, sc["page"]).crop(sc["box"])
        im.save(out)
        print(f"[still] {out.name} {im.width}x{im.height} from {sc['page']}{sc['box']} (repaired)", flush=True)
    return paths


def _pick_workflow(registry):
    for wid in ("wan22_14b_i2v_fast", "wan22_5b_i2v_fp8", "wan22_5b_i2v"):
        pre = registry.preflight(wid)
        print(f"preflight {wid}: ready={pre['ready']} missing_nodes={pre['missing_nodes']} missing_models={pre['missing_models']}")
        if pre["ready"]:
            return wid
    raise SystemExit("no Wan 2.2 i2v workflow ready")


def make_clips(force=False, only=None):
    client = ComfyUIClient()
    registry = ComfyWorkflowRegistry(client)
    workflow_id = _pick_workflow(registry)
    workflow, sha = registry.load(workflow_id)
    slots = registry.metadata(workflow_id)["patch_slots"]
    engine = ArtEngine(client, registry)
    release_ollama()
    try:  # free models cached in the shared ComfyUI server before Wan loads
        import urllib.request as _ur
        _req = _ur.Request("http://127.0.0.1:8188/free", data=json.dumps({"unload_models": True, "free_memory": True}).encode(),
                           headers={"Content-Type": "application/json"}, method="POST")
        _ur.urlopen(_req, timeout=60).read()
        print("ComfyUI models unloaded")
    except Exception as e:
        print("ComfyUI /free skipped:", str(e)[:120])
    paths = []
    for i, sc in enumerate(CONCEPT, 1):
        still = OUT / "stills" / f"{sc['slug']}.png"
        out = OUT / "clips" / f"{sc['slug']}.mp4"
        paths.append(out)
        if only and sc["slug"] != only:
            continue
        if out.exists() and not force:
            print(f"[skip] clip {out.name} exists")
            continue
        if not still.exists():
            raise SystemExit(f"still missing: {still} (run the stills stage first)")
        out.parent.mkdir(parents=True, exist_ok=True)
        t0 = time.monotonic()
        patched = _patch_workflow(workflow, slots, sc["act"], NEG, CLIP_W, CLIP_H, 4100 + i,
                                  f"video/gatekeeper_short_{sc['slug']}", reference_image=client.upload_image(still))
        for node in patched.values():
            if node.get("class_type") in ("Wan22ImageToVideoLatent", "WanImageToVideo"):
                node["inputs"]["length"] = CLIP_FRAMES
        raw, prompt_id, _ = engine.run(patched, timeout=2400, collect=_history_videos)
        out.write_bytes(raw)
        print(f"[clip ] {out.name} {len(raw)/1024/1024:.2f} MB {time.monotonic()-t0:.1f} s "
              f"(workflow {workflow_id}, prompt {prompt_id[:8]})", flush=True)
    return paths


# ---------------- audio: synthesized comedy music + SFX ----------------

def _synth_mix() -> Path:
    import numpy as np

    sr = 44100
    dur = SEG_DUR * len(CONCEPT)
    n = int(sr * dur)
    mix = np.zeros((n, 2), np.float64)
    rng = np.random.default_rng(7)

    def add(sig, t0, vol=1.0):
        i0 = int(t0 * sr)
        i1 = min(n, i0 + len(sig))
        if i1 <= i0:
            return
        mix[i0:i1] += sig[:i1 - i0, None] * vol

    def env(length, decay):
        t = np.arange(length) / sr
        return np.exp(-decay * t)

    def pluck(freq, t0, vol=0.16, decay=9.0, length=0.22):
        m = int(sr * length)
        t = np.arange(m) / sr
        sig = (np.sin(2 * np.pi * freq * t) + 0.45 * np.sin(4 * np.pi * freq * t)
               + 0.2 * np.sin(6 * np.pi * freq * t) + 0.08 * np.sin(8 * np.pi * freq * t)) * env(m, decay)
        add(sig, t0, vol)

    def tap(t0, vol=0.5, freq=2100.0):
        m = int(sr * 0.05)
        sig = (np.sin(2 * np.pi * freq * np.arange(m) / sr) * 0.7
               + rng.standard_normal(m) * 0.5) * env(m, 90)
        add(sig, t0, vol)

    def thud(t0, vol=0.9):
        m = int(sr * 0.3)
        t = np.arange(m) / sr
        f = 130 - 85 * (1 - np.exp(-t * 14))
        ph = 2 * np.pi * np.cumsum(f) / sr
        sig = np.sin(ph) * env(m, 11) + rng.standard_normal(m) * 0.35 * env(m, 30)
        add(sig, t0, vol)

    def boing(t0, vol=0.55):
        m = int(sr * 0.4)
        t = np.arange(m) / sr
        f = 90 + 300 * np.exp(-t * 7) * np.cos(2 * np.pi * 13 * t)
        ph = 2 * np.pi * np.cumsum(np.maximum(f, 30)) / sr
        add(np.sin(ph) * env(m, 6), t0, vol)

    def glide(t0, f0, f1, length=0.5, vol=0.3):
        m = int(sr * length)
        t = np.arange(m) / sr
        f = f0 + (f1 - f0) * (t / length)
        ph = 2 * np.pi * np.cumsum(f) / sr
        add(np.sin(ph) * np.sin(np.pi * t / length) ** 2, t0, vol)

    def rustle(t0, vol=0.22, length=0.16):
        m = int(sr * length)
        noise = np.convolve(rng.standard_normal(m), np.ones(24) / 24, mode="same")
        add(noise * np.sin(np.pi * np.arange(m) / m) ** 2, t0, vol)

    # music: pizzicato pluck loop, C major, ~120 bpm eighths
    notes = {"C4": 261.63, "D4": 293.66, "E4": 329.63, "F4": 349.23, "G4": 392.0,
             "A4": 440.0, "B4": 493.88, "C5": 523.25, "D5": 587.33, "E5": 659.25}
    melody = ["E4", "G4", "C5", "G4", "A4", "G4", "E4", "D4",
              "E4", "G4", "A4", "G4", "E5", "C5", "G4", "E4",
              "F4", "A4", "C5", "A4", "G4", "B4", "D5", "B4",
              "C5", "G4", "E4", "G4", "C4", "E4", "G4", "C5"]
    roots = [130.81, 110.0, 174.61, 196.0]  # C A F G per bar
    step = 0.25
    t = 0.0
    i = 0
    while t < dur - 0.3:
        pluck(notes[melody[i % len(melody)]], t, 0.15)
        if i % 8 == 0:
            pluck(roots[(i // 8) % 4] * 2, t, 0.20, decay=5.0, length=0.4)
        t += step
        i += 1

    # SFX per segment
    s0 = 0.0
    glide(s0 + 0.15, 850, 260, 0.55, 0.22)          # slide down as he drops through
    for k, dt in enumerate([0.45, 1.05, 1.65, 2.2]):
        rustle(s0 + dt, 0.3)
        tap(s0 + dt + 0.08, 0.25, 1400)
    s1 = SEG_DUR
    glide(s1 + 0.25, 700, 1250, 0.45, 0.30)          # cartoon panic squeal up
    for dt in [0.5, 0.85, 1.2, 1.55, 1.9]:
        tap(s1 + dt, 0.55, 900)
    boing(s1 + 1.15, 0.5)
    boing(s1 + 2.0, 0.45)
    s2 = 2 * SEG_DUR
    for k in range(9):
        tap(s2 + 0.25 + k * 0.19, 0.4, 2600)
    thud(s2 + 0.35, 1.0)                              # door slam hits
    thud(s2 + 1.45, 0.85)
    boing(s2 + 1.95, 0.6)

    peak = np.max(np.abs(mix)) or 1.0
    mix *= 0.82 / peak
    mix = np.tanh(mix * 2.0)  # gentle glue compression: raises RMS vs peaks so loudnorm can hit -14 LUFS under TP -1
    thr, ceil = 0.25, 0.36  # soft limiter: cap transient peaks (thuds) relative to RMS
    ax = np.abs(mix)
    over = ax > thr
    mix[over] = np.sign(mix[over]) * (thr + (ceil - thr) * np.tanh((ax[over] - thr) / (ceil - thr)))
    mix *= 0.62 / (np.max(np.abs(mix)) or 1.0)
    import wave as _wave
    out = OUT / "audio_mix_raw.wav"
    out.parent.mkdir(parents=True, exist_ok=True)
    pcm = (mix * 32767).astype("<i2")
    with _wave.open(str(out), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    print(f"[audio] {out.name} {dur:.2f}s synth music+SFX")
    return out


def _loudnorm_two_pass(wav: Path) -> Path:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(wav), "-af", "loudnorm=print_format=json",
                        "-f", "null", "NUL"], capture_output=True, text=True)
    blk = r.stderr[r.stderr.rfind("{"):]
    m = json.loads(blk[:blk.rfind("}") + 1])
    out = OUT / "audio_mix_loud.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(wav), "-af",
                    "loudnorm=I=-14:TP=-2.2:LRA=11"
                    f":measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
                    f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true",
                    "-ar", "44100", str(out)], check=True)
    v = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(out), "-af", "loudnorm=print_format=json",
                        "-f", "null", "NUL"], capture_output=True, text=True)
    mm = json.loads(v.stderr[v.stderr.rfind("{"):][:v.stderr[v.stderr.rfind("{"):].rfind("}") + 1])
    print(f"[audio] loudnorm integrated={mm['input_i']} LUFS true_peak={mm['input_tp']} dBTP")
    return out


def _caption_png(lines, path: Path):
    W, H = 1080, 1920
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    try:
        font = ImageFont.truetype(r"C:\Windows\Fonts\arialbd.ttf", 54)
    except Exception:
        font = ImageFont.load_default()
    pad_x, pad_y, line_h = 36, 22, 68
    widths = [d.textlength(s, font=font) for s in lines]
    bw = int(max(widths) + 2 * pad_x)
    bh = int(line_h * len(lines) + 2 * pad_y)
    x0, y1 = (W - bw) // 2, H - 130
    d.rounded_rectangle([x0, y1 - bh, x0 + bw, y1], radius=28, fill=(0, 0, 0, 165))
    y = y1 - bh + pad_y
    for s, wdt in zip(lines, widths):
        d.text((x0 + (bw - wdt) / 2, y), s, font=font, fill=(255, 235, 120, 255))
        y += line_h
    im.save(path)


def assemble():
    clips = [OUT / "clips" / f"{s['slug']}.mp4" for s in CONCEPT]
    missing = [str(c) for c in clips if not c.exists()]
    if missing:
        raise SystemExit(f"clips missing: {missing}")
    OUT.mkdir(parents=True, exist_ok=True)
    final = OUT / "gatekeeper_funny_shorts_v2.mp4"
    loud = _loudnorm_two_pass(_synth_mix())

    segs = []
    for i, (sc, clip) in enumerate(zip(CONCEPT, clips)):
        seg = OUT / f"seg{i}.mp4"
        cap = OUT / f"caption{i}.png"
        _caption_png(sc["caption"], cap)
        h = int(1080 * CLIP_H / CLIP_W / 2) * 2  # 1872
        pad_top = (1920 - h) // 2
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(clip), "-loop", "1", "-framerate", str(FPS),
                        "-i", str(cap), "-filter_complex",
                        f"[0:v]scale=1080:{h}:flags=lanczos,pad=1080:1920:0:{pad_top}:black,"
                        f"unsharp=5:5:0.8:3:3:0.5[vs];[vs][1:v]overlay=0:0[vout]",
                        "-map", "[vout]", "-r", str(FPS), "-c:v", "libx264", "-crf", "19",
                        "-pix_fmt", "yuv420p", "-t", f"{SEG_DUR:.4f}", str(seg)], check=True)
        segs.append(seg)
        print(f"[seg  ] {seg.name} caption={sc['caption']}")

    listing = OUT / "concat_v2.txt"
    listing.write_text("".join(f"file '{c.resolve().as_posix()}'\n" for c in segs), encoding="utf-8")
    tmp = OUT / "joined_v2.mp4"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(listing),
                    "-c:v", "copy", str(tmp)], check=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(tmp), "-i", str(loud),
                    "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
                    "-movflags", "+faststart", str(final)], check=True)
    print(f"[join ] {final} ({final.stat().st_size/1024/1024:.2f} MB)")
    return final


def main(argv=None):
    p = argparse.ArgumentParser(description="Gatekeeper funny Wan 2.2 shorts from chapter 1 panels")
    p.add_argument("stage", choices=["stills", "clips", "assemble", "all"])
    p.add_argument("--force", action="store_true")
    p.add_argument("--only", default=None, help="one scene slug")
    p.add_argument("--width", type=int, default=480, help="clip width (native portrait; 704x1280 is 2.25x the pixels and very slow)")
    p.add_argument("--height", type=int, default=832, help="clip height")
    p.add_argument("--frames", type=int, default=41, help="frames per clip (41 @16fps = 2.6s; measured 66.8s/clip on RTX 5060 Ti, under the 80s target)")
    args = p.parse_args(argv)
    global CLIP_W, CLIP_H, CLIP_FRAMES, SEG_DUR
    CLIP_W, CLIP_H, CLIP_FRAMES = args.width, args.height, args.frames
    SEG_DUR = CLIP_FRAMES / FPS
    started = time.monotonic()
    if args.stage in ("stills", "all"):
        make_stills(args.force)
    if args.stage in ("clips", "all"):
        make_clips(args.force, args.only)
    if args.stage in ("assemble", "all"):
        assemble()
    print(f"[total ] {time.monotonic() - started:.1f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
