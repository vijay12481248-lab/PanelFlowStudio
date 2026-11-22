"""Data contracts for the Scriptwriter & Director agentic collaboration system.

Captures every step of the bilateral creative dialogue:
  1. Raw copy input -> Directorial Brief (Director's creative vision & constraints)
  2. Directorial Brief -> Script Treatment (Scriptwriter's high-concept pitch & characters)
  3. Treatment -> Directorial Notes (Director's incisive critique, pacing & reaction notes)
  4. Scriptwriter -> Master Screenplay (Hollywood-standard screenplay with embedded model reaction directives)
  5. Screenplay -> Director's Shot Blueprint (Cinematography, blocking, micro-expressions & AI prompts)
  6. Final Assembly -> Production Package (Screenplay, Blueprint, Presentation & Pipeline Adapters)
"""
from __future__ import annotations

from enum import Enum
import time
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class TargetFormat(str, Enum):
    CINEMATIC_SHORT_FILM = "cinematic_short_film"       # 16:9, dramatic narrative scene / short film
    VERTICAL_REEL_SHORT = "vertical_reel_short"         # 9:16, YouTube Shorts / Reels viral narrative
    ANIME_EPISODE_SCENE = "anime_episode_scene"         # 16:9, Japanese anime dramatic / action scene
    COMMERCIAL_TEASER = "commercial_teaser"             # 16:9 or 9:16 high-impact cinematic trailer / teaser
    EXPLAINER_NARRATIVE = "explainer_narrative"         # 16:9 engaging story-driven explainer


class Genre(str, Enum):
    DRAMA = "drama"
    SCI_FI = "sci_fi"
    CYBERPUNK = "cyberpunk"
    THRILLER = "thriller"
    ACTION = "action"
    COMEDY = "comedy"
    HORROR = "horror"
    FANTASY = "fantasy"
    ROMANCE = "romance"
    MYSTERY = "mystery"


class Pacing(str, Enum):
    TENSE_ESCALATION = "tense_escalation"
    FAST_PUNCHY = "fast_punchy"
    CONTEMPLATIVE = "contemplative"
    RHYTHMIC_BUILD = "rhythmic_build"


class Framing(str, Enum):
    EXTREME_WIDE = "extreme_wide"
    WIDE = "wide"
    MEDIUM = "medium"
    MEDIUM_CLOSE = "medium_close"
    CLOSE_UP = "close_up"
    EXTREME_CLOSE_UP = "extreme_close_up"
    OVER_SHOULDER = "over_shoulder"


class CameraAngle(str, Enum):
    EYE_LEVEL = "eye_level"
    LOW_ANGLE = "low_angle"
    HIGH_ANGLE = "high_angle"
    DUTCH_ANGLE = "dutch_angle"
    OVERHEAD = "overhead"


class CameraMovement(str, Enum):
    STATIC = "static"                      # Locked off (recommended for AI video stability)
    SLOW_PUSH_IN = "slow_push_in"          # Slow push-in for rising tension
    SLOW_PULL_OUT = "slow_pull_out"        # Slow pull-out for isolation / reveal
    SLOW_PAN_LEFT = "slow_pan_left"
    SLOW_PAN_RIGHT = "slow_pan_right"
    SUBTLE_DRIFT = "subtle_drift"


class ElementType(str, Enum):
    ACTION = "action"
    DIALOGUE = "dialogue"
    PARENTHETICAL = "parenthetical"
    SOUND_CUE = "sound_cue"
    TRANSITION = "transition"


class RawCopyInput(BaseModel):
    raw_copy: str = Field(description="The user's raw, unpolished, brief, or messy copy/story idea")
    target_format: TargetFormat = Field(default=TargetFormat.CINEMATIC_SHORT_FILM)
    genre: Optional[str] = Field(default=None, description="Optional genre preference")
    visual_style: Optional[str] = Field(default=None, description="Optional visual aesthetics preference")
    pacing: Optional[Pacing] = Field(default=None, description="Optional pacing preference")
    target_duration_s: float = Field(default=30.0, description="Target total video/scene duration in seconds")
    character_count: Optional[int] = Field(default=None, description="Preferred number of primary characters (1-2 recommended for AI consistency)")


