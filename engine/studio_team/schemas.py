"""Brain schemas: tiers, targets, profiles, requests, results and errors."""
from __future__ import annotations

from decimal import Decimal
from enum import Enum, IntEnum
from typing import List, Optional

from pydantic import BaseModel, Field, model_validator


class Tier(IntEnum):
    T0 = 0
    T1 = 1
    T2 = 2
    T3 = 3


class Backend(str, Enum):
    SDK = "sdk"
    AGY = "agy"
    OPENCODE = "opencode"
    GATEWAY = "gateway"
    OLLAMA = "ollama"
    WEB_BRIDGE = "web_bridge"


class BrainTarget(BaseModel):
    backend: Backend
    model: str
    provider_id: Optional[str] = None
    effort: Optional[str] = None

    @model_validator(mode="after")
    def _gateway_needs_provider(self) -> "BrainTarget":
        if self.backend == Backend.GATEWAY and not self.provider_id:
            raise ValueError("gateway targets require provider_id")
        return self


class BrainProfile(BaseModel):
    agent_id: str
    tier: Tier
    targets: List[BrainTarget]
    escalation: List[BrainTarget] = Field(default_factory=list)
    allow_cloud: bool = False
    max_tokens: int = Field(default=2048, gt=0, le=1_000_000)
    budget_usd: Optional[Decimal] = Field(default=None, ge=0)


class BrainRequest(BaseModel):
    agent_id: str
    prompt: str
    system: Optional[str] = None
    output_schema: Optional[dict] = None
    brief_id: Optional[str] = None
    channel_id: Optional[str] = None
    temperature: float = Field(default=0.2, ge=0, le=2)
    contains_rights_gated: bool = False
    timeout_seconds: int = Field(default=180, gt=0)
    # None = the profile's max_tokens. A tool-loop step (a tiny JSON reply) still needs headroom for the model's thinking.
    max_tokens: Optional[int] = Field(default=None, gt=0, le=1_000_000)


class BrainResult(BaseModel):
    text: str
    data: Optional[dict]
    backend: Backend
    model: str
    tokens_in: int
    tokens_out: int
    cost_usd: Decimal
    latency_ms: int
    fallback_from: Optional[str] = None
    escalated: bool = False


class BrainError(Exception):
    """Base class for all brain-layer errors."""


class NoBrainConfigured(BrainError):
    pass


class AllBrainsFailed(BrainError):
    def __init__(self, reasons: List[str]):
        self.reasons = list(reasons)
        super().__init__("all brains failed: " + "; ".join(self.reasons))


class BudgetExceeded(BrainError):
    pass


class CloudNotAllowed(BrainError):
    pass


class BrainSchemaError(BrainError):
    pass


class BrainStoreError(BrainError):
    """A profile/provider file or the ledger could not be read or written (damaged file, locked database)."""


class BackendDisabled(BrainError):
    pass


class BrainRequestTooLarge(BrainError):
    pass


def target_label(t: BrainTarget) -> str:
    """Stable 'backend:model' label used in the ledger and fallback_from."""
    return f"{t.backend.value}:{t.model}"
