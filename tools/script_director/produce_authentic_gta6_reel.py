"""Produce Authentic GTA 6 Vice City Reel with 100% Character Consistency and Zero Anime.

Enforces:
1. Authentic Rockstar Games GTA VI loading screen art style (negative: anime, manga, stickman).
2. Verbatim invariant character anchor (Marcus: 22yo, fade haircut, stubble, turquoise Miami floral shirt, silver chain).
3. Locked base seed for face & wardrobe continuity across all 5 shots.
4. Voice narration via Qwen3-TTS, cartoon SFX, music mix, and neon subtitle burn into final MP4.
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

from engine.comfyui import ComfyUIClient, ComfyWorkflowRegistry
from engine.comfyui.art import ArtEngine

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("gta6_authentic")

VOICE_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "PanelFlow Studio" / "voice_references"
QWEN_PY = Path(os.environ.get("PANELFLOW_QWEN3_TTS_PYTHON", r"D:\Tools\Qwen3-TTS\.venv\Scripts\python.exe"))
QWEN_RUNNER = Path(os.environ.get("PANELFLOW_QWEN3_TTS_RUNNER", r"D:\Tools\Qwen3-TTS\runner.py"))
SR = 48000
W, H = 1080, 1920

GTA6_STYLE = (
    "Grand Theft Auto VI official loading screen concept art, Rockstar Games promotional artwork, "
    "stylized digital illustration, bold graphic novel linework, gritty realistic human proportions, "
    "hyper-saturated Miami Vice sunset lighting with warm golden rim light, deep magenta and turquoise neon accents, "
    "sharp digital painting, Vice City street culture aesthetic, 8k keyframe"
)

NEGATIVE_PROMPT = (
    "anime, manga, cartoon doodle, stickman, chibi, 3d render, extra limbs, deformed fingers, low quality, blurry"
)

MARCUS_ANCHOR = (
    "the exact same young man named Marcus: 22 years old, athletic build, short textured dark taper fade haircut, "
    "sharp jawline with light beard stubble, intense dark brown eyes, wearing an open turquoise Miami floral resort shirt "
    "over a white ribbed tank top, silver chain necklace"
)

SHOT_SPECS = [
    {
        "id": "s1",
        "action": "sitting on a modern sofa in a Vice City apartment at midnight holding a black game controller with both hands, glowing TV casting cyan light across the room, wide excited smile",
        "speaker": "Marcus",
        "voice_ref": "marcus_male.wav",
        "line": "POV: You told yourself 'just one more minute' an hour ago.",
        "motion": "push",
        "sfx": "scratch",
    },
    {
        "id": "s2",
        "action": "standing in his Vice City apartment in bright morning sunlight, holding a smartphone to his ear with one hand, shocked wide-eyed expression looking at the wall clock",
        "speaker": "Marcus",
        "voice_ref": "marcus_male.wav",
        "line": "Now it is 2:00 AM, and your brain decides it is showtime.",
        "motion": "pull",
        "sfx": "ring",
    },
    {
        "id": "s3",
        "action": "intimate portrait holding smartphone to ear, listening intently to the speaker call with raised nervous eyebrows and tense jawline, apartment window behind him",
        "speaker": "Boss",
        "voice_ref": "aria_female.wav",
        "line": "Suddenly you are rehearsing arguments from seventh grade.",
        "motion": "push",
        "sfx": "boing",
    },
    {
        "id": "s4",
        "action": "standing near the window pointing outside in utter disbelief, mouth slightly agape, bright morning palm trees and tropical lawn visible outside",
        "speaker": "Marcus",
        "voice_ref": "marcus_male.wav",
        "line": "Then you realize: tomorrow's alarm goes off in three hours.",
        "motion": "pan_left",
        "sfx": "splash",
    },
    {
        "id": "s5",
        "action": "close-up portrait looking straight toward the camera with a deadpan comedic smirk, smartphone still held to ear, giving a calm single nod",
        "speaker": "Boss",
        "voice_ref": "aria_female.wav",
        "line": "Good night to everyone except my circadian rhythm. Tag a night owl.",
        "motion": "pull",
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


def create_ken_burns_clip(image_path: Path, audio_path: Path, out_clip: Path, motion_type: str = "push") -> None:
    data, sr = sf.read(str(audio_path))
    dur = len(data) / sr + 0.35

    if motion_type == "push":
        vf = f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920," \
             f"zoompan=z='min(zoom+0.0012,1.12)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={int(dur * 30)}:s=1080x1920:fps=30"
    elif motion_type == "pull":
        vf = f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920," \
             f"zoompan=z='if(lte(zoom,1.0),1.15,max(1.001,zoom-0.0012))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={int(dur * 30)}:s=1080x1920:fps=30"
    elif motion_type == "pan_left":
        vf = f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920," \
             f"zoompan=z=1.08:x='iw*0.1*(on/{int(dur*30)})':y='ih/2-(ih/zoom/2)':d={int(dur * 30)}:s=1080x1920:fps=30"
    else:
        vf = f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920," \
             f"zoompan=z='min(zoom+0.0008,1.08)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={int(dur * 30)}:s=1080x1920:fps=30"

    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-loop", "1", "-i", str(image_path),
        "-vf", vf,
        "-t", f"{dur:.3f}",
        "-pix_fmt", "yuv420p",
        "-c:v", "libx264", "-preset", "fast", "-crf", "18",
        str(out_clip)
    ]
    subprocess.run(cmd, check=True)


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
    out_dir = ROOT / "output" / "reels" / "gta6_authentic_consistent"
    out_dir.mkdir(parents=True, exist_ok=True)
    img_dir = out_dir / "panels"
    img_dir.mkdir(parents=True, exist_ok=True)
    audio_dir = out_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)
    seg_dir = out_dir / "seg"
    seg_dir.mkdir(parents=True, exist_ok=True)

    client = ComfyUIClient()
    reg = ComfyWorkflowRegistry(client)
    art_engine = ArtEngine(client, reg)

    base_seed = 8888

    # Reuse verified test keyframes for s1 and s2 if available
    test_dir = ROOT / "output" / "test_gta6_consistency"
    if (test_dir / "shot1_bedroom.png").exists() and not (img_dir / "s1.png").exists():
        (img_dir / "s1.png").write_bytes((test_dir / "shot1_bedroom.png").read_bytes())
        logger.info("Imported verified shot1_bedroom.png -> s1.png")
    if (test_dir / "shot2_shock.png").exists() and not (img_dir / "s2.png").exists():
        (img_dir / "s2.png").write_bytes((test_dir / "shot2_shock.png").read_bytes())
        logger.info("Imported verified shot2_shock.png -> s2.png")

    logger.info("================================================================================")
    logger.info("STAGE 1: RENDERING 5 CONSISTENT GTA 6 KEYFRAMES ON RTX 5060 TI")
    logger.info("================================================================================")
    for spec in SHOT_SPECS:
        target_png = img_dir / f"{spec['id']}.png"
        if target_png.exists() and target_png.stat().st_size > 50000:
            logger.info("Keyframe %s exists (%d bytes)", target_png.name, target_png.stat().st_size)
            continue

        prompt = f"{GTA6_STYLE}. Characters: {MARCUS_ANCHOR}. Scene: {spec['action']}."
        logger.info("Rendering %s with prompt: %s", spec['id'], prompt[:140] + "...")
        t0 = time.monotonic()
        img = art_engine.generate(
            prompt=prompt,
            negative_prompt=NEGATIVE_PROMPT,
            width=768,
            height=1344,
            seed=base_seed,  # Locked base seed for face & character continuity
            prefix=f"gta6_authentic_{spec['id']}",
            workflow_id="zimage_turbo",
            timeout=300.0,
        )
        elapsed = time.monotonic() - t0
        target_png.write_bytes(img.png)
        logger.info("  -> Rendered %s on RTX 5060 Ti in %.1fs (%d bytes)", target_png.name, elapsed, len(img.png))

    logger.info("================================================================================")
    logger.info("STAGE 2: VOICE SYNTHESIS VIA QWEN3-TTS")
    logger.info("================================================================================")
    for spec in SHOT_SPECS:
        target_wav = audio_dir / f"{spec['id']}.wav"
        if target_wav.exists() and target_wav.stat().st_size > 1000:
            logger.info("Audio %s exists (%d bytes)", target_wav.name, target_wav.stat().st_size)
            continue
        ref_voice = VOICE_DIR / spec["voice_ref"]
        cmd = [
            str(QWEN_PY), str(QWEN_RUNNER), "synth",
            "--text", spec["line"],
            "--output", str(target_wav),
            "--ref-audio", str(ref_voice),
            "--language", "English",
        ]
        t0 = time.monotonic()
        subprocess.run(cmd, check=True)
        logger.info("  -> Synthesized %s in %.1fs (%d bytes)", target_wav.name, time.monotonic() - t0, target_wav.stat().st_size)

    logger.info("================================================================================")
    logger.info("STAGE 3: AUDIO-VISUAL MIXING, SFX SYNTHESIS & VIDEO ASSEMBLY")
    logger.info("================================================================================")
    timeline_events = []
    curr_time = 0.0
    voice_track = []
    sfx_track = []
    seg_files = []

    for spec in SHOT_SPECS:
        panel_path = img_dir / f"{spec['id']}.png"
        audio_path = audio_dir / f"{spec['id']}.wav"
        seg_clip = seg_dir / f"{spec['id']}.mp4"

        create_ken_burns_clip(panel_path, audio_path, seg_clip, motion_type=spec["motion"])
        seg_files.append(seg_clip)

        v_data, _ = sf.read(str(audio_path), dtype="float32")
        if v_data.ndim > 1:
            v_data = v_data.mean(axis=1)
        v_dur = len(v_data) / SR
        shot_dur = v_dur + 0.35

        style = "Punchline" if spec["id"] == "s5" else ("Boss" if spec["speaker"] == "Boss" else "Marcus")
        timeline_events.append({
            "start": curr_time + 0.1,
            "end": curr_time + v_dur + 0.2,
            "speaker": spec["speaker"],
            "text": spec["line"],
            "style": style,
        })

        v_padded = np.zeros(int(shot_dur * SR), dtype=np.float32)
        v_padded[int(0.12 * SR): int(0.12 * SR) + len(v_data)] = v_data[:len(v_padded) - int(0.12 * SR)]
        voice_track.append(v_padded)

        sfx_data = generate_synthesized_sfx(spec["sfx"], duration_s=min(0.6, shot_dur))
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

    final_video_mp4 = out_dir / "gta6_authentic_consistent.mp4"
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
    logger.info("PRODUCTION COMPLETED IN %.1fs! OUTPUT: %s (%d bytes)", total_time, final_video_mp4.name, final_video_mp4.stat().st_size)
    logger.info("================================================================================")


if __name__ == "__main__":
    main()
