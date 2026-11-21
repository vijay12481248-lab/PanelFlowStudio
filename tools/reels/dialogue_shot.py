"""Spoken-shot clips for a dialogue reel: Kokoro voice per character, anchored into H3 so the mouth moves to the words.

  python tools/reels/dialogue_shot.py frames  [slug] [ids]   first frames, 480x832 (vertical)
  python tools/reels/dialogue_shot.py voices  [slug] [ids]   Kokoro line per scene -> audio/sN.wav (padded to the H3 frame grid)
  python tools/reels/dialogue_shot.py clips   [slug] [ids]   one H3 clip per scene through fastvideo_h3_film_voice (voice anchored)
  python tools/reels/dialogue_shot.py status  [slug]

`ids` is a comma list like 1,3,5 (default: all). Everything is resumable: an existing frame / wav / clip is skipped.
The output layout is the same as make_reel.py (`panels/sN.png`, `audio/sN.wav`, `clips/sN.mp4`), so
`make_reel.py assemble <slug>` cuts the final with music, captions and loudness exactly as for a narration reel.

Why this exists: the narration reels draw silent H3 clips and lay a voice over them, so no mouth ever moves with the words.
This path is the film step's anchored-voice graph (`engine/original/film.py`): the voice wav is padded to the 17k+5 frame grid and
passed to H3 as a guide, and H3 generates the mouth to that audio. Resolution comes from the frame picture, so vertical works.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from specs import NEGATIVE  # noqa: E402
from spec_thief import THIEF  # noqa: E402

OUT = ROOT / "output" / os.environ.get("REEL_OUT_DIR", "reels")
IMG_WF = os.environ.get("REEL_IMG_WORKFLOW", "zimage_turbo")
W, H = 480, 832
FPS = 24
LEAD, TAIL, PEAK, MIN_SEC = 0.15, 0.35, 0.7, 2.2  # 2.2 s is the H3 grid's 56-frame step (2.33 s) for a short line
MIN_CLIP = 3.04  # 73 frames on the 17k+5 grid: every scene gets at least 3 s of real animation, so no shot is a held still
END_SEC = 2.43  # the freeze-frame end card
VOICE_WF = "fastvideo_h3_film_voice"
WHO = {"hoodie": "the hoodie stickman", "waiter": "the waiter stickman"}


def reel() -> dict:
    return THIEF


def rdir(*sub: str) -> Path:
    p = OUT / reel()["slug"]
    for s in sub:
        p = p / s
    return p


def have(p: Path) -> bool:
    return p.exists() and p.stat().st_size > 0


def ids_of(args: list[str]) -> list[int]:
    n = len(reel()["scenes"])
    rest = [a for a in args if not a.startswith("r1")]  # a slug prefix like r18 is accepted and ignored
    if not rest:
        return list(range(1, n + 1))
    return [int(x) for x in rest[0].split(",") if x.strip()]


def snap_frames(seconds: float) -> int:
    """H3 renders 17k+5 frames at 24 fps."""
    x = max(5, round(seconds * FPS))
    return x + (5 - x % 17) % 17


# ------------------------------------------------------------------ stage 1: frames
def stage_frames(ids: list[int]) -> None:
    from engine.comfyui import ComfyUIClient, ComfyWorkflowRegistry
    from engine.comfyui.art import ArtEngine

    r = reel()
    client = ComfyUIClient()
    engine = ArtEngine(client, ComfyWorkflowRegistry(client))
    for i in ids:
        s = r["scenes"][i - 1]
        out = rdir("panels", f"s{i}.png")
        if s.get("endcard") or have(out):
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        prompt = f"{r['style']}. {r['palette']}. Characters: {r['chars']}. Scene: {s['img']}."
        art = engine.generate(prompt=prompt, negative_prompt=NEGATIVE, width=W, height=H, seed=3100 + i,
                              prefix=f"reels/{r['slug']}_f{i}", workflow_id=IMG_WF)
        out.write_bytes(art.png)
        print(f"frame s{i} -> {out.name}", flush=True)


# ------------------------------------------------------------------ stage 2: voices
def stage_voices(ids: list[int]) -> None:
    from engine.narration.runtime import audio as rt

    r = reel()
    tts = rt.get_default_tts()
    times = json.loads((rdir("voices.json")).read_text(encoding="utf-8")) if have(rdir("voices.json")) else {}
    for i in ids:
        s = r["scenes"][i - 1]
        out = rdir("audio", f"s{i}.wav")
        if s.get("endcard"):  # a held picture, no voice: a silent wav of the card's length
            total = int(round(END_SEC * rt.SR))
            rt.write_wav_atomic(out, np.zeros(total, dtype=np.float32))
            times[str(i)] = {"seconds": END_SEC, "clip_seconds": END_SEC, "line": s["line"], "speaker": "card"}
            rdir("voices.json").write_text(json.dumps(times, indent=1), encoding="utf-8")
            continue
        if have(out) and str(i) in times:
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        raw = tts.synth(s["line"], s["voice"], s.get("rate", 1.0))
        audio, _, _ = rt.normalize_silence(raw)
        peak = float(np.max(np.abs(audio))) if audio.size else 0.0
        if peak > 0:
            audio = audio * (PEAK / peak)
        lead, tail = int(LEAD * rt.SR), int(TAIL * rt.SR)
        frames = snap_frames(max(MIN_SEC, (lead + len(audio) + tail) / rt.SR))
        total = int(round(frames / FPS * rt.SR))
        full = np.zeros(total, dtype=np.float32)
        full[lead:lead + len(audio)] = audio[: max(0, total - lead)]
        rt.write_wav_atomic(out, full)
        times[str(i)] = {"seconds": round(frames / FPS, 3), "clip_seconds": round(max(MIN_CLIP, frames / FPS), 3),
                         "line": s["line"], "speaker": s["speaker"]}
        rdir("voices.json").write_text(json.dumps(times, indent=1), encoding="utf-8")
        print(f"voice s{i} ({s['speaker']}, {frames / FPS:.2f}s): {s['line']}", flush=True)


# ------------------------------------------------------------------ stage 3: clips
def clip_prompt(s: dict) -> str:
    who = WHO[s["speaker"]]
    return ("For the target video, at 0.00 seconds into the target video, <Picture 1> (from [Shot 1]) is fully referenced.\n"
            f"integrated_multimodal_description: [Shot 1] {s['act'].rstrip('.')}. {who}'s lips move in exact sync with the words, with natural "
            f"blinks, expressive eyebrows and small head movements. {who} says: <d>[English] {s['line']}</d> The camera does a Static Shot. "
            "Single continuous take, 2D stickman cartoon animation, smooth natural motion, consistent character appearance in every frame. "
            "No text, no letters, no numbers, no subtitles, no captions, no writing anywhere in the picture.\n\n"
            "overall_soundscape: only the spoken voice, no other sound.\n\nnon_diegetic_music: none.")


def freeze_last_frame(src: Path, out: Path, seconds: float) -> None:
    """The last frame of `src`, held for `seconds` at 30 fps - the comedy freeze-frame (make_reel scales to 1080x1920 later)."""
    import subprocess

    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-sseof", "-0.15", "-i", str(src), "-frames:v", "1",
                    str(out.with_suffix(".png"))], check=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-framerate", "30", "-t", f"{seconds:.3f}",
                    "-i", str(out.with_suffix(".png")), "-an", "-c:v", "libx264", "-crf", "16", "-preset", "fast",
                    "-pix_fmt", "yuv420p", str(out)], check=True)


def stage_clips(ids: list[int]) -> None:
    from engine.comfyui import ComfyUIClient, ComfyWorkflowRegistry
    from engine.comfyui.art import ArtEngine
    from engine.comfyui.service import _history_videos
    from engine.original.animate import release_ollama
    from engine.original.film import _apply

    r = reel()
    times = json.loads(rdir("voices.json").read_text(encoding="utf-8"))
    client = ComfyUIClient()
    reg = ComfyWorkflowRegistry(client)
    pre = reg.preflight(VOICE_WF)
    if not pre.get("ready"):
        sys.exit(f"{VOICE_WF} not ready: {pre}")
    workflow, _ = reg.load(VOICE_WF)
    slots = reg.metadata(VOICE_WF)["patch_slots"]
    engine = ArtEngine(client, reg)
    release_ollama()
    for i in ids:
        s = r["scenes"][i - 1]
        frame, voice, out = rdir("panels", f"s{i}.png"), rdir("audio", f"s{i}.wav"), rdir("clips", f"s{i}.mp4")
        if have(out):
            continue
        if s.get("endcard"):  # hold the previous clip's last frame: a true freeze-frame, text comes from the caption style
            freeze_last_frame(rdir("clips", f"s{i - 1}.mp4"), out, END_SEC)
            print(f"clip s{i} end card ({END_SEC}s) -> {out.stat().st_size // 1024} KB", flush=True)
            continue
        if not have(frame) or not have(voice):
            sys.exit(f"s{i}: frame or voice missing (run the frames/voices stage first)")
        out.parent.mkdir(parents=True, exist_ok=True)
        values = {"prompt": clip_prompt(s), "seed": 4100 + i, "filename_prefix": f"video/thief_{r['slug']}_{i}",
                  "reference_image": client.upload_image(frame), "duration": float(times[str(i)]["clip_seconds"]),
                  "voice_audio": client.upload_audio(voice)}
        raw, prompt_id, _ = engine.run(_apply(workflow, slots, values), timeout=1500.0, collect=_history_videos)
        out.write_bytes(raw)
        print(f"clip s{i} ({times[str(i)]['clip_seconds']}s) -> {len(raw) // 1024} KB", flush=True)


# ------------------------------------------------------------------ status
def stage_status() -> None:
    r = reel()
    n = len(r["scenes"])
    c = lambda sub, ext: sum(have(rdir(sub, f"s{i}.{ext}")) for i in range(1, n + 1))
    print(f"{r['slug']:18s} frames {c('panels', 'png')}/{n}  voice {c('audio', 'wav')}/{n}  clips {c('clips', 'mp4')}/{n}")


STAGES = {"frames": stage_frames, "voices": stage_voices, "clips": stage_clips}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in (*STAGES, "status"):
        sys.exit(__doc__)
    if sys.argv[1] == "status":
        stage_status()
    else:
        STAGES[sys.argv[1]](ids_of(sys.argv[2:]))
