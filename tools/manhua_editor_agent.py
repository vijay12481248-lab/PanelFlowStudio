"""Editorial director agent for manhua review renders.

The plain manga_review build scrolls every tall crop top-to-bottom, full
screen, every segment. This agent instead assigns each segment a deliberate
shot from edit_plan.json and renders accordingly:

  hero           cover-crop fullscreen with a slow push-in zoom
                 (key art, reveals, cliffhangers only)
  inset          panel framed over its own blurred enlarged backdrop,
                 dialogue/exposition segments (no fullscreen, no scroll)
  detail         crop a focus region (face, object, text) from the panel
                 and cover-fit it with a push-in (attention direction)
  scroll         vertical pan over part of a tall crop (from->to fractions
                 of the scroll range) for journey/fall beats only
  scroll_full    the old whole-crop top-to-bottom pan (rare)

Inputs in the workspace: strip.png, panel_bands.json, crop_plan.json,
agent_script.json, edit_plan.json, voice2/sXX.wav (mastered narration).
Outputs: <output>.mp4 (music bed mixed, mastered -16 LUFS), timeline_v2.json.

--style ref renders the exact Manga Explained grammar (manhua-review-editing skill):
the current panel enlarged and blurred as the background (no watermark), whole
panels inset filling the frame height (never fullscreen, never square), fades
through the background between panels, slow Ken Burns push-in (hero shots reveal
from 1.3x), detail punch-ins inside the same column, in-column scroll <=15%
height, NO burned captions (sidecar .srt written from the timeline instead).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import re
import subprocess
import sys
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engine.anime.review.render import DEFAULT_MUSIC, caption_chunks, srt_text, video_encoder, CPU_ENCODER, W, H

FPS = 30.0
MUSIC_DB = -24.0
EDITOR_CACHE_VERSION = "ref7"  # bump when ref_filter/shot_filter/slicing output changes (busts segment cache)


def _sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _seg_key(*parts) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(str(p).encode("utf-8"))
        h.update(b"\0")
    return h.hexdigest()


def build_crops(ws: Path) -> list[dict]:
    from PIL import Image

    bands = json.loads((ws / "panel_bands.json").read_text(encoding="utf-8"))
    offsets = {p["page"]: p["y0"] for p in bands["pages"]}
    plan = json.loads((ws / "crop_plan.json").read_text(encoding="utf-8"))
    out_dir = ws / "crops"
    out_dir.mkdir(exist_ok=True)
    cache_key = hashlib.sha256(_sha256_file(ws / "strip.png").encode()
                               + (ws / "crop_plan.json").read_bytes()).hexdigest()
    cache_file = out_dir / "_cache.json"
    if cache_file.exists():
        try:
            cached = json.loads(cache_file.read_text(encoding="utf-8"))
            if cached.get("key") == cache_key:
                by_id = {e["id"]: e for e in cached["entries"]}
                if all((out_dir / f"{e['id']}.png").exists() for e in cached["entries"]):
                    for c in plan:
                        c["w"] = by_id[c["id"]]["w"]
                        c["h"] = by_id[c["id"]]["h"]
                    print("crops cache hit", flush=True)
                    return plan
        except Exception:
            pass
    strip = Image.open(ws / "strip.png")
    entries = []
    for c in plan:
        top = offsets[c["page"]] + c["local_y0"]
        crop = strip.crop((0, top, strip.width, offsets[c["page"]] + c["local_y1"]))
        crop.save(out_dir / f"{c['id']}.png")
        c["h"] = crop.height
        c["w"] = crop.width
        entries.append({"id": c["id"], "w": c["w"], "h": c["h"]})
    cache_file.write_text(json.dumps({"key": cache_key, "entries": entries}), encoding="utf-8")
    return plan


def wav_seconds(p: Path) -> float:
    with wave.open(str(p), "rb") as w:
        return w.getnframes() / w.getframerate()


def pad_wav(src: Path, dst: Path, tail_sec: float = 0.3) -> float:
    """Append silence tail and frame-align, mirroring manga_review endings."""
    with wave.open(str(src), "rb") as w:
        params = w.getparams()
        frames = w.readframes(w.getnframes())
    sr = params.framerate
    frames += b"\x00" * int(tail_sec * sr) * params.nchannels * params.sampwidth
    frame_samples = sr / FPS
    total_samples = len(frames) // (params.nchannels * params.sampwidth)
    n = math.ceil(total_samples / frame_samples - 1e-9) * frame_samples
    frames += b"\x00" * int(round(n - total_samples)) * params.nchannels * params.sampwidth
    with wave.open(str(dst), "wb") as w:
        w.setparams(params)
        w.writeframes(frames)
    return wav_seconds(dst)


def zoom_chain(n_frames: int, max_zoom: float = 1.06) -> str:
    step = (max_zoom - 1.0) / max(n_frames, 1)
    return (f"scale={W*2}:{H*2},zoompan=z='min(1+on*{step:.8f},{max_zoom})'"
            f":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={int(FPS)}")


def shot_filter(shot: dict, crop_w: int, crop_h: int, n_frames: int) -> str:
    kind = shot.get("shot", "inset")
    if kind == "hero":
        # focus_y (0..1): bias the cover-crop window so the subject stays in frame
        # (faces sit in the top third; a center crop loses them — lessons: s01 v2).
        fy = shot.get("focus_y")
        if fy is not None:
            s = max(W * 2 / crop_w, H * 2 / crop_h)
            sw, sh = round(crop_w * s), round(crop_h * s)
            y = max(0, min(round(float(fy) * sh - H), max(0, sh - 2 * H)))
            return (f"scale={sw}:{sh},crop={W*2}:{2*H}:0:{y},"
                    + zoom_chain(n_frames, 1.06).split(",", 1)[1])
        return (f"scale={W*2}:{H*2}:force_original_aspect_ratio=increase,crop={W*2}:{H*2},"
                + zoom_chain(n_frames, 1.06).split(",", 1)[1])
    if kind == "detail":
        fx0, fy0, fx1, fy1 = shot.get("focus", [0.15, 0.1, 0.85, 0.7])
        # Guard (lesson s03 v2): tiny/narrow detail boxes lose all context.
        # Expand around the box center to a minimum area/aspect, clamped to the crop.
        area = (fx1 - fx0) * (fy1 - fy0)
        if area < 0.12:
            cxm, cym = (fx0 + fx1) / 2, (fy0 + fy1) / 2
            grow = (0.16 / max(area, 1e-6)) ** 0.5
            hw, hh = (fx1 - fx0) * grow / 2, (fy1 - fy0) * grow / 2
            fx0, fx1 = max(0.0, cxm - hw), min(1.0, cxm + hw)
            fy0, fy1 = max(0.0, cym - hh), min(1.0, cym + hh)
            print(f"WARN detail focus expanded (area {area:.2f} too small)", flush=True)
        pw, ph = (fx1 - fx0) * crop_w, (fy1 - fy0) * crop_h
        if ph > 0 and pw / ph < 0.35:
            cxm = (fx0 + fx1) / 2
            half = 0.35 * ph / crop_w / 2
            fx0, fx1 = max(0.0, cxm - half), min(1.0, cxm + half)
            print("WARN detail focus widened (aspect too narrow)", flush=True)
        cw, ch = max(16, round((fx1 - fx0) * crop_w)), max(16, round((fy1 - fy0) * crop_h))
        cx, cy = round(fx0 * crop_w), round(fy0 * crop_h)
        return (f"crop={cw}:{ch}:{cx}:{cy},"
                f"scale={W*2}:{H*2}:force_original_aspect_ratio=increase,crop={W*2}:{H*2},"
                + zoom_chain(n_frames, 1.06).split(",", 1)[1])
    if kind in ("scroll", "scroll_full"):
        scaled_h = round(crop_h * W / 800)
        max_y = scaled_h - H
        if max_y <= 0:
            return (f"scale={W*2}:{H*2}:force_original_aspect_ratio=increase,crop={W*2}:{H*2},"
                    + zoom_chain(n_frames, 1.06).split(",", 1)[1])
        f0 = float(shot.get("from", 0.0))
        f1 = float(shot.get("to", 1.0))
        y0, y1 = f0 * max_y, f1 * max_y
        denom = max(n_frames - 1, 1)
        return f"scale={W}:{scaled_h},crop={W}:{H}:0:'{y0:.2f}+{y1-y0:.2f}*n/{denom}'"
    # inset (default): framed panel over blurred backdrop, gentle push on the whole comp
    return (f"[0:v]split[a][b];"
            f"[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=20:5[bg];"
            f"[b]scale=-1:980,pad=iw+8:ih+8:4:4:black[fg];"
            f"[bg][fg]overlay=(W-w)/2:(H-h)/2,"
            f"scale={W*2}:{H*2}," + zoom_chain(n_frames, 1.03).split(",", 1)[1])


REF_BOX_W, REF_BOX_H = 700, 1080  # panels fill the FULL frame height, flush 0 px top/bottom (owner rule)


def branded_bg(ws: Path) -> Path:
    """Permanent branded night-sky background (generated once per workspace)."""
    from PIL import Image, ImageDraw, ImageFont, ImageFilter
    import math, random

    bg_path = ws / "brand_bg.png"
    if bg_path.exists():
        return bg_path
    rng = random.Random(20261215)
    top, bot = (18, 58, 104), (5, 15, 32)
    grad = Image.new("RGB", (1, H))
    for y in range(H):
        t = y / (H - 1)
        grad.putpixel((0, y), tuple(round(top[i] + (bot[i] - top[i]) * t) for i in range(3)))
    img = grad.resize((W, H)).convert("RGBA")
    stars = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(stars)
    for _ in range(420):
        x, y = rng.randrange(W), rng.randrange(int(H * 0.72))
        r = rng.choice([1, 1, 1, 2])
        d.ellipse([x, y, x + r, y + r], fill=(255, 255, 255, rng.randrange(40, 170)))
    img = Image.alpha_composite(img, stars)
    clouds = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(clouds)
    for _ in range(26):
        x, y = rng.randrange(-100, W), rng.randrange(int(H * 0.62))
        w, h = rng.randrange(220, 460), rng.randrange(28, 64)
        d.ellipse([x, y, x + w, y + h], fill=(210, 225, 245, rng.randrange(14, 34)))
    img = Image.alpha_composite(img, clouds.filter(ImageFilter.GaussianBlur(18)))
    d = ImageDraw.Draw(img)
    for base, col, amp, ph in [(930, (13, 32, 28), 16, 0.0), (995, (6, 15, 12), 10, 1.7)]:
        pts = [(x, base + amp * math.sin(x / 260 + ph) + amp * 0.5 * math.sin(x / 97 + ph * 2))
               for x in range(0, W + 40, 40)]
        d.polygon(pts + [(W, H), (0, H)], fill=col + (255,))
    for _ in range(260):
        x = rng.randrange(W)
        y = 995 + 10 * math.sin(x / 260 + 1.7) + rng.randrange(0, 45)
        d.line([x, y, x + rng.randrange(-2, 3), y - rng.randrange(5, 13)], fill=(10, 26, 18, 255), width=1)
    # no watermark (owner direction 2026-12-16)
    img.convert("RGB").save(bg_path)
    return bg_path


def _ref_fit(w: int, h: int) -> tuple[int, int]:
    # Fill the frame height (no top/bottom margins) with the WHOLE panel, width-capped
    # so the branded background stays visible on both sides; short/wide panels
    # (e.g. cover art) grow taller instead of floating centred.
    s = min(REF_BOX_H / h, 1560 / w)
    return max(2, round(w * s / 2) * 2), max(2, round(h * s / 2) * 2)


def ref_filter(shot: dict, crop_w: int, crop_h: int, n_frames: int, audio_sec: float) -> str:
    """--style ref chain: [0:v]=panel loop, [1:v]=branded bg loop -> [vv]."""
    kind = shot.get("shot", "inset")
    pre, cw, ch = "", crop_w, crop_h
    if kind == "detail":
        fx0, fy0, fx1, fy1 = shot.get("focus", [0.15, 0.1, 0.85, 0.7])
        area = (fx1 - fx0) * (fy1 - fy0)
        if area < 0.12:
            cxm, cym = (fx0 + fx1) / 2, (fy0 + fy1) / 2
            grow = (0.16 / max(area, 1e-6)) ** 0.5
            hw, hh = (fx1 - fx0) * grow / 2, (fy1 - fy0) * grow / 2
            fx0, fx1 = max(0.0, cxm - hw), min(1.0, cxm + hw)
            fy0, fy1 = max(0.0, cym - hh), min(1.0, cym + hh)
            print("WARN ref detail focus expanded (area too small)", flush=True)
        pw, ph = (fx1 - fx0) * crop_w, (fy1 - fy0) * crop_h
        if ph > 0 and pw / ph < 0.35:
            cxm = (fx0 + fx1) / 2
            half = 0.35 * ph / crop_w / 2
            fx0, fx1 = max(0.0, cxm - half), min(1.0, cxm + half)
            print("WARN ref detail focus widened (aspect too narrow)", flush=True)
        cw = max(16, round((fx1 - fx0) * crop_w))
        ch = max(16, round((fy1 - fy0) * crop_h))
        pre = f"crop={cw}:{ch}:{round(fx0 * crop_w)}:{round(fy0 * crop_h)},"
    dur = max(audio_sec, 1.3)
    fade = (f"format=rgba,fade=t=in:st=0:d=0.6:alpha=1,"
            f"fade=t=out:st={dur - 0.6:.3f}:d=0.6:alpha=1")
    if kind == "scroll":
        s = min(REF_BOX_W / cw, (REF_BOX_H * 1.15) / ch)
        dw, dh = max(2, round(cw * s / 2) * 2), max(2, round(ch * s / 2) * 2)
        if dh <= REF_BOX_H + 4:
            dw, dh = _ref_fit(cw, ch)
            panel = f"scale={dw}:{dh}"
        else:
            rng = dh - REF_BOX_H
            y0, y1 = float(shot.get("from", 0.0)) * rng, float(shot.get("to", 1.0)) * rng
            panel = (f"scale={dw}:{dh},crop={dw}:{REF_BOX_H}:0:"
                     f"'{y0:.2f}+{y1 - y0:.2f}*n/{max(n_frames - 1, 1)}'")
        fg = f"[0:v]{pre}{panel},{fade}[fg]"
    elif kind == "hero":
        dw, dh = _ref_fit(cw, ch)
        panel = (f"scale={dw}:{dh},zoompan=z='1.3-0.3*min(on/90,1)'"
                 f":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={dw}x{dh}:fps={int(FPS)}")
        fg = f"[0:v]{pre}{panel},{fade}[fg]"
    else:
        dw, dh = _ref_fit(cw, ch)
        zoom = 1.03 if kind == "detail" else 1.07
        dw2, dh2 = round(dw * zoom / 2) * 2, round(dh * zoom / 2) * 2
        step = (zoom - 1.0) / max(n_frames, 1)
        panel = (f"scale={dw2}:{dh2},zoompan=z='min(1+on*{step:.8f},{zoom})'"
                 f":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={dw}x{dh}:fps={int(FPS)}")
        fg = f"[0:v]{pre}{panel},{fade}[fg]"
    # Background = the current panel itself enlarged, cover-cropped, blurred and slightly
    # darkened (owner direction 2026-12-16; no watermark, no permanent branded bg).
    return (f"[1:v]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
            f"boxblur=20:5,eq=brightness=-0.06:saturation=0.9,setsar=1,fps={int(FPS)},format=yuv420p[bg];{fg};"
            f"[bg][fg]overlay=(W-w)/2:0,format=yuv420p[vv]")  # flush top/bottom: zero margin on any shot


def run_ffmpeg(cmd: list[str], cwd: Path) -> None:
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {r.stderr[-1000:]}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--workspace", required=True, type=Path)
    ap.add_argument("--output", default="manhua_review_edited.mp4")
    ap.add_argument("--voice-dir", default="voice2")
    ap.add_argument("--edit-plan", default="edit_plan.json")
    ap.add_argument("--style", choices=["stock", "ref"], default="stock",
                    help="ref = exact reference grammar (branded bg, inset column, fades, no burned captions)")
    ap.add_argument("--only", default=None, help="render only this segment id (test renders)")
    args = ap.parse_args()
    ws = args.workspace.resolve()
    voice_dir = ws / args.voice_dir
    script = json.loads((ws / "agent_script.json").read_text(encoding="utf-8"))
    segs = script["segments"]
    if args.only:
        segs = [s for s in segs if s["id"] == args.only]
    texts = {s["id"]: s["text"] for s in segs}
    plan = build_crops(ws)
    crop_wh = {c["id"]: (c["w"], c["h"]) for c in plan}
    edit = json.loads((ws / args.edit_plan).read_text(encoding="utf-8"))

    pad_dir = ws / "voice2pad"
    pad_dir.mkdir(exist_ok=True)
    entries, t = [], 0.0
    for s in segs:
        src = voice_dir / f"{s['id']}.wav"
        dst = pad_dir / f"{s['id']}.wav"
        d = pad_wav(src, dst, tail_sec=(0.1 if args.style == "ref" else 0.3))
        entries.append({"id": s["id"], "audio_path": str(dst), "audio_sec": round(d, 4),
                        "timeline_start": round(t, 4), "shot": edit.get(s["id"], {}).get("shot", "inset")})
        t += d
    total = t
    (ws / ("timeline_ref.json" if args.style == "ref" else "timeline_v2.json")).write_text(json.dumps(
        {"fps": FPS, "total_sec": round(total, 4), "entries": entries}, indent=2), encoding="utf-8")

    seg_dir = ws / ("render_segments_ref" if args.style == "ref" else "render_segments2")
    bg_path = None  # ref background is the current panel blurred (no branded bg asset, no watermark)
    seg_dir.mkdir(exist_ok=True)
    segcache_file = seg_dir / "_segcache.json"
    segcache = {}
    if segcache_file.exists():
        try:
            segcache = json.loads(segcache_file.read_text(encoding="utf-8"))
        except Exception:
            segcache = {}

    def _seg_cached(key, out):
        return out.exists() and segcache.get(out.name) == key

    def _seg_store(key, out):
        segcache[out.name] = key
        _tmp = segcache_file.with_suffix(".tmp.json")
        _tmp.write_text(json.dumps(segcache, indent=1), encoding="utf-8")
        _tmp.replace(segcache_file)
    parts = []
    for e in entries:
        sid = e["id"]
        cw, ch = crop_wh[sid]
        n_frames = round(e["audio_sec"] * FPS)
        (ws / "tmp_seg.srt").write_text(
            srt_text(caption_chunks(texts[sid], max(e["audio_sec"] - 0.3, 0.5))), encoding="utf-8")
        shot = edit.get(sid, {})
        kind = shot.get("shot", "inset")
        out = seg_dir / f"{sid}.mp4"
        if args.style == "ref":
            # Per-beat sub-segments (reference cadence ~1 panel per 1-2 short lines):
            # group sentences to >=11 words, split audio at word-proportional times,
            # split the crop at the nearest panel-gap (dark band) to each boundary.
            from PIL import Image as _Im
            import numpy as _np

            crop_png = ws / "crops" / f"{sid}.png"
            crop_im = _Im.open(crop_png)
            CW, CH = crop_im.size
            sents = [p.strip() for p in re.split(r"[.!?]+", texts[sid]) if p.strip()]
            groups, cur, curw = [], [], 0
            for sen in sents:
                cur.append(sen)
                curw += len(sen.split())
                if curw >= 11:
                    groups.append(cur)
                    cur, curw = [], 0
            if cur:
                groups.append(cur)
            total_words = max(1, len(texts[sid].split()))
            bounds = [0.0]
            acc = 0
            for g in groups[:-1]:
                acc += sum(len(x.split()) for x in g)
                bounds.append(acc / total_words)
            bounds.append(1.0)
            gray = _np.asarray(crop_im.convert("L"), dtype=_np.float32)
            row_mean = gray.mean(axis=1)
            row_std = gray.std(axis=1)
            # Gutters are near-uniform rows: dark (black bars) OR light (white/light
            # page gutters) - dark-only detection missed most manhua panel breaks.
            # Runs must be >=12px: thinner uniform bands inside artwork (blinds,
            # speed lines, gradients) are NOT panel breaks and must not be cut at.
            is_gutter = ((row_mean < 25) & (row_std < 15)) | ((row_mean > 240) & (row_std < 20))
            gap_centers, run_start = [], None
            for yy in range(CH + 1):
                is_g = yy < CH and bool(is_gutter[yy])
                if is_g and run_start is None:
                    run_start = yy
                elif not is_g and run_start is not None:
                    if yy - run_start >= 12:
                        gap_centers.append((run_start + yy) / 2 / CH)
                    run_start = None
            # Keep a beat boundary ONLY where a real gutter sits near the
            # word-proportional position; otherwise merge beats - never slice
            # through artwork (owner rule: no missing/cut panels).
            snapped = [0.0]
            merged_groups = [groups[0]] if groups else []
            for gi, b in enumerate(bounds[1:-1], start=1):
                cand = min(gap_centers, key=lambda g: abs(g - b)) if gap_centers else None
                if cand is not None and abs(cand - b) < 0.12 and cand > snapped[-1] + 0.08:
                    snapped.append(cand)
                    merged_groups.append(groups[gi])
                else:
                    merged_groups[-1] = merged_groups[-1] + groups[gi]
            if merged_groups != groups:
                groups = merged_groups
                bounds = [0.0]
                acc = 0
                for g in groups[:-1]:
                    acc += sum(len(x.split()) for x in g)
                    bounds.append(acc / total_words)
                bounds.append(1.0)
            snapped.append(1.0)
            # Merge very thin slices into a neighbour: bubble-only strips and
            # leftover-space frames come from slices far thinner than a panel
            # (owner review: shots must show illustrations, not bubble close-ups).
            # Threshold is ABSOLUTE pixels, not a fraction of the crop: on a
            # whole-page crop (CH ~4000) every real panel is <35% of the crop,
            # so the old fractional rule merged all panels back into one
            # whole-page strip (tiny centre column, unreadable). Only slivers
            # under ~220px (bubble fragments / leftover bands) merge now.
            while len(snapped) > 2:
                heights = [snapped[i + 1] - snapped[i] for i in range(len(snapped) - 1)]
                thin = next((i for i, h in enumerate(heights) if h * CH < 220 or h < 0.05), None)
                if thin is None:
                    break
                if thin < len(heights) - 1:
                    del snapped[thin + 1]
                    groups[thin] = groups[thin] + groups[thin + 1]
                    del groups[thin + 1]
                else:
                    del snapped[thin]
                    groups[thin - 1] = groups[thin - 1] + groups[thin]
                    del groups[thin]
            # Fallback for tall whole-page crops where uniform-gutter detection
            # collapses to a single beat (pages without full-width uniform
            # gutters): slice at border-fraction separator peaks accumulated to
            # >=800px per slice. Without this the whole tall page renders as one
            # tiny centre strip. Groups are rebuilt word-proportional to the
            # new slice heights so audio bounds follow the slices.
            _heights = [snapped[i + 1] - snapped[i] for i in range(len(snapped) - 1)]
            if CH > 2000 and (len(snapped) <= 2 or max(_heights, default=0) > 0.5):
                _bf = ((gray > 245) | (gray < 25)).mean(axis=1)
                _sm = _np.convolve(_bf, _np.ones(15) / 15, mode="same")
                _peaks, _taken = [], _np.zeros(CH, bool)
                for _yy in _np.argsort(_sm)[::-1]:
                    if _sm[_yy] < 0.5 or _taken[_yy] or _yy < 300 or _yy > CH - 250:
                        continue
                    _peaks.append(int(_yy))
                    _taken[max(0, _yy - 250):_yy + 250] = True
                    if len(_peaks) >= 14:
                        break
                _peaks.sort()
                _bounds_px = [0]
                for _pk in _peaks:
                    if _pk - _bounds_px[-1] >= 800:
                        _bounds_px.append(_pk)
                if CH - _bounds_px[-1] < 400 and len(_bounds_px) > 1:
                    _bounds_px.pop()
                _bounds_px.append(CH)
                if len(_bounds_px) >= 3:
                    snapped = [b / CH for b in _bounds_px]
                    _words = texts[sid].split()
                    _groups, _wi = [], 0
                    for _k in range(len(snapped) - 1):
                        _end = int(round(snapped[_k + 1] * len(_words))) if _k < len(snapped) - 2 else len(_words)
                        _groups.append([" ".join(_words[_wi:_end])])
                        _wi = _end
                    groups = _groups
            bounds = [0.0]
            acc = 0
            for g in groups[:-1]:
                acc += sum(len(x.split()) for x in g)
                bounds.append(acc / total_words)
            bounds.append(1.0)
            with wave.open(str(e["audio_path"]), "rb") as _w:
                _params = _w.getparams()
                _frames = _w.readframes(_w.getnframes())
            _sw = _params.nchannels * _params.sampwidth
            _tot = len(_frames) // _sw
            sub_dir = seg_dir / "subs"
            sub_dir.mkdir(exist_ok=True)
            for _old in sub_dir.glob(f"{sid}_*.png"):
                _old.unlink(missing_ok=True)
            for k in range(len(groups)):
                y0 = int(snapped[k] * CH)
                y1 = int(snapped[k + 1] * CH) if k + 1 < len(snapped) else CH
                if kind == "detail" and k > 0:
                    fx0, fy0, fx1, fy1 = shot.get("focus", [0.15, 0.1, 0.85, 0.7])
                    sub_im = crop_im.crop((round(fx0 * CW), round(fy0 * CH), round(fx1 * CW), round(fy1 * CH)))
                    sub_shot = {"shot": "inset"}
                else:
                    sub_im = crop_im.crop((0, y0, CW, max(y1, y0 + 8)))
                    sub_shot = shot if k == 0 else {"shot": "inset"}
                    if kind == "detail" and k == 0:
                        sub_shot = {"shot": "inset"}
                _s = min(REF_BOX_H / sub_im.size[1], 1560 / sub_im.size[0])
                if sub_im.size[1] * _s < 900 and CH <= 2000:
                    # Short slice would leave top/bottom margin space (owner rule:
                    # no margins, no square panels) -> show the whole panel this beat.
                    # Tall whole-page crops (CH > 2000) must keep the slice: falling
                    # back to the whole crop recreates the tiny centre-strip page.
                    sub_im = crop_im
                sub_png = sub_dir / f"{sid}_{k}.png"
                sub_im.save(sub_png)
                a0 = int(bounds[k] * _tot)
                a1 = int(bounds[k + 1] * _tot) if k + 1 < len(bounds) else _tot
                if a1 - a0 < int(0.4 * _params.framerate):
                    continue
                sub_wav = sub_dir / f"{sid}_{k}.wav"
                with wave.open(str(sub_wav), "wb") as _ow:
                    _ow.setparams(_params)
                    _ow.writeframes(_frames[a0 * _sw:a1 * _sw])
                sub_dur = (a1 - a0) / _params.framerate
                sub_nf = round(sub_dur * FPS)
                chain = ref_filter(sub_shot, sub_im.size[0], sub_im.size[1], sub_nf, sub_dur)
                out = seg_dir / f"{sid}_{k}.mp4"
                _key = _seg_key(EDITOR_CACHE_VERSION, "ref", json.dumps(sub_shot, sort_keys=True),
                                _sha256_file(sub_png), _sha256_file(sub_wav), sub_nf)
                if _seg_cached(_key, out):
                    parts.append(out)
                    print("cache hit", out.name, flush=True)
                    continue
                cmd_in = ["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", str(int(FPS)),
                          "-i", str(sub_png),
                          "-loop", "1", "-framerate", str(int(FPS)), "-i", str(sub_png),
                          "-i", str(sub_wav)]  # [1:v] = same panel, used as the blurred background
                tail = ["-filter_complex", chain, "-map", "[vv]", "-map", "2:a", "-frames:v", str(sub_nf),
                        "-t", f"{sub_dur}", "-r", str(int(FPS)), "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", str(out)]
                try:
                    run_ffmpeg(cmd_in + tail[:4] + video_encoder() + tail[4:], ws)
                except RuntimeError:
                    if video_encoder() == CPU_ENCODER:
                        raise
                    run_ffmpeg(cmd_in + tail[:4] + CPU_ENCODER + tail[4:], ws)
                _seg_store(_key, out)
                parts.append(out)
            print("rendered", sid, "ref subsegs", len(groups), flush=True)
            continue
        else:
            vf = shot_filter(shot, cw, ch, n_frames)
            if kind == "scroll" and (float(edit[sid].get("from", 0.0)) > 0.02 or float(edit[sid].get("to", 1.0)) < 0.98):
                print(f"WARN {sid}: partial scroll boundaries must sit at panel gaps, not mid-bubble", flush=True)
            # Hero/detail subjects often sit low in frame; lift subtitles clear of faces (lesson s13 v2).
            margin_v = 110 if kind in ("hero", "detail") else 48
            style = f"subtitles=tmp_seg.srt:force_style='FontName=Arial,FontSize=22,Bold=1,Outline=2,Shadow=1,MarginV={margin_v}'"
            if vf.startswith("[0:v]"):
                chain = vf + f",{style},format=yuv420p[vv]"
            else:
                chain = f"[0:v]{vf},{style},format=yuv420p[vv]"
            cmd_in = ["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", str(int(FPS)),
                      "-i", str(ws / "crops" / f"{sid}.png"), "-i", e["audio_path"]]
            audio_map = "1:a"
        tail = ["-filter_complex", chain, "-map", "[vv]", "-map", audio_map, "-frames:v", str(n_frames),
                "-t", f"{e['audio_sec']}", "-r", str(int(FPS)), "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", str(out)]
        _key = _seg_key(EDITOR_CACHE_VERSION, "stock", chain, texts[sid],
                        _sha256_file(ws / "crops" / f"{sid}.png"), _sha256_file(Path(e["audio_path"])), n_frames)
        if _seg_cached(_key, out):
            print("cache hit", out.name, flush=True)
        else:
            try:
                run_ffmpeg(cmd_in + tail[:4] + video_encoder() + tail[4:], ws)
            except RuntimeError:
                if video_encoder() == CPU_ENCODER:
                    raise
                run_ffmpeg(cmd_in + tail[:4] + CPU_ENCODER + tail[4:], ws)
            _seg_store(_key, out)
        parts.append(out)
        print("rendered", sid, edit.get(sid, {}).get("shot", "inset"), n_frames, "frames", flush=True)

    sfx = "_ref" if args.style == "ref" else "2"
    (ws / f"concat{sfx}.txt").write_text("".join(f"file '{p.relative_to(ws).as_posix()}'\n" for p in parts), encoding="utf-8")
    mixed = ws / f"_mixed{sfx}.mp4"
    run_ffmpeg(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", f"concat{sfx}.txt",
                "-stream_loop", "-1", "-i", str(DEFAULT_MUSIC),
                "-filter_complex", f"[1:a]volume={-18.0 if args.style == 'ref' else MUSIC_DB}dB,afade=t=out:st={max(total-2,0):.3f}:d=2[m];[0:a][m]amix=inputs=2:normalize=0:duration=first[a]",
                "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", f"{total}",
                "-movflags", "+faststart", str(mixed)], ws)
    r = subprocess.run(["ffmpeg", "-v", "info", "-i", str(mixed), "-map", "0:a",
                        "-af", "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json", "-f", "null", "NUL"],
                       capture_output=True, text=True)
    m = re.search(r'"input_i"\s*:\s*"([\d.\-]+)".*?"input_tp"\s*:\s*"([\d.\-]+)"', r.stderr, re.S)
    if m:
        print(f"loudness before: {m.group(1)} LUFS, TP {m.group(2)} dBTP")
    final = ws / args.output
    run_ffmpeg(["ffmpeg", "-y", "-v", "error", "-i", str(mixed), "-map", "0:v", "-map", "0:a", "-c:v", "copy",
                "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart", str(final)], ws)
    if args.style == "ref":
        chunks = []
        for e in entries:
            for a, b, t in caption_chunks(texts[e["id"]], max(e["audio_sec"] - 0.3, 0.5)):
                chunks.append((e["timeline_start"] + a, e["timeline_start"] + b, t))
        final.with_suffix(".srt").write_text(srt_text(chunks), encoding="utf-8")
        print("SIDECAR SRT written:", final.with_suffix(".srt"), flush=True)
    mixed.unlink(missing_ok=True)
    (ws / "tmp_seg.srt").unlink(missing_ok=True)
    (ws / f"concat{sfx}.txt").unlink(missing_ok=True)
    print("FINAL", final, round(total, 1), "s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
