"""Adapters for engines that are allowlisted but not configured on this machine.

Each honestly reports MODEL_NOT_FOUND (recoverable) until config/models.yaml points at a
local install. No silent mock, no automatic weight download (spec §2/§7 Phase 3).
"""
from __future__ import annotations

from pathlib import Path

from ..errors import model_not_found
from .base import AudioEngine, GenerationRequest, GenerationResult


class _PathGatedEngine(AudioEngine):
    python_module: str | None = None

    def available(self) -> tuple[bool, str]:
        if not self.config.get("enabled", False):
            return False, f"{self.name} disabled in config/models.yaml (engines.{self.name}.enabled=false)."
        install = self.config.get("install_path") or ""
        if install and Path(install).expanduser().exists():
            return True, f"local install found at {install}"
        if self.config.get("endpoint"):
            return False, f"endpoint {self.config['endpoint']} configured but not probed by this adapter; set install_path to a local checkout."
        return False, f"no local install_path configured for {self.name}."

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        ok, reason = self.available()
        if not ok:
            raise model_not_found(self.name, reason)
        raise model_not_found(self.name, f"{self.name} install present at {self.config.get('install_path')} but its generation backend is not wired in this environment — wire its local runner here (see README).")


class MingOmniAdapter(_PathGatedEngine):
    name = "ming-omni-tts"
    license_id = "MIT"
    capabilities = ("sfx", "ambience", "speech")


class VoiceboxAdapter(_PathGatedEngine):
    name = "voicebox"
    license_id = "MIT"
    capabilities = ("voice", "cloning")


class StepEditXAdapter(_PathGatedEngine):
    name = "step-audio-editx"
    license_id = "Apache-2.0"
    capabilities = ("voice_edit",)


class StableAudioAdapter(_PathGatedEngine):
    name = "stable-audio-open"
    license_id = "Stability-Community"
    capabilities = ("sfx", "music")

    def available(self) -> tuple[bool, str]:
        if not self.config.get("enable_stability_community_license", False):
            return False, ("Stable Audio Open is behind an explicit opt-in: set enable_stability_community_license=true "
                           "in config/models.yaml after registering (free for self-hosted commercial use under $1M revenue).")
        return super().available()
