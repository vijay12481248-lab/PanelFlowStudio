"""Schemas for the Autonomous Viral Content Crew."""
from __future__ import annotations

from typing import List, Literal, Optional
from pydantic import BaseModel, Field


PresentationFormat = Literal[
    "relatable_comedy",
    "pov",
    "explainer",
    "listicle",
    "mini_story",
    "emotional_warm",
    "transformation",
]


class ViralProductionRequest(BaseModel):
    """Single-sentence / abstract-topic request from the owner."""

    prompt: str = Field(..., min_length=3, max_length=2000, description="Abstract topic or sentence describing the video goal")
    channel_id: str = Field(default="auto", min_length=1, max_length=128)
    format_mode: Literal["reel", "full", "both"] = Field(default="reel", description="Produce vertical Reel (9:16), full-length video (16:9), or both")
    length_s: int = Field(default=25, ge=15, le=300)
    visual_style: str = Field(default="auto", max_length=80)
    prefer_frontier: bool = Field(default=True, description="Prioritize Frontier models first with local GPU fallback")
    preferred_web_provider: str = Field(default="auto", max_length=40)
    image_workflow: str = Field(default="zimage_turbo", max_length=40, description="Default workflow for local image generation (zimage_turbo)")
    video_workflow: str = Field(default="google_flow", max_length=40, description="Default workflow for video generation")
    use_frontier_images: bool = Field(default=False, description="Opt in to Frontier web portals for image generation instead of local ComfyUI")
    use_frontier_media: bool = Field(default=True, description="Use Google Flow Browser Bridge for video generation (with CPU/local fallback)")
    avoid_local_gpu: bool = Field(default=False, description="Use Frontier Bridge + CPU Kokoro/FFmpeg motion; only use local GPU when required")
    budget_usd: float = Field(default=0.0, ge=0.0, le=1000.0)


class TrendingAngle(BaseModel):
    angle: str
    viral_trigger: str
    why_trending: str


class TrendingConcept(BaseModel):
    raw_prompt: str
    refined_topic: str
    target_audience: str
    trending_angles: List[TrendingAngle] = Field(default_factory=list)
    chosen_angle: str
    presentation_format: PresentationFormat = "relatable_comedy"
    visual_style: str = "stickman"
    hook_candidates: List[str] = Field(default_factory=list)
    chosen_hook: str
    enjoyable_factors: List[str] = Field(default_factory=list)
    pacing_strategy: str = ""
    brain_used: str = ""
    fallback_from: Optional[str] = None


class ViralEvaluation(BaseModel):
    hook_score: int = Field(ge=1, le=10)
    enjoyable_score: int = Field(ge=1, le=10)
    pacing_score: int = Field(ge=1, le=10)
    watchability_score: int = Field(ge=1, le=10)
    clarity_score: int = Field(ge=1, le=10)
    overall_score: float = Field(ge=1.0, le=10.0)
    is_fun_and_watchable: bool
    strengths: List[str] = Field(default_factory=list)
    weaknesses: List[str] = Field(default_factory=list)
    revision_directives: List[str] = Field(default_factory=list)
    verdict: Literal["approved", "revise"] = "approved"
    evaluator_brain: str = ""
    fallback_from: Optional[str] = None
