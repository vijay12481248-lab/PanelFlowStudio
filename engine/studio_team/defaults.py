"""Default brain profiles for the nine Studio Team roles (local Ollama only, cloud off)."""
from __future__ import annotations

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
