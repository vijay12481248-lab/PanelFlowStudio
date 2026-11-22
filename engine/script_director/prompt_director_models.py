"""Data contracts for the Prompt Director (AI Technical Director & Showrunner).

Manages model-specific compilation contracts for:
  - ComfyUI Image Generation (HiDream-I1 Fast, Z-Image Turbo, SDXL) with 4-tier style anchors
  - AI Video Motion Generation (FastH3, MiniMax H3) with camera-lock anti-zoom controls
  - Voice / Narration TTS (Qwen3-TTS, Kokoro) with strict word-per-second (WPS) budgets
  - Music & Foley Generation (ACE-Step, AudioCraft) with exact BPM, keys, and ducking profiles
"""
from __future__ import annotations

from enum import Enum
import time
from typing import Any, Dict, List, Optional, Tuple
from pydantic import BaseModel, Field


class ImageEngineModel(str, Enum):
    HIDREAM_I1_FAST = "hidream_i1_fast"   # HiDream-I1 Fast (MIT transformer, CFG 1, positive-only framing)
    ZIMAGE_TURBO = "zimage_turbo"         # Z-Image Turbo (stickman/stylized alternative)
    SDXL_LEGACY = "sdxl_legacy"           # SDXL conditioning / inpaint / matting substrate


class VideoEngineModel(str, Enum):
    FAST_H3 = "fasth3"                    # FastH3 local video pipeline
    MINIMAX_H3 = "minimax_h3"             # MiniMax H3 image-to-video


class VoiceEngineModel(str, Enum):
    KOKORO = "kokoro"                     # Kokoro af_heart (measured 2.86 words/s)
    QWEN3_TTS = "qwen3_tts"               # Qwen3-TTS reference voice pipeline


class MusicEngineModel(str, Enum):
    ACE_STEP = "ace_step"                 # ACE-Step instrumental score generator
    AUDIOCRAFT = "audiocraft"             # Meta AudioCraft musicgen


class FourTierStyleAnchor(BaseModel):
    """Immutable 4-tier visual style anchor locking consistency across all generated frames."""
    tier1_medium: str = Field(description="Medium & render substrate (e.g. 'cinematic 35mm Panavision anamorphic film')")
    tier2_line_geometry: str = Field(description="Line geometry & contour detail (e.g. 'organic micro-contrasts, soft cinematic diffusion')")
    tier3_palette: str = Field(description="Palette & color grading (e.g. 'deep midnight cyan, wet asphalt charcoal, piercing amber highlights')")
    tier4_lighting_physics: str = Field(description="Lighting physics & optics (e.g. 'volumetric sodium vapor backlight, shallow depth of field, natural bokeh')")

    def to_anchor_prompt(self) -> str:
        return f"{self.tier1_medium}, {self.tier2_line_geometry}, {self.tier3_palette}, {self.tier4_lighting_physics}"


class TechnicalConstraints(BaseModel):
    """Inviolable technical bounding box issued by the Prompt Director to creative agents."""
    image_engine: ImageEngineModel = Field(default=ImageEngineModel.HIDREAM_I1_FAST)
    video_engine: VideoEngineModel = Field(default=VideoEngineModel.FAST_H3)
    voice_engine: VoiceEngineModel = Field(default=VoiceEngineModel.KOKORO)
    music_engine: MusicEngineModel = Field(default=MusicEngineModel.ACE_STEP)
    vram_budget_mb: int = Field(default=16000, description="Available GPU VRAM ceiling on host machine")
    max_actors_per_frame: int = Field(default=2, description="Maximum simultaneous characters to prevent model identity bleed")
    words_per_second_ceiling: float = Field(default=2.8, description="Strict speech pace ceiling (Kokoro measured 2.86 wps)")
    camera_drift_lock: bool = Field(default=True, description="Strictly forbid camera move verbs in motion prompts to stop 38% zoom drift")
    positive_framing_required: bool = Field(default=True, description="Enforce zero negative words in prompts (crucial for HiDream CFG 1)")
    aspect_ratio: str = Field(default="16:9", description="'16:9' or '9:16'")
    resolution: Tuple[int, int] = Field(default=(1344, 768), description="(width, height) resolution")
    total_duration_s: float = Field(default=30.0)


