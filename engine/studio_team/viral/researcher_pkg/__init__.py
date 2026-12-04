"""Antigravity-backed Multi-Frontier Researcher Agent package."""
from __future__ import annotations

from .council import DelegateRouter, resolve_council_roster
from .schemas import (
    COUNCIL_DEFAULT_ROLES,
    FRONTIER_PANEL_PROVIDERS,
    SUPPORTED_COUNCIL_PROVIDERS,
    ConsensusResult,
    CouncilAnswer,
    CouncilDirectedQuestion,
    CouncilMemberSpec,
    CouncilTurnEnvelope,
    DomainType,
    ProvenanceEntry,
    ProviderVote,
    ResearchHandoffPacket,
    ResearchRunRequest,
    ResearchSessionApproveRequest,
    ResearchSessionCreateRequest,
    ResearchSessionReplyRequest,
    ResearchSessionState,
    SceneBeat,
    ScriptDraft,
    TrendCandidate,
)
from .sessions import ResearchSessionManager
from .workflow import FrontierResearcherWorkflow, run_frontier_researcher

__all__ = [
    "COUNCIL_DEFAULT_ROLES",
    "FRONTIER_PANEL_PROVIDERS",
    "SUPPORTED_COUNCIL_PROVIDERS",
    "ConsensusResult",
    "CouncilAnswer",
    "CouncilDirectedQuestion",
    "CouncilMemberSpec",
    "CouncilTurnEnvelope",
    "DelegateRouter",
    "DomainType",
    "FrontierResearcherWorkflow",
    "ProvenanceEntry",
    "ProviderVote",
    "ResearchHandoffPacket",
    "ResearchRunRequest",
    "ResearchSessionApproveRequest",
    "ResearchSessionCreateRequest",
    "ResearchSessionManager",
    "ResearchSessionReplyRequest",
    "ResearchSessionState",
    "SceneBeat",
    "ScriptDraft",
    "TrendCandidate",
    "resolve_council_roster",
    "run_frontier_researcher",
]
