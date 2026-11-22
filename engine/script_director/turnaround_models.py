"""Data models for Multi-Character Turnaround Sheet Generation."""
from __future__ import annotations

import time
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from .models import CharacterDossier, TargetFormat


class TurnaroundView(BaseModel):
    view_name: str = Field(description="'front', 'three_quarter', 'profile', or 'back'")
    relative_angle_deg: int = Field(description="0, 45, 90, or 180 degrees")
    image_path: str = Field(description="Absolute file path on disk")
    image_url: str = Field(description="API route for UI preview")
    width: int
    height: int


class CharacterTurnaroundPackage(BaseModel):
    character_id: str
    character_name: str
    archetype: str
    full_sheet_path: str
    full_sheet_url: str
    views: Dict[str, TurnaroundView] = Field(default_factory=dict)
    positive_prompt: str
    negative_prompt: str = ""
    seed: int
    workflow_id: str = "zimage_turbo"
    consistency_tags: List[str] = Field(default_factory=list)
    color_palette_swatches: List[str] = Field(default_factory=list)
    created_at: float = Field(default_factory=time.time)


class MultiCharacterTurnaroundManifest(BaseModel):
    manifest_id: str
    package_id: Optional[str] = None
    created_at: float = Field(default_factory=time.time)
    workflow_id: str = "zimage_turbo"
    characters: List[CharacterTurnaroundPackage] = Field(default_factory=list)
    total_characters: int = 0
