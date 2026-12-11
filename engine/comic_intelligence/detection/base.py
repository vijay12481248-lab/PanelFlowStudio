"""Panel detector adapter interface.

Adapters only *discover candidates*; geometry refinement, QA and extraction are
the engine's job, so a model can be swapped without touching them.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

from ..types import Bubble, PanelCandidate


@dataclass
class DetectorResult:
    panels: list[PanelCandidate] = field(default_factory=list)
    bubbles: list[Bubble] = field(default_factory=list)
    gutter_rows: list[tuple[int, int]] = field(default_factory=list)
    gutter_cols: list[tuple[int, int]] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


class PanelDetectorAdapter(Protocol):
    name: str
    version: str

    def available(self) -> bool: ...

    def detect(self, rgb: np.ndarray, page_id: str, *, settings) -> DetectorResult: ...


_REGISTRY: dict[str, PanelDetectorAdapter] = {}


def register(adapter: PanelDetectorAdapter) -> None:
    _REGISTRY[adapter.name] = adapter


def get_adapter(name: str) -> PanelDetectorAdapter | None:
    return _REGISTRY.get(name)


def available_adapters() -> list[PanelDetectorAdapter]:
    return [adapter for adapter in _REGISTRY.values() if adapter.available()]


def load_default_adapters() -> None:
    """Import bundled adapters once (idempotent)."""
    from . import classical, learned  # noqa: F401
