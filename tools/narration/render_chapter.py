"""Render a narration run to one watchable MP4, with the composition the project already uses.

Panels are tall; a scale-to-fit leaves most of a 1080p frame black. This lays each panel over a
blurred, darkened copy of itself (`duplicate_blur`, the preset in engine/narration/project.py),
the same look the real renderer produces.

Reuses a previous voice/performance/timeline in the run directory when they exist, so a
composition change costs seconds instead of re-synthesising the chapter.

Usage:
    python tools/narration/render_chapter.py --project <id> --run <run_dir> [--out <mp4>] [--refresh]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

W, H, FPS = 1920, 1080, 30
SR = 24000
BLUR_BG = (
    f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
    f"gblur=sigma=42,eq=brightness=-0.24:saturation=0.85"
)
FOREGROUND = f"scale={W}:{H}:force_original_aspect_ratio=decrease"


def _load(run: Path):
    from engine.narration.artifacts import BeatSheet, PanelFacts, ScriptIR
    return (ScriptIR.model_validate_json((run / "script.json").read_text(encoding="utf-8")),
            [PanelFacts.model_validate(f) for f in json.loads((run / "panel_facts.json").read_text(encoding="utf-8"))],
            BeatSheet.model_validate_json((run / "beat_sheet.json").read_text(encoding="utf-8")))


def _chapter(project: str, run: Path, refresh: bool):
    """Perform, voice and lock the timeline, reusing what the run already has."""
    from engine.database.models import ProjectRecord
    from engine.database.session import SessionLocal
    from engine.llm.registry import llm_registry
    from engine.narration.artifacts import PerformancePlan, LockedTimeline, VoiceTake
    from engine.narration.bible.store import BibleStore
    from engine.narration.cache import ArtifactCache
    from engine.narration.inputs import load_chapter_inputs
    from engine.narration.runtime.audio import Qwen3Tts, WhisperStt
    from engine.narration.runtime.client import ProviderModelClient
    from engine.narration.runtime.roles import load_roles
    from engine.narration.runtime.scheduler import ModelScheduler, ollama_unloader
    from engine.narration.steps import perform, timeline, voice

    with SessionLocal() as db:
        inputs = load_chapter_inputs(db, project)
        workspace = Path(db.get(ProjectRecord, project).workspace_path)
    script, facts, sheet = _load(run)
    story_ids = [p.panel_id for p in inputs.panels]
    perf_f = next((run / n for n in ("performance_render.json", "performance_listen.json") if (run / n).exists()),
                  run / "performance_render.json")
    tl_f = next((run / n for n in ("timeline_render.json", "timeline_listen.json") if (run / n).exists()),
                run / "timeline_render.json")
    voice_dir = run / "voice_render"

    if not refresh and perf_f.exists() and tl_f.exists():
        return inputs, script, PerformancePlan.model_validate_json(perf_f.read_text(encoding="utf-8")), \
            LockedTimeline.model_validate_json(tl_f.read_text(encoding="utf-8"))

    bible = BibleStore().load(inputs.series_key)
    roles = load_roles()
    provider = llm_registry.get_ollama_provider()
    if not asyncio.run(provider.health_check()):
        raise SystemExit("Ollama is not reachable; pass an existing performance/timeline to reuse")
    scheduler = ModelScheduler(roles, ollama_unloader(provider.endpoint_url))

    async def plan_it():
        plan = await perform.perform(script, sheet, facts, bible, ProviderModelClient(provider, roles), scheduler,
                                     ArtifactCache(workspace / "narration" / "cache"))
        await scheduler.release()
        return plan

    plan = asyncio.run(plan_it())
    perf_f.write_text(plan.model_dump_json(indent=2), encoding="utf-8")
    takes, reasons = asyncio.run(voice.voice_lines(script, plan, bible, Qwen3Tts(), WhisperStt(), voice_dir,
                                                   "marcus_male", facts, {}))
    tl = timeline.lock_timeline(script, plan, takes, sheet, story_ids)
    tl_f.write_text(tl.model_dump_json(indent=2), encoding="utf-8")
    print(f"voiced {len(takes)} lines, mean WER {np.mean([t.wer for t in takes]):.3f} | {reasons}")
    return inputs, script, plan, tl


def _audio(tl, out: Path) -> Path:
    total = int(round(tl.duration * SR)) + SR
    master = np.zeros(total, dtype=np.float32)
    for c in tl.clips:
        data, sr = sf.read(str(c.audio_path), dtype="float32")
        if data.ndim > 1:
            data = data.mean(axis=1)
        if sr != SR:
            n = max(1, round(data.size * SR / sr))
            data = np.interp(np.linspace(0, data.size - 1, n), np.arange(data.size), data).astype(np.float32)
        at = int(round(c.start * SR))
        master[at:at + data.size] += data[: max(0, master.size - at)]
    peak = float(np.abs(master).max())
    if peak:
        master = master / peak * 0.89
    sf.write(str(out), master, SR, subtype="PCM_16")
    return out


def _video(inputs, tl, wav: Path, out: Path) -> None:
    imgs = {p.panel_id: p.image_path for p in inputs.panels}
    rows = []
    for p in tl.panels:
        img = imgs.get(p.panel_id)
        if img and Path(img).exists():
            rows += [f"file '{Path(img).as_posix()}'", f"duration {max(0.3, p.end - p.start):.3f}"]
    if not rows:
        raise SystemExit("no panel images found")
    rows.append(rows[-2])
    lst = out.with_suffix(".txt")
    lst.write_text("\n".join(rows), encoding="utf-8")
    # Split the concat stream once: one branch becomes the blurred fill, the other the sharp
    # foreground. Referencing [0:v] twice freezes the second tap on the first frame (ffmpeg
    # does not duplicate a live demuxed stream), which made the whole video show one panel.
    fc = (f"[0:v]split=2[bgsrc][fgsrc];"
          f"[bgsrc]{BLUR_BG}[bg];[fgsrc]{FOREGROUND}[fg];"
          f"[bg][fg]overlay=(W-w)/2:(H-h)/2,vignette=PI/5,format=yuv420p[v]")
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
           "-i", str(wav), "-filter_complex", fc, "-map", "[v]", "-map", "1:a",
           # delivery spec: 48 kHz stereo, -16 LUFS integrated, -1.5 dBTP
           "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "48000", "-ac", "2",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-r", str(FPS),
           "-c:a", "aac", "-b:a", "192k", "-shortest", str(out)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise SystemExit(f"ffmpeg failed: {res.stderr[-400:]}")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project", required=True)
    ap.add_argument("--run", required=True)
    ap.add_argument("--out", default="")
    ap.add_argument("--refresh", action="store_true", help="re-run perform/voice instead of reusing the run")
    args = ap.parse_args()
    run = Path(args.run)
    inputs, script, plan, tl = _chapter(args.project, run, args.refresh)
    out = Path(args.out) if args.out else run / "chapter.mp4"
    wav = run / "chapter_track.wav"
    _audio(tl, wav)
    _video(inputs, tl, wav, out)
    print(f"video: {out} ({out.stat().st_size / 1e6:.1f} MB, {tl.duration:.1f} s, {len(tl.panels)} panels)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
