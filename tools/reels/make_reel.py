"""Produce the Shorts/Reels in tools/reels/specs.py with the local PanelFlow models.

  python tools/reels/make_reel.py <stage> [slug ...]      stages: tts music art clips assemble status
  Every stage is also a per-reel function (do_narration, do_music, do_pictures, do_animation, do_assembly, do_captions, do_thumbnail,
  check_spec, reel_status) that takes the reel dict and an output folder and raises ReelStageError instead of exiting: the Studio Team
  (engine/studio_team/shorts) calls those. The command line behaves as before.
  Order matters for the 16 GB GPU: tts -> music -> art -> clips (one model family at a time), assemble is CPU/ffmpeg only.

Models: Qwen3-TTS (voice clone, D:\\Tools\\Qwen3-TTS) · ACE-Step 1.5 (instrumental bed) · Qwen Image 2.1 Turbo (ArtEngine) ·
MiniMax FastH3 image-to-video (workflow fastvideo_h3_i2v). Everything is resumable: an existing file is never redone, and a missing
model fails loudly (no silent fallback to another TTS).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402
import soundfile as sf  # noqa: E402

from specs import NEGATIVE, NO_REF, REELS, STYLE  # noqa: E402

OUT = ROOT / "output" / os.environ.get("REEL_OUT_DIR", "reels")
IMG_WF = os.environ.get("REEL_IMG_WORKFLOW", "zimage_turbo")  # reels: Z-Image (one look, no stray text; owner 2026-11-17). hidream_i1_fast = richer art + text check, minimax_h3_image_edit = H3-Image
SR = 48000
W, H = 1080, 1920
QWEN_PY = Path(os.environ.get("PANELFLOW_QWEN3_TTS_PYTHON", r"D:\Tools\Qwen3-TTS\.venv\Scripts\python.exe"))
QWEN_RUNNER = Path(os.environ.get("PANELFLOW_QWEN3_TTS_RUNNER", r"D:\Tools\Qwen3-TTS\runner.py"))
VOICE_DIR = Path(os.environ["LOCALAPPDATA"]) / "PanelFlow Studio" / "voice_references"
FONT = "Impact"


class ReelStageError(RuntimeError):
    """A stage could not run (missing model, missing input). The command line turns it into an exit message."""


def _cli(fn):
    def run(reels):
        try:
            return fn(reels)
        except ReelStageError as exc:
            sys.exit(str(exc))
    return run


def load_reel(slug: str) -> dict:
    for r in REELS:
        if r["slug"] == slug:
            return r
    raise ReelStageError(f"no reel with slug {slug!r}")


def pick(slugs: list[str]) -> list[dict]:
    chosen = [r for r in REELS if not slugs or any(r["slug"].startswith(s) for s in slugs)]
    if not chosen:
        sys.exit(f"no reel matches {slugs}")
    return chosen


def ridx(reel: dict) -> int:
    return [x["slug"] for x in REELS].index(reel["slug"])


def rdir(reel: dict, *sub: str, out: Path | None = None) -> Path:
    p = Path(out or OUT) / reel["slug"]
    for s in sub:
        p = p / s
    return p


def have(p: Path) -> bool:
    return p.exists() and p.stat().st_size > 0


def probe_duration(p: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                         capture_output=True, text=True, check=True).stdout
    return float(out.strip())


# ---------------------------------------------------------------- stage 0: concept (the spec itself is data in specs.py)
def check_spec(reel: dict) -> list[str]:
    """Problems that would make a later stage fail or look wrong. An empty list means the spec is usable."""
    bad = []
    for key in ("slug", "title", "hook", "voice", "music", "bpm", "palette", "chars", "tags"):
        if not reel.get(key):
            bad.append(f"missing {key}")
    scenes = reel.get("scenes") or []
    if not scenes:
        bad.append("no scenes")
    for i, s in enumerate(scenes, 1):
        if not str(s.get("img", "")).strip():
            bad.append(f"scene {i}: empty img")
        if s.get("still"):          # an insert shot: only the picture moves (camera + sfx), no clip and no narration
            continue
        if not str(s.get("act", "")).strip():
            bad.append(f"scene {i}: empty act")
        if not str(s.get("line") or s.get("cap") or "").strip():   # `cap` = a burned caption with no voice
            bad.append(f"scene {i}: empty line")
    if reel.get("lipsync"):
        import lip_check
        bad += lip_check.spec_problems(reel)
    return bad


# ---------------------------------------------------------------- stage 1: voice (narration)
def _tts_tasks(reel: dict, out: Path) -> list[dict]:
    tasks = []
    for i, s in enumerate(reel["scenes"], 1):
        ref = VOICE_DIR / f"{s.get('voice', reel['voice'])}.wav"   # a scene may name its own speaker (a dialogue line)
        if not ref.exists():
            raise ReelStageError(f"voice reference missing: {ref}")
        target = rdir(reel, "audio", f"s{i}.wav", out=out)
        if s.get("line") and not have(target):
            tasks.append(dict(id=f"{reel['slug']}_s{i}", text=s["line"], target_path=str(target), ref_audio=str(ref), language="English"))
    return tasks


def _run_tts(tasks: list[dict], out: Path, tag: str = "") -> None:
    if not tasks:
        return print("tts: nothing to do")
    out.mkdir(parents=True, exist_ok=True)
    inp, res = out / f"_tts_in{tag}.json", out / f"_tts_out{tag}.json"
    inp.write_text(json.dumps(tasks), encoding="utf-8")
    print(f"tts: {len(tasks)} lines through Qwen3-TTS ...")
    subprocess.run([str(QWEN_PY), str(QWEN_RUNNER), "batch", "--input", str(inp), "--output", str(res)], check=True)
    bad = [x for x in json.loads(res.read_text(encoding="utf-8")) if not x.get("success")]
    if bad:
        raise ReelStageError(f"tts failures: {bad}")
    print("tts: done")


def _need_tts() -> None:
    if not QWEN_PY.exists() or not QWEN_RUNNER.exists():
        raise ReelStageError(f"Qwen3-TTS not found ({QWEN_PY} / {QWEN_RUNNER}); refusing to fall back to another voice")


def do_narration(reel: dict, out: Path | None = None) -> dict:
    out = Path(out or OUT)
    _need_tts()
    tasks = _tts_tasks(reel, out)
    _run_tts(tasks, out, tag=f"_{reel['slug']}")
    return {"files": [f"s{i}.wav" for i in range(1, len(reel["scenes"]) + 1) if have(rdir(reel, "audio", f"s{i}.wav", out=out))], "lines_made": len(tasks)}


@_cli
def stage_tts(reels):
    _need_tts()
    tasks = [t for r in reels for t in _tts_tasks(r, OUT)]
    _run_tts(tasks, OUT)


# ---------------------------------------------------------------- stage 2: music
def _music_one(prov, reel: dict, out: Path, seed_bump: int = 0) -> list[str]:
    mdir = rdir(reel, "audio", "music", out=out)
    if list(mdir.glob("music_*.wav")):
        return []
    mdir.mkdir(parents=True, exist_ok=True)
    total = float(reel.get("music_sec", 32.0))
    print(f"music: {reel['slug']} ...")
    rec = prov.generate_music_take("reels", reel["slug"], mdir, prompt=reel["music"], audio_duration=total, bpm=reel["bpm"],
                                   key_scale=reel.get("key") or ("C Major" if reel["music"].startswith("soft") else "G Major"),
                                   seed=4000 + ridx(reel) + seed_bump, use_random_seed=False)
    print(f"  -> {rec.audio_file_path} ({rec.duration_sec}s)")
    return [Path(rec.audio_file_path).name]


def _music_run(reels: list[dict], out: Path, seed_bump: int = 0) -> list[str]:
    from engine.audio.providers.ace_step import ACEStepProvider
    prov = ACEStepProvider()
    made: list[str] = []
    try:
        for r in reels:
            made += _music_one(prov, r, out, seed_bump)
    finally:  # free the GPU for ComfyUI
        if prov._daemon_process is not None:
            prov._daemon_process.terminate()
    return made


def do_music(reel: dict, out: Path | None = None, seed_bump: int = 0) -> dict:
    made = _music_run([reel], Path(out or OUT), seed_bump)
    return {"files": made or [p.name for p in rdir(reel, "audio", "music", out=out).glob("music_*.wav")], "made": len(made)}


@_cli
def stage_music(reels):
    _music_run(reels, OUT)


# ---------------------------------------------------------------- stage 3: pictures
def _engine():
    from engine.comfyui import ComfyUIClient, ComfyWorkflowRegistry
    from engine.comfyui.art import ArtEngine
    client = ComfyUIClient()
    return client, ComfyWorkflowRegistry(client), ArtEngine


def staging_clause(s: dict) -> str:
    """The Scene Director's staging rule, reused verbatim so a reel and a director scene cannot drift apart: two figures in one frame are
    turned toward each other in profile, and a blow that lands from out of frame says which edge it comes from.
    Measured on the fight reels: without the first the image model squares everyone to the lens; without the second a "hit" still comes
    back as the subject punching the viewer."""
    from engine.original.scene_prompt import BLOCKING_RULE, IMPACT_TEXT
    clause = ""
    if s.get("two_shot"):
        clause += " " + BLOCKING_RULE
    if s.get("impact_from"):
        clause += " " + IMPACT_TEXT[s["impact_from"]] + "."
    return clause


def still_prompt(r: dict, s: dict) -> str:
    return f"{r.get('style', STYLE)}. {r['palette']}. Characters: {s.get('chars') or r['chars']}. Scene: {s['img']}.{staging_clause(s)}"


def anatomy_draw(engine, img_wf: str | None = None, **kw):
    """Draw one picture; with REEL_ANATOMY_CHECK=1 through the anatomy review (redraw on confirmed defects, lessons learned), otherwise exactly as before.
    Never asks the engine to auto-repair: an inpainted patch is not publishable without the owner's look."""
    from engine.original.anatomy.draw import draw_picture
    wf = img_wf or IMG_WF
    if os.environ.get("REEL_ANATOMY_CHECK") != "1":
        if wf == "hidream_i1_fast" and os.environ.get("REEL_TEXT_CHECK", "1") != "0":  # HiDream prints stray headlines: judge each picture, redraw while text is found
            from engine.comfyui.edit_prompt import release_local_model
            from engine.llm.registry import llm_registry
            from engine.original.anatomy.text_check import free_comfyui
            from engine.original.judges import OllamaJudge
            global _TEXT_JUDGE
            if _TEXT_JUDGE is None:
                _TEXT_JUDGE = OllamaJudge(llm_registry.get_ollama_provider())
            return draw_picture(engine, **kw, check_text=True, text_judge=_TEXT_JUDGE, between=release_local_model, before_judge=free_comfyui,
                                text_fallback=os.environ.get("REEL_TEXT_FALLBACK", "zimage_turbo") or None)  # Z-Image from the 3rd attempt on (set REEL_TEXT_FALLBACK= to keep HiDream only)
        return draw_picture(engine, **kw)
    global _ANATOMY
    if _ANATOMY is None:
        from engine.comfyui.edit_prompt import release_local_model
        from engine.config.settings import settings
        from engine.creative.mistakes import MistakeLedger
        from engine.llm.registry import llm_registry
        from engine.original.anatomy.lessons import seed_known_rules
        from engine.original.anatomy.store import checks_path
        from engine.original.judges import default_judges
        ledger = MistakeLedger(file_path=settings.app_data_dir / "config" / "anatomy_lessons.json")
        seed_known_rules(ledger, wf)
        _ANATOMY = dict(check=True, judges=default_judges(llm_registry.get_ollama_provider()), ledger=ledger, record_path=checks_path(), between=release_local_model)
    return draw_picture(engine, **kw, **_ANATOMY)


