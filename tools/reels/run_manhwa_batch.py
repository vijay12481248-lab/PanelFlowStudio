r"""Batch runner for the 10 original manhwa-style music-only Shorts in tools/reels/spec_manhwa_batch.py.

  .venv\Scripts\python.exe -u tools/reels/run_manhwa_batch.py images [slug...]      Meta AI (Imagine) via the browser bridge -> panels/sN.png
  .venv\Scripts\python.exe -u tools/reels/run_manhwa_batch.py music [slug...]       ACE-Step 1.5 SFT -> audio/music/music_*.wav (--force: new take, old moved to audio/music/_prev)
  .venv\Scripts\python.exe -u tools/reels/run_manhwa_batch.py sheets [slug...]      contact sheet of the 5 stills per short
  .venv\Scripts\python.exe -u tools/reels/run_manhwa_batch.py thumbart [slug...]    Meta AI cover art (no text) -> thumb/raw.png
  .venv\Scripts\python.exe -u tools/reels/run_manhwa_batch.py zimage [slug...]      local Z-Image Turbo (ComfyUI) -> panels/sN.png (skips existing; force one with <slug>:s3 --force)
  .venv\Scripts\python.exe -u tools/reels/run_manhwa_batch.py zthumb [slug...]      local Z-Image Turbo cover art x2 -> thumb/_alts/raw_1..2.png, raw.png
  .venv\Scripts\python.exe -u tools/reels/run_manhwa_batch.py assemble [slug...]    cine.py stills-only build (no narration, no captions, no SFX; --force rebuilds existing mp4)
  .venv\Scripts\python.exe -u tools/reels/run_manhwa_batch.py thumbs [slug...]      hook text over the cover art -> thumb/final.jpg
  .venv\Scripts\python.exe -u tools/reels/run_manhwa_batch.py publish [slug...]     PUBLISH.md + copy mp4/cover to output/reels/_READY_TO_UPLOAD
  .venv\Scripts\python.exe -u tools/reels/run_manhwa_batch.py status
  .venv\Scripts\python.exe -u tools/reels/run_manhwa_batch.py all

Every stage is resumable: existing panels, music and mp4 files are skipped. `images` and `music` are independent and can run in parallel
(Chrome/network vs GPU). To redraw one still: delete panels/sN.png (or run `images --force <slug> sN`).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
os.environ.setdefault("REEL_IMG_WORKFLOW", "zimage_turbo")
os.environ.setdefault("PANELFLOW_COMFYUI_WORKFLOW_DIR", r"E:\VIJAY SEKAR\ComfyUI\workflow")
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(HERE))

import make_reel  # noqa: E402
import specs  # noqa: E402
from spec_manhwa_batch import SPECS  # noqa: E402

OUT = ROOT / "output" / os.environ.get("REEL_OUT_DIR", "reels")
READY = OUT / "_READY_TO_UPLOAD"
API = "http://127.0.0.1:8765/api/browser-bridge"
SLUGS = [s["slug"] for s in SPECS]

for _s in SPECS:  # register so make_reel.ridx()/rdir() work (music seeds depend on the index)
    if _s["slug"] not in [r["slug"] for r in specs.REELS]:
        specs.REELS.append(_s)


def pick(args: list[str]) -> list[dict]:
    args = [a for a in args if not a.startswith("--") and ":" not in a]
    chosen = [s for s in SPECS if not args or any(s["slug"].startswith(p) for p in args)]
    if not chosen:
        sys.exit(f"no batch spec matches {args}")
    return chosen


def rdir(spec: dict, *sub: str) -> Path:
    p = OUT / spec["slug"]
    for x in sub:
        p = p / x
    return p


def have(p: Path) -> bool:
    return p.exists() and p.stat().st_size > 0


# ---------------------------------------------------------------- bridge helpers
def _get(path: str, timeout: float = 120.0):
    with urllib.request.urlopen(f"{API}{path}", timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def _post(path: str, payload: dict, timeout: float = 120.0):
    req = urllib.request.Request(f"{API}{path}", data=json.dumps(payload).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"POST {path} -> {e.code}: {e.read().decode('utf-8', 'replace')[:300]}") from e


def ensure_meta_tab() -> None:
    st = _get("/status", timeout=20)
    if st.get("providers", {}).get("meta_ai", {}).get("isOpen"):
        return
    print("opening Meta AI tab...", flush=True)
    _post("/open-tab", {"provider_id": "meta_ai"}, timeout=20)
    for _ in range(30):
        time.sleep(2)
        st = _get("/status", timeout=20)
        if st.get("providers", {}).get("meta_ai", {}).get("isOpen"):
            print("Meta AI tab open", flush=True)
            return
    raise RuntimeError("Meta AI tab did not open (is the Chrome extension/native host running?)")


def _pick_and_copy(saved: list[Path], target: Path, alts: Path) -> None:
    choice = alts / f"{target.stem}.choice"
    chosen = saved[0]
    if choice.exists():
        try:
            k = int(choice.read_text(encoding="utf-8").strip())
            if 1 <= k <= len(saved):
                chosen = saved[k - 1]
        except Exception:
            pass
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(chosen, target)
    print(f"    saved {target.name} from {chosen.name} ({len(saved)} variants)", flush=True)


def _save_result(st: dict, target: Path, alts: Path) -> list[Path]:
    """Save the images of a COMPLETED bridge command: imported_assets (downloaded) first, then inline base64."""
    import base64
    import hashlib
    import io
    from PIL import Image
    alts.mkdir(parents=True, exist_ok=True)
    blobs: list[bytes] = []
    for asset in (st.get("imported_assets") or []):
        url = asset.get("url") or (f"/api/browser-bridge/assets/{asset['asset_id']}/file" if asset.get("asset_id") else "")
        if not url:
            continue
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:8765{url}", timeout=120) as r:
                blobs.append(r.read())
        except Exception as e:
            print(f"    download failed for {url}: {e}", flush=True)
    for img in (st.get("images") or []):
        b64 = img.get("dataBase64") or ""
        if b64:
            blobs.append(base64.b64decode(b64))
    saved, seen = [], set()
    for raw in blobs:
        try:
            im = Image.open(io.BytesIO(raw)).convert("RGB")
        except Exception as e:
            print(f"    bad image bytes: {e}", flush=True)
            continue
        # dedupe the same generated picture returned as .webp + .png
        key = hashlib.sha1(im.resize((64, 64)).tobytes()).hexdigest()
        if key in seen:
            continue
        seen.add(key)
        p = alts / f"{target.stem}_{len(saved) + 1}.png"
        im.save(p)
        saved.append(p)
    if not saved:
        raise RuntimeError("no image data in bridge result")
    _pick_and_copy(saved, target, alts)
    return saved


def bridge_image(spec: dict, label: str, prompt: str, target: Path, alts: Path, force: bool = False) -> None:
    if have(target) and not force:
        print(f"  {spec['slug']} {label}: exists, skip", flush=True)
        return
    if force:
        for old in alts.glob(f"{target.stem}_*.png"):
            old.unlink(missing_ok=True)
        target.unlink(missing_ok=True)
    ensure_meta_tab()
    attempts = 0
    while True:
        attempts += 1
        t0 = time.time()
        r = _post("/execute-automated", dict(
            provider_id="meta_ai", prompt=prompt, modality="image", project_id=f"reels_{spec['slug']}",
            aspect_ratio="9:16", style_preset="manga_cinematic", outputs_count=1, reset_session=True), timeout=30)
        cid = r["command_id"]
        waited = 0.0
        status, err, st = "QUEUED", None, {}
        while waited < 360:
            time.sleep(3)
            waited += 3
            try:
                st = _get(f"/command-status/{cid}", timeout=120).get("command", {})
            except Exception as e:
                err = f"status poll error: {e}"
                continue
            status = st.get("status", "")
            err = st.get("error")
            if status in ("COMPLETED", "FAILED", "ERROR"):
                break
        if status == "COMPLETED":
            try:
                _save_result(st, target, alts)
                print(f"  {spec['slug']} {label}: done in {time.time() - t0:.0f}s", flush=True)
                return
            except Exception as e:
                print(f"    completed but could not save images: {e}", flush=True)
        msg = f"{spec['slug']} {label}: command {status} error={err!r} images={len(st.get('images') or [])} (attempt {attempts})"
        print("  " + msg, flush=True)
        if status != "COMPLETED" and _recover_recent(prompt, target, alts):
            print(f"  {spec['slug']} {label}: reused existing generation, done in {time.time() - t0:.0f}s", flush=True)
            return
        if attempts >= 4:
            raise RuntimeError(msg)
        time.sleep(25 if attempts < 3 else 90)


def _recover_recent(prompt: str, target: Path, alts: Path, max_age_s: float = 600.0) -> bool:
    """If Meta AI already produced this prompt (e.g. the extension lost the reply), reuse that image instead of generating it again."""
    from datetime import datetime, timezone
    try:
        assets = _get("/recent-assets?limit=12", timeout=30).get("assets") or []
    except Exception:
        return False
    now = datetime.now(timezone.utc)
    matches = []
    for a in assets:
        if not (a.get("prompt") or "").strip().startswith(prompt[:80]):
            continue
        try:
            ts = datetime.fromisoformat((a.get("imported_at") or "").replace("Z", "+00:00"))
            if (now - ts).total_seconds() > max_age_s:
                continue
        except Exception:
            pass
        matches.append({"url": a.get("url") or f"/api/browser-bridge/assets/{a['id']}/file"})
    if not matches:
        return False
    try:
        _save_result({"imported_assets": matches[:4]}, target, alts)
        print(f"    recovered already-generated image for {target.name} (no regeneration)", flush=True)
        return True
    except Exception as e:
        print(f"    recent-asset recovery failed: {e}", flush=True)
        return False


def gen_image(spec: dict, i: int, prompt: str, force: bool = False) -> None:
    bridge_image(spec, f"s{i}", prompt, rdir(spec, "panels", f"s{i}.png"), rdir(spec, "panels", "_alts"), force=force)


def stage_images(selected: list[dict], force: bool = False, force_items: list[str] | None = None) -> None:
    for spec in selected:
        print(f"images: {spec['slug']}", flush=True)
        for i, sc in enumerate(spec["scenes"], 1):
            f = force or (force_items and f"{spec['slug']}:s{i}" in force_items)
            gen_image(spec, i, sc["img"], force=bool(f))


THUMB_ART = {
    "r43_mh_regressor": "dramatic vertical cover illustration: Ryu, a battle-worn swordsman with messy white hair, a vertical scar over his left eye, a long black coat with silver embroidery and a crimson scarf, facing the viewer with glowing azure eyes, a huge blazing blue clock magic ring behind him, the shadowy horned demon king silhouette with crimson eyes in the dark red background, upper quarter dark and empty",
    "r44_mh_zero_mana": "dramatic vertical cover illustration: Sora, a frail teenage boy with messy silver hair, pale skin, grey eyes and a worn white academy uniform with a cracked blue emblem, raising one hand as glowing azure light is pulled into his palm, shattered blue crystal shards and dissolving magic circles around him, the colossal stone statue of an academy founder crumbling behind him, upper quarter dark and empty",
    "r45_mh_dungeon_father": "dramatic vertical cover illustration: Dain, a lone young dungeon diver with messy dark brown hair, goggles pushed up on his forehead, a worn olive-green explorer coat and a small lantern glowing warm amber, holding up a glowing golden dungeon core, a massive ancient stone dragon head with glowing amber eyes looming behind him in a red-lit cavern, upper quarter dark and empty",
    "r46_mh_godforge": "dramatic vertical cover illustration: Bram, a broad-shouldered middle-aged blacksmith with a thick braided grey beard, soot-stained leather apron, huge scarred arms and one milky blind eye glowing bright gold, gripping a massive golden god-forged blade with blinding golden lightning and orange forge sparks, the giant hand of a four-armed god of light descending from storm clouds behind him, upper quarter dark and empty",
    "r47_mh_summon_girl": "dramatic vertical cover illustration: a tiny pale little girl with long silver hair, big glowing crimson eyes and a black lace dress standing in front with one small hand raised, a gigantic throne of black thorns and crimson eyes rising behind her, black butterflies swirling, Ren, a thin nervous young summoner with messy chestnut hair, round glasses and a patched navy academy robe, staring behind her, violet storm light, upper quarter dark and empty",
    "r48_mh_plague_doctor": "dramatic vertical cover illustration: Viktor, a gaunt plague doctor in a worn brown leather coat, cracked white beaked mask and round brass goggles glowing amber, holding a glowing green vial in one gloved hand, a tall crowned undead king in black armor with green crown fire and a glowing green-eyed skeletal army rising behind him in a dark crypt, upper quarter dark and empty",
    "r49_mh_sold_shadow": "dramatic vertical cover illustration: Evan, a desperate young man with slicked-back black hair, a sharp pale face and a long dark green coat with a gold collar, facing the viewer with a smirk, a perfectly flat pitch-black shadow copy of him with glowing white eyes looming right behind his shoulder in the dark violet rain, upper quarter dark and empty",
    "r50_mh_chosen_sword": "dramatic vertical cover illustration: Cedric, a chubby clumsy young squire with short sandy-brown hair, freckles and oversized dented silver armor with a red-and-gold royal tabard, holding a huge blazing holy greatsword with white-gold fire in a confident fierce smile, a wall of dark horned ogres and a giant war troll in the stormy background, upper quarter dark and empty",
    "r51_mh_one_second": "dramatic vertical cover illustration: Taro, a tired slim young man with messy charcoal hair, dark circles under his eyes and a plain grey hoodie, a glowing red hourglass-shaped rune shattering into shards above his head, a towering hooded grim reaper made of black smoke holding a huge silver scythe kneeling behind him on a rooftop at night with lightning, upper quarter dark and empty",
    "r52_mh_dragon_egg": "dramatic vertical cover illustration: Aria, a young female knight with a short dark-blue bob, steel pauldrons over a white tunic with a blue dragon crest and a red cape, holding a short spear protectively in front of a small pale silver-haired girl with eyes blazing molten gold and tiny golden light wings, a colossal silver dragon with golden eyes rising from the snowstorm behind them, upper quarter dark and empty",
}


def stage_thumbart(selected: list[dict], force: bool = False) -> None:
    for spec in selected:
        art = spec["thumb"].get("art") or THUMB_ART.get(spec["slug"])
        if not art:
            print(f"thumbart: {spec['slug']}: no cover prompt, skip", flush=True)
            continue
        prompt = art + " " + spec["style"]
        bridge_image(spec, "thumbart", prompt, rdir(spec, "thumb", "raw.png"), rdir(spec, "thumb", "_alts"), force=force)


# ---------------------------------------------------------------- Z-Image Turbo (local ComfyUI) fallback for panels + cover art
def _zimage_engine():
    from engine.comfyui import ComfyUIClient, ComfyWorkflowRegistry
    from engine.comfyui.art import ArtEngine
    client = ComfyUIClient()
    return ArtEngine(client, ComfyWorkflowRegistry(client))


def stage_zimage(selected: list[dict], force: bool = False, force_items: list[str] | None = None) -> None:
    engine = _zimage_engine()
    wf = os.environ.get("REEL_IMG_WORKFLOW", "zimage_turbo")
    bump = int(os.environ.get("REEL_SEED_BUMP", "0"))
    for spec in selected:
        print(f"zimage: {spec['slug']}", flush=True)
        for i, sc in enumerate(spec["scenes"], 1):
            target = rdir(spec, "panels", f"s{i}.png")
            f = force or (force_items and f"{spec['slug']}:s{i}" in force_items)
            if have(target) and not f:
                print(f"  {spec['slug']} s{i}: exists, skip", flush=True)
                continue
            t0 = time.time()
            png, _report = make_reel.anatomy_draw(
                engine, wf, prompt=make_reel.still_prompt(spec, sc), negative_prompt=make_reel.NEGATIVE,
                width=768, height=1344, seed=1000 + 10 * make_reel.ridx(spec) + i + bump,
                prefix=f"reels/{spec['slug']}_s{i}", workflow_id=wf)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(png)
            print(f"  {spec['slug']} s{i}: zimage done in {time.time() - t0:.0f}s", flush=True)


def stage_trim(selected: list[dict], min_px: int = 12) -> None:
    """Crop a uniform white manga frame that Z-Image sometimes draws around a panel (no regeneration)."""
    import numpy as np
    from PIL import Image
    for spec in selected:
        for i in range(1, 6):
            p = rdir(spec, "panels", f"s{i}.png")
            if not p.exists():
                continue
            im = Image.open(p).convert("RGB")
            w, h = im.size
            a = np.asarray(im.convert("L"), dtype=np.float32)
            wm = a > 232
            t = b = l = r = 0
            while t < 60 and wm[t, :].mean() >= 0.97:
                t += 1
            while b < 60 and wm[h - 1 - b, :].mean() >= 0.97:
                b += 1
            while l < 60 and wm[:, l].mean() >= 0.97:
                l += 1
            while r < 60 and wm[:, w - 1 - r].mean() >= 0.97:
                r += 1
            m = max(t, b, l, r)
            if m < min_px:
                continue
            box = (m, m, w - m, h - m)
            im.crop(box).resize((768, 1344), Image.LANCZOS).save(p)
            print(f"trim: {spec['slug']} s{i}: cropped white frame {max(t, b, l, r)}px -> 768x1344", flush=True)


def stage_zthumb(selected: list[dict], force: bool = False) -> None:
    engine = _zimage_engine()
    wf = os.environ.get("REEL_IMG_WORKFLOW", "zimage_turbo")
    for spec in selected:
        art = spec["thumb"].get("art") or THUMB_ART.get(spec["slug"])
        if not art:
            print(f"zthumb: {spec['slug']}: no cover prompt, skip", flush=True)
            continue
        alts = rdir(spec, "thumb", "_alts")
        alts.mkdir(parents=True, exist_ok=True)
        prompt = f"{art} {spec['style']}"
        made = []
        for k in (1, 2):
            p = alts / f"raw_{k}.png"
            if not have(p) or force:
                t0 = time.time()
                res = engine.generate(prompt=prompt, negative_prompt=make_reel.NEGATIVE, width=768, height=1344,
                                      seed=7000 + 10 * make_reel.ridx(spec) + k, prefix=f"reels/{spec['slug']}_thumb_{k}",
                                      workflow_id=wf)
                p.write_bytes(res.png)
                print(f"  {spec['slug']} cover {k}: zimage done in {time.time() - t0:.0f}s", flush=True)
            made.append(p)
        raw = rdir(spec, "thumb", "raw.png")
        if not have(raw) or force:
            shutil.copy2(made[0], raw)
        print("zthumb:", spec["slug"], "->", raw, flush=True)


# ---------------------------------------------------------------- music (ACE-Step 1.5 SFT)
def stage_music(selected: list[dict], force: bool = False) -> None:
    from engine.audio.providers.ace_step import ACEStepProvider
    prov = ACEStepProvider()
    bump = int(os.environ.get("REEL_MUSIC_SEED_BUMP", "100"))
    try:
        for spec in selected:
            mdir = rdir(spec, "audio", "music")
            old = list(mdir.glob("music_*.wav"))
            if old and not force:
                print(f"music: {spec['slug']}: exists, skip", flush=True)
                continue
            mdir.mkdir(parents=True, exist_ok=True)
            if old:
                prev = mdir / "_prev"
                prev.mkdir(exist_ok=True)
                for p in old + list(mdir.glob("music_*.music.json")):
                    if p.is_file():
                        shutil.move(str(p), str(prev / p.name))
                print(f"music: {spec['slug']}: moved {len(old)} old take(s) to _prev", flush=True)
            t0 = time.time()
            print(f"music: {spec['slug']} ({spec['bpm']} bpm, {spec['key']}) ...", flush=True)
            rec = prov.generate_music_take("reels", spec["slug"], mdir, prompt=spec["music"], audio_duration=float(spec["music_sec"]),
                                           bpm=spec["bpm"], key_scale=spec["key"],
                                           seed=4100 + SLUGS.index(spec["slug"]) + (bump if force else 0),
                                           use_random_seed=False)
            print(f"  -> {Path(rec.audio_file_path).name} ({rec.duration_sec}s, {time.time() - t0:.0f}s)", flush=True)
    finally:
        if getattr(prov, "_daemon_process", None) is not None:
            prov._daemon_process.terminate()


# ---------------------------------------------------------------- contact sheet
def stage_sheets(selected: list[dict]) -> None:
    from PIL import Image, ImageDraw
    for spec in selected:
        ims = []
        for i in range(1, 6):
            p = rdir(spec, "panels", f"s{i}.png")
            ims.append(Image.open(p).convert("RGB").resize((270, 480), Image.LANCZOS) if p.exists() else Image.new("RGB", (270, 480), "#222"))
        tp = rdir(spec, "thumb", "final.jpg")
        th = Image.open(tp).convert("RGB").resize((270, 480), Image.LANCZOS) if tp.exists() else Image.new("RGB", (270, 480), "#222")
        sheet = Image.new("RGB", (270 * 6, 480), "#111")
        dr = ImageDraw.Draw(sheet)
        for k, im in enumerate(ims + [th]):
            sheet.paste(im, (k * 270, 0))
            dr.rectangle([k * 270 + 4, 4, k * 270 + 58, 32], fill="black")
            dr.text((k * 270 + 10, 9), "thumb" if k == 5 else f"s{k + 1}", fill="yellow")
        dest = rdir(spec, "_stills_sheet.jpg")
        sheet.save(dest, quality=88)
        print("sheet:", dest, flush=True)


# ---------------------------------------------------------------- assemble (stills only, music only, no captions)
EMPTY_ASS = (
    "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n\n"
    "[V4+ Styles]\nFormat: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,"
    "Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\n"
    "Style: Cap,Impact,96,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,1,0,1,9,3,2,60,60,420,1\n\n"
    "[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n"
)


def stage_assemble(selected: list[dict], force: bool = False) -> None:
    import cine
    import sfx_plan
    sfx_plan.plan_shots = lambda shots, total, merge_ms=80, cine=False: sfx_plan.Plan(total=total)
    cine.build_ass = lambda r, plan: EMPTY_ASS
    for spec in selected:
        out = rdir(spec, f"{spec['slug']}.mp4")
        if have(out) and not force:
            print(f"assemble: {spec['slug']}: exists, skip", flush=True)
            continue
        missing_p = [i for i in range(1, 6) if not have(rdir(spec, "panels", f"s{i}.png"))]
        missing_m = not list(rdir(spec, "audio", "music").glob("music_*.wav"))
        if missing_p or missing_m:
            print(f"assemble: {spec['slug']}: MISSING panels={missing_p} music_missing={missing_m} - skip", flush=True)
            continue
        print(f"assemble: {spec['slug']} ...", flush=True)
        t0 = time.time()
        cine.build(spec, 1.0, True)
        print(f"assemble: {spec['slug']} done in {time.time() - t0:.0f}s", flush=True)


# ---------------------------------------------------------------- thumbnail compose
def stage_thumbs(selected: list[dict]) -> None:
    from PIL import Image, ImageDraw, ImageFont
    W, H = 1080, 1920
    font_path = "C:/Windows/Fonts/impact.ttf"
    for spec in selected:
        th = spec["thumb"]
        raw = rdir(spec, "thumb", "raw.png")
        src = raw if raw.exists() else rdir(spec, "panels", f"s{th['scene']}.png")
        if not src.exists():
            print("thumbs: missing", src, flush=True)
            continue
        im = Image.open(src).convert("RGB").resize((W, H), Image.LANCZOS)
        d = ImageDraw.Draw(im)
        size = 210
        while True:
            font = ImageFont.truetype(font_path, size)
            if max(d.textlength(t, font=font) for t in th["lines"]) <= W - 110 or size < 80:
                break
            size -= 6
        y = th.get("y", 120)
        for t, c in zip(th["lines"], th["colors"]):
            x = (W - d.textlength(t, font=font)) / 2
            d.text((x + 10, y + 12), t, font=font, fill="#000000", stroke_width=26, stroke_fill="#000000")
            d.text((x, y), t, font=font, fill=c, stroke_width=26, stroke_fill="#000000")
            y += int(size * 1.02)
        dest = rdir(spec, "thumb", "final.jpg")
        dest.parent.mkdir(parents=True, exist_ok=True)
        im.save(dest, quality=92)
        READY.mkdir(parents=True, exist_ok=True)
        (READY / "thumbnails").mkdir(exist_ok=True)
        shutil.copy2(dest, READY / "thumbnails" / f"{spec['slug']}.jpg")
        print("thumb:", dest, flush=True)


# ---------------------------------------------------------------- publish + QA + index
def qa_video(spec: dict) -> str:
    mp4 = rdir(spec, f"{spec['slug']}.mp4")
    pr = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                         "format=duration,size:stream=codec_type,codec_name,width,height,r_frame_rate", "-of", "json", str(mp4)],
                        capture_output=True, text=True)
    info = json.loads(pr.stdout or "{}")
    dur = float(info.get("format", {}).get("duration", 0))
    v = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), {})
    au = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), {})
    er = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(mp4), "-af", "ebur128=peak=true", "-f", "null", "-"],
                        capture_output=True, text=True)
    lines = er.stderr.splitlines()
    lufs = tp = "?"
    for k, ln in enumerate(lines):
        if "Integrated loudness:" in ln and k + 1 < len(lines):
            lufs = lines[k + 1].split("I:")[1].split("LUFS")[0].strip()
        if "True peak:" in ln and k + 1 < len(lines):
            tp = lines[k + 1].split("Peak:")[1].split("dBFS")[0].strip()
    try:
        loud_ok = -16.5 <= float(lufs) <= -11.5 and float(tp) <= -0.5
    except ValueError:
        loud_ok = False
    ok = (v.get("width") == 1080 and v.get("height") == 1920 and 22 <= dur <= 34 and au.get("codec_name") == "aac"
          and loud_ok)
    report = (f"slug={spec['slug']}\nvideo={v.get('codec_name')} {v.get('width')}x{v.get('height')} {v.get('r_frame_rate')}\n"
              f"audio={au.get('codec_name')}\nduration={dur:.2f}s\nintegrated={lufs} LUFS\ntrue_peak={tp} dBFS\nok={ok}\n")
    (rdir(spec, "qa.txt")).write_text(report, encoding="utf-8")
    return report


def stage_publish(selected: list[dict]) -> None:
    READY.mkdir(parents=True, exist_ok=True)
    (READY / "thumbnails").mkdir(exist_ok=True)
    index_rows = []
    for spec in selected:
        c = spec["copy"]
        tags = c["tags"]
        tag_str = ", ".join(tags)
        assert len(c["yt_title"]) <= 100, (spec["slug"], len(c["yt_title"]))
        assert len(tag_str) <= 500, (spec["slug"], len(tag_str))
        md = f"""# {spec['title']}

