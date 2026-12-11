"""Smart task-complexity model router & per-agent Crew override resolver.

Classifies tasks deterministically (<1ms, 0 LLM tokens) into 4 cost/difficulty tiers:
  - ``quick_qa``      : greetings, short Q&A, lookups -> free / flash / local models
  - ``routine_work``  : checklists, QA scans, docs/JSON -> fast efficient models
  - ``coding_build``  : multi-file code, scripts, shaders, UI -> strong coding models
  - ``frontier_hard`` : hard debugging, architecture, strategic design -> top frontier models

Per-agent overrides configured by the owner in ``TeamSettings.agent_routes`` take
precedence over Smart Auto selection, while ``strategy == "auto"`` dynamically picks
the best enabled provider + model to save frontier quota and API tokens.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

CREW_AGENT_CATALOG: List[Dict[str, str]] = [
    {"id": "game_director", "crew": "game_studio", "title": "Game Director (CEO)", "default_tier": "frontier_hard", "purpose": "Vision, 3 Design Pillars & studio gates"},
    {"id": "level_designer", "crew": "game_studio", "title": "Lead Game & Level Designer", "default_tier": "coding_build", "purpose": "Physics tuning, level JSON & boss balance"},
    {"id": "godot_architect", "crew": "game_studio", "title": "Godot Engineering Architect", "default_tier": "frontier_hard", "purpose": "System architecture, project.godot & autoload contracts"},
    {"id": "godot_gameplay_dev", "crew": "game_studio", "title": "Gameplay & World Dev", "default_tier": "coding_build", "purpose": "Player FSM, TileMapLayer, AI, shaders & HUD code"},
    {"id": "qa_verifier", "crew": "game_studio", "title": "QA & Craft Verifier", "default_tier": "routine_work", "purpose": "File checks, schema checks, static typing & sign-off"},
    {"id": "producer", "crew": "video_crew", "title": "Video Producer", "default_tier": "routine_work", "purpose": "Production plan & milestone tracking"},
    {"id": "director", "crew": "video_crew", "title": "Creative Director", "default_tier": "frontier_hard", "purpose": "Story, shot scripting & visual direction"},
    {"id": "quality_reviewer", "crew": "video_crew", "title": "Quality Reviewer", "default_tier": "routine_work", "purpose": "Deliverable & framing audit"},
    {"id": "architect", "crew": "none", "title": "Lead Architect", "default_tier": "frontier_hard", "purpose": "Folder structure & design blueprint"},
    {"id": "builder", "crew": "none", "title": "Senior Builder", "default_tier": "coding_build", "purpose": "Core implementation & file generation"},
    {"id": "reviewer", "crew": "none", "title": "QA Reviewer", "default_tier": "routine_work", "purpose": "Verification & completeness check"},
]

_FRONTIER_KW = re.compile(
    r"\b(architect|architecture|debug|root cause|race condition|deadlock|refactor|security|auth|oauth|"
    r"design pattern|system design|optimize|benchmark|hard problem|complex|full game|end[- ]to[- ]end|"
    r"multi[- ]agent|pipeline|3[- ]phase boss|state machine)\b",
    re.IGNORECASE,
)
_CODING_KW = re.compile(
    r"\b(implement|build|create|write|script|code|component|shader|gdscript|typescript|react|python|"
    r"fastapi|function|class|endpoint|ui|frontend|backend|fix|patch|level|scene)\b",
    re.IGNORECASE,
)
_QUICK_QA_KW = re.compile(
    r"^(hi|hello|hey|ok|thanks|what|why|how|when|who|which|explain|summarize|define|list|show|check)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class RouteDecision:
    provider_id: str
    model: Optional[str]
    tier: str  # fixed | quick_qa | routine_work | coding_build | frontier_hard
    reason: str
    switched: bool = False


def classify_task_complexity(
    prompt: str,
    *,
    agent_role: Optional[str] = None,
    has_schema: bool = False,
    step_index: int = 0,
) -> Tuple[str, str]:
    """Classify prompt/step into ``quick_qa``, ``routine_work``, ``coding_build``, or ``frontier_hard``."""
    text = (prompt or "").strip()
    role = (agent_role or "").strip().lower()

    # Subsequent QA / verification / review roles save frontier tokens unless hitting a complex error
    if role in ("qa_verifier", "quality_reviewer", "reviewer", "producer"):
        if len(text) > 1800 or "traceback" in text.lower() or "critical" in text.lower():
            return "coding_build", "QA deep audit"
        return "routine_work", f"{role} verification & checks (token-saving)"

    if role in ("game_director", "godot_architect", "director", "architect"):
        if step_index >= 2 and not _FRONTIER_KW.search(text):
            return "coding_build", f"{role} follow-up handoff step"
        return "frontier_hard", f"{role} architecture & planning"

    if role in ("godot_gameplay_dev", "builder", "level_designer"):
        if step_index >= 3 and "verify" in text.lower():
            return "routine_work", f"{role} final check"
        return "coding_build", f"{role} implementation"

    # General prompt classification (Chat / Single-Agent / Smart Auto)
    if not has_schema and len(text) <= 240 and not _CODING_KW.search(text) and not _FRONTIER_KW.search(text):
        if _QUICK_QA_KW.search(text) or text.endswith("?") or len(text) <= 60:
            return "quick_qa", "Short Q&A / greeting (saving premium tokens)"

    if _FRONTIER_KW.search(text) or len(text) >= 1200:
        return "frontier_hard", "Complex architecture / debugging / deep task"

    if _CODING_KW.search(text) or has_schema or len(text) >= 300:
        return "coding_build", "Coding / implementation / structured task"

    return "routine_work", "General routine task"


def _provider_available(pid: str, svc: Any) -> bool:
    """Return True if ``pid`` is enabled/configured on ``svc``."""
    from engine.studio_team.backends.opencode import OPENCODE_SECRET_REF
    from engine.studio_team.backends.sdk import GEMINI_SECRET_REF

    if pid in ("antigravity", "agy"):
        return bool(getattr(svc.settings, "agy_enabled", False))
    if pid == "opencode":
        return bool(getattr(svc.settings, "opencode_enabled", False))
    if pid in ("sdk", "antigravity_sdk"):
        return bool(svc.secrets.has(GEMINI_SECRET_REF) or getattr(svc.settings, "agy_enabled", False))
    if pid in ("opencode_go", "opencode_zen"):
        return bool(svc.providers.get(pid) is not None or svc.secrets.has(OPENCODE_SECRET_REF))
    if pid == "ollama":
        return False  # Explicit local fallback only unless already enabled in a fixed route or fallback check
    return svc.providers.get(pid) is not None


def _pick_first_matching(available_models: List[str], preferred: List[str]) -> Optional[str]:
    if not available_models:
        return None
    low_map = {m.lower(): m for m in available_models}
    for cand in preferred:
        if cand.lower() in low_map:
            return low_map[cand.lower()]
    return None


def _auto_candidate_for_tier(tier: str, svc: Any, preferred_pid: Optional[str] = None) -> Optional[Tuple[str, Optional[str], str]]:
    """Choose best ``(provider_id, model, description)`` among active providers for ``tier``."""
    or_entry = svc.providers.get("openrouter")
    go_entry = svc.providers.get("opencode_go")
    free_entry = svc.providers.get("freellmapi")
    or_models = list(or_entry.models) if or_entry else []
    go_models = list(go_entry.models) if go_entry else []
    free_models = list(free_entry.models) if free_entry else []

    if tier == "quick_qa":
        candidates: List[Tuple[str, Optional[str], str]] = []
        if _provider_available("freellmapi", svc):
            mdl = _pick_first_matching(free_models, ["auto", "gemini-2.5-flash", "gemini-flash"]) or "auto"
            candidates.append(("freellmapi", mdl, "Free local router for quick Q&A"))
        if _provider_available("openrouter", svc):
            mdl = _pick_first_matching(or_models, ["openrouter/free", "google/gemma-4-31b-it:free", "nvidia/nemotron-3.5-super-vl:free", "openrouter/auto"]) or "openrouter/free"
            candidates.append(("openrouter", mdl, "OpenRouter zero-cost/free tier for quick Q&A"))
        if _provider_available("opencode", svc):
            candidates.append(("opencode", "opencode/deepseek-v4.1-flash-free", "OpenCode fast free model for quick Q&A"))
        if _provider_available("opencode_go", svc):
            mdl = _pick_first_matching(go_models, ["deepseek-v4.1-flash", "hy4-flash", "glm-5.3-flash"]) or "deepseek-v4.1-flash"
            candidates.append(("opencode_go", mdl, "OpenCode Go flash model for quick Q&A"))
        if _provider_available("antigravity", svc):
            candidates.append(("antigravity", "gemini-4-hydrogen-low", "Antigravity low-effort tier (quota-saving)"))
    elif tier == "routine_work":
        candidates = []
        if _provider_available("opencode_go", svc):
            mdl = _pick_first_matching(go_models, ["deepseek-v4.1-flash", "qwen3.8-flash", "glm-5.3-flash", "gemini-4-argon"]) or "deepseek-v4.1-flash"
            candidates.append(("opencode_go", mdl, "OpenCode Go fast balanced model for routine/QA work"))
        if _provider_available("opencode", svc):
            candidates.append(("opencode", "opencode-go/deepseek-v4.1-flash", "OpenCode fast tier for routine/QA work"))
        if _provider_available("freellmapi", svc):
            mdl = _pick_first_matching(free_models, ["auto", "gemini-2.5-flash", "claude-haiku-4-5"]) or "auto"
            candidates.append(("freellmapi", mdl, "FreeLLMAPI balanced model for routine/QA work"))
        if _provider_available("openrouter", svc):
            mdl = _pick_first_matching(or_models, ["openrouter/free", "google/gemma-4-31b-it:free", "openrouter/auto"]) or "openrouter/auto"
            candidates.append(("openrouter", mdl, "OpenRouter efficient model for routine/QA work"))
        if _provider_available("antigravity", svc):
            candidates.append(("antigravity", "gemini-4-hydrogen-medium", "Antigravity medium tier (balanced quota)"))
    elif tier == "coding_build":
        candidates = []
        if _provider_available("opencode_go", svc):
            mdl = _pick_first_matching(go_models, ["qwen4-max", "deepseek-v4-pro", "glm-5.4", "gemini-4-argon"]) or "qwen4-max"
            candidates.append(("opencode_go", mdl, "OpenCode Go high-skill coder"))
        if _provider_available("opencode", svc):
            oc_pref = getattr(svc.settings, "opencode_model", "opencode-go/qwen4-max")
            mdl = oc_pref if oc_pref.startswith(("opencode-go/", "claude-agent/")) else "opencode-go/qwen4-max"
            candidates.append(("opencode", mdl, "OpenCode coding tier"))
        if _provider_available("antigravity", svc):
            candidates.append(("antigravity", getattr(svc.settings, "agy_model", "gemini-4-hydrogen-high"), "Antigravity high tier for coding"))
        if _provider_available("openrouter", svc):
            mdl = _pick_first_matching(or_models, ["google/gemini-4-hydrogen", "openrouter/auto"]) or (or_models[0] if or_models else "openrouter/auto")
            candidates.append(("openrouter", mdl, "OpenRouter coding tier"))
        if _provider_available("freellmapi", svc):
            mdl = _pick_first_matching(free_models, ["claude-sonnet-4-5", "auto", "fusion"]) or "auto"
            candidates.append(("freellmapi", mdl, "FreeLLMAPI coding tier"))
    else:  # frontier_hard
        candidates = []
        if _provider_available("antigravity", svc):
            candidates.append(("antigravity", getattr(svc.settings, "agy_model", "gemini-4-hydrogen-high"), "Antigravity frontier tier"))
        if _provider_available("openrouter", svc):
            mdl = _pick_first_matching(or_models, ["google/gemini-4-hydrogen", "google/gemini-4-carbon", "openrouter/auto"]) or "openrouter/auto"
            candidates.append(("openrouter", mdl, "OpenRouter frontier model"))
        if _provider_available("opencode_go", svc):
            mdl = _pick_first_matching(go_models, ["gemini-4-argon", "qwen4-max", "deepseek-v4-pro", "kimi-k3.1-pro"]) or "gemini-4-argon"
            candidates.append(("opencode_go", mdl, "OpenCode Go frontier model"))
        if _provider_available("opencode", svc):
            oc_pref = getattr(svc.settings, "opencode_model", "opencode-go/gemini-4-argon")
            mdl = oc_pref if oc_pref.startswith(("opencode-go/", "opencode/", "claude-agent/")) else "opencode-go/gemini-4-argon"
            candidates.append(("opencode", mdl, "OpenCode frontier model"))
        if _provider_available("freellmapi", svc):
            mdl = _pick_first_matching(free_models, ["fusion", "claude-opus-4-5", "auto"]) or "auto"
            candidates.append(("freellmapi", mdl, "FreeLLMAPI fusion frontier model"))

    if not candidates:
        return None
    # If the user's selected primary provider matches one of the candidates at the same tier, slightly prefer staying consistent within frontier_hard
    if preferred_pid and tier == "frontier_hard":
        for c in candidates:
            if c[0] == preferred_pid:
                return c
    return candidates[0]


def resolve_smart_route(
    *,
    svc: Any,
    requested_provider: Optional[str],
    requested_model: Optional[str],
    prompt: str,
    agent_role: Optional[str] = None,
    has_schema: bool = False,
    step_index: int = 0,
    crew_mode: bool = False,
) -> RouteDecision:
    """Resolve the provider & model for a turn or Crew step, respecting per-agent overrides & Smart Token Saver."""
    req_pid = (requested_provider or "").strip()
    req_mdl = (requested_model or "").strip() or None
    routes = getattr(svc.settings, "agent_routes", {}) or {}
    smart_on = bool(getattr(svc.settings, "smart_routing_enabled", True))

    # 1. Explicit per-agent Crew override configured in Settings
    if agent_role and agent_role in routes:
        rule = routes[agent_role]
        if rule.get("strategy") == "fixed":
            fixed_pid = (rule.get("provider_id") or "").strip()
            fixed_mdl = (rule.get("model") or "").strip() or None
            if fixed_pid and fixed_pid != "auto" and _provider_available(fixed_pid, svc):
                return RouteDecision(
                    provider_id=fixed_pid,
                    model=fixed_mdl,
                    tier="fixed",
                    reason=f"Configured override for {agent_role}",
                    switched=(fixed_pid != req_pid or (fixed_mdl is not None and fixed_mdl != req_mdl)),
                )

    # 2. Direct manual provider/model choice outside Crew (unless user chose 'auto' Smart mode)
    if not crew_mode and req_pid and req_pid != "auto":
        if req_mdl is not None or not smart_on:
            return RouteDecision(
                provider_id=req_pid,
                model=req_mdl,
                tier="fixed",
                reason="Explicit provider/model selection",
                switched=False,
            )

    # 3. Smart Auto-Routing (active in 'auto' mode or Crew/Agent when smart_routing_enabled=True)
    if req_pid == "auto" or smart_on:
        tier, why = classify_task_complexity(
            prompt,
            agent_role=agent_role,
            has_schema=has_schema,
            step_index=step_index,
        )
        picked = _auto_candidate_for_tier(tier, svc, preferred_pid=None if req_pid == "auto" else req_pid)
        if picked is not None:
            pick_pid, pick_mdl, pick_note = picked
            return RouteDecision(
                provider_id=pick_pid,
                model=pick_mdl,
                tier=tier,
                reason=f"{why} -> {pick_note}",
                switched=(pick_pid != req_pid or pick_mdl != req_mdl),
            )

    fallback_pid = req_pid if (req_pid and req_pid != "auto") else "antigravity"
    return RouteDecision(
        provider_id=fallback_pid,
        model=req_mdl,
        tier="fixed",
        reason="Default active provider",
        switched=False,
    )
