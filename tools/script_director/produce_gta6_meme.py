"""Autonomous End-to-End GTA 6 Meme Reel Production.

Drives the 3-Tier Showrunner Agent system on a trending GTA 6 meme concept:
1. Research & intake: Trending GTA 6 meme concept.
2. 3-Tier Showrunner Collaboration:
   - Prompt Director (Technical constraints, WPS ceiling, positive prompt rules)
   - Director (Directorial brief, treatment critique, shot blueprint, micro-expressions)
   - Scriptwriter (Treatment, characters, Hollywood Courier screenplay, Fountain)
   - Prompt Director (Master compilation bundle, positive image prompts, audio timing)
3. Self-Review & Quality Audit:
   - Pacing compliance
   - Words-per-second (WPS <= 2.8) ceiling check
   - Zero camera words in image prompts compliance
   - Visual style adherence (Stylized Vice City Graphic Novel - NOT stickman!)
4. Host Hardware Execution (RTX 5060 Ti):
   - Qwen3-TTS voice narration synthesis (Marcus + Boss voices)
   - ComfyUI ArtEngine keyframe generation
   - Audio-visual mix, camera movement, transitions, and subtitle burning
   - Export to final .mp4 video
"""
from __future__ import annotations

import argparse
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
from engine.script_director.collab import ScriptDirectorCollaborator
from engine.script_director.adapters import screenplay_to_reel_spec
from engine.script_director.models import TargetFormat

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("gta6_production")

VOICE_DIR = Path(os.environ.get("LOCALAPPDATA", "")) / "PanelFlow Studio" / "voice_references"
QWEN_PY = Path(os.environ.get("PANELFLOW_QWEN3_TTS_PYTHON", r"D:\Tools\Qwen3-TTS\.venv\Scripts\python.exe"))
QWEN_RUNNER = Path(os.environ.get("PANELFLOW_QWEN3_TTS_RUNNER", r"D:\Tools\Qwen3-TTS\runner.py"))
SR = 48000
W, H = 1080, 1920


def generate_synthesized_sfx(name: str, duration_s: float = 0.5) -> np.ndarray:
    """Offline mathematical audio synthesis for cartoon sound effects."""
    t = np.arange(int(duration_s * SR)) / SR
    if name == "ring":
        # Double phone chirp ring
        x = np.sin(2 * np.pi * 853 * t) * 0.5 + np.sin(2 * np.pi * 960 * t) * 0.5
        pulsing = (np.sin(2 * np.pi * 20 * t) > 0).astype(float)
        return (x * pulsing * 0.6).astype(np.float32)
    elif name == "scratch":
        # Record scratch
        noise = np.random.default_rng(42).standard_normal(t.size)
        x = noise * np.sin(2 * np.pi * (6 + 25 * t) * t) ** 2 * np.exp(-t * 4)
        return (x / (np.abs(x).max() + 1e-9) * 0.6).astype(np.float32)
    elif name == "boing":
        # Comedy boing spring
        ph = 2 * np.pi * np.cumsum(180 + 380 * np.abs(np.sin(2 * np.pi * 3.5 * t)) * np.exp(-t * 4)) / SR
        env = np.minimum(t / 0.005, 1) * np.exp(-t * 3.2)
        return (np.sin(ph) * env * 0.7).astype(np.float32)
    elif name == "stinger":
        # Dramatic comedy stinger brass hit
        x = sum(np.sin(2 * np.pi * f * t) for f in (440, 554, 659, 880)) * np.exp(-t * 3.5)
        return (x / (np.abs(x).max() + 1e-9) * 0.75).astype(np.float32)
    elif name == "splash":
        # Water/alligator splash burst
        noise = np.random.default_rng(7).standard_normal(t.size)
        env = np.exp(-t * 6) * np.sin(np.pi * np.clip(t / duration_s, 0, 1)) ** 0.5
        return (noise * env * 0.5).astype(np.float32)
    else:
        # Default gentle pop
        x = np.sin(2 * np.pi * 800 * np.exp(-t * 30)) * np.exp(-t * 15)
        return (x * 0.5).astype(np.float32)


