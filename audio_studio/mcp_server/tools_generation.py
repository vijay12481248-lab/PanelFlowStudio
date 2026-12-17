"""MCP generation tools: generate_sfx, generate_music, generate_voice (spec §4)."""
from __future__ import annotations

import re

from ..engines.base import GenerationRequest
from ..errors import AudioStudioError, model_not_found
from ..paths import RAW_DIR, rel
from .helpers import err, pick_engine

LAYER_HINTS = {
    "transient": "crisp attack transient only, tight 0-80ms impact, high-frequency click, dry",
    "body": "full resonant body and material weight, mid-low frequencies, natural decay",
    "tail": "natural room tail and resonance decay, quiet ending",
    "ambience": "continuous room tone and environmental bed, steady level",
    "oneshot": "single complete sound effect, natural attack and decay",
}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:48] or "take"


async def generate_sfx(prompt: str, duration_sec: float = 5.0, layer_role: str = "oneshot",
                       variations: int = 3, seed: int | None = None, engine: str | None = None) -> dict:
    try:
        if layer_role not in LAYER_HINTS:
            raise AudioStudioError("INVALID_INPUT", f"Unknown layer_role '{layer_role}'.", True, f"Use: {sorted(LAYER_HINTS)}")
        eng = pick_engine(engine, "sfx")
        ok, reason = eng.available()
        if not ok:
            raise model_not_found(eng.name, reason)
        full_prompt = f"{prompt} — {LAYER_HINTS[layer_role]}"
        raw_files: list[str] = []
        seeds: list[int] = []
        base_seed = seed if seed is not None else 4102
        for i in range(max(1, int(variations))):
            s = base_seed + i
            async def _run(s=s):
                return await eng.generate(GenerationRequest(prompt=full_prompt, duration_sec=float(duration_sec), seed=s, extra={"layer_role": layer_role}))
            result = await eng.queue.submit(_run)
            raw_files.extend(result.raw_files)
            seeds.append(s)
        return {"job_id": eng.new_job_id(), "raw_files": [rel(f) for f in raw_files], "engine_used": eng.name,
                "license": eng.license_id, "seeds": seeds, "duration_sec": float(duration_sec),
                "layer_role": layer_role, "prompt_used": full_prompt}
    except Exception as exc:
        return err(exc)


async def generate_music(prompt: str, duration_sec: float = 30.0, bpm: int | None = None,
                         musical_key: str | None = None, lora_style_id: str | None = None,
                         seed: int | None = None, engine: str | None = None) -> dict:
    try:
        eng = pick_engine(engine or "ace-step-1.5", "music")
        ok, reason = eng.available()
        if not ok:
            raise model_not_found(eng.name, reason)
        full = prompt
        if bpm:
            full += f", {bpm} BPM"
        if musical_key:
            full += f", in {musical_key}"
        s = seed if seed is not None else 0
        async def _run():
            return await eng.generate(GenerationRequest(prompt=full, duration_sec=float(duration_sec), seed=s,
                                                        extra={"lora_style_id": lora_style_id, "bpm": bpm, "musical_key": musical_key}))
        result = await eng.queue.submit(_run)
        return {"job_id": result.job_id, "raw_file": rel(result.raw_files[0]) if result.raw_files else None,
                "engine_used": eng.name, "license": eng.license_id,
                "bpm_detected": bpm, "duration_sec": float(duration_sec), "seed": s,
                "output_dir_hint": rel(RAW_DIR)}
    except Exception as exc:
        return err(exc)


async def generate_voice(text: str, voice_profile_id: str, language: str = "en", seed: int | None = None,
                         engine: str | None = None) -> dict:
    try:
        eng = pick_engine(engine or "voicebox", "voice")
        ok, reason = eng.available()
        if not ok:
            raise model_not_found(eng.name, reason)
        s = seed if seed is not None else 0
        async def _run():
            return await eng.generate(GenerationRequest(prompt=text, duration_sec=0.0, seed=s,
                                                        extra={"voice_profile_id": voice_profile_id, "language": language}))
        result = await eng.queue.submit(_run)
        return {"job_id": result.job_id, "raw_file": rel(result.raw_files[0]) if result.raw_files else None,
                "engine_used": eng.name, "license": eng.license_id, "duration_sec": result.duration_sec,
                "voice_profile_id": voice_profile_id, "slug": _slug(text)}
    except Exception as exc:
        return err(exc)
