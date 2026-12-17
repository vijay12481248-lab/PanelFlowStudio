"""MCP mixing/mastering tools: layer_and_mix, master_and_export (spec §4)."""
from __future__ import annotations

from pathlib import Path

from ..config_loader import load_qa_profiles
from ..dsp.io import export_formats, read_wav, write_wav
from ..dsp.master import master_to_target
from ..dsp.mixer import layer_and_mix as _layer_and_mix
from ..paths import MASTERED_DIR, rel, resolve
from .helpers import err, write_recipe


def layer_and_mix(layers: list[dict], output_name: str, shared_reverb_ir: str | None = None,
                  wet_mix: float = 0.12, sample_rate: int = 48000) -> dict:
    try:
        paths = [layer.get("file") for layer in layers]
        if any(not p for p in paths):
            return {"error_code": "INVALID_INPUT", "message": "Every layer needs a 'file'.", "recoverable": True,
                    "suggested_action": "Provide layers=[{file, offset_ms, gain_db, pan}, ...]."}
        norm = [dict(layer, file=rel(layer["file"])) for layer in layers]
        mix, metrics = _layer_and_mix(norm, sample_rate, shared_reverb_ir=shared_reverb_ir, wet_mix=wet_mix)
        out_name = output_name if output_name.lower().endswith(".wav") else output_name + ".wav"
        out = MASTERED_DIR / Path(out_name).name
        write_wav(out, mix, sample_rate)
        ops = [{"op": "layer_and_mix", "layers": norm, "shared_reverb_ir": shared_reverb_ir, "wet_mix": wet_mix}]
        recipe = write_recipe(norm[0]["file"], rel(out), ops, notes="Multi-layer mix; sources preserved in RAW_DIR.")
        return {"mixed_file": rel(out), "recipe_path": recipe, "peak_db": metrics["peak_db"],
                "duration_sec": metrics["duration_sec"], "sample_rate": sample_rate}
    except Exception as exc:
        return err(exc)


def master_and_export(source_file: str, bus: str, formats: list[str] | None = None,
                      sample_rate: int = 48000) -> dict:
    try:
        formats = [f.lower() for f in (formats or ["wav", "ogg"])]
        profiles = load_qa_profiles()
        profile = (profiles.get("buses") or {}).get(bus)
        if profile is None:
            return {"error_code": "INVALID_INPUT", "message": f"Unknown bus '{bus}'.", "recoverable": True,
                    "suggested_action": "Use one of: sfx, ui, voice, bgm, ambience."}
        x, sr = read_wav(source_file)
        y, metrics = master_to_target(x, sr, target_lufs=float(profile["target_lufs"]),
                                      ceiling_dbtp=float(profile["peak_ceiling_dbtp"]))
        src = resolve(source_file)
        out_name = f"{src.stem}_mastered.wav"
        out = MASTERED_DIR / out_name
        write_wav(out, y, sr)
        exported = export_formats(out, formats, sample_rate=sample_rate if sample_rate != sr else None)
        # If a different sample rate was requested, re-export properly via ffmpeg from the mastered wav.
        if sample_rate != sr and "wav" not in formats:
            exported = export_formats(out, formats, sample_rate=sample_rate)
        ops = [{"op": "master", "bus": bus, "target_lufs": profile["target_lufs"],
                "ceiling_dbtp": profile["peak_ceiling_dbtp"], "sample_rate": sample_rate, "formats": formats}]
        recipe = write_recipe(source_file, rel(out), ops)
        return {"exported_files": {k: rel(v) for k, v in exported.items()},
                "recipe_path": recipe,
                "integrated_lufs": metrics["integrated_lufs"],
                "true_peak_dbtp": metrics["true_peak_dbtp"],
                "lra_lu": metrics["lra_lu"], "bus": bus, "sample_rate": sample_rate}
    except Exception as exc:
        return err(exc)