def create_ken_burns_clip(image_path: Path, audio_path: Path, out_clip: Path, motion_type: str = "push") -> None:
    """Renders a dynamic Ken Burns video segment from a keyframe image matching audio duration."""
    import soundfile as sf
    data, sr = sf.read(str(audio_path))
    dur = len(data) / sr + 0.35  # hold tail slightly
    
    # Motion zoom / pan filter
    if motion_type == "push":
        # Slow cinematic push in (1.0 to 1.12x)
        vf = f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920," \
             f"zoompan=z='min(zoom+0.0012,1.12)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={int(dur * 30)}:s=1080x1920:fps=30"
    elif motion_type == "pull":
        # Pull back from 1.15 to 1.0x
        vf = f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920," \
             f"zoompan=z='if(lte(zoom,1.0),1.15,max(1.001,zoom-0.0012))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={int(dur * 30)}:s=1080x1920:fps=30"
    elif motion_type == "pan_left":
        vf = f"scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920," \
             f"zoompan=z=1.08:x='iw*0.1*(on/{int(dur*30)})':y='ih/2-(ih/zoom/2)':d={int(dur * 30)}:s=1080x1920:fps=30"
    else:
        # Subtle drift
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
    """Generates ASS subtitle stream with bold Vice City yellow/cyan glowing captions."""
    header = (
        "[Script Info]\n"
        "ScriptType: v4.00+\n"
        "PlayResX: 1080\n"
        "PlayResY: 1920\n"
        "WrapStyle: 0\n\n"
        "[V4+ Styles]\n"
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding\n"
        "Style: Hook,Impact,115,&H0000E5FF,&H0000E5FF,&H00000000,&H80000000,1,0,0,0,100,100,1,0,1,10,4,8,60,60,250,1\n"
        "Style: Marcus,Impact,96,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,1,0,0,0,100,100,1,0,1,8,3,2,60,60,400,1\n"
        "Style: Boss,Impact,98,&H0050E0FF,&H0050E0FF,&H00000000,&H80000000,1,0,0,0,100,100,1,0,1,9,3,2,60,60,400,1\n"
        "Style: Punchline,Impact,110,&H0000FFEA,&H0000FFEA,&H00000000,&H80000000,1,0,0,0,100,100,1,0,1,12,5,5,80,80,0,1\n\n"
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


def run_gta6_meme_production(
    raw_meme_prompt: str,
    visual_style: str,
    output_dir: Path,
    image_workflow: str = "zimage_turbo",
    max_keyframes: int = 1,
    force_art: bool = False,
) -> Dict[str, Any]:
    output_dir.mkdir(parents=True, exist_ok=True)
    start_time = time.monotonic()

    logger.info("================================================================================")
    logger.info("STAGE 1: 3-TIER SHOWRUNNER AGENT BILATERAL COLLABORATION")
    logger.info("================================================================================")
    logger.info("Input Meme Premise: %s", raw_meme_prompt)
    logger.info("Mandated Visual Style: %s (NOT stickman)", visual_style)

    collab = ScriptDirectorCollaborator()
    pkg = collab.collaborate(
        raw_copy=raw_meme_prompt,
        target_format="vertical_reel_short",
        genre="comedy",
        visual_style=visual_style,
        target_duration_s=25.0,
    )

    # Save screenplays, treatments, presentation and compiled bundle
    (output_dir / "screenplay.txt").write_text(pkg.screenplay.formatted_courier_text, encoding="utf-8")
    (output_dir / "screenplay.fountain").write_text(pkg.screenplay.fountain_text, encoding="utf-8")
    (output_dir / "presentation.md").write_text(pkg.executive_presentation_markdown, encoding="utf-8")
    (output_dir / "compiled_bundle.json").write_text(json.dumps(pkg.compiled_bundle, indent=2), encoding="utf-8")
    (output_dir / "collaboration_transcript.json").write_text(
        json.dumps(pkg.collaboration_transcript.model_dump(), indent=2), encoding="utf-8"
    )

    logger.info("Directorial Brief: '%s' - %s", pkg.directorial_brief.title, pkg.directorial_brief.high_concept)
    logger.info("Screenplay Scenes: %d | Blueprint Shots: %d", len(pkg.screenplay.scenes), len(pkg.shot_blueprint))

    logger.info("================================================================================")
    logger.info("STAGE 2: AGENT SELF-REVIEW & QUALITY AUDIT REPORT")
    logger.info("================================================================================")
    audit = pkg.compiled_bundle.get("audit_report", {})
    logger.info("Self-Review Audit Metrics:")
    logger.info("  - Total Duration Estimate: %.2f s", audit.get("total_duration_estimate", 0.0))
    logger.info("  - Speech Pacing Ceiling (<= 2.8 WPS): %s", audit.get("wps_compliant"))
    logger.info("  - Prompt Framing (Zero Camera Words): %s", audit.get("camera_words_zero_compliant"))
    logger.info("  - Shot Count: %d", audit.get("shot_count", 0))
    logger.info("  - Framing Distribution: %s", json.dumps(audit.get("framing_distribution", {})))

    (output_dir / "audit_report.json").write_text(json.dumps(audit, indent=2), encoding="utf-8")

    logger.info("================================================================================")
    logger.info("STAGE 3: VOICE NARRATION SYNTHESIS (QWEN3-TTS HOST ENGINE)")
    logger.info("================================================================================")
    audio_dir = output_dir / "audio"
    audio_dir.mkdir(parents=True, exist_ok=True)

    shots_data = pkg.compiled_bundle.get("shots", [])
    tts_tasks = []
    marcus_voice = VOICE_DIR / "marcus_male.wav"
    boss_voice = VOICE_DIR / "aria_female.wav"

    for idx, shot in enumerate(shots_data, 1):
        line = shot.get("audio", {}).get("spoken_line", "")
        # Speaker determination:
        speaker = "Boss" if idx in (3, 5) else "Marcus"
        ref_voice = boss_voice if speaker == "Boss" else marcus_voice
        target_wav = audio_dir / f"s{idx}.wav"

        logger.info("Shot %d [%s] Line: \"%s\"", idx, speaker, line)
        if target_wav.exists() and target_wav.stat().st_size > 0:
            logger.info("  -> Audio cached: %s (%d bytes)", target_wav.name, target_wav.stat().st_size)
            continue

        if QWEN_PY.exists() and QWEN_RUNNER.exists() and ref_voice.exists():
            cmd = [
                str(QWEN_PY), str(QWEN_RUNNER), "synth",
                "--text", line,
                "--output", str(target_wav),
                "--ref-audio", str(ref_voice),
                "--language", "English",
            ]
            t0 = time.monotonic()
            proc = subprocess.run(cmd, capture_output=True, text=True)
            elapsed = time.monotonic() - t0
            if proc.returncode == 0 and target_wav.exists() and target_wav.stat().st_size > 0:
                logger.info("  -> Synthesized in %.2fs: %s (%d bytes)", elapsed, target_wav.name, target_wav.stat().st_size)
            else:
                logger.error("  -> TTS Error: %s", proc.stderr.strip() or proc.stdout.strip())
                raise RuntimeError(f"TTS synthesis failed for shot {idx}")
        else:
            raise FileNotFoundError(f"Missing Qwen3-TTS engine or voice references: {ref_voice}")

    logger.info("================================================================================")
    logger.info("STAGE 4: PRODUCTION KEYFRAME RENDERING (COMFYUI ARTENGINE ON RTX 5060 TI)")
    logger.info("================================================================================")
    client = ComfyUIClient()
    reg = ComfyWorkflowRegistry(client)
    art_engine = ArtEngine(client, reg)

    img_dir = output_dir / "panels"
    img_dir.mkdir(parents=True, exist_ok=True)

    rendered_panels = []
    # Render keyframes for shots using the rich Vice City Comic graphic novel style
    for idx, shot in enumerate(shots_data, 1):
        target_png = img_dir / f"s{idx}.png"
        img_info = shot.get("image", {})
        pos_prompt = img_info.get("positive_prompt", pkg.shot_blueprint[idx-1].image_prompt)
        res = img_info.get("resolution", (768, 1344))
        
        # Ensure positive prompt includes the mandated visual style explicitly
        full_prompt = f"{visual_style}. {pos_prompt}"

        logger.info("Shot %d Prompt: %s", idx, full_prompt[:120] + "...")
        if not force_art and target_png.exists() and target_png.stat().st_size > 10000:
            logger.info("  -> Keyframe cached: %s (%d bytes)", target_png.name, target_png.stat().st_size)
            rendered_panels.append(target_png)
            continue

        if idx > max_keyframes:
            # Reuse hero keyframe for remaining shots
            hero_png = img_dir / "s1.png"
            if hero_png.exists() and hero_png.stat().st_size > 10000:
                logger.info("  -> Reusing hero keyframe for Shot %d", idx)
                target_png.write_bytes(hero_png.read_bytes())
                rendered_panels.append(target_png)
                continue

        t0 = time.monotonic()
        art_image = art_engine.generate(
            prompt=full_prompt,
            negative_prompt="",
            width=res[0],
            height=res[1],
            seed=5000 + idx * 77,
            prefix=f"gta6_meme_s{idx}",
            workflow_id=image_workflow,
            timeout=360.0,
        )
        elapsed = time.monotonic() - t0
        target_png.write_bytes(art_image.png)
        logger.info("  -> Rendered Shot %d on RTX 5060 Ti in %.1fs: %s (%dx%d, %d bytes)",
                    idx, elapsed, target_png.name, art_image.width, art_image.height, len(art_image.png))
        rendered_panels.append(target_png)

    logger.info("================================================================================")
    logger.info("STAGE 5: AUDIO-VISUAL MIX, SFX SYNTHESIS & VIDEO ASSEMBLY")
    logger.info("================================================================================")
    seg_dir = output_dir / "seg"
    seg_dir.mkdir(parents=True, exist_ok=True)

    motions = ["push", "pull", "pan_left", "push", "pull"]
    sfx_types = ["ring", "scratch", "boing", "splash", "stinger"]

    timeline_events = []
    curr_time = 0.0
    voice_track = []
    sfx_track = []
    seg_files = []

    for idx in range(1, len(shots_data) + 1):
        panel_path = img_dir / f"s{idx}.png"
        audio_path = audio_dir / f"s{idx}.wav"
        seg_clip = seg_dir / f"s{idx}.mp4"

        # Generate Ken Burns clip
        create_ken_burns_clip(panel_path, audio_path, seg_clip, motion_type=motions[idx-1])
        seg_files.append(seg_clip)

        # Audio duration & timeline calculation
        v_data, _ = sf.read(str(audio_path), dtype="float32")
        if v_data.ndim > 1:
            v_data = v_data.mean(axis=1)
        v_dur = len(v_data) / SR
        shot_dur = v_dur + 0.35

        # Subtitle event
        speaker = "Boss" if idx in (3, 5) else "Marcus"
        line = shots_data[idx-1].get("audio", {}).get("spoken_line", "")
        style = "Punchline" if idx == 5 else ("Boss" if speaker == "Boss" else "Marcus")
        timeline_events.append({
            "start": curr_time + 0.1,
            "end": curr_time + v_dur + 0.2,
            "speaker": speaker,
            "text": line,
            "style": style,
        })

        # Voice audio pad
        v_padded = np.zeros(int(shot_dur * SR), dtype=np.float32)
        v_padded[int(0.12 * SR): int(0.12 * SR) + len(v_data)] = v_data[:len(v_padded) - int(0.12 * SR)]
        voice_track.append(v_padded)

        # SFX synthesis
        sfx_data = generate_synthesized_sfx(sfx_types[idx-1], duration_s=min(0.6, shot_dur))
        s_padded = np.zeros(int(shot_dur * SR), dtype=np.float32)
        s_offset = int((shot_dur - len(sfx_data) / SR - 0.05) * SR)
        if s_offset > 0:
            s_padded[s_offset:s_offset + len(sfx_data)] = sfx_data
        sfx_track.append(s_padded)

        curr_time += shot_dur

    # Concatenate audio tracks
    full_voice = np.concatenate(voice_track)
    full_sfx = np.concatenate(sfx_track)

    # Comedy music bed (from existing approved library bed)
    music_bed_path = ROOT / "output" / "intel_anime" / "r17_lunch_anime" / "audio" / "music" / "music_r16_lunch_thief_t1_1794850694.wav"
    if music_bed_path.exists():
        m_data, m_sr = sf.read(str(music_bed_path), dtype="float32")
        if m_data.ndim > 1:
            m_data = m_data.mean(axis=1)
        if m_sr != SR:
            m_data = np.interp(np.linspace(0, len(m_data) - 1, round(len(m_data) * SR / m_sr)), np.arange(len(m_data)), m_data).astype(np.float32)
        # Loop / trim music
        if len(m_data) < len(full_voice):
            repeats = int(np.ceil(len(full_voice) / len(m_data)))
            m_data = np.tile(m_data, repeats)
        m_data = m_data[:len(full_voice)]
        # Ducking: compress music when voice is speaking
        env = np.convolve(np.abs(full_voice), np.ones(SR // 6) / (SR // 6), mode="same")
        duck = np.clip(env / 0.025, 0, 1)
        gain = 0.22 - 0.14 * np.convolve(duck, np.ones(SR // 4) / (SR // 4), mode="same")
        music_bed = m_data * gain
    else:
        music_bed = np.zeros_like(full_voice)

    final_audio = np.clip(full_voice * 0.95 + full_sfx * 0.45 + music_bed, -1.0, 1.0)
    mix_wav = output_dir / "final_mix.wav"
    sf.write(str(mix_wav), final_audio, SR, subtype="PCM_16")

    # Generate ASS Subtitles
    ass_file = output_dir / "captions.ass"
    ass_file.write_text(build_stylized_ass(timeline_events), encoding="utf-8")

    # Concat video clips
    concat_list = output_dir / "concat.txt"
    concat_list.write_text("\n".join(f"file 'seg/{p.name}'" for p in seg_files), encoding="utf-8")

    video_nocap = output_dir / "video_nocap.mp4"
    subprocess.run([
        "ffmpeg", "-y", "-v", "error",
        "-f", "concat", "-safe", "0",
        "-i", str(concat_list),
        "-c", "copy",
        str(video_nocap)
    ], check=True)

    # Burn subtitles and combine final audio mix
    final_video_mp4 = output_dir / "gta6_florida_fever_meme.mp4"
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
    logger.info("PRODUCTION COMPLETED IN %.1fs!", total_time)
    logger.info("FINAL DELIVERABLE: %s (%d bytes)", final_video_mp4.name, final_video_mp4.stat().st_size)
    logger.info("================================================================================")

    res_dict = {
        "status": "success",
        "package_id": pkg.package_id,
        "title": pkg.directorial_brief.title,
        "high_concept": pkg.directorial_brief.high_concept,
        "total_elapsed_s": total_time,
        "final_video": str(final_video_mp4),
        "final_video_size_bytes": final_video_mp4.stat().st_size,
        "panels": [str(p) for p in rendered_panels],
        "screenplay": str(output_dir / "screenplay.txt"),
        "presentation": str(output_dir / "presentation.md"),
        "audit_report": audit,
    }
    (output_dir / "production_summary.json").write_text(json.dumps(res_dict, indent=2), encoding="utf-8")
    return res_dict


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Produce GTA 6 Meme Reel with 3-Tier Showrunner Agent")
    parser.add_argument(
        "--prompt",
        type=str,
        default=(
            "POV: You played GTA 6 all night until reality and Vice City completely merged. "
            "At 8:00 AM, your boss calls demanding why you are not at work. "
            "You look out your Florida apartment window, and an actual Florida man in neon pink trunks is wrestling an alligator on your front lawn. "
            "You tell your boss you caught GTA 6 Fever and cannot come in. "
            "Then your boss drops the punchline: 'Marcus, look out your window! I am the one wrestling the alligator!'"
        ),
    )
    parser.add_argument(
        "--style",
        type=str,
        default="Stylized Vice City Comic Graphic Novel, saturated neon magenta and cyan sunset lighting, bold stylized ink outlines, dynamic cinematic anime expressions, rich environmental detail with palm trees and neon signs, 8k comic keyframe",
    )
    parser.add_argument(
        "--workflow",
        type=str,
        default="zimage_turbo",
        choices=["zimage_turbo", "hidream_i1_fast"],
    )
    parser.add_argument(
        "--out",
        type=str,
        default="output/reels/gta6_florida_fever",
    )
    parser.add_argument(
        "--max-keyframes",
        type=int,
        default=1,
        help="Number of keyframes to render on GPU before reusing (default 1 for rapid verification)",
    )
    parser.add_argument(
        "--force-art",
        action="store_true",
        help="Force fresh GPU generation of all keyframes, ignoring cache",
    )
    args = parser.parse_args()

    run_gta6_meme_production(
        raw_meme_prompt=args.prompt,
        visual_style=args.style,
        output_dir=ROOT / args.out,
        image_workflow=args.workflow,
        max_keyframes=args.max_keyframes,
        force_art=args.force_art,
    )
