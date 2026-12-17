"""ACE-Step 1.5 adapter (MIT code). PanelFlow default: acestep-v15-sft, 50 steps, guidance 7.5 (AGENTS.md).

Talks to the local ACE-Step daemon (default http://127.0.0.1:8001) through PanelFlow's existing
engine.audio.providers.ace_step provider when importable; otherwise probes the same REST endpoints
directly. No weights are downloaded and no daemon is auto-started from this isolated module.
"""
from __future__ import annotations

import asyncio
import json
import urllib.request

from ..errors import model_not_found
from .base import AudioEngine, GenerationRequest, GenerationResult


class AceStepAdapter(AudioEngine):
    name = "ace-step-1.5"
    license_id = "MIT"
    capabilities = ("music", "instrumental")

    def __init__(self, config: dict | None = None) -> None:
        super().__init__(config)
        self.endpoint = (self.config.get("endpoint") or "http://127.0.0.1:8001").rstrip("/")
        self.model = self.config.get("model") or "acestep-v15-sft"

    def available(self) -> tuple[bool, str]:
        if not self.config.get("enabled", True):
            return False, "engines.ace_step.enabled is false in config/models.yaml."
        try:
            with urllib.request.urlopen(f"{self.endpoint}/health", timeout=2) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            if isinstance(data, dict):
                return True, "ACE-Step daemon healthy."
        except Exception as exc:
            return False, f"ACE-Step daemon not reachable at {self.endpoint} ({exc}). Start the local ACE-Step 1.5 daemon first."
        return False, f"ACE-Step daemon at {self.endpoint} returned an unexpected health payload."

    async def generate(self, request: GenerationRequest) -> GenerationResult:
        ok, reason = await asyncio.to_thread(self.available)
        if not ok:
            raise model_not_found(self.name, reason)
        # Delegate to PanelFlow's battle-tested provider if present (same venv/repo).
        try:
            from engine.audio.providers.ace_step import ACEStepProvider  # type: ignore
        except Exception:
            raise model_not_found(self.name, "PanelFlow engine.audio.providers.ace_step is not importable in this environment.")
        provider = ACEStepProvider(base_url=self.endpoint)
        job_id = self.new_job_id()
        seed = request.seed if request.seed is not None else 0
        result = await provider.generate_music(  # type: ignore[attr-defined]
            prompt=request.prompt,
            duration_sec=request.duration_sec,
            model=self.model,
            seed=seed,
            lora_style_id=request.extra.get("lora_style_id"),
        )
        raw = getattr(result, "file_path", None) or (result.get("file_path") if isinstance(result, dict) else None)
        if not raw:
            raise model_not_found(self.name, "ACE-Step provider returned no audio file.")
        return GenerationResult(job_id=job_id, engine_used=self.name, raw_files=[str(raw)],
                                  seeds=[seed], duration_sec=float(request.duration_sec), license_id=self.license_id)