class ModelReactionDirective(BaseModel):
    """Explicit performance direction for the AI video/image model or actor."""
    character_id: str
    facial_micro_expression: str = Field(description="Pupil focus, eyebrow tension, jaw clench, mouth tension, breath tell")
    eye_line_and_gaze: str = Field(description="Direction and intensity of gaze (e.g. sharp glance down-left, unblinking lock on opponent)")
    breath_and_chest: str = Field(description="Breathing tempo (e.g. sharp intake of breath, shallow chest rise, slow tremulous exhale)")
    body_posture_dynamics: str = Field(description="Spine alignment, shoulder drop/raise, kinetic weight shift")
    hand_and_finger_action: str = Field(description="Finger curling, grip tightening, open trembling palm")
    emotional_subtext: str = Field(description="Underlying psychological state motivating the physical reaction")


class CharacterDossier(BaseModel):
    id: str = Field(description="Short alphanumeric identifier (e.g. 'marcus', 'elena')")
    name: str = Field(description="Full display name")
    archetype: str = Field(description="Dramatic archetype (e.g. Reluctant Veteran, Cynical Infiltrator)")
    dramatic_want: str = Field(description="External conscious objective in this story")
    internal_need: str = Field(description="Subconscious emotional / psychological need")
    fatal_flaw: str = Field(description="Core vulnerability or behavioral flaw that creates dramatic friction")
    visual_signature: str = Field(description="Exact distinct visual clothing/physical tags for model consistency")
    voice_profile: str = Field(description="Vocal cadence, vocabulary, pitch, emotional baseline")
    body_language_profile: str = Field(description="Default posture, stress tells, micro-reaction mannerisms")


class NarrativeBeat(BaseModel):
    beat_number: int
    name: str = Field(description="Beat name (e.g. Hook, Inciting Incident, Tension Surge, Crisis, Payoff)")
    dramatic_function: str = Field(description="What this beat achieves for the audience")
    emotional_polarity: str = Field(description="Shift in emotional polarity (e.g. '+ to -' or 'hope to betrayal')")
    action_summary: str = Field(description="Concrete physical events occurring in this beat")


class DirectorialBrief(BaseModel):
    brief_id: str
    title: str
    high_concept: str = Field(description="One-sentence hook that sells the premise immediately")
    dramatic_question: str = Field(description="The central question driving viewer engagement")
    theme: str = Field(description="The underlying philosophical or emotional theme")
    target_format: TargetFormat
    genre: str
    tone_and_mood: str
    visual_style: str = Field(description="Detailed cinematographic and artistic references")
    color_palette: str = Field(description="Color scheme, key contrast, and atmosphere")
    aspect_ratio: str = Field(default="16:9", description="16:9 for landscape cinema, 9:16 for vertical reels")
    target_duration_s: float
    structural_beats: List[NarrativeBeat] = Field(default_factory=list)
    cinematic_rules: List[str] = Field(default_factory=list, description="Directorial ground rules for AI safety and visual elegance")
    directorial_vision_statement: str = Field(description="Director's memo to the Scriptwriter outlining the visual and emotional North Star")


class ScriptTreatment(BaseModel):
    title: str
    logline: str = Field(description="Industry standard logline (Protagonist + Inciting Incident + Conflict + Stakes)")
    dramatic_premise: str = Field(description="Deep exploration of premise, conflict, and subtext")
    theme_statement: str = Field(description="How the story proves or explores its theme")
    characters: List[CharacterDossier] = Field(default_factory=list)
    beat_outlines: List[NarrativeBeat] = Field(default_factory=list)
    setting_details: str = Field(description="Sensory and spatial staging of the primary location")
    writers_artistic_statement: str = Field(description="Scriptwriter's note to the Director explaining character choices and subtext")


class DirectorialNotes(BaseModel):
    overall_verdict: str = Field(description="'approved_with_notes', 'needs_revision', or 'exceptional_proceed'")
    strengths: List[str] = Field(default_factory=list, description="What works brilliantly and must be preserved")
    pacing_critique: str = Field(description="Analysis of dramatic tempo, scene transitions, and rhythm")
    visual_storytelling_critique: str = Field(description="Identification of dialogue that should become visual actions (Show, Don't Tell)")
    model_performance_critique: str = Field(description="Specific directives for actor/model micro-expressions and physical performance")
    generative_feasibility_notes: List[str] = Field(default_factory=list, description="Checks against AI video/image generator artifacts")
    actionable_revision_requests: List[str] = Field(default_factory=list, description="Numbered, concrete changes the Scriptwriter must make")


