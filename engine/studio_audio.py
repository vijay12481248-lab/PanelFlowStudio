"""Music and speech jobs for the AI Game Studio, run through the engine's job queue (so the VRAM gate and the job history apply).

Music is ACE-Step 1.5 (its own local API server, started by the provider when needed); speech is Kokoro-82M in-process. Both
persist the result as a project asset with its provenance, like the ComfyUI jobs. Hugging Face runs offline, so a missing
weight is an error and never a silent download.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import subprocess
import tempfile
import time
import urllib.parse
import uuid
from pathlib import Path
from typing import Any

import numpy as np
from sqlalchemy.orm import Session

from engine.database.models import AssetRecord, ProjectRecord
from engine.jobs.workflow import register_operation_factory
from engine.security.paths import open_contained_output, resolve_contained_path

MUSIC_JOB_TYPE = "STUDIO_MUSIC_GENERATION"
SPEECH_JOB_TYPE = "STUDIO_SPEECH_GENERATION"
MUSIC_VRAM_MB = 3000   # measured 2026-11-13: ACE-Step turbo raised GPU use by 2.1 GB (a 24 s take, cold start 152 s); the gate admits on this number
SPEECH_VRAM_MB = 1500  # Kokoro-82M: measured +1.2 GB (a 5 s line, 14 s)
KOKORO_SR = 24000
SPEECH_PROVIDERS = ("kokoro", "qwen3_tts")
QWEN3_TTS_VRAM_MB = 5000  # an estimate until measured (1.7B model in bf16); the first live run replaces it
QWEN3_TTS_PYTHON = Path(os.environ.get("PANELFLOW_QWEN3_TTS_PYTHON", r"D:\Tools\Qwen3-TTS\.venv\Scripts\python.exe"))
QWEN3_TTS_RUNNER = Path(os.environ.get("PANELFLOW_QWEN3_TTS_RUNNER", r"D:\Tools\Qwen3-TTS\runner.py"))
VOICE_REFERENCE_DIR = Path(os.environ.get("PANELFLOW_VOICE_REFERENCE_DIR", "")) if os.environ.get("PANELFLOW_VOICE_REFERENCE_DIR") else Path(os.environ.get("LOCALAPPDATA", "")) / "PanelFlow Studio" / "voice_references"


class StudioAudioError(RuntimeError):
    """Raised when studio audio cannot be generated or persisted."""


def _project(db: Session, project_id: str) -> tuple[ProjectRecord, Path]:
    project = db.query(ProjectRecord).filter(ProjectRecord.id == project_id).first()
    if not project:
        raise StudioAudioError("Project not found")
    return project, Path(str(project.workspace_path))


def _persist(db: Session, project_id: str, workspace: Path, wav: bytes, asset_type: str, provenance: dict[str, Any]) -> dict[str, Any]:
    import soundfile as sf

    info = sf.info(io.BytesIO(wav))
    if info.frames <= 0:
        raise StudioAudioError("the generated audio is empty")
    asset_id = str(uuid.uuid4())
    filename = f"{asset_id}.wav"
    relative = Path("generated") / "studio_audio" / filename
    target = resolve_contained_path(workspace, relative)
    target.parent.mkdir(parents=True, exist_ok=True)
    with open_contained_output(workspace, relative, exclusive=True) as out:
        out.write(wav)
    sha256 = hashlib.sha256(wav).hexdigest()
    db.add(AssetRecord(id=asset_id, project_id=project_id, asset_type=asset_type, filename=filename, relative_path=relative.as_posix(),
                       content_type="audio/wav", byte_size=len(wav), sha256=sha256, status="READY",
                       provenance={**provenance, "seconds": round(info.frames / info.samplerate, 3), "sample_rate": info.samplerate, "channels": info.channels}))
    db.commit()
    return {"asset_id": asset_id, "relative_path": relative.as_posix(), "filename": filename, "content_type": "audio/wav", "byte_size": len(wav),
            "sha256": sha256, "seconds": round(info.frames / info.samplerate, 3), "sample_rate": info.samplerate}


def generate_music_operation(db: Session, progress, is_cancelled, *, project_id: str, prompt: str, seconds: float, bpm: int, key_scale: str, seed: int,
                             model: str = "acestep-v15-turbo", inference_steps: int = 8) -> dict[str, Any]:
    from engine.audio.providers.ace_step import ACEStepProvider  # lazy: heavy

    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    _, workspace = _project(db, project_id)
    music_dir = workspace / "audio" / "music"
    music_dir.mkdir(parents=True, exist_ok=True)
    try:
        take = ACEStepProvider().generate_music_take(project_id=project_id, cue_id=f"studio_{seed}", workspace_music_dir=music_dir, prompt=prompt,
                                                     audio_duration=seconds, bpm=bpm, key_scale=key_scale, seed=seed, use_random_seed=False,
                                                     inference_steps=inference_steps, model=model, progress_cb=progress, cancel_check=is_cancelled)
    except Exception as exc:  # the provider raises ConnectionError, TimeoutError, cancellation: all become one job failure with the reason
        raise StudioAudioError(f"ACE-Step: {exc}") from exc
    wav = Path(take.audio_file_path).read_bytes()
    result = _persist(db, project_id, workspace, wav, "STUDIO_MUSIC", {"provider": "ace_step", "model": model, "prompt": prompt, "bpm": bpm,
                                                                         "key_scale": key_scale, "seed": seed, "requested_seconds": seconds})
    progress(1.0, "Music take persisted")
    return result


def generate_speech_operation(db: Session, progress, is_cancelled, *, project_id: str, text: str, voice: str, speed: float,
                             provider: str = "kokoro", language: str = "English") -> dict[str, Any]:
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
    if provider == "qwen3_tts":
        return _qwen3_speech(db, progress, is_cancelled, project_id, text, voice, language)
    if provider != "kokoro":
        raise StudioAudioError(f"unknown speech provider '{provider}'; known: {', '.join(SPEECH_PROVIDERS)}")
    import soundfile as sf
    from kokoro import KPipeline

    _, workspace = _project(db, project_id)
    if is_cancelled():
        raise StudioAudioError("Speech generation cancelled before it started")
    progress(0.1, f"Speaking with Kokoro voice {voice}")
    try:
        pipe = KPipeline(lang_code=voice[0])  # 'a' American, 'b' British: the voice name's first letter
        chunks = [np.asarray(a.detach().cpu() if hasattr(a, "detach") else a) for _, _, a in pipe(text, voice=voice, speed=speed)]
    except Exception as exc:
        raise StudioAudioError(f"Kokoro: {exc}") from exc
    if not chunks:
        raise StudioAudioError(f"Kokoro produced no audio for '{text[:40]}'")
    buf = io.BytesIO()
    sf.write(buf, np.concatenate(chunks), KOKORO_SR, format="WAV", subtype="PCM_16")
    result = _persist(db, project_id, workspace, buf.getvalue(), "STUDIO_SPEECH", {"provider": "kokoro", "model": "kokoro-82m", "voice": voice, "speed": speed, "text": text})
    progress(1.0, "Speech persisted")
    return result


CANONICAL_VOICE_NAMES = {
    "marcus_male", "marcus_deep", "marcus_young", "marcus_boy", "marcus_male_cinematic",
    "aria_female", "aria_female_narrator", "aria_bright", "aria_low",
    "seraphina_female", "seraphina_female_cinematic", "seraphina_low", "seraphina_main"
}

CANONICAL_VOICE_INFO: dict[str, dict[str, str]] = {
    "marcus_deep": {
        "name": "Marcus Deep",
        "gender": "Male",
        "timbre": "Deep, resonant cinematic storyteller",
        "transcript": "Some call me nature. Others call me Mother Nature."
    },
    "marcus_male": {
        "name": "Marcus",
        "gender": "Male",
        "timbre": "Standard heroic male protagonist",
        "transcript": "Some call me nature. Others call me Mother Nature."
    },
    "marcus_young": {
        "name": "Marcus Young",
        "gender": "Male",
        "timbre": "Youthful adventurous warrior",
        "transcript": "Some call me nature. Others call me Mother Nature."
    },
    "marcus_boy": {
        "name": "Marcus Boy",
        "gender": "Male",
        "timbre": "Young boy / apprentice protagonist",
        "transcript": "Some call me nature. Others call me Mother Nature."
    },
    "aria_female_narrator": {
        "name": "Aria Narrator",
        "gender": "Female",
        "timbre": "Elegant, measured acoustic warmth narrator",
        "transcript": "The examination and testimony of the experts enabled the commission to conclude that five shots may have been fired."
    },
    "aria_female": {
        "name": "Aria",
        "gender": "Female",
        "timbre": "Clear, expressive female lead",
        "transcript": "The examination and testimony of the experts enabled the commission to conclude that five shots may have been fired."
    },
    "aria_bright": {
        "name": "Aria Bright",
        "gender": "Female",
        "timbre": "Bright, lively female character",
        "transcript": "The examination and testimony of the experts enabled the commission to conclude that five shots may have been fired."
    },
    "aria_low": {
        "name": "Aria Low",
        "gender": "Female",
        "timbre": "Calm, serious female scholar",
        "transcript": "The examination and testimony of the experts enabled the commission to conclude that five shots may have been fired."
    },
    "seraphina_main": {
        "name": "Seraphina",
        "gender": "Female",
        "timbre": "Fierce, dramatic rogue / assassin",
        "transcript": "I sleep with the dagger. If you so much as move to touch me, I will save your manhood. You understand?"
    },
    "seraphina_low": {
        "name": "Seraphina Low",
        "gender": "Female",
        "timbre": "Intimate, tense whisperer",
        "transcript": "I sleep with the dagger. If you so much as move to touch me, I will save your manhood. You understand?"
    },
}


def get_voice_manifest() -> dict[str, Any]:
    manifest_path = VOICE_REFERENCE_DIR / "voice_manifest.json"
    if manifest_path.exists():
        try:
            return json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def save_voice_manifest(manifest: dict[str, Any]) -> None:
    VOICE_REFERENCE_DIR.mkdir(parents=True, exist_ok=True)
    manifest_path = VOICE_REFERENCE_DIR / "voice_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def get_qwen3_voice_profiles() -> list[dict[str, Any]]:
    """List detailed profiles for all registered Qwen3-TTS voices (built-in and custom cloned)."""
    voices = qwen3_voices()
    manifest = get_voice_manifest()
    profiles: list[dict[str, Any]] = []

    for vid, vpath in sorted(voices.items()):
        is_custom = vid not in CANONICAL_VOICE_NAMES
        man_entry = manifest.get(vid, {})
        canon_entry = CANONICAL_VOICE_INFO.get(vid, {})

        display_name = man_entry.get("name") or canon_entry.get("name") or vid.replace("_", " ").title()
        gender = man_entry.get("gender") or canon_entry.get("gender") or ("Female" if "female" in vid or "aria" in vid or "seraphina" in vid else "Male")
        timbre = man_entry.get("description") or canon_entry.get("timbre") or ("Custom cloned voice" if is_custom else "Built-in reference voice")
        transcript = man_entry.get("transcript") or canon_entry.get("transcript") or ""

        duration_s = man_entry.get("duration_s")
        if duration_s is None:
            try:
                import soundfile as sf
                info = sf.info(str(vpath))
                duration_s = round(info.duration, 2)
            except Exception:
                duration_s = 3.0

        sample_url = f"/api/audio/studio/stream?path={urllib.parse.quote(str(vpath.resolve()))}"
        profiles.append({
            "id": vid,
            "name": display_name,
            "filename": vpath.name,
            "is_custom": is_custom,
            "gender": gender,
            "timbre": timbre,
            "ref_text": transcript,
            "duration_s": duration_s,
            "sample_url": sample_url,
        })
    return profiles


def register_cloned_voice(
    file_bytes: bytes,
    name: str,
    transcript: str = "",
    gender: str = "Neutral",
    description: str = "",
) -> dict[str, Any]:
    """Register a new cloned voice reference for Qwen3-TTS zero-shot voice cloning."""
    safe_name = re.sub(r"[^a-z0-9_]", "", name.lower().replace(" ", "_")).strip("_")
    if not safe_name:
        raise ValueError("Invalid voice name. Please use alphanumeric characters and underscores.")
    if safe_name in CANONICAL_VOICE_NAMES:
        raise ValueError(f"'{safe_name}' is a protected built-in voice name. Please choose a custom name.")

    VOICE_REFERENCE_DIR.mkdir(parents=True, exist_ok=True)
    target_wav = VOICE_REFERENCE_DIR / f"{safe_name}.wav"

    with tempfile.TemporaryDirectory() as td:
        in_file = Path(td) / "input_raw"
        in_file.write_bytes(file_bytes)
        cmd = [
            "ffmpeg", "-y", "-v", "error",
            "-i", str(in_file),
            "-ac", "1",
            "-ar", "24000",
            str(target_wav),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0 or not target_wav.exists():
            raise RuntimeError(f"Audio conversion to 24kHz mono WAV failed: {res.stderr or 'unknown error'}")

    dur_s = 0.0
    try:
        import soundfile as sf
        info = sf.info(str(target_wav))
        dur_s = round(info.duration, 2)
    except Exception:
        dur_s = 3.0

    manifest = get_voice_manifest()
    manifest[safe_name] = {
        "name": name.strip() or safe_name,
        "gender": gender,
        "transcript": transcript.strip(),
        "description": description.strip(),
        "is_custom": True,
        "created_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "duration_s": dur_s,
    }
    save_voice_manifest(manifest)

    sample_url = f"/api/audio/studio/stream?path={urllib.parse.quote(str(target_wav.resolve()))}"
    return {
        "id": safe_name,
        "name": manifest[safe_name]["name"],
        "filename": target_wav.name,
        "gender": gender,
        "is_custom": True,
        "ref_text": transcript.strip(),
        "description": description.strip(),
        "duration_s": dur_s,
        "sample_url": sample_url,
    }


def delete_cloned_voice(name: str) -> bool:
    """Delete a custom cloned voice reference."""
    safe_name = name.lower().strip()
    if safe_name in CANONICAL_VOICE_NAMES:
        raise ValueError(f"Cannot delete built-in canonical voice '{name}'")
    manifest = get_voice_manifest()
    wav_path = VOICE_REFERENCE_DIR / f"{safe_name}.wav"
    mp3_path = VOICE_REFERENCE_DIR / f"{safe_name}.mp3"
    deleted = False
    if wav_path.exists():
        wav_path.unlink()
        deleted = True
    if mp3_path.exists():
        mp3_path.unlink()
        deleted = True
    if safe_name in manifest:
        del manifest[safe_name]
        save_voice_manifest(manifest)
        deleted = True
    return deleted


def synthesize_test_speech(voice: str, text: str, language: str = "English") -> dict[str, Any]:
    """Synthesize test speech using Qwen3-TTS with zero-shot voice cloning."""
    voices = qwen3_voices()
    if voice not in voices:
        raise ValueError(f"Voice '{voice}' not found in Qwen3-TTS references. Available: {', '.join(sorted(voices.keys()))}")
    if not (QWEN3_TTS_PYTHON.exists() and QWEN3_TTS_RUNNER.exists()):
        raise RuntimeError(f"Qwen3-TTS runner not found ({QWEN3_TTS_PYTHON} / {QWEN3_TTS_RUNNER})")

    manifest = get_voice_manifest()
    ref_text = manifest.get(voice, {}).get("transcript") or CANONICAL_VOICE_INFO.get(voice, {}).get("transcript")

    samples_dir = Path("output/studio_audio_samples")
    samples_dir.mkdir(parents=True, exist_ok=True)
    text_hash = hashlib.sha256(f"{voice}:{text}:{language}".encode()).hexdigest()[:12]
    out_file = samples_dir / f"test_{voice}_{text_hash}.wav"

    cmd = [
        str(QWEN3_TTS_PYTHON), str(QWEN3_TTS_RUNNER), "synth",
        "--text", text,
        "--output", str(out_file),
        "--ref-audio", str(voices[voice]),
        "--language", language,
    ]
    if ref_text:
        cmd += ["--ref-text", ref_text]

    env = {**os.environ, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "PYTHONIOENCODING": "utf-8"}
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)
    if proc.returncode != 0 or not out_file.exists():
        err_msg = (proc.stderr or proc.stdout or "").strip()
        filtered = "\n".join(l for l in err_msg.splitlines() if not any(w in l for w in ("Warning: flash-attn", "SoX could not be found")))
        raise RuntimeError(f"Qwen3-TTS synthesis failed: {filtered[-300:].strip() or 'process error'}")

    dur_s = 0.0
    try:
        import soundfile as sf
        info = sf.info(str(out_file))
        dur_s = round(info.duration, 2)
    except Exception:
        dur_s = 3.0

    sample_url = f"/api/audio/studio/stream?path={urllib.parse.quote(str(out_file.resolve()))}"
    return {
        "success": True,
        "voice": voice,
        "text": text,
        "duration_s": dur_s,
        "sample_rate": 24000,
        "file_url": sample_url,
        "file_path": str(out_file.resolve()),
    }


def qwen3_voices() -> dict[str, Path]:
    """Voice name -> reference clip. Qwen3-TTS clones the voice of a reference recording, so the available voices are the files in the reference folder."""
    if not VOICE_REFERENCE_DIR.is_dir():
        return {}
    return {f.stem: f for f in sorted(VOICE_REFERENCE_DIR.iterdir()) if f.suffix.lower() in (".wav", ".mp3")}


def _qwen3_speech(db: Session, progress, is_cancelled, project_id: str, text: str, voice: str, language: str) -> dict[str, Any]:
    """Qwen3-TTS 1.7B through its own runner and virtualenv (the same runner the engine's narration uses)."""
    import json
    import subprocess
    import tempfile

    _, workspace = _project(db, project_id)
    voices = qwen3_voices()
    if voice not in voices:
        raise StudioAudioError(f"Qwen3-TTS has no voice '{voice}'; reference voices on disk: {', '.join(voices) or 'none'}")
    if not (QWEN3_TTS_PYTHON.exists() and QWEN3_TTS_RUNNER.exists()):
        raise StudioAudioError(f"Qwen3-TTS runner not found ({QWEN3_TTS_PYTHON} / {QWEN3_TTS_RUNNER})")
    if is_cancelled():
        raise StudioAudioError("Speech generation cancelled before it started")
    progress(0.1, f"Speaking with Qwen3-TTS, voice {voice}")

    manifest = get_voice_manifest()
    ref_text = manifest.get(voice, {}).get("transcript") or CANONICAL_VOICE_INFO.get(voice, {}).get("transcript")

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "line.wav"
        env = {**os.environ, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1", "PYTHONIOENCODING": "utf-8"}
        proc = None
        cmd = [
            str(QWEN3_TTS_PYTHON), str(QWEN3_TTS_RUNNER), "synth",
            "--text", text,
            "--output", str(out),
            "--ref-audio", str(voices[voice]),
            "--language", language,
        ]
        if ref_text:
            cmd += ["--ref-text", ref_text]

        for attempt in range(2):
            proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=900, env=env)
            if proc.returncode == 0 and out.exists():
                break
            if attempt == 0 and proc.returncode in (-1073741819, 3221225477, 1):
                import time
                time.sleep(1.0)
                continue
            break

        if proc.returncode != 0 or not out.exists():
            err_msg = (proc.stderr or proc.stdout or "").strip()
            filtered = "\n".join(l for l in err_msg.splitlines() if not any(w in l for w in ("Warning: flash-attn", "SoX could not be found", "'sox' is not recognized")))
            err_detail = filtered[-300:].strip() or err_msg[-300:].strip() or f"process exited with code {proc.returncode}"
            raise StudioAudioError(f"Qwen3-TTS: {err_detail}")
        wav = out.read_bytes()
    result = _persist(db, project_id, workspace, wav, "STUDIO_SPEECH", {"provider": "qwen3_tts", "model": "qwen3-tts-12hz-1.7b-base", "voice": voice,
                                                                         "language": language, "text": text})
    progress(1.0, "Speech persisted")
    return result


def build_music_operation(project_id: str, payload: dict[str, Any]):
    return lambda db, progress, is_cancelled: generate_music_operation(
        db, progress, is_cancelled, project_id=project_id, prompt=payload["prompt"], seconds=payload["seconds"], bpm=payload["bpm"],
        key_scale=payload["key_scale"], seed=payload["seed"], model=payload.get("model", "acestep-v15-turbo"), inference_steps=payload.get("inference_steps", 8))


def build_speech_operation(project_id: str, payload: dict[str, Any]):
    return lambda db, progress, is_cancelled: generate_speech_operation(
        db, progress, is_cancelled, project_id=project_id, text=payload["text"], voice=payload["voice"], speed=payload["speed"],
        provider=payload.get("provider", "kokoro"), language=payload.get("language", "English"))


register_operation_factory(MUSIC_JOB_TYPE, build_music_operation)
register_operation_factory(SPEECH_JOB_TYPE, build_speech_operation)