_ANATOMY = None
_TEXT_JUDGE = None


def _pictures_one(engine, r: dict, out: Path, img_wf: str, seed_bump: int = 0, redraw: bool = False) -> list[str]:
    made = []
    anchor = rdir(r, "panels", "s1.png", out=out)
    for i, s in enumerate(r["scenes"], 1):
        target = rdir(r, "panels", f"s{i}.png", out=out)
        if (have(target) and not redraw) or s.get("reuse"):  # reuse = replay of another scene's picture; redraw = a retry with changed settings redoes all
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        t0 = time.monotonic()
        takes_ref = engine.accepts_reference(img_wf)
        ref = anchor if takes_ref and i > 1 and have(anchor) and i not in NO_REF.get(r['slug'], ()) else None
        png, report = anatomy_draw(engine, img_wf, prompt=still_prompt(r, s), negative_prompt=NEGATIVE, width=768, height=1344,
                                   seed=1000 + 10 * ridx(r) + i + seed_bump, prefix=f"reels/{r['slug']}_s{i}", workflow_id=img_wf, reference_image=ref)
        target.write_bytes(png)
        if report:  # REEL_ANATOMY_CHECK=1: what the anatomy review found, beside the picture
            target.with_suffix(".anatomy.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
        print(f"art {r['slug']} s{i}: {time.monotonic() - t0:.0f}s" + (f" [anatomy {report['status']}, {report['attempts']} drawn, confirmed {report['confirmed']}]" if report else ""))
        made.append(target.name)
    return made


def do_pictures(reel: dict, out: Path | None = None, img_wf: str | None = None, seed_bump: int = 0, redraw: bool = False) -> dict:
    out, wf = Path(out or OUT), img_wf or IMG_WF
    client, reg, ArtEngine = _engine()
    made = _pictures_one(ArtEngine(client, reg), reel, out, wf, seed_bump, redraw)
    return {"files": [f"s{i}.png" for i in range(1, len(reel["scenes"]) + 1) if have(rdir(reel, "panels", f"s{i}.png", out=out))], "made": len(made), "workflow": wf}


@_cli
def stage_art(reels):
    client, reg, ArtEngine = _engine()
    engine = ArtEngine(client, reg)
    for r in reels:
        _pictures_one(engine, r, OUT, IMG_WF)


# ---------------------------------------------------------------- stage 4: H3 clips
LORA4 = "minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors"
CLIP_W, CLIP_H = int(os.environ.get("REEL_CLIP_W", "480")), int(os.environ.get("REEL_CLIP_H", "832"))


def listening_clause(r: dict, s: dict) -> str:
    """For a shot whose line is spoken by someone NOT drawn in it (phone voice, narrator) the drawn character must not talk: the silent clip model otherwise
    invents mouth motion that reads as him speaking the other voice's words (tools/reels/lip_check.py rule)."""
    import lip_check
    if s.get("line") and lip_check.speaker_mode(s, r) == "closed":
        return " He is listening and not speaking: his lips stay gently closed for the whole shot, no talking, no open mouth."
    return ""


def turbo_prompt(r: dict, s: dict) -> str:
    return (f"{s.get('chars') or r['chars']}. {s['act']}.{listening_clause(r, s)} The camera is a static shot, fixed on a tripod. Only the action of this moment moves; "
            + r.get("clip_style", "everything else stays exactly as drawn in the same flat hand-drawn doodle cartoon style, no new objects appear.")
            + staging_clause(s))


def turbo_clip(panel: Path, prompt: str, seed: int, tag: str) -> bytes:
    """5 s clip with the 4-step H3 turbo LoRA (the owner's faster path, same graph ChronoFlow uses): the picture is the first frame."""
    import asyncio
    import shutil
    from engine.chronoflow.pipeline import COMFY_INPUT_DIR, ChronoFlowPipeline
    pipe = ChronoFlowPipeline()
    name = f"reel_{tag}.png"
    shutil.copy2(panel, COMFY_INPUT_DIR / name)
    graph = pipe.build_h3_prompt(prompt=prompt, width=CLIP_W, height=CLIP_H, length=124, steps=4, lora_name=LORA4, workflow_mode="sliding_window",
                                 first_frame_filename=name, seed=seed, fast_h3=False)
    return Path(asyncio.run(pipe.execute_prompt(graph))).read_bytes()


def _clip_setup(mode: str) -> dict:
    """Release Ollama; for fast8 also load the H3 workflow once."""
    from engine.original.animate import release_ollama
    release_ollama()
    if mode != "fast8":
        return {}
    from engine.comfyui.art import _patch_workflow
    from engine.comfyui.service import _history_videos
    client, reg, ArtEngine = _engine()
    wf_id = "fastvideo_h3_i2v"
    pre = reg.preflight(wf_id)
    if not pre.get("ready"):
        raise ReelStageError(f"H3 preflight failed: {pre}")
    workflow, _ = reg.load(wf_id)
    return dict(client=client, workflow=workflow, slots=reg.metadata(wf_id)["patch_slots"], engine=ArtEngine(client, reg),
                patch=_patch_workflow, videos=_history_videos)


def _clips_one(r: dict, out: Path, mode: str, setup: dict, seed_bump: int = 0, redraw: bool = False) -> list[str]:
    made = []
    for i, s in enumerate(r["scenes"], 1):
        clip, panel = rdir(r, "clips", f"s{i}.mp4", out=out), rdir(r, "panels", f"s{i}.png", out=out)
        if r.get("lipsync") and not s.get("still") and __import__("lip_check").speaker_mode(s, r) == "speak":
            continue   # a lip-sync reel draws its speaking shots from their voice: tools/reels/lipsync.py
        if (have(clip) and not redraw) or s.get("still") or s.get("reuse"):  # "still" = an insert shot that is only a picture with camera moves (tools/reels/cine.py)
            continue
        if not have(panel):
            raise ReelStageError(f"{panel} missing: run the art stage first")
        clip.parent.mkdir(parents=True, exist_ok=True)
        seed = 2000 + 10 * ridx(r) + i + seed_bump + int(os.environ.get("REEL_SEED_BUMP", "0"))
        t0 = time.monotonic()
        if mode == "fast8":
            prompt = ("For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.\n"
                      f"integrated_multimodal_description: [Shot 1] {s.get('chars') or r['chars']}. {s['act']}.{listening_clause(r, s)} The camera is a Static Shot, fixed on a tripod. "
                      "Only the action of this moment moves; " + r.get("clip_style", "everything else stays exactly as drawn in the same flat hand-drawn doodle cartoon style.") + "\n\n"
                      "overall_soundscape: quiet light room tone, no dialogue.\n\nnon_diegetic_music: none.")
            patched = setup["patch"](setup["workflow"], setup["slots"], prompt, negative_prompt="", width=480, height=832, seed=seed,
                                     prefix=f"reels/{r['slug']}_clip{i}", reference_image=setup["client"].upload_image(panel), duration=5.0)
            raw, _, _ = setup["engine"].run(patched, timeout=900.0, collect=setup["videos"])
        else:
            raw = turbo_clip(panel, turbo_prompt(r, s), seed, f"{out.name}_{r['slug']}_s{i}")  # out.name keeps two renders of one reel from sharing an input file name in ComfyUI
        clip.write_bytes(raw)
        print(f"clip {r['slug']} s{i} ({mode}): {time.monotonic() - t0:.0f}s ({len(raw) // 1024} KB)", flush=True)
        made.append(clip.name)
    return made


def do_animation(reel: dict, out: Path | None = None, mode: str | None = None, seed_bump: int = 0, redraw: bool = False) -> dict:
    """mode: turbo4 (default, ~2 min per clip) or fast8 (FastH3 8-step, ~3-5 min); REEL_CLIP_MODE sets the default."""
    out, mode = Path(out or OUT), mode or os.environ.get("REEL_CLIP_MODE", "turbo4")
    made = _clips_one(reel, out, mode, _clip_setup(mode), seed_bump, redraw)
    return {"files": [f"s{i}.mp4" for i in range(1, len(reel["scenes"]) + 1) if have(rdir(reel, "clips", f"s{i}.mp4", out=out))], "made": len(made), "mode": mode}


@_cli
def stage_clips(reels):
    """REEL_CLIP_MODE=turbo4 (default, ~2 min per clip) or fast8 (FastH3 8-step, ~3-5 min)."""
    mode = os.environ.get("REEL_CLIP_MODE", "turbo4")
    setup = _clip_setup(mode)
    for r in reels:
        _clips_one(r, OUT, mode, setup)


# ---------------------------------------------------------------- stage 5: assemble (video + mix), captions, thumbnail
def ass_time(t: float) -> str:
    cs = round(t * 100)
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def chunks(line: str, n: int = 3) -> list[str]:
    words = line.split()
    out, i = [], 0
    while i < len(words):
        take = n if len(words) - i != n + 1 else n + 1  # avoid a one-word orphan
        out.append(" ".join(words[i:i + take]))
        i += take
    return out


def build_ass(r: dict, starts: list[float], voice_dur: list[float]) -> str:
    head = ("[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n\n[V4+ Styles]\n"
            "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\n"
            f"Style: Cap,{FONT},92,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,0,0,0,0,100,100,1,0,1,8,2,2,60,60,430,1\n"
            f"Style: Hook,{FONT},118,&H0000E5FF,&H0000E5FF,&H00000000,&H80000000,0,0,0,0,100,100,1,0,1,9,3,8,60,60,230,1\n"
            f"Style: End,{FONT},104,&H0000E5FF,&H0000E5FF,&H00000000,&H80000000,-1,0,0,0,100,100,1,0,1,10,4,5,90,90,0,1\n\n"
            "[Events]\nFormat: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n")
    ev = [f"Dialogue: 1,{ass_time(0.0)},{ass_time(2.6)},Hook,,0,0,0,,{r['hook'].upper()}"]
    for s, t0, a in zip(r["scenes"], starts, voice_dur):
        if s.get("endcard"):  # one big centred line over the freeze-frame
            end = t0 + max(a, float(r.get("end_card_sec", 2.0)))
            ev.append(f"Dialogue: 0,{ass_time(t0 + 0.1)},{ass_time(end - 0.05)},End,,0,0,0,,{s['line'].upper()}")
            continue
        parts = chunks(s["line"].upper().replace(".", "").replace(",", ""))
        weights = [max(1, len(p)) for p in parts]
        span, t = max(a, 0.8), t0 + 0.12
        for p, w in zip(parts, weights):
            d = span * w / sum(weights)
            ev.append(f"Dialogue: 0,{ass_time(t)},{ass_time(t + d)},Cap,,0,0,0,,{p}")
            t += d
    return head + "\n".join(ev) + "\n"


def read_mono(p: Path) -> np.ndarray:
    d, sr = sf.read(str(p), dtype="float32")
    if d.ndim > 1:
        d = d.mean(axis=1)
    if sr != SR:
        d = np.interp(np.linspace(0, d.size - 1, round(d.size * SR / sr)), np.arange(d.size), d).astype(np.float32)
    return d


def sync_info(d: Path, i: int) -> dict | None:
    """audio/sN.sync.json: written by tools/reels/lipsync.py for a shot whose clip was generated FROM its voice (the wav is already padded to the clip: lead
    silence + line + tail, same length as the clip), so the assembly lays it at the shot start with no extra offset and no extra hold."""
    p = d / "audio" / f"s{i}.sync.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def compute_timing(reel: dict, out: Path | None = None) -> dict:
    """Scene starts and voice lengths exactly as the assembly lays them out (from the narration files)."""
    d, starts, durs, t = rdir(reel, out=out), [], [], 0.0
    floor, hold = float(reel.get("min_scene", 3.4)), float(reel.get("hold", 0.4))
    for i in range(1, len(reel["scenes"]) + 1):
        a = read_mono(d / "audio" / f"s{i}.wav").size / SR
        starts.append(t)
        durs.append(a)
        t += max(float(reel["scenes"][i - 1].get("min_scene", floor)), a if sync_info(d, i) else a + hold)
    return {"starts": starts, "voice_dur": durs, "total": t}


def do_assembly(reel: dict, out: Path | None = None, force: bool = False) -> dict:
    """Segments, voice + ducked music mix (mix.wav), joined silent video (video_nocap.mp4) and timing.json. Captions come next (do_captions)."""
    r, d = reel, rdir(reel, out=out)
    final = d / f"{r['slug']}.mp4"
    if (have(final) and not force) or r.get("cine"):  # cinematic reels are assembled by tools/reels/cine.py
        return {"skipped": "final video already exists" if have(final) else "cinematic reel (tools/reels/cine.py)", "files": []}
    n = len(r["scenes"])
    missing = [p for i in range(1, n + 1) for p in (d / "clips" / f"s{i}.mp4", d / "audio" / f"s{i}.wav") if not have(p)]
    if missing:
        raise ReelStageError(f"assemble {r['slug']}: missing {len(missing)} files (e.g. {missing[0].name})")
    voice_parts, starts, durs, seg_files, t = [], [], [], [], 0.0
    floor, hold = float(r.get("min_scene", 3.4)), float(r.get("hold", 0.4))
    for i in range(1, n + 1):
        v = read_mono(d / "audio" / f"s{i}.wav")
        a = v.size / SR
        sync = sync_info(d, i)
        dur = max(float(r["scenes"][i - 1].get("min_scene", floor)), a if sync else a + hold)
        clip = d / "clips" / f"s{i}.mp4"
        cdur = probe_duration(clip)
        seg = d / "seg" / f"s{i}.mp4"
        seg.parent.mkdir(exist_ok=True)
        vf = f"scale={W}:{H}:flags=lanczos,unsharp=5:5:0.6,fps=30,setsar=1"
        if dur > cdur:  # hold the last frame rather than loop a jump
            vf += f",tpad=stop_mode=clone:stop_duration={dur - cdur + 0.1:.2f}"
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(clip), "-vf", vf, "-t", f"{dur:.3f}", "-an",
                        "-c:v", "libx264", "-crf", "16", "-preset", "fast", "-pix_fmt", "yuv420p", str(seg)], check=True)
        pad = np.zeros(round(dur * SR), dtype=np.float32)
        off = 0 if sync else round(0.12 * SR)      # a synced shot's wav already carries its lead silence
        pad[off:off + v.size] = v[:pad.size - off]
        voice_parts.append(pad)
        starts.append(t)
        durs.append(a)
        seg_files.append(seg)
        t += dur
    voice = np.concatenate(voice_parts)
    music_files = sorted((d / "audio" / "music").glob("music_*.wav"))
    music = np.zeros_like(voice)
    if music_files:
        m = read_mono(music_files[-1])
        m = np.pad(m, (0, max(0, voice.size - m.size)))[:voice.size]
        env = np.convolve(np.abs(voice), np.ones(SR // 5) / (SR // 5), mode="same")
        duck = np.clip(env / 0.03, 0, 1)
        gain = 0.33 - 0.21 * np.convolve(duck, np.ones(SR // 4) / (SR // 4), mode="same")
        fade = np.minimum(1.0, np.linspace(1, 0, voice.size) * (voice.size / SR) / 1.5)
        music = m * gain * fade
    mix = np.clip(voice * 0.95 + music, -1, 1)
    sf.write(str(d / "mix.wav"), mix, SR, subtype="PCM_16")
    sf.write(str(d / "stem_voice.wav"), voice * 0.95, SR, subtype="PCM_16")  # stems, so a sound-design pass can re-mix
    sf.write(str(d / "stem_music.wav"), music, SR, subtype="PCM_16")
    (d / "timing.json").write_text(json.dumps({"starts": starts, "voice_dur": durs, "total": t, "has_music": bool(music_files)}), encoding="utf-8")
    (d / "concat.txt").write_text("\n".join(f"file 'seg/{p.name}'" for p in seg_files), encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", "concat.txt", "-c", "copy", "video_nocap.mp4"], cwd=d, check=True)
    return {"files": ["mix.wav", "video_nocap.mp4", "timing.json"], "seconds": round(t, 2), "has_music": bool(music_files)}


def do_captions(reel: dict, out: Path | None = None, force: bool = False) -> dict:
    """captions.ass, the burn-in render with loudness normalisation, and PUBLISH.md. Needs do_assembly first."""
    r, d = reel, rdir(reel, out=out)
    final = d / f"{r['slug']}.mp4"
    if (have(final) and not force) or r.get("cine"):
        return {"skipped": "final video already exists" if have(final) else "cinematic reel", "files": []}
    if not have(d / "video_nocap.mp4") or not have(d / "mix.wav") or not have(d / "timing.json"):
        raise ReelStageError(f"captions {r['slug']}: run the assembly first (video_nocap.mp4 / mix.wav / timing.json missing)")
    timing = json.loads((d / "timing.json").read_text(encoding="utf-8"))
    (d / "captions.ass").write_text(build_ass(r, timing["starts"], timing["voice_dur"]), encoding="utf-8")
    mix = d / "mix_sfx.wav" if have(d / "mix_sfx.wav") else d / "mix.wav"  # tools/reels/sfx.py writes the designed mix
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", "video_nocap.mp4", "-i", str(mix.name),
                    "-vf", "subtitles=captions.ass",
                    "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", final.name], cwd=d, check=True)
    (d / "PUBLISH.md").write_text(
        f"# {r['title']}\n\n**Hook (first 2 s):** {r['hook']}\n\n**Title:** {r['title']} #shorts\n\n**Description:**\n"
        f"{r['scenes'][-1]['line']}\n\n{r['tags']}\n\n_AI-generated visuals and voice: tick the altered/synthetic content disclosure on upload._\n",
        encoding="utf-8")
    return {"files": ["captions.ass", final.name, "PUBLISH.md"], "seconds": round(probe_duration(final), 2)}


def do_thumbnail(reel: dict, out: Path | None = None) -> dict:
    """The cover is hand-planned per reel in tools/reels/thumbs.py (THUMBS): without an entry nothing is made and we say so."""
    import thumbs
    d = rdir(reel, "thumb", out=out)
    have_thumbs = sorted(p.name for p in d.glob("thumb_*.jpg")) if d.exists() else []
    if have_thumbs:
        return {"files": have_thumbs}
    if reel["slug"] not in thumbs.THUMBS or Path(out or OUT) != OUT:
        return {"skipped": "no THUMBS entry for this reel (or a non-default output folder): make the cover by hand", "files": []}
    thumbs.stage_art([reel["slug"]])
    thumbs.stage_compose([reel["slug"]])
    return {"files": sorted(p.name for p in d.glob("thumb_*.jpg"))}


def reel_status(reel: dict, out: Path | None = None) -> dict:
    n = len(reel["scenes"])
    c = lambda sub, ext: sum(have(rdir(reel, sub, f"s{i}.{ext}", out=out)) for i in range(1, n + 1))
    return {"slug": reel["slug"], "scenes": n, "voice": c("audio", "wav"), "music": len(list(rdir(reel, "audio", "music", out=out).glob("music_*.wav"))),
            "art": c("panels", "png"), "clips": c("clips", "mp4"), "final": have(rdir(reel, f"{reel['slug']}.mp4", out=out))}


@_cli
def stage_assemble(reels):
    for r in reels:
        try:
            if not have(rdir(r, f"{r['slug']}.mp4")) and not r.get("cine"):
                do_assembly(r)
                do_captions(r)
                print(f"assemble {r['slug']}: {rdir(r, r['slug'] + '.mp4')} ({probe_duration(rdir(r, r['slug'] + '.mp4')):.1f}s)")
        except ReelStageError as exc:
            print(f"{exc}; skipped")


def stage_status(reels):
    for r in reels:
        s = reel_status(r)
        n = s["scenes"]
        print(f"{r['slug']:20s} voice {s['voice']}/{n}  music {s['music']}/1  art {s['art']}/{n}  clips {s['clips']}/{n}  final {'YES' if s['final'] else '-'}")


STAGES = dict(tts=stage_tts, music=stage_music, art=stage_art, clips=stage_clips, assemble=stage_assemble, status=stage_status)

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in STAGES:
        sys.exit(__doc__)
    STAGES[sys.argv[1]](pick(sys.argv[2:]))