class SceneElement(BaseModel):
    type: ElementType
    content: str = Field(description="Action line, spoken dialogue, parenthetical, or sound effect description")
    character_id: Optional[str] = Field(default=None, description="Character id for dialogue or parenthetical")
    character_name: Optional[str] = Field(default=None, description="Display name for dialogue")
    model_reaction: Optional[ModelReactionDirective] = Field(default=None, description="Embedded physical performance cues")
    subtext: Optional[str] = Field(default=None, description="Internal unsaid emotion behind the line or action")
    estimated_duration_s: float = Field(default=3.0, description="Estimated screen time for this element")


class ScreenplayScene(BaseModel):
    scene_number: int
    slugline: str = Field(description="Standard screenplay scene header (e.g. 'EXT. RAIN-SLICKED ALLEY - NIGHT')")
    location_id: str
    setting_description: str = Field(description="Vivid, present-tense atmosphere and spatial layout")
    elements: List[SceneElement] = Field(default_factory=list)
    dramatic_intensity: int = Field(default=5, ge=1, le=10, description="Tension score from 1 (calm) to 10 (climax)")


class Screenplay(BaseModel):
    title: str
    author: str = Field(default="PanelFlow Cinema Scriptwriter Agent")
    based_on: str = Field(description="Credit line referencing the user's raw copy and Director's brief")
    draft_version: str = Field(default="Production Draft / Shooting Script")
    date: str = Field(default_factory=lambda: time.strftime("%Y-%m-%d"))
    logline: str
    theme: str
    characters: List[CharacterDossier]
    scenes: List[ScreenplayScene]
    revision_log: List[str] = Field(default_factory=list, description="How each of the Director's notes was addressed")
    fountain_text: str = Field(default="", description="Industry standard Fountain script markup")
    formatted_courier_text: str = Field(default="", description="Industry standard Courier-formatted screenplay layout")


class ShotBlueprint(BaseModel):
    shot_id: str = Field(description="Unique shot identifier, e.g. 'SC01_SH01'")
    scene_number: int
    shot_number: int
    framing: Framing
    camera_angle: CameraAngle
    camera_movement: CameraMovement
    lens_choice: str = Field(description="Focal length and aperture, e.g. '35mm f/1.8 anamorphic'")
    lighting_and_atmosphere: str = Field(description="Key, fill, rim light, volumetric fog, color temperature")
    subject_blocking: str = Field(description="Exact spatial positioning: screen-left, screen-right, depth plane")
    actor_model_reaction: ModelReactionDirective = Field(description="Comprehensive performance instructions for this shot")
    dialogue_or_voiceover: str = Field(default="", description="Spoken line or voiceover accompanying this shot")
    sound_effects: List[str] = Field(default_factory=list, description="Diegetic foley and environment sound cues")
    music_accent: str = Field(default="", description="Non-diegetic musical accent or score movement")
    image_prompt: str = Field(description="Positive-formulated, camera-word-free prompt for ComfyUI / HiDream / Z-Image")
    video_motion_prompt: str = Field(description="Single dominant kinetic motion prompt for FastH3 / MiniMax / Kling")
    duration_seconds: float = Field(default=5.0)


class CollaborationTurn(BaseModel):
    turn_number: int
    timestamp: float = Field(default_factory=time.time)
    sender: str = Field(description="'director', 'scriptwriter', or 'user'")
    recipient: str = Field(description="'director', 'scriptwriter', or 'user'")
    stage: str = Field(description="Creative phase (e.g. 'brief', 'pitch', 'critique', 'screenplay', 'blueprint')")
    summary: str
    content_payload: Dict[str, Any] = Field(default_factory=dict)


class CollaborationTranscript(BaseModel):
    session_id: str
    started_at: float = Field(default_factory=time.time)
    turns: List[CollaborationTurn] = Field(default_factory=list)


class ProductionPackage(BaseModel):
    package_id: str
    created_at: float = Field(default_factory=time.time)
    raw_user_input: RawCopyInput
    directorial_brief: DirectorialBrief
    treatment: ScriptTreatment
    directorial_notes: DirectorialNotes
    screenplay: Screenplay
    shot_blueprint: List[ShotBlueprint]
    collaboration_transcript: CollaborationTranscript
    executive_presentation_markdown: str = ""
    reel_spec: Optional[Dict[str, Any]] = None
    original_story: Optional[Dict[str, Any]] = None
    compiled_bundle: Optional[Dict[str, Any]] = None
