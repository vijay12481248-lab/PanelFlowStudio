"""Autonomous Viral Content Crew: Frontier-First + Local-GPU-Fallback multi-agent production."""
from __future__ import annotations

from .crew import VIRAL_BOTH, VIRAL_FULL, VIRAL_SHORT, get_viral_dialogue, launch_viral_production, register_viral_handlers
from .models import TrendingAngle, TrendingConcept, ViralEvaluation, ViralProductionRequest

__all__ = [
    "VIRAL_BOTH",
    "VIRAL_FULL",
    "VIRAL_SHORT",
    "TrendingAngle",
    "TrendingConcept",
    "ViralEvaluation",
    "ViralProductionRequest",
    "get_viral_dialogue",
    "launch_viral_production",
    "register_viral_handlers",
]
