"""Multi-layer timeline compositor (spec §6A 3-layer rule) + optional Demucs stem rebalancing."""
from __future__ import annotations

import numpy as np

from ..errors import AudioStudioError
from .cleaner import fade
from .io import read_wav
from .processor import convolution_reverb, load_ir, synthetic_room_ir


def _pan_gains(pan: float) -> tuple[float, float]:
    pan = max(-1.0, min(1.0, float(pan)))
    angle = (pan + 1.0) * np.pi / 4.0  # constant-power
    return float(np.cos(angle) * np.sqrt(2)), float(np.sin(angle) * np.sqrt(2))


def layer_and_mix(layers: list[dict], sr: int, shared_reverb_ir: str | None = None,
                  wet_mix: float = 0.12, seed: int = 7) -> tuple[np.ndarray, dict]:
    """Layers: [{file, offset_ms, gain_db, pan, eq?}]. Returns 2ch mix + peak/duration metrics."""
    if not layers:
        raise AudioStudioError("INVALID_INPUT", "layer_and_mix needs at least one layer.", True, "Provide layers[].")
    parsed: list[tuple[np.ndarray, int, float, float]] = []
    total = 0
    for layer in layers:
        audio, layer_sr = read_wav(layer["file"])
        if layer_sr != sr:
            from .processor import resample_speed
            audio = resample_speed(audio, sr / layer_sr)
        offset = int(sr * float(layer.get("offset_ms", 0.0)) / 1000.0)
        gain = 10 ** (float(layer.get("gain_db", 0.0)) / 20.0)
        parsed.append((audio, offset, gain, float(layer.get("pan", 0.0))))
        total = max(total, offset + audio.shape[0])
    mix = np.zeros((total, 2), dtype=np.float64)
    for audio, offset, gain, pan in parsed:
        if audio.shape[1] == 1:
            left, right = _pan_gains(pan)
            stereo = np.column_stack([audio[:, 0] * left, audio[:, 0] * right])
        elif audio.shape[1] >= 2:
            stereo = audio[:, :2]
        else:
            stereo = np.column_stack([audio[:, 0], audio[:, 0]])
        mix[offset:offset + stereo.shape[0]] += stereo * gain
    if shared_reverb_ir:
        ir = load_ir(shared_reverb_ir, sr)
    else:
        ir = synthetic_room_ir(sr, seed=seed)
    if wet_mix > 0:
        mix = convolution_reverb(mix, ir, wet=wet_mix)
    mix = fade(mix, sr, fade_in_ms=1.0, fade_out_ms=1.0)
    peak = float(np.max(np.abs(mix))) if mix.size else 0.0
    metrics = {
        "peak_db": float(20 * np.log10(peak + 1e-12)),
        "duration_sec": float(mix.shape[0] / sr),
        "layers": len(parsed),
        "wet_mix": wet_mix,
    }
    return mix, metrics


def separate_stems_stub(source_file: str) -> dict:
    """Demucs is an optional extra (MIT). Without it, return a structured recoverable error — never a fake split."""
    try:
        import demucs  # noqa: F401
    except Exception:
        raise AudioStudioError(
            "MODEL_NOT_FOUND",
            "Demucs is not installed in this environment.",
            True,
            "Install the optional extra (pip install 'panelflow-audio-studio[stems]') and provide a local htdemucs checkpoint, then retry.",
        )
    raise AudioStudioError(
        "MODEL_NOT_FOUND",
        "Demucs package present but no local checkpoint configured in config/models.yaml (engines.demucs).",
        True,
        "Set engines.demucs.checkpoint to a local htdemucs checkpoint path. Weights are never downloaded automatically.",
    )
