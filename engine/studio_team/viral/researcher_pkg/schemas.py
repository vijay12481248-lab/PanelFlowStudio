"""Typed Pydantic contracts for the Antigravity Multi-Frontier Researcher Agent."""
from __future__ import annotations

from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field

FRONTIER_PANEL_PROVIDERS = ("chatgpt", "meta_ai", "gemini")

SUPPORTED_COUNCIL_PROVIDERS = (
    "chatgpt",
    "meta_ai",
    "gemini",
    "deepseek",
    "qwen",
    "claude",
    "perplexity",
    "grok",
)

COUNCIL_DEFAULT_ROLES: Dict[str, str] = {
    "chatgpt": "Systems & Product Architect",
    "meta_ai": "Viral Hooks & Audience Scout",
    "gemini": "Scale, UX & Multimodal Strategist",
    "deepseek": "Algorithms, Data & Edge-Case Critic",
    "qwen": "Implementation & Mobile Performance Lead",
    "claude": "Security, Maintainability & Quality Reviewer",
    "perplexity": "Live Market & Fact Verifier",
    "grok": "Devil's Advocate & Contrarian Critic",
}

DomainType = Literal["video", "game", "android_app", "web_app", "software", "general"]
SessionStatus = Literal[
    "NEEDS_CLARIFICATION",
    "AWAITING_FINAL_APPROVAL",
    "APPROVED_AND_HANDED_OFF",
    "FAILED",
]


class CouncilMemberSpec(BaseModel):
    """One configurable member of the AI Council with an optional specialty role."""

    provider_id: str
    role: str = ""
    required: bool = True


class CouncilDirectedQuestion(BaseModel):
    """A directed question emitted by one Council member toward another member, 'all', or 'owner'."""

    msg_id: str = ""
    from_member: str = ""
    to_member: str = "all"
    question: str
    reason: str = ""
    round_num: int = 0


class CouncilAnswer(BaseModel):
    """Answer to a prior directed question identified by `in_reply_to`."""

    in_reply_to: str = ""
    from_member: str = ""
    answer: str


class CouncilTurnEnvelope(BaseModel):
    """Structured prompt/JSON envelope enforcing concise, traceable inter-council communication."""

    provider_id: str
    role: str = ""
    status: Literal["ok", "unavailable", "parse_error"] = "ok"
    summary: str = ""
    answers: List[CouncilAnswer] = Field(default_factory=list)
    questions_for: List[CouncilDirectedQuestion] = Field(default_factory=list)
    locked_recommendations: List[str] = Field(default_factory=list)
    tech_stack: List[str] = Field(default_factory=list)
    project_structure: List[str] = Field(default_factory=list)
    best_practices: List[str] = Field(default_factory=list)
    vote: Literal["APPROVE", "REVISE", "REJECT"] = "REVISE"
    hard_veto_flags: List[str] = Field(default_factory=list)
    swipe_away_risks: List[str] = Field(default_factory=list)
    copy_paste_prompt: str = ""
    raw_turn_id: Optional[str] = None


class ProvenanceEntry(BaseModel):
    """Audit record tracking exact sender -> recipient, message ID, reply target, and timestamp."""

    msg_id: str
    round_num: int
    from_member: str
    to_member: str
    in_reply_to: Optional[str] = None
    kind: Literal["kickoff", "delegated_question", "delegated_answer", "council_vote", "owner_reply", "final_approval"]
    summary: str
    timestamp: str
    turn_id: Optional[str] = None


class ResearchRunRequest(BaseModel):
    """Input configuration for running Researcher Agent #1 across video, game, Android, or software ideas."""

    niche_hint: str = Field(default="viral general entertainment & tech storytelling", max_length=1000)
    domain_type: DomainType = "video"
    target_platforms: List[str] = Field(default_factory=list)
    channel_id: str = Field(default="default", min_length=1, max_length=128)
    project_id: str = Field(default="viral_researcher", min_length=1, max_length=128)
    work_order_id: Optional[str] = None
    format_type: Literal["shorts", "long_form"] = "shorts"
    target_duration_sec: int = Field(default=25, ge=15, le=600)
    visual_style: str = Field(default="stickman", max_length=64)
    providers: List[str] = Field(default_factory=lambda: list(FRONTIER_PANEL_PROVIDERS))
    max_candidates: int = Field(default=3, ge=1, le=5)
    max_revisions: int = Field(default=2, ge=0, le=3)
    prefer_antigravity_sdk: bool = True
    require_final_approval: bool = False


class TrendCandidate(BaseModel):
    """Candidate trending video idea synthesized from the frontier panel."""

    candidate_id: str
    topic: str
    hook: str
    angle: str
    why_trending: str
    evidence_recency: str = ""
    proposed_by: List[str] = Field(default_factory=list)
    overlap_count: int = 1
    presentation_format: str = "relatable_comedy"
    target_audience: str = "YouTube Shorts viewers"


class ProviderVote(BaseModel):
    """Adversarial retention & view-potential scorecard from one frontier model."""

    provider: str
    status: Literal["ok", "unavailable", "parse_error"]
    scores: Dict[str, int] = Field(default_factory=dict)
    weighted_score: float = 0.0
    verdict: Literal["APPROVE", "REVISE", "REJECT"] = "REVISE"
    hard_veto_flags: List[str] = Field(default_factory=list)
    swipe_away_risks: List[str] = Field(default_factory=list)
    required_fixes: List[str] = Field(default_factory=list)
    rationale: str = ""
    raw_turn_id: Optional[str] = None


