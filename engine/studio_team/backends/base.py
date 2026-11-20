"""The contract every brain backend fulfils."""
from __future__ import annotations

from typing import Protocol

from engine.studio_team.schemas import BrainProfile, BrainRequest, BrainResult, BrainTarget


class BrainBackend(Protocol):
    async def complete(self, target: BrainTarget, profile: BrainProfile, req: BrainRequest) -> BrainResult:
        """Run one completion. Raise a BrainError (sanitized text only) on any failure."""
        ...
