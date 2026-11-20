"""Common gate result. A gate measures; it never decides an approval.

`not_verified` means "a required check could not run": it is never a pass and blocks `ready` (see aggregate.py).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, List

STATUSES = ("pass", "fail", "not_verified")


@dataclass(frozen=True)
class Redo:
    role: str  # who must redo it (a role id from defaults.ROLE_IDS or a stage name)
    what: str

    def to_dict(self) -> dict:
        return {"role": self.role, "what": self.what}


@dataclass
class GateResult:
    gate_id: str
    status: str
    summary: str
    evidence: dict = field(default_factory=dict)  # measured numbers, file paths, cited snippets
    redo: List[Redo] = field(default_factory=list)
    not_verified: List[str] = field(default_factory=list)  # plain-language list of what was NOT checked

    def __post_init__(self) -> None:
        if self.status not in STATUSES:
            raise ValueError(f"gate status must be one of {STATUSES}, got {self.status!r}")

    def to_dict(self) -> dict:
        return {
            "gate_id": self.gate_id, "status": self.status, "summary": self.summary, "evidence": self.evidence,
            "redo": [r.to_dict() for r in self.redo], "not_verified": list(self.not_verified),
        }

    @classmethod
    def from_dict(cls, d: dict) -> "GateResult":
        return cls(d["gate_id"], d["status"], d.get("summary", ""), d.get("evidence", {}),
                   [Redo(**r) for r in d.get("redo", [])], list(d.get("not_verified", [])))


def derive_status(checks: Iterable[str]) -> str:
    """fail beats not_verified beats pass; no checks at all is not_verified."""
    seen = list(checks)
    for s in seen:
        if s not in STATUSES:
            raise ValueError(f"unknown check status {s!r}")
    if "fail" in seen:
        return "fail"
    if not seen or "not_verified" in seen:
        return "not_verified"
    return "pass"
