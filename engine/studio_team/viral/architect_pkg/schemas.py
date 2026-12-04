"""Typed Pydantic contracts for Agent #2 (Architect / Planner Agent)."""
from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, model_validator

from engine.studio_team.viral.researcher_pkg.schemas import (
    CouncilMemberSpec,
    DomainType,
    SessionStatus,
)


class ArchitectureModule(BaseModel):
    """One architectural module / boundary inside the planned system or production."""

    module_id: str
    name: str
    path: str = ""
    responsibility: str
    interfaces: List[str] = Field(default_factory=list)


class ExecutionMilestone(BaseModel):
    """One ordered, token-lean execution milestone ready to hand directly to a coding/production agent."""

    milestone_id: str
    order: int = 1
    title: str
    depends_on: List[str] = Field(default_factory=list)
    deliverables: List[str] = Field(default_factory=list)
    acceptance_checks: List[str] = Field(default_factory=list)
    copy_paste_prompt: str = ""


class ArchitectSessionCreateRequest(BaseModel):
    """Start an Architect / Planner Agent session from an approved Researcher session & Memory Capsule."""

    research_session_id: Optional[str] = None
    require_approved_research: bool = True
    approved_prompt: str = Field(default="", max_length=6000)
    domain_type: Optional[DomainType] = None
    target_platforms: List[str] = Field(default_factory=list)
    project_id: Optional[str] = None
    channel_id: str = Field(default="default", min_length=1, max_length=128)
    providers: Optional[List[str]] = None
    council_members: Optional[List[CouncilMemberSpec]] = None
    max_hops: int = Field(default=2, ge=0, le=5)
    max_concurrent_tabs: int = Field(default=3, ge=1, le=6)

    @model_validator(mode="after")
    def _validate_source(self) -> "ArchitectSessionCreateRequest":
        if not (self.research_session_id or "").strip() and len((self.approved_prompt or "").strip()) < 3:
            raise ValueError("Provide either research_session_id or an approved_prompt (min 3 chars)")
        return self


class ArchitectSessionReplyRequest(BaseModel):
    """Send clarification answers, milestone adjustments, or targeted Council follow-ups."""

    message: str = Field(..., min_length=1, max_length=4000)
    ask_frontier: bool = True
    target_members: Optional[List[str]] = None


class ArchitectSessionApproveRequest(BaseModel):
    """Explicit final approval gate locking modules, milestones & copy-paste prompts into Shared Memory."""

    approved: bool = True
    note: str = ""
    override_reason: str = ""


class ArchitectPlanPacket(BaseModel):
    """Canonical handoff artifact emitted by Agent #2 to Agent #3 / Executor & Shared Memory."""

    schema_version: str = "1.0"
    session_id: str
    thread_id: str
    research_session_id: Optional[str] = None
    research_thread_id: Optional[str] = None
    project_id: str
    work_order_id: str
    domain_type: DomainType = "general"
    target_platforms: List[str] = Field(default_factory=list)
    architecture_overview: str
    tech_stack: List[str] = Field(default_factory=list)
    folder_structure: List[str] = Field(default_factory=list)
    modules: List[ArchitectureModule] = Field(default_factory=list)
    milestones: List[ExecutionMilestone] = Field(default_factory=list)
    risk_register: List[str] = Field(default_factory=list)
    consensus_status: str = ""
    master_copy_paste_prompt: str = ""


class ArchitectSessionState(BaseModel):
    """Token-lean interactive Architect session view returned to Antigravity / Claude Code."""

    session_id: str
    thread_id: str
    research_session_id: Optional[str] = None
    research_thread_id: Optional[str] = None
    project_id: str
    domain_type: DomainType
    concept: str
    status: SessionStatus
    round_num: int = 1
    hop_count: int = 0
    consensus_status: str = ""
    council_roster: List[Dict[str, str]] = Field(default_factory=list)
    inherited_decisions: List[str] = Field(default_factory=list)
    decisions_summary: List[str] = Field(default_factory=list)
    modules: List[ArchitectureModule] = Field(default_factory=list)
    milestones: List[ExecutionMilestone] = Field(default_factory=list)
    risk_register: List[str] = Field(default_factory=list)
    open_questions: List[str] = Field(default_factory=list)
    copy_paste_prompt: str = ""
    provenance_trace: List[Dict[str, Any]] = Field(default_factory=list)
    token_savings_note: str = (
        "Agent #2 Architect consumes Researcher Capsule & offloads deep system design to the AI Council; "
        "local Ollama compresses milestone prompts."
    )
    handoff: Optional[ArchitectPlanPacket] = None
