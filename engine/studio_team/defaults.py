"""Default brain profiles for the nine Studio Team roles (local Ollama only, cloud off),
plus Frontier-First + Local-GPU-Fallback profile helpers for autonomous production."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from .schemas import Backend, BrainProfile, BrainTarget, Tier

ROLE_IDS = (
    "producer",
    "director",
    "image_artist",
    "animator",
    "voice_audio",
    "editor",
    "quality_reviewer",
    "compliance_publisher",
    "engineer",
)

DEFAULT_MODEL = "qwen3.5:9b"

_TIERS: Dict[str, Tier] = {
    "producer": Tier.T2,
    "director": Tier.T2,
    "image_artist": Tier.T1,
    "animator": Tier.T1,
    "voice_audio": Tier.T1,
    "editor": Tier.T1,
    "quality_reviewer": Tier.T1,
    "compliance_publisher": Tier.T2,
    "engineer": Tier.T3,
}

_CREWS: Dict[str, Tuple[str, ...]] = {
    "video_crew": ROLE_IDS,
}


def register_crew_roles(crew_id: str, roles: Dict[str, Tier]) -> None:
    """Register roles and tiers for an additional studio crew (e.g. ``game_studio``)."""
    if not crew_id or crew_id == "video_crew":
        raise ValueError("cannot overwrite built-in video_crew roles")
    if not roles:
        raise ValueError("crew must declare at least one role")
    for role_id, tier in roles.items():
        if role_id in ROLE_IDS:
            raise ValueError(f"role {role_id!r} collides with built-in video_crew")
        _TIERS[role_id] = tier
    _CREWS[crew_id] = tuple(roles.keys())


def crew_role_ids(crew_id: str = "video_crew") -> Tuple[str, ...]:
    if crew_id not in _CREWS:
        raise ValueError(f"unknown crew {crew_id!r}; expected one of {', '.join(sorted(_CREWS))}")
    return _CREWS[crew_id]


def list_crews() -> Tuple[str, ...]:
    return tuple(_CREWS.keys())


def all_role_ids() -> Tuple[str, ...]:
    seen: List[str] = []
    for roles in _CREWS.values():
        for r in roles:
            if r not in seen:
                seen.append(r)
    return tuple(seen)


def default_profile(agent_id: str) -> BrainProfile:
    """Local-first default: Ollama qwen3.5:9b, no escalation, cloud not allowed."""
    if agent_id not in _TIERS:
        raise ValueError(f"unknown agent role {agent_id!r}; expected one of {', '.join(all_role_ids())}")
    return BrainProfile(
        agent_id=agent_id,
        tier=_TIERS[agent_id],
        targets=[BrainTarget(backend=Backend.OLLAMA, model=DEFAULT_MODEL)],
        escalation=[],
        allow_cloud=False,
    )


def frontier_first_profile(
    agent_id: str,
    *,
    saved_profile: Optional[BrainProfile] = None,
    preferred_web_provider: str = "auto",
    prefer_frontier: bool = True,
) -> BrainProfile:
    """Build a profile prioritizing Frontier models first, with Local GPU Ollama fallback.

    Order when ``prefer_frontier`` is True:
    1. Any configured non-local / non-Ollama targets on ``saved_profile`` (e.g. Gateway, SDK, AGY)
    2. Universal Web AI Frontier Bridge (``web_bridge:<preferred_web_provider>``)
    3. Local GPU fallback (``ollama:qwen3.5:9b``)
    """
    if agent_id not in _TIERS:
        raise ValueError(f"unknown agent role {agent_id!r}; expected one of {', '.join(all_role_ids())}")
    base = saved_profile or default_profile(agent_id)
    local_target = BrainTarget(backend=Backend.OLLAMA, model=DEFAULT_MODEL)

    if not prefer_frontier:
        targets = [t for t in base.targets if t.backend == Backend.OLLAMA] or [local_target]
        return BrainProfile(
            agent_id=agent_id,
            tier=base.tier,
            targets=targets,
            escalation=list(base.escalation),
            allow_cloud=False,
            max_tokens=max(base.max_tokens, 4096),
            budget_usd=base.budget_usd,
        )

    targets: List[BrainTarget] = []
    seen: set[tuple[str, str, Optional[str]]] = set()

    def _add(t: BrainTarget) -> None:
        key = (t.backend.value, t.model, t.provider_id)
        if key not in seen:
            seen.add(key)
            targets.append(t)

    for t in base.targets:
        if t.backend not in (Backend.OLLAMA, Backend.WEB_BRIDGE):
            _add(t)
    _add(BrainTarget(backend=Backend.WEB_BRIDGE, model=preferred_web_provider or "auto"))
    for t in base.targets:
        if t.backend == Backend.OLLAMA:
            _add(t)
    _add(local_target)

    escalation: List[BrainTarget] = list(base.escalation)
    if not escalation:
        escalation = [
            BrainTarget(backend=Backend.WEB_BRIDGE, model=preferred_web_provider or "auto"),
            local_target,
        ]

    return BrainProfile(
        agent_id=agent_id,
        tier=base.tier,
        targets=targets,
        escalation=escalation,
        allow_cloud=base.allow_cloud,
        max_tokens=max(base.max_tokens, 4096),
        budget_usd=base.budget_usd,
    )


class FrontierFirstProfileStore:
    """Read-only ProfileStore wrapper returning Frontier-First + Local-GPU-Fallback profiles."""

    def __init__(
        self,
        inner: Any,
        *,
        prefer_frontier: bool = True,
        preferred_web_provider: str = "auto",
    ) -> None:
        self._inner = inner
        self._prefer_frontier = prefer_frontier
        self._preferred_web_provider = preferred_web_provider

    def get(self, agent_id: str) -> BrainProfile:
        saved = self._inner.get(agent_id)
        return frontier_first_profile(
            agent_id,
            saved_profile=saved,
            preferred_web_provider=self._preferred_web_provider,
            prefer_frontier=self._prefer_frontier,
        )

    def list(self, crew_id: Optional[str] = None) -> List[BrainProfile]:
        roles = crew_role_ids(crew_id) if crew_id is not None else ROLE_IDS
        return [self.get(role) for role in roles]


_CREATIVE_T3_ROLES = frozenset({
    "game_director",
    "level_designer",
    "godot_architect",
    "godot_gameplay_dev",
    "godot_world_ai_dev",
    "director",
    "engineer",
})


def lean_company_profile(
    agent_id: str,
    *,
    saved_profile: Optional[BrainProfile] = None,
    preferred_web_provider: str = "auto",
    brain_mode: str = "lean_company",
    agy_model: str = "gemini-4-hydrogen-high",
    agy_effort: Optional[str] = "medium",
    agy_enabled: bool = False,
    opencode_enabled: bool = False,
    opencode_model: str = "freellmapi/auto",
    sdk_enabled: bool = False,
    sdk_model: str = "gemini-2.5-pro",
    gateway_targets: Optional[List[BrainTarget]] = None,
) -> BrainProfile:
    """Cost-minimizing company profile: T1/routine specialists run local Ollama first with frontier escalation;
    T2/T3 core architecture & gameplay leads run Antigravity/OpenCode/SDK/Gateway/WebBridge with tightened token caps.
    """
    if brain_mode == "frontier_all":
        prof = frontier_first_profile(
            agent_id, saved_profile=saved_profile, preferred_web_provider=preferred_web_provider, prefer_frontier=True
        )
        extra: List[BrainTarget] = []
        if agy_enabled:
            extra.append(BrainTarget(backend=Backend.AGY, model=agy_model or "gemini-4-hydrogen-high", effort=agy_effort or None))
        if opencode_enabled:
            extra.append(BrainTarget(backend=Backend.OPENCODE, model=opencode_model or "freellmapi/auto"))
        if sdk_enabled:
            extra.append(BrainTarget(backend=Backend.SDK, model=sdk_model or "gemini-2.5-pro"))
        for g in (gateway_targets or []):
            extra.append(g)
        if extra:
            seen_k = set()
            merged = []
            for t in [*extra, *prof.targets]:
                k = (t.backend.value, t.model, t.provider_id)
                if k not in seen_k:
                    seen_k.add(k)
                    merged.append(t)
            return BrainProfile(
                agent_id=prof.agent_id,
                tier=prof.tier,
                targets=merged,
                escalation=prof.escalation or merged,
                allow_cloud=True,
                max_tokens=prof.max_tokens,
                budget_usd=prof.budget_usd,
            )
        return prof
    if brain_mode == "local_only":
        return frontier_first_profile(
            agent_id, saved_profile=saved_profile, preferred_web_provider=preferred_web_provider, prefer_frontier=False
        )

    if agent_id not in _TIERS:
        raise ValueError(f"unknown agent role {agent_id!r}; expected one of {', '.join(all_role_ids())}")
    base = saved_profile or default_profile(agent_id)
    local_target = BrainTarget(backend=Backend.OLLAMA, model=DEFAULT_MODEL)
    web_target = BrainTarget(backend=Backend.WEB_BRIDGE, model=preferred_web_provider or "auto")
    agy_target = BrainTarget(backend=Backend.AGY, model=agy_model or "gemini-4-hydrogen-high", effort=agy_effort or None)
    oc_target = BrainTarget(backend=Backend.OPENCODE, model=opencode_model or "freellmapi/auto")
    sdk_target = BrainTarget(backend=Backend.SDK, model=sdk_model or "gemini-2.5-pro")
    gw_list = list(gateway_targets or [])

    if brain_mode == "antigravity":
        t_list = [agy_target, *([oc_target] if opencode_enabled else []), *gw_list, web_target, local_target]
        return BrainProfile(
            agent_id=agent_id,
            tier=base.tier,
            targets=t_list,
            escalation=t_list,
            allow_cloud=True,
            max_tokens=2048 if agent_id in _CREATIVE_T3_ROLES else 1400,
            budget_usd=base.budget_usd,
        )

    if brain_mode == "opencode":
        t_list = [oc_target, *([agy_target] if agy_enabled else []), *gw_list, web_target, local_target]
        return BrainProfile(
            agent_id=agent_id,
            tier=base.tier,
            targets=t_list,
            escalation=t_list,
            allow_cloud=True,
            max_tokens=2048 if agent_id in _CREATIVE_T3_ROLES else 1400,
            budget_usd=base.budget_usd,
        )

    if brain_mode == "sdk":
        t_list = [sdk_target, *([agy_target] if agy_enabled else []), *([oc_target] if opencode_enabled else []), *gw_list, web_target, local_target]
        return BrainProfile(
            agent_id=agent_id,
            tier=base.tier,
            targets=t_list,
            escalation=t_list,
            allow_cloud=True,
            max_tokens=2048 if agent_id in _CREATIVE_T3_ROLES else 1400,
            budget_usd=base.budget_usd,
        )

    frontier_chain: List[BrainTarget] = []
    if agy_enabled:
        frontier_chain.append(agy_target)
    if opencode_enabled:
        frontier_chain.append(oc_target)
    if sdk_enabled:
        frontier_chain.append(sdk_target)
    frontier_chain.extend(gw_list)

    if agent_id in _CREATIVE_T3_ROLES:
        # High-leverage architecture/gameplay leads: Antigravity / OpenCode / SDK / Gateway -> Web Bridge -> Ollama.
        prof = frontier_first_profile(
            agent_id, saved_profile=base, preferred_web_provider=preferred_web_provider, prefer_frontier=True
        )
        targets = [*frontier_chain, *prof.targets]
        seen_t = set()
        dedup_targets = []
        for t in targets:
            k = (t.backend.value, t.model, t.provider_id)
            if k not in seen_t:
                seen_t.add(k)
                dedup_targets.append(t)
        allow_cloud = bool(frontier_chain) or prof.allow_cloud
        return BrainProfile(
            agent_id=prof.agent_id,
            tier=prof.tier,
            targets=dedup_targets,
            escalation=prof.escalation or dedup_targets,
            allow_cloud=allow_cloud,
            max_tokens=min(int(prof.max_tokens), 2048),
            budget_usd=prof.budget_usd,
        )

    # Routine/formatting/verification/support roles: $0 local Ollama primary, frontier escalation if stuck.
    escalation = list(base.escalation) or ([*frontier_chain, web_target] if frontier_chain else [web_target])
    return BrainProfile(
        agent_id=agent_id,
        tier=base.tier,
        targets=[local_target, *frontier_chain, web_target],
        escalation=escalation,
        allow_cloud=True if frontier_chain else base.allow_cloud,
        max_tokens=1400,
        budget_usd=base.budget_usd,
    )


class LeanCompanyProfileStore:
    """ProfileStore wrapper supporting ``lean_company``, ``antigravity``, ``opencode``, ``sdk``, ``frontier_all``, and ``local_only``."""

    def __init__(
        self,
        inner: Any,
        *,
        brain_mode: str = "lean_company",
        preferred_web_provider: str = "auto",
        agy_model: str = "gemini-4-hydrogen-high",
        agy_effort: Optional[str] = "medium",
        agy_enabled: bool = False,
        opencode_enabled: bool = False,
        opencode_model: str = "freellmapi/auto",
        sdk_enabled: bool = False,
        sdk_model: str = "gemini-2.5-pro",
        gateway_targets: Optional[List[BrainTarget]] = None,
    ) -> None:
        self._inner = inner
        self._brain_mode = brain_mode or "lean_company"
        self._preferred_web_provider = preferred_web_provider
        self._agy_model = agy_model
        self._agy_effort = agy_effort
        self._agy_enabled = bool(agy_enabled)
        self._opencode_enabled = bool(opencode_enabled)
        self._opencode_model = opencode_model
        self._sdk_enabled = bool(sdk_enabled)
        self._sdk_model = sdk_model
        self._gateway_targets = list(gateway_targets or [])

    def get(self, agent_id: str) -> BrainProfile:
        saved = self._inner.get(agent_id)
        return lean_company_profile(
            agent_id,
            saved_profile=saved,
            preferred_web_provider=self._preferred_web_provider,
            brain_mode=self._brain_mode,
            agy_model=self._agy_model,
            agy_effort=self._agy_effort,
            agy_enabled=self._agy_enabled,
            opencode_enabled=self._opencode_enabled,
            opencode_model=self._opencode_model,
            sdk_enabled=self._sdk_enabled,
            sdk_model=self._sdk_model,
            gateway_targets=self._gateway_targets,
        )

    def list(self, crew_id: Optional[str] = None) -> List[BrainProfile]:
        roles = crew_role_ids(crew_id) if crew_id is not None else ROLE_IDS
        return [self.get(role) for role in roles]
