"""Agent-driven manga chapter review videos (agent mode only).

When an AI coding agent drives a review, the agent itself reviews the page
images and writes the evidence + script — no local LLM round-trip for
understanding, writing, or fact-checking (that is what makes it fast).
The headless PanelFlow app pipeline is unchanged and still uses local models.

Stages:
  check   Deterministic fact-check of agent_script.json against
          agent_analysis.jsonl (Layer-1 lexical rules reused from
          engine.anime.review.factcheck: invented names, kinship words,
          numbers not in evidence; verdict segment exempt from numbers).
  build   Voice + render. Voice is Qwen3-TTS with a UNIQUE reference voice
          chosen per video (--voice is required): stock TTS voices such as
          Kokoro's am_michael are identical across thousands of faceless
          channels and risk YouTube reused-content demonetization.
          Tall panel crops scroll vertically (full-width pan top-to-bottom)
          so a huge panel is shown properly instead of shrinking to fit.

Workspace layout (all inside the given dir):
  pages/page_NN.webp, strip.png, panel_bands.json, crop_plan.json,
  agent_analysis.jsonl, agent_script.json, source.json (optional)
Outputs: <Title>_Review_1080p.mp4, review.srt, thumbnail.jpg,
         youtube_package.json, timeline.json, voice/, render_segments/
"""
from __future__ import annotations

import argparse
import json
import math
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engine.anime.review.factcheck import lexical_issues
from engine.anime.review.render import DEFAULT_MUSIC, caption_chunks, srt_text, video_encoder, CPU_ENCODER, W, H
from engine.narration.runtime import audio as rt
from engine.narration.runtime import voices as voice_refs

FPS = 30.0
SCROLL_MIN_H = 700      # crop taller than this scrolls instead of pillarboxing
COVER_MAX_H = 500       # crop at/below this cover-crops (near 16:9 already)
MUSIC_DB = -24.0


