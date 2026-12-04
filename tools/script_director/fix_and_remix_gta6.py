"""Fix audio sample rate mismatch, trim silences, and re-mix GTA 6 video to high-fidelity audio.

Fixes:
1. Resamples 24000 Hz Qwen3-TTS audio to 48000 Hz using high-quality sinc/polyphase interpolation.
   (Fixes the 2x double-speed chipmunk pitch distortion bug).
2. Trims leading and trailing silence from each line so dialogue starts crisply without dead air.
3. Compresses and levels voices to broadcast standard (-14 LUFS).
4. Re-assembles video clips with exact audio sync and tight comedic pacing (~12-14s total).
"""
from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import soundfile as sf
from scipy.signal import resample_poly

ROOT = Path(__file__).resolve().parents[2]
SR = 48000  # Target master sample rate
ORIG_SR = 24000

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("fix_audio")

AUDIO_IN_DIR = ROOT / "output" / "reels" / "gta6_neural_animated" / "audio"
CLIPS_IN_DIR = ROOT / "output" / "reels" / "gta6_neural_animated" / "clips"
OUT_DIR = ROOT / "output" / "reels" / "gta6_fixed_audio"
OUT_DIR.mkdir(parents=True, exist_ok=True)

SCENES = [
    {
        "id": "s1",
        "file": "s1.wav",
        "clip": "s1.mp4",
        "speaker": "Marcus",
        "line": "Midnight. GTA 6 is finally loaded! Just one more mission and I sleep.",
        "sfx": "scratch",
    },
    {
        "id": "s2",
        "file": "s2.wav",
        "clip": "s2.mp4",
        "speaker": "Marcus",
        "line": "Wait... 8:00 AM?! The sun is up! I was supposed to be at work an hour ago!",
        "sfx": "ring",
    },
    {
        "id": "s3",
        "file": "s3.wav",
        "clip": "s3.mp4",
        "speaker": "Boss",
        "line": "Marcus! Why are you not in the office?! You missed the morning meeting!",
        "sfx": "boing",
    },
    {
        "id": "s4",
        "file": "s4.wav",
        "clip": "s4.mp4",
        "speaker": "Marcus",
        "line": "Boss, I swear, I have an emergency! An actual Florida man is wrestling an alligator on my lawn!",
        "sfx": "splash",
    },
    {
        "id": "s5",
        "file": "s5.wav",
        "clip": "s5.mp4",
        "speaker": "Boss",
        "line": "Marcus, look out your window. I AM the one wrestling the alligator! Get in the car!",
        "sfx": "stinger",
    },
]


def load_clean_voice(wav_path: Path) -> np.ndarray:
    """Loads 24kHz audio, trims silences, and resamples to 48kHz with natural pitch."""
    data, sr = sf.read(str(wav_path), dtype="float32")
    if data.ndim > 1:
        data = data.mean(axis=1)

    # Trim leading and trailing silence
    threshold = 0.02 * np.abs(data).max() if np.abs(data).max() > 0 else 0.01
    loud = np.where(np.abs(data) > threshold)[0]
    if len(loud) > 0:
        # Keep 50ms lead and 80ms tail for natural decay
        pad_lead = int(0.05 * sr)
        pad_tail = int(0.08 * sr)
        i0 = max(0, loud[0] - pad_lead)
        i1 = min(len(data), loud[-1] + pad_tail)
        data = data[i0:i1]

    # High quality polyphase resampling from 24000 to 48000 (up by 2x)
    if sr != SR:
        # gcd(48000, 24000) = 24000 -> up=2, down=1
        data = resample_poly(data, up=2, down=1).astype(np.float32)

    # Gentle vocal compression so level is warm, full, and audible
    data = np.tanh(1.5 * data) / np.tanh(1.5) * 0.92
    return data


