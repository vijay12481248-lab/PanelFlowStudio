"""Agent #2 (Architect / Planner Agent): consumes Researcher's approved prompt & Memory Capsule."""
from __future__ import annotations

from .prompts import (
    build_architect_consensus_prompt,
    build_architect_followup_prompt,
    build_architect_kickoff_prompt,
)
from .schemas import (
    ArchitectPlanPacket,
    ArchitectSessionApproveRequest,
    ArchitectSessionCreateRequest,
    ArchitectSessionReplyRequest,
    ArchitectSessionState,
    ArchitectureModule,
    ExecutionMilestone,
)
from .sessions import ArchitectSessionManager

__all__ = [
    "ArchitectPlanPacket",
    "ArchitectSessionApproveRequest",
    "ArchitectSessionCreateRequest",
    "ArchitectSessionManager",
    "ArchitectSessionReplyRequest",
    "ArchitectSessionState",
    "ArchitectureModule",
    "ExecutionMilestone",
    "build_architect_consensus_prompt",
    "build_architect_followup_prompt",
    "build_architect_kickoff_prompt",
]
