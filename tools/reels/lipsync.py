r"""Lip-synced clips for a reel: speaking shots are generated FROM their voice, shots spoken by someone else keep a closed mouth.

  .venv\Scripts\python.exe tools/reels/run_short.py <spec module> syncvoices    (CPU) pad each speaking shot's wav to the H3 frame grid
  .venv\Scripts\python.exe tools/reels/run_short.py <spec module> clips          (GPU) speaking shots -> fastvideo_h3_film_voice, others -> silent turbo4 with a closed mouth
  .venv\Scripts\python.exe tools/reels/run_short.py <spec module> lipcheck       (CPU) per-shot verdicts + labelled strip

Why (r40 diagnosis, 2026-11-21): the narration pipeline lays the voice over SILENT H3 clips. A silent clip invents its own mouth motion, so the mouth
did not follow the words of the character who speaks, and it moved on lines spoken by the phone voice. The speaker rule (lip_check.speaker_mode) decides per
shot: the drawn character's own voice -> "speak" (voice anchored into H3 with the real TTS audio, the mouth is generated to it); any other voice or a
voice-over -> "closed" (silent clip whose prompt keeps the lips shut). Shot length follows the REAL voice length: a speaking shot's clip is exactly as long
as its padded wav (lead silence + line + tail), so nothing is frozen while the voice is still speaking.

A reel opts in with `lipsync=True`; optional `on_screen_voice` (default: the reel voice), scene `mouth` ("speak"|"closed"), `voiceover=True`, `who` (how the
clip prompt names the drawn speaker). Every generated clip is checked from its own frames (lip_check.judge_shot); a clip that contradicts its audio is
redrawn with another seed (at most RETRIES more), keeping the best one, and the verdict is written to clips/sN.lipcheck.json.
"""
from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))
import lip_check  # noqa: E402
import make_reel as mr  # noqa: E402

FPS = 24
LEAD, TAIL = 0.15, 0.35   # silence before the first word and after the last, so the mouth closes before the cut (same as engine/original/film.py)
MIN_SHOT = 2.2            # the H3 grid's 56-frame step for a very short line
RETRIES = 2
VOICE_WF = "fastvideo_h3_film_voice"
SIZE = (480, 832)


def snap_frames(seconds: float) -> int:
    """H3 renders 17k+5 frames at 24 fps: the smallest such count that holds `seconds`."""
    x = max(5, int(np.ceil(seconds * FPS - 1e-9)))
    return x + (5 - x % 17) % 17


def padded_wav(raw: np.ndarray, sr: int, floor_seconds: float = 0.0) -> tuple[np.ndarray, int]:
    """lead silence + line + tail on the H3 frame grid, at least `floor_seconds` long. Returns (wav, frames)."""
    lead = int(round(LEAD * sr))
    frames = snap_frames(max(MIN_SHOT, floor_seconds, (lead + raw.size) / sr + TAIL))
    total = int(round(frames / FPS * sr))
    out = np.zeros(total, dtype=np.float32)
    out[lead:lead + raw.size] = raw[: max(0, total - lead)]
    return out, frames


def sync_voices(reel: dict, d: Path | None = None) -> list[int]:
    """Pad the speaking shots' voice files (CPU). The TTS output is kept as sN.raw.wav so this is repeatable; sN.wtimes.json is dropped (it timed the old wav)."""
    d = d or mr.rdir(reel)
    floor = float(reel.get("min_scene", 3.4))
    done = []
    for i, s in enumerate(reel["scenes"], 1):
        if not s.get("line") or lip_check.speaker_mode(s, reel) != "speak" or mr.sync_info(d, i):
            continue
        wav, raw = d / "audio" / f"s{i}.wav", d / "audio" / f"s{i}.raw.wav"
        if not raw.exists():
            shutil.copy2(wav, raw)
        v = mr.read_mono(raw)
        padded, frames = padded_wav(v, mr.SR, float(s.get("min_scene", floor)))
        sf.write(str(wav), padded, mr.SR, subtype="PCM_16")
        (d / "audio" / f"s{i}.sync.json").write_text(json.dumps({"lead": LEAD, "frames": frames, "clip_seconds": round(frames / FPS, 4),
                                                              "raw_seconds": round(v.size / mr.SR, 3)}), encoding="utf-8")
        (d / "audio" / f"s{i}.wtimes.json").unlink(missing_ok=True)
        done.append(i)
        print(f"sync voice s{i}: {v.size / mr.SR:.2f}s line -> {frames / FPS:.2f}s shot ({frames} frames)", flush=True)
    return done


def speak_prompt(reel: dict, s: dict) -> str:
    who = s.get("who") or reel.get("who") or "the character"
    return ("For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.\n"
            f"integrated_multimodal_description: [Shot 1] {s['act'].rstrip('.')}. {who}'s lips move in exact sync with the words, with natural "
            f"blinks, expressive eyebrows and small head movements; between the words and after the last word the lips close. {who} says: "
            f"<d>[English] {s['line']}</d> The camera does a Static Shot. Single continuous take, "
            + reel.get("clip_style", "2D cartoon animation, bold black outlines, smooth natural motion, consistent character appearance in every frame.")
            + "\n\noverall_soundscape: only the spoken voice, no other sound.\n\nnon_diegetic_music: none.")