class ConsensusResult(BaseModel):
    """Deterministic Python-evaluated consensus gate result across the frontier panel."""

    gate_kind: Literal["angle", "script", "architecture"]
    candidate_id: str
    revision_num: int = 0
    status: Literal["APPROVED", "REVISE", "HARD_VETO", "HUMAN_TIEBREAK", "DEGRADED_QUORUM"]
    unanimous_3_of_3: bool = False
    approve_count: int = 0
    total_responded: int = 0
    mean_weighted_score: float = 0.0
    votes: List[ProviderVote] = Field(default_factory=list)
    merged_critiques: List[str] = Field(default_factory=list)
    blocking_reasons: List[str] = Field(default_factory=list)
    unavailable_providers: List[str] = Field(default_factory=list)
    copy_paste_prompt: str = ""
    open_questions: List[str] = Field(default_factory=list)
    decision_id: Optional[str] = None


class SceneBeat(BaseModel):
    """One timed production beat for Director / Voice Audio / Image Artist / Animator."""

    scene_id: int
    duration_sec: float = Field(default=5.0, ge=1.0, le=60.0)
    narration: str
    on_screen_text: str = ""
    visual_intent: str
    pattern_interrupt: str = ""
    sfx_or_music_cue: str = ""


class ScriptDraft(BaseModel):
    """Full video script pitched by the Researcher Agent for Gate B (Script Sign-Off)."""

    title: str
    hook_line: str
    chosen_topic: str
    angle_thesis: str
    presentation_format: str = "relatable_comedy"
    visual_style: str = "stickman"
    target_duration_sec: int = 25
    scenes: List[SceneBeat] = Field(default_factory=list)
    cta_line: str = ""


class ResearchHandoffPacket(BaseModel):
    """Canonical handoff artifact emitted to downstream Studio Team agents, coding agents & Shared Memory."""

    schema_version: str = "1.0"
    project_id: str
    work_order_id: str
    thread_id: str
    domain_type: DomainType = "video"
    target_platforms: List[str] = Field(default_factory=list)
    format_type: Literal["shorts", "long_form"] = "shorts"
    target_duration_sec: int = 25
    title: str
    hook_line: str
    chosen_topic: str
    angle_thesis: str
    presentation_format: str = "relatable_comedy"
    visual_style: str = "stickman"
    scenes: List[SceneBeat] = Field(default_factory=list)
    cta_line: str = ""
    copy_paste_prompt: str = ""
    architecture_blueprint: Dict[str, Any] = Field(default_factory=dict)
    open_questions: List[str] = Field(default_factory=list)
    consensus_status: Literal["APPROVED_3_OF_3", "HUMAN_TIEBREAK_REQUIRED", "DEGRADED_QUORUM"]
    angle_consensus: Dict[str, Any] = Field(default_factory=dict)
    script_consensus: Dict[str, Any] = Field(default_factory=dict)
    human_tiebreak_required: bool = False
    rejected_candidates: List[Dict[str, str]] = Field(default_factory=list)
    watchout_retention_risks: List[str] = Field(default_factory=list)
    compliance_watchouts: List[str] = Field(default_factory=list)
    canonical_thread_ids: List[str] = Field(default_factory=list)
    decision_ids: List[str] = Field(default_factory=list)
    agent_runtime_used: str = ""


class ResearchSessionCreateRequest(BaseModel):
    """Start an interactive Antigravity <-> Researcher <-> 3-Frontier Council session."""

    concept: str = Field(..., min_length=3, max_length=2000)
    domain_type: DomainType = "general"
    target_platforms: List[str] = Field(default_factory=list)
    project_id: str = Field(default="viral_researcher", min_length=1, max_length=128)
    channel_id: str = Field(default="default", min_length=1, max_length=128)
    providers: List[str] = Field(default_factory=lambda: list(FRONTIER_PANEL_PROVIDERS))
    council_members: Optional[List[CouncilMemberSpec]] = None
    max_hops: int = Field(default=2, ge=0, le=5)
    max_concurrent_tabs: int = Field(default=3, ge=1, le=6)
    max_candidates: int = Field(default=3, ge=1, le=5)
    max_revisions: int = Field(default=2, ge=0, le=3)


class ResearchSessionReplyRequest(BaseModel):
    """Send clarification answers or follow-up questions to the Researcher Agent."""

    message: str = Field(..., min_length=1, max_length=4000)
    ask_frontier: bool = True
    target_members: Optional[List[str]] = None


class ResearchSessionApproveRequest(BaseModel):
    """Explicit final approval before handing off copy-paste blueprint / script to next phase."""

    approved: bool = True
    note: str = ""
    override_reason: str = ""


class ResearchSessionState(BaseModel):
    """Token-lean interactive Researcher session view returned to Antigravity / Claude Code."""

    session_id: str
    thread_id: str
    project_id: str
    domain_type: DomainType
    concept: str
    status: SessionStatus
    round_num: int = 1
    hop_count: int = 0
    consensus_status: str = ""
    council_roster: List[Dict[str, str]] = Field(default_factory=list)
    decisions_summary: List[str] = Field(default_factory=list)
    open_questions: List[str] = Field(default_factory=list)
    copy_paste_prompt: str = ""
    architecture_blueprint: Dict[str, Any] = Field(default_factory=dict)
    provenance_trace: List[Dict[str, Any]] = Field(default_factory=list)
    token_savings_note: str = "Heavy reasoning offloaded to extensible AI council; local Ollama handles compression & routing."
    handoff: Optional[ResearchHandoffPacket] = None