class CompiledImagePrompt(BaseModel):
    """Precision-compiled prompt contract for ComfyUI image models."""
    workflow_id: str = Field(description="'hidream_i1_fast' or 'zimage_turbo'")
    positive_prompt: str = Field(description="Fully compiled, camera-word-free positive prompt")
    negative_prompt: str = Field(default="", description="Negative prompt (empty for CFG 1 models like HiDream)")
    style_anchor: FourTierStyleAnchor
    unnamed_subjects: List[str] = Field(default_factory=list, description="Visual identity tags replacing proper names")
    resolution: Tuple[int, int]
    cfg_scale: float = Field(default=1.0)
    steps: int = Field(default=28)
    seed_offset: int = Field(default=0)


class CompiledVideoPrompt(BaseModel):
    """Precision-compiled prompt contract for FastH3 / MiniMax video models."""
    engine_id: str = Field(description="'fasth3' or 'minimax_h3'")
    motion_prompt: str = Field(description="Clean, single-kinetic-motion prompt")
    dominant_kinetic_vector: str = Field(description="The single isolated action")
    camera_lock_clause: str = Field(default="static locked camera shot, zero zoom drift, stationary viewpoint")
    duration_seconds: float = Field(default=5.0)
    fps: int = Field(default=24)


class CompiledAudioPrompt(BaseModel):
    """Precision-compiled narration contract for Qwen3-TTS / Kokoro."""
    engine_id: str = Field(description="'kokoro' or 'qwen3_tts'")
    voice_id: str = Field(description="Voice model reference (e.g. 'marcus_male', 'aria_female', 'af_heart')")
    spoken_line: str = Field(description="The exact text line to synthesize")
    word_count: int
    duration_budget_s: float
    estimated_audio_duration_s: float
    is_pace_compliant: bool = Field(default=True, description="True if word_count / duration <= words_per_second_ceiling")
    wps_pace: float
    phonetic_markup: str = Field(default="", description="Line with natural pause punctuation and phonetic cues")


class CompiledMusicPrompt(BaseModel):
    """Precision-compiled musical score contract for ACE-Step."""
    engine_id: str = Field(default="ace_step")
    prompt: str = Field(description="Curated descriptive prompt for instrumental generation")
    bpm: int = Field(default=118)
    musical_key: str = Field(default="G Major")
    instrument_stems: List[str] = Field(default_factory=list)
    ducking_db: float = Field(default=-14.0, description="Ducking reduction during spoken dialogue")


class CompiledSFXPreset(BaseModel):
    """Time-aligned foley and sound effect preset."""
    timestamp_ms: int = Field(description="Start time in milliseconds")
    category: str = Field(description="'diegetic' (in-world) or 'non_diegetic' (dramatic accent)")
    cue_name: str
    prompt: str


class CompiledShotResource(BaseModel):
    """All compiled model assets for a single shot/scene."""
    shot_id: str
    scene_number: int
    shot_number: int
    duration_seconds: float
    image: CompiledImagePrompt
    video: CompiledVideoPrompt
    audio: CompiledAudioPrompt
    music: CompiledMusicPrompt
    sfx: List[CompiledSFXPreset] = Field(default_factory=list)


class MasterProductionAssetBundle(BaseModel):
    """Complete technical asset bundle compiled by the Prompt Director."""
    bundle_id: str
    project_title: str
    created_at: float = Field(default_factory=time.time)
    technical_constraints: TechnicalConstraints
    style_anchor: FourTierStyleAnchor
    shots: List[CompiledShotResource]
    audit_report: Dict[str, Any] = Field(default_factory=dict, description="Audit check findings (WPS pass, prompt length, safety)")
