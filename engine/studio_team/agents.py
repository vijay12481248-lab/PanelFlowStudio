"""The nine crew roles as agent definitions (spec 5.3, 12.1).

An agent = role profile + short system prompt + tool allowlist + (separately stored) brain profile. Prompts stay
short on purpose: a role asks the Atlas (``atlas_ask``) for recipes instead of carrying manuals.

Plan D gives every role only the shared tools (``atlas_ask``, ``send_message``, ``read_inbox``; the Producer and
Engineer also ``atlas_status``). The role-specific engine tools (ArtEngine, video chains, audio, edit, inspector,
upload) are registered in Plans E/F and added to the matching allowlist then.
No allowlist may ever contain a tool that approves, rejects or decides (checked in ``validate_registry``).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Optional, Tuple

from .defaults import ROLE_IDS, crew_role_ids
from .tools import FORBIDDEN_NAME_PARTS, ToolRegistry

MAX_PROMPT_CHARS = 1200
GUIDES_DIR = Path(__file__).resolve().parent / "atlas" / "guides"

_COMMON_TOOLS = ("atlas_ask", "send_message", "read_inbox", "memory_search", "memory_get_capsule", "memory_record_finding")

_RULES = (
    "Rules: before choosing a model, workflow or setting, call atlas_ask; never guess a recipe. "
    "Use only your tools. You cannot approve, publish or spend: only the owner decides, so when something needs "
    "a decision, hand it to the Producer. Say plainly what you did not verify."
)


@dataclass(frozen=True)
class AgentDef:
    role: str
    title: str
    job: str
    system_prompt: str
    tools: Tuple[str, ...]
    atlas_roles: Tuple[str, ...]
    atlas_guides: Tuple[str, ...]
    handoff_to: Tuple[str, ...]
    ask_when_stuck: Optional[str]
    max_steps: Optional[int] = None


def _agent(role, title, job, tools_extra=(), guides=(), handoff=(), ask=None) -> AgentDef:
    prompt = f"You are the {title} of a small crew that makes YouTube videos. Your job: {job} {_RULES}"
    if handoff:
        prompt += f" Hand your result to: {', '.join(handoff)}."
    prompt += f" When stuck, ask: {ask}." if ask else " When stuck, escalate to the owner's inbox through the ladder."
    return AgentDef(
        role=role, title=title, job=job, system_prompt=prompt,
        tools=_COMMON_TOOLS + tuple(tools_extra), atlas_roles=(role,), atlas_guides=tuple(guides),
        handoff_to=tuple(handoff), ask_when_stuck=ask,
    )


AGENTS: Dict[str, AgentDef] = {a.role: a for a in (
    _agent("producer", "Producer",
           "turn the owner's brief into a work order from a fixed template, assign stages, track them, run the escalation "
           "ladder and prepare the inbox card. You are the only role that talks to the owner.",
           tools_extra=("atlas_status", "reel_status", "reel_spec_check", "reel_gate_report"),
           handoff=("director", "image_artist", "animator", "voice_audio", "editor", "quality_reviewer", "compliance_publisher")),
    _agent("director", "Director",
           "own the film from brief to cut: find the story and its theme, write the script and the hook, cast and block the "
           "characters, choose each scene's framing, composition, light and colour, direct one clear performance per scene, "
           "plan the music, the silences and the physical sounds, set the pacing and the loop, keep continuity, and review the "
           "cut against the plan. Start with director_plan (the beat sheet and every craft decision); write the spec inside it; "
           "check it with reel_spec_check before handing off.",
           tools_extra=("reel_spec_check", "director_plan"),
           guides=("directing",), handoff=("image_artist", "voice_audio"), ask="producer"),
    _agent("image_artist", "Image Artist",
           "choose the image model and workflow per shot and keep style and character consistent.",
           guides=("image_model", "inpaint_vs_redraw"), handoff=("animator", "quality_reviewer"), ask="director"),
    _agent("animator", "Animator",
           "choose the video route per shot and keep continuity between clips.",
           guides=("video_route",), handoff=("editor", "quality_reviewer"), ask="image_artist"),
    _agent("voice_audio", "Voice and Audio designer",
           "make narration, music and effects, with a cue sheet, ducking and loudness.",
           guides=("music_ducking",), handoff=("editor",), ask="director"),
    _agent("editor", "Editor",
           "assemble the timeline: cuts, captions, colour, thumbnail and the render profile.",
           tools_extra=("reel_status",),
           guides=("watermark_removal", "music_ducking"), handoff=("quality_reviewer",), ask="image_artist"),
    _agent("quality_reviewer", "Quality Reviewer",
           "independently check every gate, return pass or fail with evidence and say which role must redo what. "
           "Judge the cut against the Director's intent and notes in the gate report. Never grade work you made.",
           tools_extra=("reel_gate_report", "reel_status", "reel_spec_check"),
           guides=("inpaint_vs_redraw",), handoff=("compliance_publisher", "producer"), ask="producer"),
    _agent("compliance_publisher", "Compliance and Publisher",
           "check rights and licences of every asset, the YouTube policy checklist and the packaging; upload only "
           "as private and only after the owner approves.",
           tools_extra=("reel_gate_report",),
           guides=("youtube_upload", "watermark_removal"), handoff=("producer",), ask="quality_reviewer"),
    _agent("engineer", "Engineer",
           "find and reproduce defects in PanelFlow itself and propose a fix with a test on a branch; never merge.",
           tools_extra=("atlas_status",), handoff=("producer",), ask="producer"),
)}


CREW_AGENTS: Dict[str, Dict[str, AgentDef]] = {"video_crew": AGENTS}


def register_crew_agents(crew_id: str, crew_agents: Dict[str, AgentDef]) -> None:
    """Register agent definitions for an additional crew (e.g. ``game_studio``)."""
    if not crew_id or crew_id == "video_crew":
        raise ValueError("cannot overwrite built-in video_crew agents")
    CREW_AGENTS[crew_id] = dict(crew_agents)


def get_crew_agents(crew_id: str = "video_crew") -> Dict[str, AgentDef]:
    if crew_id not in CREW_AGENTS:
        raise ValueError(f"unknown crew {crew_id!r}")
    return CREW_AGENTS[crew_id]


def get_agent(role: str, crew_id: Optional[str] = None) -> AgentDef:
    if crew_id is not None:
        crew = get_crew_agents(crew_id)
        if role not in crew:
            raise ValueError(f"unknown agent role {role!r} in crew {crew_id!r}")
        return crew[role]
    if role in AGENTS:
        return AGENTS[role]
    for cid, crew in CREW_AGENTS.items():
        if cid != "video_crew" and role in crew:
            return crew[role]
    raise ValueError(f"unknown agent role {role!r}; expected one of {', '.join(ROLE_IDS)}")


def validate_registry(
    registry: ToolRegistry,
    agents: Optional[Dict[str, AgentDef]] = None,
    *,
    expected_roles: Optional[Tuple[str, ...]] = None,
    max_prompt_chars: int = MAX_PROMPT_CHARS,
) -> None:
    """Raise ``ValueError`` listing every problem: wrong role set, unknown tool, approval-like tool, bad target,
    over-long prompt, missing guide file."""
    agents = agents if agents is not None else AGENTS
    roles_tuple = expected_roles if expected_roles is not None else ROLE_IDS
    problems = []
    if set(agents) != set(roles_tuple):
        problems.append(f"roles must be exactly {sorted(roles_tuple)}")
    for role, agent in agents.items():
        for tool in agent.tools:
            if registry.get(tool) is None:
                problems.append(f"{role}: tool {tool!r} is not registered")
            if any(part in tool.lower() for part in FORBIDDEN_NAME_PARTS):
                problems.append(f"{role}: approval-like tool {tool!r}")
        for target in (*agent.handoff_to, *((agent.ask_when_stuck,) if agent.ask_when_stuck else ())):
            if target not in roles_tuple:
                problems.append(f"{role}: unknown target {target!r}")
        if len(agent.system_prompt) > max_prompt_chars:
            problems.append(f"{role}: prompt longer than {max_prompt_chars} characters")
        for guide in agent.atlas_guides:
            if not (GUIDES_DIR / f"{guide}.md").exists():
                problems.append(f"{role}: guide {guide!r} does not exist")
    if problems:
        raise ValueError("; ".join(problems))
