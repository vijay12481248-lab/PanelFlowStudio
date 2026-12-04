"""Concise JSON/Prompt builders for Agent #2 (Architect / Planner Agent)."""
from __future__ import annotations

from typing import Sequence

from engine.studio_team.viral.researcher_pkg.schemas import CouncilMemberSpec


def build_architect_kickoff_prompt(
    *,
    spec: CouncilMemberSpec,
    concept: str,
    domain_type: str,
    target_platforms: Sequence[str],
    roster: Sequence[CouncilMemberSpec],
    capsule_summary: str,
    date_iso: str,
    avoided_topics: Sequence[str],
    approved_research_prompt: str = "",
    inherited_decisions: Sequence[str] = (),
    inherited_constraints: Sequence[str] = (),
) -> str:
    """Architect Hop 0 prompt transforming Researcher's approved prompt + Memory Capsule into modules & milestones."""
    plat = ", ".join(target_platforms) if target_platforms else "cross-platform"
    peers = ", ".join(f"{m.provider_id} ({m.role})" for m in roster if m.provider_id != spec.provider_id) or "none"
    dec_txt = "; ".join(inherited_decisions[:6]) or "none"
    con_txt = "; ".join(inherited_constraints[:6]) or "none"
    avoid = f"\nAvoid rejected approaches: {', '.join(avoided_topics[:5])}." if avoided_topics else ""
    research_block = (approved_research_prompt or capsule_summary or concept)[:1200]
    return (
        f"Today is {date_iso}. You are serving on Agent #2 (PanelFlow Architect & Milestone Planner Council).\n"
        f"YOUR MEMBER ID: {spec.provider_id} | YOUR ROLE: {spec.role}\n"
        f"OTHER COUNCIL MEMBERS YOU CAN QUESTION: {peers} (plus 'all' or 'owner')\n"
        f"DOMAIN: {domain_type} | PLATFORMS: {plat}\n"
        f"CONCEPT: {concept}\n"
        f"APPROVED RESEARCHER PROMPT & CAPSULE:\n{research_block}\n"
        f"INHERITED LOCKED DECISIONS: {dec_txt}\n"
        f"INHERITED CONSTRAINTS: {con_txt}{avoid}\n\n"
        "TASK: Decompose the approved Research blueprint into clean module boundaries, ordered implementation milestones, "
        "concrete deliverables/tests, key technical risks, and per-milestone copy-paste prompts for coding agents.\n"
        "CONSTRAINT: Reply ONLY in crisp JSON/prompt format (NO long essays). "
        "Use `questions_for` to cross-question another Council specialist (or `owner`) if an interface, dependency, "
        "scale limit, or security boundary needs verification before locking the plan.\n\n"
        "Return ONLY valid JSON:\n"
        '{"summary":"1-2 concise sentences of overall architecture",'
        '"tech_stack":["..."],'
        '"project_structure":["dir/file - purpose"],'
        '"modules":[{"module_id":"M1","name":"...","path":"...","responsibility":"...","interfaces":["..."]}],'
        '"milestones":[{"milestone_id":"MS1","order":1,"title":"...","depends_on":[],"deliverables":["..."],'
        '"acceptance_checks":["..."],"copy_paste_prompt":"compact self-contained execution prompt"}],'
        '"risk_register":["risk + mitigation"],'
        '"locked_recommendations":["..."],'
        '"questions_for":[{"to_member":"<member_id|all|owner>","question":"concise specific question","reason":"why needed"}],'
        '"vote":"APPROVE|REVISE|REJECT",'
        '"hard_veto_flags":[],'
        '"copy_paste_prompt":"master step-by-step execution prompt"}'
    )


def build_architect_consensus_prompt(
    *,
    concept: str,
    domain_type: str,
    target_platforms: Sequence[str],
    blueprint_json: str,
    revision_num: int,
) -> str:
    """Blind N-member vote gate verifying architecture module boundaries, milestones & risk coverage."""
    plat = ", ".join(target_platforms) if target_platforms else "cross-platform"
    return (
        f"BLIND ARCHITECTURE & MILESTONE SIGN-OFF GATE (Revision #{revision_num})\n"
        f"DOMAIN: {domain_type} | PLATFORMS: {plat}\n"
        f"CONCEPT: {concept}\n"
        f"SYNTHESIZED ARCHITECT PLAN:\n{blueprint_json[:3200]}\n\n"
        "Evaluate strictly from an engineering, scalability, security, and token-efficiency perspective. "
        "Vote APPROVE only if module boundaries are clean, milestone order has valid dependencies, acceptance checks are testable, "
        "and the copy-paste prompts are ready for Antigravity/Claude Code without ambiguity.\n"
        "Return ONLY valid JSON:\n"
        '{"scores":{"feasibility":8,"modularity":9,"testability":8,"token_efficiency":9},'
        '"verdict":"APPROVE|REVISE|REJECT",'
        '"hard_veto_flags":[],'
        '"swipe_away_risks":["top technical risk"],'
        '"required_fixes":["if not APPROVE"],'
        '"open_questions":["any question requiring owner input"],'
        '"rationale":"1-2 concise sentences",'
        '"copy_paste_prompt":"refined master execution prompt if needed"}'
    )


def build_architect_followup_prompt(
    *,
    concept: str,
    domain_type: str,
    prior_overview: str,
    milestone_titles: Sequence[str],
    user_or_agent_message: str,
) -> str:
    """Route owner/agent clarification or milestone adjustments back to targeted Council members."""
    ms_list = "; ".join(milestone_titles[:8]) or "none"
    return (
        f"ARCHITECT COUNCIL FOLLOW-UP ({domain_type}): {concept}\n"
        f"CURRENT OVERVIEW: {prior_overview[:500]}\n"
        f"CURRENT MILESTONES: {ms_list}\n"
        f"CLARIFICATION / REVISION REQUEST:\n{user_or_agent_message[:1200]}\n\n"
        "Update only the affected modules/milestones and return a tight updated JSON response:\n"
        '{"summary":"updated overview","verdict":"APPROVE|REVISE|REJECT",'
        '"scores":{"feasibility":8,"modularity":8,"testability":8,"token_efficiency":8},'
        '"updated_decisions":["decision1"],'
        '"open_questions":[],'
        '"copy_paste_prompt":"updated master execution prompt"}'
    )
