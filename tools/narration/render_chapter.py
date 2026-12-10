"""Render a narration run to one watchable MP4, with the composition the project already uses.

Panels are tall; a scale-to-fit leaves most of a 1080p frame black. Each panel is composed over a
blurred copy of itself (`duplicate_blur`, the preset in engine/narration/project.py). The fill is
adaptive: a panel that is already dark is not darkened further, or the whole beat goes black.

Reuses a previous performance/voice/timeline in the run directory when they exist, so a look change
costs seconds instead of re-synthesising. `--repair` runs critique + repair first, which is what the
real compiler does (it is the step that drops decoration/advisory lines).

Usage:
    python tools/narration/render_chapter.py --project <id> --run <run_dir> [--out <mp4>] [--refresh] [--repair]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

W, H, FPS = 1920, 1080, 30
SR = 24000


def _mean_luma(path: Path) -> float:
    """Average brightness of a panel, 0-255, from a thumbnail (plenty for a look decision)."""
    from PIL import Image
    with Image.open(path) as im:
        return float(np.asarray(im.convert("L").resize((64, 64)), dtype=np.float32).mean())


def _look(mean: float) -> tuple[float, bool]:
    """How to fill behind a panel of this brightness: (eq brightness delta, vignette?).

    The default preset darkens the fill by 0.24. On a panel whose own average is 30-40 that turns
    the space around it to black (measured: 61% of a 1080p frame), so dark panels get a lifted fill
    instead and no vignette.
    """
    if mean < 55:
        return 0.22, False
    if mean < 95:
        return 0.02, False
    return -0.24, True


def _load(run: Path):
    from engine.narration.artifacts import BeatSheet, PanelFacts, ScriptIR
    return (ScriptIR.model_validate_json((run / "script.json").read_text(encoding="utf-8")),
            [PanelFacts.model_validate(f) for f in json.loads((run / "panel_facts.json").read_text(encoding="utf-8"))],
            BeatSheet.model_validate_json((run / "beat_sheet.json").read_text(encoding="utf-8")))


def _chapter(project: str, run: Path, refresh: bool, repair: bool):
    """Repair (optional), perform, voice and lock the timeline, reusing what the run already has."""
    from engine.database.models import ProjectRecord
    from engine.database.session import SessionLocal
    from engine.llm.registry import llm_registry
    from engine.narration.artifacts import PerformancePlan, LockedTimeline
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

    if not repair and not refresh and perf_f.exists() and tl_f.exists():
        return inputs, script, PerformancePlan.model_validate_json(perf_f.read_text(encoding="utf-8")), \
            LockedTimeline.model_validate_json(tl_f.read_text(encoding="utf-8"))

    bible = BibleStore().load(inputs.series_key)
    roles = load_roles()
    provider = llm_registry.get_ollama_provider()
    if not asyncio.run(provider.health_check()):
        raise SystemExit("Ollama is not reachable; pass an existing performance/timeline to reuse")
    scheduler = ModelScheduler(roles, ollama_unloader(provider.endpoint_url))
    cache = ArtifactCache(workspace / "narration" / "cache")

    def client() -> ProviderModelClient:
        return ProviderModelClient(provider, roles)

    if repair:
        from engine.narration.steps import repair as repair_step
        from engine.narration.steps.critique import judges
        from engine.narration.steps.factview import char_names, cues_of

        args = ({f.panel_id: f for f in facts}, story_ids, sheet, bible, client(), scheduler)

        async def repair_it():
            report = await judges.critique(script, *args, cache)
            fixed = await repair_step.repair_loop(script, report, *args, cache)
            await scheduler.release()
            return report, fixed

        report, fixed = asyncio.run(repair_it())
        if fixed.script.lines != script.lines:
            shutil.copyfile(run / "script.json", run / "script_prerepair.json")
            (run / "script.json").write_text(fixed.script.model_dump_json(indent=2), encoding="utf-8")
            (run / "critique.json").write_text(report.model_dump_json(indent=2), encoding="utf-8")
            print(f"repair: {len(script.lines)} -> {len(fixed.script.lines)} lines; gate {fixed.gate}")
            for reason in fixed.reasons:
                print(f"  reason: {reason}")
            script = fixed.script
            for stale in (perf_f, tl_f):  # the old plan/timeline describe the old script
                stale.unlink(missing_ok=True)
        else:
            print(f"repair: no change; gate {fixed.gate}")

    async def plan_it():
        plan = await perform.perform(script, sheet, facts, bible, client(), scheduler, cache)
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


def _composite(src: Path, mean: float, dest: Path) -> None:
    """Bake one panel, its blurred fill and its vignette into a ready 1920x1080 frame."""
    bright, vignette = _look(mean)
    bg = (f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
          f"gblur=sigma=42,eq=brightness={bright}:saturation=0.9")
    fg = f"scale={W}:{H}:force_original_aspect_ratio=decrease"
    fc = (f"[0:v]split=2[bs][fs];[bs]{bg}[bg];[fs]{fg}[fg];"
          f"[bg][fg]overlay=(W-w)/2:(H-h)/2")
    fc += ",vignette=PI/5" if vignette else ""
    fc += ",format=yuv420p"
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src),
           "-filter_complex", fc, "-frames:v", "1", str(dest)]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise SystemExit(f"compositing {src.name} failed: {res.stderr[-300:]}")


def _video(inputs, tl, wav: Path, out: Path) -> None:
    imgs = {p.panel_id: p.image_path for p in inputs.panels}
    comp_dir = out.parent / "composite"
    comp_dir.mkdir(exist_ok=True)
    rows, looks = [], []
    for i, p in enumerate(tl.panels):
        img = imgs.get(p.panel_id)
        if not img or not Path(img).exists():
            continue
        src = Path(img)
        mean = _mean_luma(src)
        dest = comp_dir / f"{i:03d}_{p.panel_id[:8]}.png"
        if not dest.exists() or dest.stat().st_mtime < src.stat().st_mtime:
            _composite(src, mean, dest)
        looks.append((round(mean), _look(mean)))
        rows += [f"file '{dest.as_posix()}'", f"duration {max(0.3, p.end - p.start):.3f}"]
    if not rows:
        raise SystemExit("no panel images found")
    rows.append(rows[-2])
    lst = out.with_suffix(".txt")
    lst.write_text("\n".join(rows), encoding="utf-8")
    print(f"panels: {len(rows) // 2} | looks (mean luma, brightness, vignette): {looks}")
    # Already-composited frames: one picture stream, no second tap to freeze.
    fc = f"scale={W}:{H},format=yuv420p[v]"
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
    ap.add_argument("--repair", action="store_true", help="run critique + repair before rendering (drops non-story lines)")
    args = ap.parse_args()
    run = Path(args.run)
    inputs, script, plan, tl = _chapter(args.project, run, args.refresh, args.repair)
    out = Path(args.out) if args.out else run / "chapter.mp4"
    wav = run / "chapter_track.wav"
    _audio(tl, wav)
    _video(inputs, tl, wav, out)
    print(f"video: {out} ({out.stat().st_size / 1e6:.1f} MB, {tl.duration:.1f} s, {len(tl.panels)} panels)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
