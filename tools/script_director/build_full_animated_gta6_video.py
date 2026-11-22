"""Build Full Animated GTA 6 Video with Real Neural Video Animation and Exact Story Audio.

1. Re-synthesizes all audio lines via Qwen3-TTS to EXACTLY match the GTA 6 Florida meme storyline:
   - Shot 1: Marcus playing at midnight ("Midnight. GTA 6 is finally loaded! Just one more mission and I sleep.")
   - Shot 2: Morning shock ("Wait... 8:00 AM?! The sun is up! I was supposed to be at work an hour ago!")
   - Shot 3: Boss calling ("Marcus! Why are you not in the office?! You missed the morning meeting!")
   - Shot 4: Window excuse ("Boss, I swear, I have an emergency! An actual Florida man is wrestling an alligator on my lawn!")
   - Shot 5: Punchline ("Marcus, look out your window. I AM the one wrestling the alligator! Get in the car!")

2. Generates REAL AI video clips from the consistent GTA 6 keyframes using MiniMax FastH3.
3. Mixes voice stems, cartoon SFX, and ducked comedy music bed.
4. Burns styled subtitles and outputs the complete animated video.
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

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "reels"))

from make_reel import turbo_clip

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("gta6_animated")

VOICE_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "PanelFlow Studio" / "voice_references"
QWEN_PY = Path(os.environ.get("PANELFLOW_QWEN3_TTS_PYTHON", r"D:\Tools\Qwen3-TTS\.venv\Scripts\python.exe"))
QWEN_RUNNER = Path(os.environ.get("PANELFLOW_QWEN3_TTS_RUNNER", r"D:\Tools\Qwen3-TTS\runner.py"))
SR = 48000
W, H = 1080, 1920

SCENES = [
    {
        "id": "s1",
        "panel": "s1.png",
        "speaker": "Marcus",
        "voice_ref": "marcus_male.wav",
        "line": "Midnight. GTA 6 is finally loaded! Just one more mission and I sleep.",
        "motion_prompt": "The young man in turquoise floral shirt smiles widely, laughing and mashing buttons on the black game controller, camera static tripod",
        "sfx": "scratch",
    },
    {
        "id": "s2",
        "panel": "s2.png",
        "speaker": "Marcus",
        "voice_ref": "marcus_male.wav",
        "line": "Wait... 8:00 AM?! The sun is up! I was supposed to be at work an hour ago!",
        "motion_prompt": "The young man looks up in sudden shock, eyes wide, mouth opening in panic as he realizes the time, camera static tripod",
        "sfx": "ring",
    },
    {
        "id": "s3",
        "panel": "s3.png",
        "speaker": "Boss",
        "voice_ref": "aria_female.wav",
        "line": "Marcus! Why are you not in the office?! You missed the morning meeting!",
        "motion_prompt": "The young man holds the phone to his ear, listening with raised nervous eyebrows and tense jawline, eyes darting sideways, camera static tripod",
        "sfx": "boing",
    },
    {
        "id": "s4",
        "panel": "s4.png",
        "speaker": "Marcus",
        "voice_ref": "marcus_male.wav",
        "line": "Boss, I swear, I have an emergency! An actual Florida man is wrestling an alligator on my lawn!",
        "motion_prompt": "The young man gestures excitedly, pointing his finger outside the window in utter disbelief, talking with agitated hand motion, camera static tripod",
        "sfx": "splash",
    },
    {
        "id": "s5",
        "panel": "s5.png",
        "speaker": "Boss",
        "voice_ref": "aria_female.wav",
        "line": "Marcus, look out your window. I AM the one wrestling the alligator! Get in the car!",
        "motion_prompt": "The young man pauses, gives a bewildered deadpan smirk directly toward the camera and slowly nods once, camera static tripod",
        "sfx": "stinger",
    },
]


def generate_synthesized_sfx(name: str, duration_s: float = 0.5) -> np.ndarray:
    t = np.arange(int(duration_s * SR)) / SR
    if name == "ring":
        x = np.sin(2 * np.pi * 853 * t) * 0.5 + np.sin(2 * np.pi * 960 * t) * 0.5
        pulsing = (np.sin(2 * np.pi * 20 * t) > 0).astype(float)
        return (x * pulsing * 0.6).astype(np.float32)
    elif name == "scratch":
        noise = np.random.default_rng(42).standard_normal(t.size)
        x = noise * np.sin(2 * np.pi * (6 + 25 * t) * t) ** 2 * np.exp(-t * 4)
        return (x / (np.abs(x).max() + 1e-9) * 0.6).astype(np.float32)
    elif name == "boing":
        ph = 2 * np.pi * np.cumsum(180 + 380 * np.abs(np.sin(2 * np.pi * 3.5 * t)) * np.exp(-t * 4)) / SR
        env = np.minimum(t / 0.005, 1) * np.exp(-t * 3.2)
        return (np.sin(ph) * env * 0.7).astype(np.float32)
    elif name == "stinger":
        x = sum(np.sin(2 * np.pi * f * t) for f in (440, 554, 659, 880)) * np.exp(-t * 3.5)
        return (x / (np.abs(x).max() + 1e-9) * 0.75).astype(np.float32)
    elif name == "splash":
        noise = np.random.default_rng(7).standard_normal(t.size)
        env = np.exp(-t * 6) * np.sin(np.pi * np.clip(t / duration_s, 0, 1)) ** 0.5
        return (noise * env * 0.5).astype(np.float32)
    else:
        x = np.sin(2 * np.pi * 800 * np.exp(-t * 30)) * np.exp(-t * 15)
        return (x * 0.5).astype(np.float32)


def build_stylized_ass(dialogue_events: List[Dict[str, Any]]) -> str:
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
    start_time = time.monotonic()
    out_dir = ROOT / "output" / "reels" / "gta6_neural_animated"
    out_dir.mkdir(parents=True, exist_ok=True)
    audio_dir = out_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    clips_dir = out_dir / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    seg_dir = out_dir / "seg"
    seg_dir.mkdir(parents=True, exist_ok=True)

    panel_source_dir = ROOT / "output" / "reels" / "gta6_authentic_consistent" / "panels"

    # 1. Synthesize accurate matching audio
    logger.info("================================================================================")
    logger.info("STAGE 1: SYNTHESIZING ACCURATE STORY DIALOGUE VIA QWEN3-TTS")
    logger.info("================================================================================")
    for sc in SCENES:
        target_wav = audio_dir / f"{sc['id']}.wav"
        ref_voice = VOICE_DIR / sc["voice_ref"]
        logger.info("[%s] '%s' -> %s", sc["speaker"], sc["line"], target_wav.name)
        cmd = [
            str(QWEN_PY), str(QWEN_RUNNER), "synth",
            "--text", sc["line"],
            "--output", str(target_wav),
            "--ref-audio", str(ref_voice),
            "--language", "English",
        ]
        t0 = time.monotonic()
        subprocess.run(cmd, check=True)
        logger.info("  -> Synthesized in %.1fs (%d bytes)", time.monotonic() - t0, target_wav.stat().st_size)

    # 2. Render Neural Video Clips via FastH3
    logger.info("================================================================================")
    logger.info("STAGE 2: GENERATING REAL NEURAL VIDEO CLIPS VIA MINIMAX FASTH3 ON GPU")
    logger.info("================================================================================")
    
    # Check if s1 video already exists from our test
    test_s1 = ROOT / "output" / "test_s1_video.mp4"
    if test_s1.exists() and not (clips_dir / "s1.mp4").exists():
        (clips_dir / "s1.mp4").write_bytes(test_s1.read_bytes())
        logger.info("Imported verified test_s1_video.mp4 -> s1.mp4")

    for i, sc in enumerate(SCENES, 1):
        target_clip = clips_dir / f"{sc['id']}.mp4"
        if target_clip.exists() and target_clip.stat().st_size > 50000:
            logger.info("Clip %s already exists (%d bytes)", target_clip.name, target_clip.stat().st_size)
            continue

        panel_path = panel_source_dir / sc["panel"]
        if not panel_path.exists():
            raise FileNotFoundError(f"Missing keyframe panel: {panel_path}")

        logger.info("Generating Neural Video for %s from %s...", sc["id"], panel_path.name)
        logger.info("  Motion Prompt: %s", sc["motion_prompt"])
        t0 = time.monotonic()
        raw_video_bytes = turbo_clip(
            panel=panel_path,
            prompt=sc["motion_prompt"],
            seed=8888 + i * 11,
            tag=f"gta6_anim_{sc['id']}",
        )
        target_clip.write_bytes(raw_video_bytes)
        logger.info("  -> Generated %s in %.1fs (%d bytes)", target_clip.name, time.monotonic() - t0, len(raw_video_bytes))

    # 3. Assemble Video Segments, Mix Audio, Burn Captions
    logger.info("================================================================================")
    logger.info("STAGE 3: AUDIO-VISUAL MIX, SFX SYNTHESIS & FINAL ASSEMBLY")
    logger.info("================================================================================")
    timeline_events = []
    curr_time = 0.0
    voice_track = []
    sfx_track = []
    seg_files = []

    for sc in SCENES:
        clip_path = clips_dir / f"{sc['id']}.mp4"
        audio_path = audio_dir / f"{sc['id']}.wav"
        seg_clip = seg_dir / f"{sc['id']}.mp4"

        # Read audio duration
        v_data, _ = sf.read(str(audio_path), dtype="float32")
        if v_data.ndim > 1:
            v_data = v_data.mean(axis=1)
        v_dur = len(v_data) / SR
        shot_dur = max(3.0, v_dur + 0.35)

        # Scale and pad neural video clip to 1080x1920 matching audio duration
        # Probe clip duration
        out_probe = subprocess.run([
            "ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(clip_path)
        ], capture_output=True, text=True, check=True).stdout.strip()
        c_dur = float(out_probe)

        vf = f"scale={W}:{H}:flags=lanczos,fps=30,setsar=1"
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
            "start": curr_time + 0.1,
            "end": curr_time + v_dur + 0.15,
            "speaker": sc["speaker"],
            "text": sc["line"],
            "style": style,
        })

        v_padded = np.zeros(int(shot_dur * SR), dtype=np.float32)
        v_padded[int(0.12 * SR): int(0.12 * SR) + len(v_data)] = v_data[:len(v_padded) - int(0.12 * SR)]
        voice_track.append(v_padded)

        sfx_data = generate_synthesized_sfx(sc["sfx"], duration_s=min(0.6, shot_dur))
        s_padded = np.zeros(int(shot_dur * SR), dtype=np.float32)
        s_offset = int((shot_dur - len(sfx_data) / SR - 0.05) * SR)
        if s_offset > 0:
            s_padded[s_offset:s_offset + len(sfx_data)] = sfx_data
        sfx_track.append(s_padded)

        curr_time += shot_dur

    full_voice = np.concatenate(voice_track)
    full_sfx = np.concatenate(sfx_track)

    music_bed_path = ROOT / "output" / "intel_anime" / "r17_lunch_anime" / "audio" / "music" / "music_r16_lunch_thief_t1_1794850694.wav"
    if music_bed_path.exists():
        m_data, m_sr = sf.read(str(music_bed_path), dtype="float32")
        if m_data.ndim > 1:
            m_data = m_data.mean(axis=1)
        if m_sr != SR:
            m_data = np.interp(np.linspace(0, len(m_data) - 1, round(len(m_data) * SR / m_sr)), np.arange(len(m_data)), m_data).astype(np.float32)
        if len(m_data) < len(full_voice):
            repeats = int(np.ceil(len(full_voice) / len(m_data)))
            m_data = np.tile(m_data, repeats)
        m_data = m_data[:len(full_voice)]
        env = np.convolve(np.abs(full_voice), np.ones(SR // 6) / (SR // 6), mode="same")
        duck = np.clip(env / 0.025, 0, 1)
        gain = 0.22 - 0.14 * np.convolve(duck, np.ones(SR // 4) / (SR // 4), mode="same")
        music_bed = m_data * gain
    else:
        music_bed = np.zeros_like(full_voice)

    final_audio = np.clip(full_voice * 0.95 + full_sfx * 0.45 + music_bed, -1.0, 1.0)
    mix_wav = out_dir / "final_mix.wav"
    sf.write(str(mix_wav), final_audio, SR, subtype="PCM_16")

    ass_file = out_dir / "captions.ass"
    ass_file.write_text(build_stylized_ass(timeline_events), encoding="utf-8")

    concat_list = out_dir / "concat.txt"
    concat_list.write_text("\n".join(f"file 'seg/{p.name}'" for p in seg_files), encoding="utf-8")

    video_nocap = out_dir / "video_nocap.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-v", "error",
        "-f", "concat", "-safe", "0",
        "-i", str(concat_list),
        "-c", "copy",
        str(video_nocap)
    ], check=True)

    final_video_mp4 = out_dir / "gta6_neural_animated_florida_meme.mp4"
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

    total_time = time.monotonic() - start_time
    logger.info("================================================================================")
    logger.info("FULL ANIMATED PRODUCTION COMPLETED IN %.1fs! OUTPUT: %s (%d bytes)", total_time, final_video_mp4.name, final_video_mp4.stat().st_size)
    logger.info("================================================================================")


if __name__ == "__main__":
    main()
