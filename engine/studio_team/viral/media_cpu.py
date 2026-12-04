"""Zero-VRAM CPU helpers for Kokoro narration, subtle music beds, and FFmpeg cinematic motion."""
from __future__ import annotations

import logging
import subprocess
from pathlib import Path
from typing import Optional

import numpy as np
import soundfile as sf

log = logging.getLogger("panelflow.studio_team.viral.media_cpu")

SR = 48000


def _resample(samples: np.ndarray, src_sr: int, dst_sr: int = SR) -> np.ndarray:
    arr = np.asarray(samples, dtype=np.float32)
    if arr.ndim > 1:
        arr = arr.mean(axis=1)
    if src_sr == dst_sr or arr.size == 0:
        return arr
    new_len = max(1, round(arr.size * dst_sr / src_sr))
    return np.interp(np.linspace(0, arr.size - 1, new_len), np.arange(arr.size), arr).astype(np.float32)


def synth_kokoro_line(
    text: str,
    out_wav: Path,
    *,
    voice: str = "af_heart",
    speed: float = 1.04,
) -> Path:
    """Synthesize one narration line on CPU using Kokoro-82M and save as 48 kHz PCM16 WAV."""
    from engine.audio.studio.sources.narration import _kokoro, kokoro_voices_on_disk  # noqa: PLC0415

    voices = kokoro_voices_on_disk()
    if not voices:
        raise RuntimeError("No Kokoro voices found in local cache")
    chosen = voice if voice in voices else voices[0]

    out_wav = Path(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    tmp_wav = out_wav.with_suffix(".kokoro_24k.wav")
    try:
        _kokoro(text, chosen, speed, tmp_wav)
        data, sr = sf.read(str(tmp_wav), dtype="float32")
        pcm48 = _resample(data, sr, SR)
        active = pcm48[np.abs(pcm48) > 0.01]
        rms = float(np.sqrt(np.mean(np.square(active)))) if active.size > 0 else float(np.sqrt(np.mean(np.square(pcm48))))
        if rms > 1e-5:
            pcm48 = pcm48 * (0.20 / rms)
        pcm48 = np.tanh(pcm48 * 1.1) / np.tanh(1.1) * 0.92
        sf.write(str(out_wav), pcm48.astype(np.float32), SR, subtype="PCM_16")
    finally:
        tmp_wav.unlink(missing_ok=True)
    return out_wav


def synth_cpu_bgm(
    duration_s: float,
    out_wav: Path,
    *,
    mood: str = "comedy",
    bpm: int = 112,
) -> Path:
    """Generate a clean, subtle zero-VRAM instrumental pad/groove at 48 kHz for background ducking."""
    out_wav = Path(out_wav)
    out_wav.parent.mkdir(parents=True, exist_ok=True)

    dur = max(10.0, float(duration_s))
    n = int(dur * SR)
    t = np.arange(n, dtype=np.float64) / SR

    # Progression in Hz (warm C major / playful G major)
    if mood == "warm":
        chords = [
            (261.63, 329.63, 392.00),  # C
            (220.00, 261.63, 329.63),  # Am
            (174.61, 220.00, 261.63),  # F
            (196.00, 246.94, 293.66),  # G
        ]
    else:
        chords = [
            (196.00, 246.94, 293.66),  # G
            (146.83, 185.00, 220.00),  # D
            (164.81, 196.00, 246.94),  # Em
            (130.81, 164.81, 196.00),  # C
        ]

    beat_s = 60.0 / max(70, min(150, int(bpm)))
    bar_s = beat_s * 4.0
    pad = np.zeros(n, dtype=np.float64)

    for idx, freqs in enumerate(chords):
        # Repeat progression across entire duration
        cycle = bar_s * len(chords)
        phase = np.mod(t, cycle)
        mask = (phase >= idx * bar_s) & (phase < (idx + 1) * bar_s)
        local_t = np.where(mask, phase - idx * bar_s, 0.0)
        env = np.sin(np.pi * np.clip(local_t / bar_s, 0.0, 1.0)) ** 0.45
        chord_sig = sum(np.sin(2.0 * np.pi * f * t) * w for f, w in zip(freqs, (0.45, 0.32, 0.23)))
        pad += np.where(mask, chord_sig * env, 0.0)

    # Gentle rhythmic pulse per beat
    beat_phase = np.mod(t, beat_s) / beat_s
    pulse = np.exp(-beat_phase * 5.0) * np.sin(2.0 * np.pi * (chords[0][0] * 0.5) * t) * 0.22
    sig = pad * 0.55 + pulse

    # Smooth fade-in and fade-out
    fade = min(int(1.2 * SR), n // 4)
    if fade > 0:
        sig[:fade] *= np.linspace(0.0, 1.0, fade)
        sig[-fade:] *= np.linspace(1.0, 0.0, fade)

    peak = float(np.max(np.abs(sig))) or 1.0
    sig = (sig / peak * 0.14).astype(np.float32)  # gentle bed (~ -17 dBFS peak)
    sf.write(str(out_wav), sig, SR, subtype="PCM_16")
    return out_wav


def animate_image_cpu(
    img_path: Path,
    duration_s: float,
    out_mp4: Path,
    *,
    width: int = 1080,
    height: int = 1920,
    motion_index: int = 0,
    fps: int = 30,
) -> Path:
    """Create a smooth animated MP4 clip from a still image on CPU using FFmpeg zoompan."""
    out_mp4 = Path(out_mp4)
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    dur = max(3.5, float(duration_s))
    frames = max(30, round(dur * fps))

    # Scale source to 2x target resolution before zoompan for jitter-free subpixel motion
    up_w, up_h = width * 2, height * 2
    mode = motion_index % 4
    if mode == 0:
        # Smooth push-in center
        zp = f"z='1+0.12*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
    elif mode == 1:
        # Smooth pull-out center
        zp = f"z='1.12-0.11*on/{frames}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
    elif mode == 2:
        # Gentle pan left-to-right
        zp = f"z='1.10':x='(iw-iw/zoom)*on/{frames}':y='ih/2-(ih/zoom/2)'"
    else:
        # Gentle pan right-to-left
        zp = f"z='1.10':x='(iw-iw/zoom)*(1-on/{frames})':y='ih/2-(ih/zoom/2)'"

    vf = (
        f"scale={up_w}:{up_h}:force_original_aspect_ratio=increase,"
        f"crop={up_w}:{up_h},"
        f"zoompan={zp}:d={frames}:s={width}x{height}:fps={fps},"
        f"format=yuv420p"
    )
    cmd = [
        "ffmpeg",
        "-y",
        "-v",
        "error",
        "-loop",
        "1",
        "-i",
        str(img_path),
        "-vf",
        vf,
        "-t",
        f"{dur:.3f}",
        "-c:v",
        "libx264",
        "-preset",
        "fast",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        str(out_mp4),
    ]
    subprocess.run(cmd, check=True)
    return out_mp4
