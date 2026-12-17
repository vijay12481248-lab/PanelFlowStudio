"""MCP editing tools: edit_audio_clip, edit_voice_expression, separate_stems (spec §4)."""
from __future__ import annotations

from pathlib import Path

from ..dsp.io import read_wav, write_wav
from ..dsp.mixer import separate_stems_stub
from ..dsp.processor import apply_operations
from ..engines import build_engines
from ..paths import MASTERED_DIR, STEMS_DIR, rel, resolve
from ..errors import model_not_found
from .helpers import err, write_recipe


def edit_audio_clip(source_file: str, operations: list[dict], output_name: str | None = None) -> dict:
    try:
        if not operations:
            return {"error_code": "INVALID_INPUT", "message": "operations is empty.", "recoverable": True,
                    "suggested_action": "Provide at least one DSP operation, e.g. [{'op':'trim_silence'}]."}
        x, sr = read_wav(source_file)
        y, applied = apply_operations(x, sr, operations)
        src = resolve(source_file)
        out_name = output_name or f"{src.stem}_edited.wav"
        if not out_name.lower().endswith(".wav"):
            out_name += ".wav"
        out = MASTERED_DIR / Path(out_name).name
        write_wav(out, y, sr)
        recipe = write_recipe(source_file, rel(out), operations)
        return {"output_file": rel(out), "recipe_path": recipe, "applied_ops": applied,
                "duration_sec": float(y.shape[0] / sr), "sample_rate": sr,
                "channels": int(y.shape[1])}
    except Exception as exc:
        return err(exc)


def edit_voice_expression(source_file: str, emotion: str | None = None, style: str | None = None,
                          paralinguistic_tags: list[str] | None = None) -> dict:
    try:
        engines = build_engines()
        eng = engines["step-audio-editx"]
        ok, reason = eng.available()
        if not ok:
            raise model_not_found(eng.name, reason)
        raise model_not_found(eng.name, "Step-Audio-EditX install present but its editor backend is not wired in this environment; see README.")
    except Exception as exc:
        return err(exc)


def separate_stems(source_file: str, model: str = "htdemucs") -> dict:
    try:
        stems = separate_stems_stub(source_file)
        return {"stems": stems, "lineage_parent": rel(source_file), "model": model}
    except Exception as exc:
        return err(exc)