def first_frame(panel: Path, out: Path) -> Path:
    from PIL import Image
    out.parent.mkdir(parents=True, exist_ok=True)
    Image.open(panel).convert("RGB").resize(SIZE, Image.LANCZOS).save(out)
    return out


def _env_of(reel: dict, d: Path, i: int, clip: Path) -> tuple[np.ndarray, int]:
    """Voice activity per clip frame, with the voice laid where the assembly will lay it."""
    v, sr = sf.read(str(d / "audio" / f"s{i}.wav"), dtype="float32")
    v = v.mean(axis=1) if v.ndim > 1 else v
    off = 0.0 if mr.sync_info(d, i) else 0.12
    series, _ = lip_check.mouth_series(clip)
    n = len(series)
    full = np.zeros(int(round(n / lip_check.FPS * sr)) + sr, dtype=np.float32)
    a = int(round(off * sr))
    full[a:a + v.size] = v[: max(0, full.size - a)]
    return lip_check.speech_envelope(full, sr, n), n


def check_clip(reel: dict, d: Path, i: int, clip: Path) -> dict:
    s = reel["scenes"][i - 1]
    series, _ = lip_check.mouth_series(clip)
    env, _n = _env_of(reel, d, i, clip)
    mode = lip_check.speaker_mode(s, reel)
    v, sr = sf.read(str(d / "audio" / f"s{i}.wav"), dtype="float32")
    off = 0.0 if mr.sync_info(d, i) else 0.12
    speech_end = int(round((off + v.shape[0] / sr) * lip_check.FPS))
    import cv2
    cap = cv2.VideoCapture(str(clip))
    clip_frames = int(round(cap.get(cv2.CAP_PROP_FRAME_COUNT) / max(cap.get(cv2.CAP_PROP_FPS), 1) * lip_check.FPS))
    cap.release()
    return lip_check.judge_shot(mode, series, env, speech_end_frame=speech_end, clip_frames=clip_frames)


def stage_clips(reel: dict, d: Path | None = None) -> None:
    """Speaking shots through the voice-anchored H3 graph, the rest as silent closed-mouth clips; each checked and redrawn up to RETRIES times."""
    from engine.comfyui import ComfyUIClient, ComfyWorkflowRegistry
    from engine.comfyui.art import ArtEngine
    from engine.comfyui.service import _history_videos
    from engine.original.animate import release_ollama
    from engine.original.film import _apply

    d = d or mr.rdir(reel)
    client = ComfyUIClient()
    reg = ComfyWorkflowRegistry(client)
    pre = reg.preflight(VOICE_WF)
    if not pre.get("ready"):
        raise mr.ReelStageError(f"{VOICE_WF} not ready: {pre}")
    workflow, _ = reg.load(VOICE_WF)
    slots = reg.metadata(VOICE_WF)["patch_slots"]
    engine = ArtEngine(client, reg)
    release_ollama()
    for i, s in enumerate(reel["scenes"], 1):
        clip, panel = d / "clips" / f"s{i}.mp4", d / "panels" / f"s{i}.png"
        report = d / "clips" / f"s{i}.lipcheck.json"
        if mr.have(clip) and report.exists():
            continue
        if not mr.have(panel):
            raise mr.ReelStageError(f"{panel} missing: run the art stage first")
        clip.parent.mkdir(parents=True, exist_ok=True)
        mode = lip_check.speaker_mode(s, reel)
        sync = mr.sync_info(d, i)
        if mode == "speak" and s.get("line") and not sync:
            raise mr.ReelStageError(f"s{i}: speaking shot without its padded voice: run syncvoices first")
        best = None
        for attempt in range(RETRIES + 1):
            seed = 4200 + 10 * mr.ridx(reel) + i + 100 * attempt
            t0 = time.monotonic()
            if mode == "speak" and s.get("line"):
                values = {"prompt": speak_prompt(reel, s), "seed": seed, "filename_prefix": f"reels/{reel['slug']}_sync{i}",
                          "reference_image": client.upload_image(first_frame(panel, d / "clips" / f"_ff{i}.png")),
                          "duration": float(sync["clip_seconds"]), "voice_audio": client.upload_audio(d / "audio" / f"s{i}.wav")}
                raw, _, _ = engine.run(_apply(workflow, slots, values), timeout=1500.0, collect=_history_videos)
            else:
                raw = mr.turbo_clip(panel, mr.turbo_prompt(reel, s), seed, f"{d.parent.name}_{reel['slug']}_s{i}_a{attempt}")
            tmp = clip.with_name(f"_try{attempt}_s{i}.mp4")
            tmp.write_bytes(raw)
            verdict = check_clip(reel, d, i, tmp)
            verdict.update(attempt=attempt, seed=seed, seconds=round(time.monotonic() - t0))
            print(f"clip s{i} {mode} attempt {attempt}: {'OK' if verdict['ok'] else verdict['problems']} ({verdict['seconds']}s)", flush=True)
            if best is None or len(verdict["problems"]) < len(best[1]["problems"]):
                if best:
                    best[0].unlink(missing_ok=True)
                best = (tmp, verdict)
            else:
                tmp.unlink(missing_ok=True)
            if verdict["ok"]:
                break
        tmp, verdict = best
        shutil.move(str(tmp), str(clip))
        report.write_text(json.dumps(verdict, indent=1), encoding="utf-8")
        (d / "clips" / f"_ff{i}.png").unlink(missing_ok=True)


if __name__ == "__main__":
    sys.exit(__doc__)