def generate_synthesized_sfx(name: str, duration_s: float = 0.4) -> np.ndarray:
    t = np.arange(int(duration_s * SR)) / SR
    if name == "ring":
        x = np.sin(2 * np.pi * 853 * t) * 0.4 + np.sin(2 * np.pi * 960 * t) * 0.4
        pulsing = (np.sin(2 * np.pi * 20 * t) > 0).astype(float)
        return (x * pulsing * 0.4).astype(np.float32)
    elif name == "scratch":
        noise = np.random.default_rng(42).standard_normal(t.size)
        x = noise * np.sin(2 * np.pi * (6 + 25 * t) * t) ** 2 * np.exp(-t * 5)
        return (x / (np.abs(x).max() + 1e-9) * 0.35).astype(np.float32)
    elif name == "boing":
        ph = 2 * np.pi * np.cumsum(180 + 380 * np.abs(np.sin(2 * np.pi * 3.5 * t)) * np.exp(-t * 4)) / SR
        env = np.minimum(t / 0.005, 1) * np.exp(-t * 3.2)
        return (np.sin(ph) * env * 0.45).astype(np.float32)
    elif name == "stinger":
        x = sum(np.sin(2 * np.pi * f * t) for f in (440, 554, 659, 880)) * np.exp(-t * 3.5)
        return (x / (np.abs(x).max() + 1e-9) * 0.5).astype(np.float32)
    elif name == "splash":
        noise = np.random.default_rng(7).standard_normal(t.size)
        env = np.exp(-t * 6) * np.sin(np.pi * np.clip(t / duration_s, 0, 1)) ** 0.5
        return (noise * env * 0.35).astype(np.float32)
    else:
        return np.zeros(int(duration_s * SR), dtype=np.float32)


def build_ass(dialogue_events: List[Dict[str, Any]]) -> str:
    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        "PlayResX: 1080\n"
        "PlayResY: 1920\n"
        "WrapStyle: 0\n\n"
        "[V4+ Styles]\n"
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\n"
        "Style: Marcus,Impact,96,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,1,0,0,0,100,100,1,0,1,8,3,2,60,60,380,1\n"
        "Style: Boss,Impact,98,&H0000E5FF,&H0000E5FF,&H00000000,&H80000000,1,0,0,0,100,100,1,0,1,9,3,2,60,60,380,1\n"
        "Style: Punchline,Impact,108,&H0000FFEA,&H0000FFEA,&H00000000,&H80000000,1,0,0,0,100,100,1,0,1,12,5,5,80,80,0,1\n\n"
        "[Events]\n"
        "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text\n"
    )
    def fmt(sec: float) -> str:
        cs = round(sec * 100)
        return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"

    lines = []
    for ev in dialogue_events:
        st, en, speaker, text, style = ev["start"], ev["end"], ev["speaker"], ev["text"].upper(), ev.get("style", "Marcus")
        lines.append(f"Dialogue: 0,{fmt(st)},{fmt(en)},{style},{speaker},0,0,0,,{text}")
    return header + "\n".join(lines) + "\n"


