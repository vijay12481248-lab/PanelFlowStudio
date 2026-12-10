"""The voice references a narration run may use, resolved by name and nothing else.

Qwen3-TTS clones the voice of a reference recording, so the available voices are exactly
the files in the reference folder. `engine.audio.synthesis.resolve_voice_reference` guesses
by substring ("any name containing 'male' is Marcus"), which is how three different
characters end up sounding like the narrator. Narration must not guess: a voice id either
names a file, or it does not exist and the caller has to deal with that.

A voice id is the file stem: `marcus_male`, `aria_female_narrator`, `seraphina_low`.
"""
from __future__ import annotations

import json
import os
from functools import lru_cache
from pathlib import Path

from engine.narration.runtime.roles import load_tts_config

AUDIO_SUFFIXES = (".wav", ".mp3", ".flac", ".m4a", ".ogg")


def reference_dir() -> Path:
    """Where the reference clips live: the configured folder, else the app-data default."""
    configured = os.environ.get("PANELFLOW_VOICE_REF_DIR") or os.environ.get("PANELFLOW_VOICE_REFERENCE_DIR") or ""
    if configured.strip() and Path(configured).is_dir():
        return Path(configured)
    from engine.system.setup import get_voice_reference_dir

    return Path(get_voice_reference_dir())


@lru_cache(maxsize=8)
def _index(folder: str, _mtime: float) -> dict[str, Path]:
    out: dict[str, Path] = {}
    for path in sorted(Path(folder).iterdir()):
        if path.is_file() and path.suffix.lower() in AUDIO_SUFFIXES:
            out.setdefault(path.stem, path)  # first suffix wins, and the listing is sorted
    return out


def available(engine: str | None = None) -> dict[str, Path]:
    """Every reference clip on disk, by voice id. Cached on the folder's modification time."""
    folder = reference_dir()
    if not folder.is_dir():
        return {}
    try:
        stamp = folder.stat().st_mtime
    except OSError:
        return {}
    return dict(_index(str(folder), stamp))


def uses_reference_voices(engine: str | None = None) -> bool:
    """True when the configured engine clones a reference rather than naming a preset voice."""
    engine = engine if engine is not None else load_tts_config().model
    return "qwen" in (engine or "").lower()


def resolve(voice_id: str, engine: str | None = None) -> Path | None:
    """The reference clip a voice id names, or None.

    For a reference-cloning engine this is strict: no fuzzy matching, no silent substitution.
    A preset-voice engine (Kokoro) resolves through its own voice names, so the answer here
    is None and the caller keeps the name for that engine.
    """
    if not voice_id:
        return None
    direct = Path(voice_id)
    if direct.is_file() and direct.suffix.lower() in AUDIO_SUFFIXES:
        return direct
    return available(engine).get(Path(voice_id).stem)


def can_speak(voice_id: str, engine: str | None = None) -> bool:
    """Whether this voice can actually read a line on the configured engine."""
    if not uses_reference_voices(engine):
        return bool(voice_id)
    return resolve(voice_id, engine) is not None


def describe(engine: str | None = None) -> dict:
    """A small report for the run log and the Settings screen."""
    refs = available(engine)
    return {
        "engine": engine if engine is not None else load_tts_config().model,
        "reference_voices": sorted(refs),
        "count": len(refs),
        "folder": str(reference_dir()),
    }


def write_report(path: Path, engine: str | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(describe(engine), ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)
