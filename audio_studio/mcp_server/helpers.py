"""Shared helpers for MCP tool modules: structured errors, recipes, QC evaluation, engine picking."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from ..config_loader import load_models, load_qa_profiles
from ..dsp.io import read_wav
from ..engines import build_engines
from ..errors import AudioStudioError
from ..paths import RAW_DIR, rel, resolve
from ..qa.acoustic_metrics import acoustic_metrics
from ..qa.semantic_clap import score_prompt_alignment


def err(exc: Exception) -> dict:
    if isinstance(exc, AudioStudioError):
        return exc.to_dict()
    return {"error_code": "INVALID_INPUT", "message": str(exc), "recoverable": True,
            "suggested_action": "Check inputs (paths, parameters) and retry."}


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_recipe(source_file: str, output_file: str | None, operations: list[dict], sources: list[dict] | None = None, notes: str | None = None) -> str:
    recipe = {
        "recipe_version": "1.0.0",
        "source_file": rel(source_file),
        "output_file": rel(output_file) if output_file else None,
        "created_at": now_iso(),
        "operations": operations,
        "sources": sources or [],
        "notes": notes,
    }
    out = resolve(output_file).with_suffix(".recipe.json") if output_file else (RAW_DIR / f"recipe_{now_iso().replace(':','').replace('-','')}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(recipe, indent=2) + "\n", encoding="utf-8")
    return rel(out)


def pick_engine(requested: str | None, capability: str):
    engines = build_engines()
    if requested:
        eng = engines.get(requested)
        if eng is None:
            raise AudioStudioError("MODEL_NOT_FOUND", f"Unknown engine '{requested}'. Known: {sorted(engines)}", True,
                                   "Use one of the known engine names from config/models.yaml.")
        return eng
    for eng in engines.values():
        if capability in eng.capabilities:
            ok, _ = eng.available()
            if ok:
                return eng
    # Fall back to the first capable engine so the error names a concrete fix.
    for eng in engines.values():
        if capability in eng.capabilities:
            return eng
    raise AudioStudioError("MODEL_NOT_FOUND", f"No engine registered for capability '{capability}'.", True,
                           "Enable an engine in config/models.yaml.")


def evaluate_qc(audio_file: str, intended_prompt: str = "", bus: str = "sfx", must_loop: bool = False) -> dict:
    """Closed-loop QA gate (spec §6C): acoustic metrics vs qa_profiles.yaml + optional CLAP."""
    profiles = load_qa_profiles()
    profile = (profiles.get("buses") or {}).get(bus)
    if profile is None:
        raise AudioStudioError("INVALID_INPUT", f"Unknown bus '{bus}'. Known: {sorted((profiles.get('buses') or {}))}", True,
                               "Use one of: sfx, ui, voice, bgm, ambience.")
    x, sr = read_wav(audio_file)
    if x.shape[0] == 0:
        raise AudioStudioError("QC_FAILED", "Audio file is empty/silent.", True, "Regenerate the take; empty audio cannot pass QC.")
    m = acoustic_metrics(x, sr)
    clap_cfg = ((load_models().get("engines") or {}).get("clap") or {})
    clap = score_prompt_alignment(str(resolve(audio_file)), intended_prompt, clap_cfg.get("checkpoint")) if intended_prompt else None
    metrics = {
        "lead_silence_ms": m["lead_silence_ms"],
        "lufs": m["integrated_lufs"],
        "true_peak_dbtp": m["true_peak_dbtp"],
        "lra_lu": m["lra_lu"],
        "clap_score": clap,
        "loop_seam_db": m["loop_seam_db"],
        "clipping_fraction": m["clipping_fraction"],
        "duration_sec": m["duration_sec"],
        "peak_dbfs": m["peak_dbfs"],
        "spectral_centroid_hz": m["spectral_centroid_hz"],
        "spectral_rolloff_hz": m["spectral_rolloff_hz"],
    }
    failures: list[str] = []
    fixes: list[str] = []
    if m["clipping_fraction"] > 0.001:
        failures.append(f"Clipping detected ({m['clipping_fraction']:.3%} of samples >= 0 dBFS).")
        fixes.append("Reduce gain / apply the -1.0 dBTP limiter via master_and_export.")
    lufs = m["integrated_lufs"]
    if lufs is None:
        failures.append("Audio is silent: no measurable integrated loudness.")
        fixes.append("Regenerate the take.")
    elif abs(lufs - profile["target_lufs"]) > profile["tolerance_lu"]:
        failures.append(f"Loudness {lufs:.1f} LUFS is outside {bus} target {profile['target_lufs']} ± {profile['tolerance_lu']} LU.")
        fixes.append(f"Re-master to {profile['target_lufs']} LUFS with master_and_export.")
    if m["true_peak_dbtp"] > profile["peak_ceiling_dbtp"]:
        failures.append(f"True peak {m['true_peak_dbtp']:.1f} dBTP exceeds ceiling {profile['peak_ceiling_dbtp']} dBTP.")
        fixes.append("Apply the peak limiter (master_and_export) or reduce gain.")
    max_lead = profile.get("max_lead_silence_ms")
    if max_lead is not None and m["lead_silence_ms"] > max_lead:
        failures.append(f"Lead silence {m['lead_silence_ms']:.1f} ms exceeds {max_lead} ms for bus '{bus}'.")
        fixes.append(f"Trim {m['lead_silence_ms']:.0f} ms leading silence with edit_audio_clip trim_silence.")
    seam_limit = profile.get("loop_seam_db")
    if must_loop and seam_limit is not None and m["loop_seam_db"] > seam_limit:
        failures.append(f"Loop seam step {m['loop_seam_db']:.1f} dB exceeds {seam_limit} dB.")
        fixes.append("Increase loop crossfade (edit_audio_clip make_seamless_loop, crossfade_ms=150).")
    min_clap = profile.get("min_clap_score")
    if clap is not None and min_clap is not None and clap < min_clap:
        failures.append(f"CLAP score {clap:.2f} below minimum {min_clap}: audio does not match prompt '{intended_prompt}'.")
        fixes.append("Regenerate with more concrete material descriptors (up to 3 attempts).")
    elif clap is None and intended_prompt:
        fixes.append("CLAP unavailable (no local checkpoint configured) — semantic check skipped, acoustic gates still applied.")
    return {"passed": not failures, "metrics": metrics, "failures": failures, "suggested_fixes": fixes,
            "bus": bus, "profile": profile, "attempt_note": "Retry up to 3 QC failures with suggested_fixes, then needs_human_review."}