**Files:** `{spec['slug']}.mp4` · cover: `_READY_TO_UPLOAD/thumbnails/{spec['slug']}.jpg`

## YouTube Shorts
**Title** ({len(c['yt_title'])}/100 chars):
{c['yt_title']}

**Description:**
{c['yt_desc']}

{spec['tags']}

**Tags** ({len(tag_str)}/500 chars):
{tag_str}

**Pinned comment:** {c['pin']}

## Instagram Reels
**Caption:**
{c['ig']}

{c['ig_hash']}

**Pinned comment:** {c['pin']}

## Before you post
- AI-generated visuals and music. Disclose synthetic/AI content where the platform asks.
- Upload as PRIVATE first, watch once with sound, then publish (public/scheduled needs your explicit go-ahead).
- Audience: choose "made for kids" or "not made for kids" yourself.
- Music-only short (no narration, no burned captions).
"""
        dest = rdir(spec, "PUBLISH.md")
        dest.write_text(md, encoding="utf-8")
        mp4 = rdir(spec, f"{spec['slug']}.mp4")
        if have(mp4):
            target = READY / f"{spec['slug']}.mp4"
            for attempt in range(3):
                try:
                    shutil.copy2(mp4, target)
                    break
                except PermissionError:
                    if attempt == 2:
                        target = READY / f"{spec['slug']}_updated.mp4"
                        shutil.copy2(mp4, target)
                        print(f"publish: {spec['slug']}: staged copy was locked by another process; wrote {target.name} instead", flush=True)
                    else:
                        time.sleep(2)
            qa = qa_video(spec)
            print(qa.strip(), flush=True)
            row = f"| {spec['slug']} | {c['yt_title']} | {spec['hook']} |"
        else:
            row = f"| {spec['slug']} | {c['yt_title']} | (video missing) |"
        index_rows.append(row)
    idx = "# Manhwa batch r43-r52 (music only)\n\n| slug | title | cover hook |\n|---|---|---|\n" + "\n".join(index_rows) + "\n"
    (READY / "MANHWA_BATCH_INDEX.md").write_text(idx, encoding="utf-8")
    print("wrote", READY / "MANHWA_BATCH_INDEX.md", flush=True)


def stage_status() -> None:
    for spec in SPECS:
        p = sum(have(rdir(spec, "panels", f"s{i}.png")) for i in range(1, 6))
        m = bool(list(rdir(spec, "audio", "music").glob("music_*.wav"))) if rdir(spec, "audio", "music").exists() else False
        v = have(rdir(spec, f"{spec['slug']}.mp4"))
        t = have(rdir(spec, "thumb", "final.jpg"))
        print(f"{spec['slug']:24s} panels={p}/5 music={int(m)} video={int(v)} thumb={int(t)}", flush=True)


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    cmd = sys.argv[1]
    args = sys.argv[2:]
    force = "--force" in args
    if cmd == "status":
        return stage_status()
    sel = pick(args)
    if cmd == "images":
        fi = [a for a in args if ":" in a]
        return stage_images(sel, force=force, force_items=fi)
    if cmd == "music":
        return stage_music(sel, force=force)
    if cmd == "sheets":
        return stage_sheets(sel)
    if cmd == "thumbart":
        return stage_thumbart(sel, force=force)
    if cmd == "zimage":
        fi = [a for a in args if ":" in a]
        return stage_zimage(sel, force=force, force_items=fi)
    if cmd == "zthumb":
        return stage_zthumb(sel, force=force)
    if cmd == "trim":
        return stage_trim(sel)
    if cmd == "assemble":
        return stage_assemble(sel, force=force)
    if cmd == "thumbs":
        return stage_thumbs(sel)
    if cmd == "publish":
        return stage_publish(sel)
    if cmd == "all":
        stage_images(sel, force=force)
        stage_zimage(sel, force=force)
        stage_music(sel)
        stage_thumbart(sel)
        stage_zthumb(sel, force=force)
        stage_assemble(sel)
        stage_thumbs(sel)
        stage_publish(sel)
        return stage_status()
    sys.exit(f"unknown command {cmd}\n{__doc__}")


if __name__ == "__main__":
    main()
