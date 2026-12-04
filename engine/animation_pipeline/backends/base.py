"""Abstract base class for all PanelFlow Studio animation backends."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from engine.animation_pipeline.schemas import AnimationPackage


class AnimationBackend(ABC):
    backend_id: str = "base"
    requires_gpu_vram_mb: int = 0

    @abstractmethod
    def is_available(self) -> tuple[bool, str]:
        """Return (available, reason) without allocating GPU memory."""

    @abstractmethod
    def generate_package(
        self,
        character_id: str,
        character_name: str,
        role: str,
        animation_specs: list[dict[str, Any]],
        output_dir: Path,
        palette: dict[str, str] | None = None,
    ) -> AnimationPackage:
        """Generate frames, sprite sheets, and skeleton metadata into an AnimationPackage."""