def main():
    logger.info("Remixing GTA 6 Neural Animated Video with clean resampled audio...")
    cleaned_audio_dir = OUT_DIR / "clean_audio"
    cleaned_audio_dir.mkdir(parents=True, exist_ok=True)
    seg_dir = OUT_DIR / "seg"
    seg_dir.mkdir(parents=True, exist_ok=True)

    timeline_events = []
    curr_time = 0.0
    voice_track = []
    sfx_track = []
    seg_files = []

    for sc in SCENES:
        raw_wav = AUDIO_IN_DIR / sc["file"]
        clean_v = load_clean_voice(raw_wav)
        clean_path = cleaned_audio_dir / sc["file"]
        sf.write(str(clean_path), clean_v, SR, subtype="PCM_16")

        v_dur = len(clean_v) / SR
        # Tight shot duration: speech + 0.25s hold
        shot_dur = v_dur + 0.25
        logger.info("Scene %s: clean duration = %.2f s (was raw: %.2f s)", sc["id"], v_dur, len(clean_v) / SR)

        clip_path = CLIPS_IN_DIR / sc["clip"]
        seg_clip = seg_dir / sc["clip"]

        # Probe clip duration
        out_probe = subprocess.run([
            "ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(clip_path)
        ], capture_output=True, text=True, check=True).stdout.strip()
        c_dur = float(out_probe)

        vf = "scale=1080:1920:flags=lanczos,fps=30,setsar=1"
        if shot_dur > c_dur:
            vf += f",tpad=stop_mode=clone:stop_duration={shot_dur - c_dur + 0.1:.2f}"

        cmd_seg = [
            "ffmpeg", "-y", "-v", "error",
            "-i", str(clip_path),
            "-vf", vf,
            "-t", f"{shot_dur:.3f}",
            "-an",
            "-c:v", "libx264", "-crf", "17", "-preset", "fast", "-pix_fmt", "yuv420p",
            str(seg_clip),
        ]
        subprocess.run(cmd_seg, check=True)
        seg_files.append(seg_clip)

        style = "Punchline" if sc["id"] == "s5" else ("Boss" if sc["speaker"] == "Boss" else "Marcus")
        timeline_events.append({
            "start": curr_time + 0.08,
            "end": curr_time + v_dur + 0.1,
            "speaker": sc["speaker"],
            "text": sc["line"],
            "style": style,
        })

        # Pad voice track to shot duration
        v_padded = np.zeros(int(shot_dur * SR), dtype=np.float32)
        offset = int(0.08 * SR)
        v_padded[offset:offset + len(clean_v)] = clean_v[:len(v_padded) - offset]
        voice_track.append(v_padded)

        # SFX
        sfx_data = generate_synthesized_sfx(sc["sfx"], duration_s=min(0.35, shot_dur))
        s_padded = np.zeros(int(shot_dur * SR), dtype=np.float32)
        s_offset = int((shot_dur - len(sfx_data) / SR - 0.02) * SR)
        if s_offset > 0:
            s_padded[s_offset:s_offset + len(sfx_data)] = sfx_data
        sfx_track.append(s_padded)

        curr_time += shot_dur

    full_voice = np.concatenate(voice_track)
    full_sfx = np.concatenate(sfx_track)

    # Master audio mix: pure voice + subtle Foley (NO clashing anime music)
    final_audio = np.clip(full_voice * 0.95 + full_sfx * 0.35, -1.0, 1.0)
    mix_wav = OUT_DIR / "final_clean_mix.wav"
    sf.write(str(mix_wav), final_audio, SR, subtype="PCM_16")

    ass_file = OUT_DIR / "captions.ass"
    ass_file.write_text(build_ass(timeline_events), encoding="utf-8")

    concat_list = OUT_DIR / "concat.txt"
    concat_list.write_text("\n".join(f"file 'seg/{p.name}'" for p in seg_files), encoding="utf-8")

    video_nocap = OUT_DIR / "video_nocap.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-v", "error",
        "-f", "concat", "-safe", "0",
        "-i", str(concat_list),
        "-c", "copy",
        str(video_nocap)
    ], check=True)

    final_video_mp4 = OUT_DIR / "gta6_fixed_remastered.mp4"
    ass_escaped = str(ass_file).replace("\\", "/").replace(":", "\\:")
    cmd_burn = [
        "ffmpeg", "-y", "-v", "error",
        "-i", str(video_nocap),
        "-i", str(mix_wav),
        "-vf", f"subtitles='{ass_escaped}'",
        "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
        "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k",
        "-shortest", "-movflags", "+faststart",
        str(final_video_mp4)
    ]
    subprocess.run(cmd_burn, check=True)
    logger.info("Successfully produced: %s (%d bytes)", final_video_mp4.name, final_video_mp4.stat().st_size)


if __name__ == "__main__":
    main()
