"""Default brain profiles for the nine Studio Team roles (local Ollama only, cloud off),
plus Frontier-First + Local-GPU-Fallback profile helpers for autonomous production."""
from __future__ import annotations

from typing import Any, List, Optional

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

_TIERS = {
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


def default_profile(agent_id: str) -> BrainProfile:
    """Local-first default: Ollama qwen3.5:9b, no escalation, cloud not allowed."""
    if agent_id not in _TIERS:
        raise ValueError(f"unknown agent role {agent_id!r}; expected one of {', '.join(ROLE_IDS)}")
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
        raise ValueError(f"unknown agent role {agent_id!r}; expected one of {', '.join(ROLE_IDS)}")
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

    def list(self) -> List[BrainProfile]:
        return [self.get(role) for role in ROLE_IDS]
