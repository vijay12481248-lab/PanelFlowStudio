"""Data shapes of the Atlas: one entry per capability, guide or documented fact."""
from __future__ import annotations

from typing import List, Literal, Optional

from pydantic import BaseModel, Field

EntryKind = Literal["workflow", "tool", "route", "doc", "guide"]


class AtlasBuildError(Exception):
    """A source is missing or a hand-written claim cannot be traced to its source file."""


class AtlasNotBuilt(Exception):
    """No built Atlas file exists yet (run ``tools/studio_team/atlas.py build``)."""


class AtlasEntry(BaseModel):
    id: str
    kind: EntryKind
    title: str
    summary: str = ""
    text: str = ""
    tags: List[str] = Field(default_factory=list)
    roles: List[str] = Field(default_factory=list)  # roles[0] is the owning agent role
    source: str  # repo-relative path, ``path:line`` when a line is known
    refs: List[str] = Field(default_factory=list)  # further source paths the entry's claims come from
    calls: List[str] = Field(default_factory=list)  # exact API / MCP calls
    cost: Optional[str] = None
    licence: Optional[str] = None
    verified: str = ""  # ISO date: build date for generated entries, front-matter date for guides

    @property
    def owner(self) -> Optional[str]:
        return self.roles[0] if self.roles else None
