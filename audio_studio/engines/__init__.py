"""Engine adapters. `build_engines()` reads config/models.yaml; unavailable engines explain why."""
from __future__ import annotations

from ..config_loader import load_models
from .ace_step_adapter import AceStepAdapter
from .base import AudioEngine, GenerationRequest, GenerationResult, SerialGPUQueue
from .disabled_adapters import MingOmniAdapter, StableAudioAdapter, StepEditXAdapter, VoiceboxAdapter

__all__ = ["AudioEngine", "GenerationRequest", "GenerationResult", "SerialGPUQueue",
           "AceStepAdapter", "MingOmniAdapter", "StableAudioAdapter", "StepEditXAdapter", "VoiceboxAdapter",
           "build_engines", "ENGINE_LICENSES"]

ENGINE_LICENSES = {
    "ace-step-1.5": "MIT",
    "ming-omni-tts": "MIT",
    "stable-audio-open": "Stability-Community",
    "voicebox": "MIT",
    "step-audio-editx": "Apache-2.0",
    "demucs": "MIT",
    "laion-clap": "CC0-1.0",
}


def build_engines() -> dict[str, AudioEngine]:
    cfg = (load_models().get("engines") or {})
    return {
        "ace-step-1.5": AceStepAdapter(cfg.get("ace_step") or {}),
        "ming-omni-tts": MingOmniAdapter(cfg.get("ming_omni") or {}),
        "stable-audio-open": StableAudioAdapter(cfg.get("stable_audio") or {}),
        "voicebox": VoiceboxAdapter(cfg.get("voicebox") or {}),
        "step-audio-editx": StepEditXAdapter(cfg.get("step_editx") or {}),
    }