def load_evidence(ws: Path) -> tuple[str, str]:
    rows = [json.loads(l) for l in (ws / "agent_analysis.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    evidence = "\n".join(" ".join(r.get("panels", [])) + " " + " ".join(r.get("texts", [])) for r in rows)
    dialogue = "\n".join(" ".join(r.get("texts", [])) for r in rows)
    return evidence, dialogue


def cmd_check(ws: Path) -> int:
    evidence, dialogue = load_evidence(ws)
    script = json.loads((ws / "agent_script.json").read_text(encoding="utf-8"))
    segs = script["segments"]
    failed = 0
    for i, s in enumerate(segs):
        is_verdict = i == len(segs) - 1
        issues = lexical_issues(s["text"], evidence, dialogue, check_numbers=not is_verdict)
        words = len(s["text"].split())
        flag = "WARN" if not (20 <= words <= 60) else "ok"
        if issues:
            failed += 1
            print(f"FAIL {s['id']}: {issues}")
        else:
            print(f"{flag}  {s['id']}: {words} words")
    print("FACTCHECK", "FAILED" if failed else "CLEAN", f"({failed} segment(s))")
    return 1 if failed else 0


def build_crops(ws: Path) -> list[dict]:
    from PIL import Image
    bands = json.loads((ws / "panel_bands.json").read_text(encoding="utf-8"))
    offsets = {p["page"]: p["y0"] for p in bands["pages"]}
    strip = Image.open(ws / "strip.png")
    plan = json.loads((ws / "crop_plan.json").read_text(encoding="utf-8"))
    out_dir = ws / "crops"
    out_dir.mkdir(exist_ok=True)
    for c in plan:
        top = offsets[c["page"]] + c["local_y0"]
        crop = strip.crop((0, top, strip.width, offsets[c["page"]] + c["local_y1"]))
        crop.save(out_dir / f"{c['id']}.png")
        c["h"] = crop.height
    return plan


def synth_batch_qwen(texts: list[str], voice: str) -> list:
    # Direct runner batch with a per-segment max_new_tokens cap. Without a
    # cap, a sampled run that misses EOS generates to the library maximum
    # (observed >900s hangs on 2026-12-15; a 19-word test line took 29s when
    # EOS fired normally). The cap bounds every segment; normal segments
    # stop at EOS well below it. No silent fallback to another engine.
    import tempfile
    import numpy as np
    import soundfile as sf
    tts = rt.Qwen3Tts()
    ref = tts._reference(voice)
    print(f"voice: {voice} -> {ref}")
    sampler = rt.sampler_for("neutral")
    audios = []
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        tasks = []
        for i, text in enumerate(texts):
            tasks.append({
                "id": str(i), "text": text, "target_path": str(work / f"{i}.wav"),
                "language": "English", "ref_audio": str(ref),
                **sampler,
                "max_new_tokens": max(384, len(text.split()) * 24),
            })
        inp, outp = work / "in.json", work / "out.json"
        inp.write_text(json.dumps(tasks, ensure_ascii=False), encoding="utf-8")
        res = subprocess.run([str(tts.python_exe), str(tts.runner_script), "batch",
                              "--input", str(inp), "--output", str(outp)],
                             capture_output=True, text=True, timeout=1200)
        if res.returncode != 0 or not outp.exists():
            raise RuntimeError(f"Qwen3-TTS batch failed: {(res.stderr or res.stdout or '').strip()[-600:]}")
        by_id = {str(r.get("id")): r for r in json.loads(outp.read_text(encoding="utf-8"))}
        for i in range(len(texts)):
            r = by_id.get(str(i), {})
            p = Path(str(r.get("audio_path", "")))
            if not r.get("success") or not p.exists():
                raise RuntimeError(f"Qwen3-TTS batch segment {i} failed: {r}")
            data, sr = sf.read(str(p), dtype="float32")
            if len(data.shape) > 1:
                data = data[:, 0]
            if sr != rt.SR:
                n = max(1, round(data.size * rt.SR / sr))
                data = np.interp(np.linspace(0, data.size - 1, n), np.arange(data.size), data).astype(np.float32)
            audios.append(data)
            print(f"synth {i+1}/{len(texts)} ok ({len(data)/rt.SR:.1f}s)", flush=True)

    # Duration sanity: a take that missed EOS loops to the token cap and is
    # far longer than the words justify (observed 30.6s for 19 words).
    # Re-synth those segments (calmer sampler, then resample) and keep the
    # take whose duration is closest to ~2.4 words/sec.
    for i, text in enumerate(texts):
        expected = len(text.split()) / 2.4
        dur = len(audios[i]) / rt.SR
        if expected * 0.55 <= dur <= expected * 1.6:
            continue
        print(f"retry segment {i+1}: {dur:.1f}s for {len(text.split())} words (expected ~{expected:.1f}s)", flush=True)
        best, best_err = audios[i], abs(dur - expected)
        for emotion in ("calm", "neutral"):
            cand = tts.synth(text, voice, 1.0, emotion)
            cdur = len(cand) / rt.SR
            print(f"  retry({emotion}): {cdur:.1f}s", flush=True)
            if abs(cdur - expected) < best_err:
                best, best_err = cand, abs(cdur - expected)
            if expected * 0.55 <= cdur <= expected * 1.6:
                best = cand
                break
        audios[i] = best
    return audios


def write_segment_wav(audio, out: Path) -> float:
    import numpy as np
    audio, _, _ = rt.normalize_silence(audio)
    audio = np.concatenate([audio, np.zeros(int(0.25 * rt.SR), dtype=np.float32)])
    frame = rt.SR / FPS
    n = math.ceil(len(audio) / frame - 1e-9) * frame
    audio = np.concatenate([audio, np.zeros(int(round(n)) - len(audio), dtype=np.float32)])
    rt.write_wav_atomic(out, audio)
    import wave
    with wave.open(str(out), "rb") as w:
        return w.getnframes() / w.getframerate()


def run_ffmpeg(cmd: list[str], cwd: Path) -> None:
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {r.stderr[-800:]}")


def segment_filter(crop_h: int, n_frames: int) -> str:
    step = 0.05 / max(n_frames, 1)
    zoom = (f"scale={W*2}:{H*2},zoompan=z='min(1+on*{step:.8f},1.05)'"
            f":x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={W}x{H}:fps={int(FPS)}")
    if crop_h > SCROLL_MIN_H:
        scaled_h = round(crop_h * W / 800)
        max_y = scaled_h - H
        if max_y > 0:
            # Tall panel: full-width vertical scroll, top -> bottom, over the segment.
            # Plain linear expression (ffmpeg eval: nested min/max with commas
            # breaks filter-arg parsing; -frames:v bounds 'on' exactly).
            denom = max(n_frames - 1, 1)
            return (f"scale={W}:{scaled_h},"
                    f"crop={W}:{H}:0:'{max_y}*n/{denom}'")
    if crop_h <= COVER_MAX_H:
        return f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},{zoom}"
    return (f"[0:v]split[a][b];[a]scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},boxblur=20:5[bg];"
            f"[b]scale=-1:{H}[fg];[bg][fg]overlay=(W-w)/2:0,{zoom}")


def cmd_build(ws: Path, voice: str) -> int:
    ws = ws.resolve()
    if voice not in voice_refs.available():
        raise SystemExit(f"voice '{voice}' not in {sorted(voice_refs.available())} — pick the unique voice for THIS video")
    script = json.loads((ws / "agent_script.json").read_text(encoding="utf-8"))
    segs = script["segments"]
    texts = {s["id"]: s["text"] for s in segs}
    plan = build_crops(ws)
    crop_h = {c["id"]: c["h"] for c in plan}

    voice_dir = ws / "voice"
    voice_dir.mkdir(exist_ok=True)
    # Reuse already-synthesized segment WAVs whose duration matches the text
    # (render tweaks should not force a full re-voice).
    import wave as _wave
    def _wav_sec(p: Path) -> float:
        with _wave.open(str(p), "rb") as w:
            return w.getnframes() / w.getframerate()
    reuse: dict[str, float] = {}
    for s in segs:
        p = voice_dir / f"{s['id']}.wav"
        if p.exists():
            expected = len(s["text"].split()) / 2.4
            d = _wav_sec(p)
            if expected * 0.55 <= d <= expected * 1.6:
                reuse[s["id"]] = d
    todo = [s for s in segs if s["id"] not in reuse]
    fresh: dict[str, object] = {}
    if todo:
        for s, audio in zip(todo, synth_batch_qwen([s["text"] for s in todo], voice)):
            fresh[s["id"]] = audio
    entries, t = [], 0.0
    for s in segs:
        p = voice_dir / f"{s['id']}.wav"
        if s["id"] in reuse:
            d = reuse[s["id"]]
            print("reused voice", s["id"], round(d, 2), "s", flush=True)
        else:
            d = write_segment_wav(fresh[s["id"]], p)
            print("voiced", s["id"], round(d, 2), "s", flush=True)
        entries.append({"id": s["id"], "audio_path": str(p), "audio_sec": round(d, 4), "timeline_start": round(t, 4)})
        t += d
    total = t
    (ws / "timeline.json").write_text(json.dumps(
        {"fps": FPS, "total_sec": round(total, 4), "voice": voice, "voice_engine": "Qwen3-TTS", "entries": entries}, indent=2), encoding="utf-8")

    seg_dir = ws / "render_segments"
    seg_dir.mkdir(exist_ok=True)
    parts = []
    for e in entries:
        sid = e["id"]
        n_frames = round(e["audio_sec"] * FPS)
        (ws / "tmp_seg.srt").write_text(
            srt_text(caption_chunks(texts[sid], max(e["audio_sec"] - 0.25, 0.5))), encoding="utf-8")
        vf = segment_filter(crop_h[sid], n_frames)
        if vf.startswith("[0:v]"):
            chain = vf + ",subtitles=tmp_seg.srt:force_style='FontName=Arial,FontSize=22,Bold=1,Outline=2,Shadow=1,MarginV=48',format=yuv420p[vv]"
        else:
            chain = (f"[0:v]{vf},subtitles=tmp_seg.srt:force_style='FontName=Arial,FontSize=22,Bold=1,Outline=2,Shadow=1,MarginV=48',format=yuv420p[vv]")
        out = seg_dir / f"{sid}.mp4"
        cmd_in = ["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", str(int(FPS)),
                  "-i", str(ws / "crops" / f"{sid}.png"), "-i", e["audio_path"]]
        tail = ["-filter_complex", chain, "-map", "[vv]", "-map", "1:a", "-frames:v", str(n_frames),
                "-t", f"{e['audio_sec']}", "-r", str(int(FPS)), "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", str(out)]
        try:
            run_ffmpeg(cmd_in + tail[:4] + video_encoder() + tail[4:], ws)
        except RuntimeError:
            if video_encoder() == CPU_ENCODER:
                raise
            run_ffmpeg(cmd_in + tail[:4] + CPU_ENCODER + tail[4:], ws)
        parts.append(out)
        mode = "scroll" if crop_h[sid] > SCROLL_MIN_H else ("cover" if crop_h[sid] <= COVER_MAX_H else "pillarbox")
        print("rendered", sid, mode, crop_h[sid], n_frames, "frames", flush=True)

    (ws / "review.srt").write_text(srt_text(
        [c for e in entries for c in [(a + e["timeline_start"], b + e["timeline_start"], tx)
                                       for a, b, tx in caption_chunks(texts[e["id"]], max(e["audio_sec"] - 0.25, 0.5))]]), encoding="utf-8")
    (ws / "concat.txt").write_text("".join(f"file '{p.relative_to(ws).as_posix()}'\n" for p in parts), encoding="utf-8")
    mixed = ws / "_mixed.mp4"
    run_ffmpeg(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", "concat.txt",
                "-stream_loop", "-1", "-i", str(DEFAULT_MUSIC),
                "-filter_complex", f"[1:a]volume={MUSIC_DB}dB,afade=t=out:st={max(total-2,0):.3f}:d=2[m];[0:a][m]amix=inputs=2:normalize=0:duration=first[a]",
                "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-t", f"{total}",
                "-movflags", "+faststart", str(mixed)], ws)

    # Loudness: measure, then master to -16 LUFS / -1.5 dBTP (video copied).
    r = subprocess.run(["ffmpeg", "-v", "info", "-i", str(mixed), "-map", "0:a",
                        "-af", "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json", "-f", "null", "NUL"],
                       capture_output=True, text=True)
    m = re.search(r'"input_i"\s*:\s*"([\d.\-]+)".*?"input_tp"\s*:\s*"([\d.\-]+)"', r.stderr, re.S)
    if m:
        print(f"loudness before: {m.group(1)} LUFS, TP {m.group(2)} dBTP")
    src = json.loads((ws / "source.json").read_text(encoding="utf-8")) if (ws / "source.json").exists() else {}
    title = src.get("title", "Chapter Review")
    final = ws / (title.replace(" ", "_").replace("/", "-") + ".mp4")
    run_ffmpeg(["ffmpeg", "-y", "-v", "error", "-i", str(mixed), "-map", "0:v", "-map", "0:a", "-c:v", "copy",
                "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart", str(final)], ws)
    mixed.unlink(missing_ok=True)
    (ws / "tmp_seg.srt").unlink(missing_ok=True)
    (ws / "concat.txt").unlink(missing_ok=True)
    print("FINAL", final, round(total, 1), "s, voice", voice)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("check", help="deterministic fact-check of agent_script.json vs agent_analysis.jsonl")
    p.add_argument("--workspace", required=True, type=Path)
    p = sub.add_parser("build", help="Qwen3-TTS unique-voice narration + tall-panel-scroll render")
    p.add_argument("--workspace", required=True, type=Path)
    p.add_argument("--voice", required=True, help="unique Qwen3-TTS reference voice for THIS video, e.g. marcus_male_cinematic")
    a = ap.parse_args()
    return cmd_check(a.workspace) if a.cmd == "check" else cmd_build(a.workspace, a.voice)


if __name__ == "__main__":
    raise SystemExit(main())
