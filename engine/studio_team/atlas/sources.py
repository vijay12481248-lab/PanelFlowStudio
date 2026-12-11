"""Allow-lists that say which real files feed the Atlas and who owns what.

Nothing here is user input. Facts in ``WORKFLOW_NOTES`` are only kept when ``needle`` is found verbatim in
``source`` (checked at build time and by a test), so a note cannot outlive the sentence it came from.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Tuple

REGISTRY_PATH = "engine/comfyui/workflow_registry.json"
GUIDES_DIR = "engine/studio_team/atlas/guides"

Note = Tuple[str, str, str, str]  # (label, text, source path, needle)

# path (globs allowed) -> (roles with the owner first, tags)
DOC_SOURCES: Dict[str, Tuple[Tuple[str, ...], str]] = {
    "AGENTS.md": (("engineer", "image_artist"), "rules licences art workflows hidream zimage"),
    "docs/DIRECTOR.md": (("director", "image_artist", "editor"), "director story script hook beat shot framing light colour performance sound pacing continuity"),
    "docs/ORIGINAL_STORY_STUDIO.md": (("director", "image_artist", "compliance_publisher"), "story shot director art youtube upload series"),
    "docs/SCENE_DIRECTOR.md": (("director", "image_artist"), "scene plan director qwen judges"),
    "docs/ANATOMY_REVIEW.md": (("quality_reviewer", "image_artist"), "anatomy hands extra redraw judges inspector"),
    "docs/quality_inspector/AUDIT_2026-11-20.md": (("quality_reviewer", "image_artist"), "inspector inpaint repair publishable audit"),
    "docs/ANIME_REVIEW.md": (("director", "compliance_publisher"), "anime review rights gate episode"),
    "docs/H3_LONG_VIDEO.md": (("animator",), "h3 chain long video clips stitch"),
    "docs/H3_CLIP_EVAL.md": (("animator", "quality_reviewer"), "h3 clip evaluation zoom drift static camera"),
    "docs/H3_IMAGE_EDIT.md": (("image_artist",), "h3 image edit pose camera transfer"),
    "docs/MOTION_BANK.md": (("animator",), "motion bank poses"),
    "docs/AUDIO_STUDIO.md": (("voice_audio",), "audio music sfx ducking mix loudness stems licence ace-step"),
    "docs/LOCAL_TTS_MODEL_INVENTORY.md": (("voice_audio",), "tts voices narration kokoro"),
    "docs/TTS_VOICE_QUALITY_COMPARISON.md": (("voice_audio",), "tts voices narration quality"),
    "docs/IMAGE_STUDIO.md": (("editor", "image_artist"), "image studio edit inpaint colour"),
    "docs/CHRONOFLOW_COLOR.md": (("editor",), "chronoflow colour grade lut"),
    "docs/CHRONOFLOW_DELIVER.md": (("editor",), "chronoflow deliver export render"),
    "docs/ONE_SERVER.md": (("engineer", "producer"), "engine mcp profiles server"),
    ".claude/skills/audio-studio-production/SKILL.md": (("voice_audio",), "audio music sfx ducking cue sheet"),
    ".claude/skills/minimax-h3-video-production/SKILL.md": (("animator",), "h3 video clip prompt mode"),
    ".claude/skills/minimax-h3-video-production/references/*.md": (("animator",), "h3 video clip prompt"),
    ".claude/skills/shorts-reels-production/SKILL.md": (("editor", "director"), "shorts reels vertical stickman"),
}

# Routers whose capability has no MCP tool, or that agents must know exactly.
ROUTER_SOURCES: Dict[str, Tuple[Tuple[str, ...], str]] = {
    "engine/api/routers/video_watermark.py": (("editor", "compliance_publisher"), "watermark logo removal video inpaint"),
    "engine/api/routers/inspector.py": (("quality_reviewer",), "inspector quality check repair image video"),
    "engine/api/routers/youtube.py": (("compliance_publisher",), "youtube upload oauth private"),
}

# MCP tools: first matching name prefix wins, then the domain.
ROLE_BY_PREFIX: List[Tuple[str, Tuple[str, ...]]] = [
    ("panelflow_chronoflow_audio_", ("voice_audio", "editor")),
    ("panelflow_audio_library_", ("voice_audio", "editor")),
    ("panelflow_anatomy_", ("quality_reviewer", "image_artist")),
    ("panelflow_reels_", ("editor",)),
    ("panelflow_creative_", ("director",)),
    ("panelflow_scene_", ("director", "image_artist")),
    ("panelflow_team_", ("producer", "engineer")),
]
ROLE_BY_DOMAIN: Dict[str, Tuple[str, ...]] = {
    "chronoflow": ("editor",),
    "original": ("director", "image_artist"),
    "creative_agent": ("director",),
    "projects": ("producer",),
    "system": ("engineer",),
    "panels": ("director",),
    "ocr": ("director",),
    "youtube": ("compliance_publisher",),
    "story": ("director",),
    "audio": ("voice_audio",),
    "anime_review": ("director",),
    "motion": ("animator", "editor"),
    "render": ("editor",),
    "autopilot": ("producer",),
    "team": ("producer", "engineer"),
}
DEFAULT_TOOL_ROLES: Tuple[str, ...] = ("engineer",)

IMAGE_PURPOSES = {"text_to_image", "text_to_image_alt", "image_edit", "inpaint", "matting", "sdxl_conditioning"}
VIDEO_PURPOSES = {"image_to_video", "text_to_video", "reference_to_video", "character_animation", "latent_stitch"}

_SDXL_NOTE: Note = (
    "status",
    "Legacy substrate of the ControlNet / IP-Adapter / inpaint / matting tools, not an art workflow.",
    "AGENTS.md",
    "are the legacy",
)
_KLEIN_RETIRED: Note = (
    "status",
    "Retired on 2026-11-16 at the owner's request (kept in the registry as retired_*). Do not choose it.",
    "AGENTS.md",
    "retired on 2026-11-16 at the owner's request",
)
_UNCHECKED: Note = (
    "licence",
    "Licence of Z-Image was NOT checked for monetised use: check before monetising.",
    "AGENTS.md",
    "Licence of Z-Image was not checked: check before monetising",
)
# workflow id -> notes. label: when | licence | measured | failure | status
WORKFLOW_NOTES: Dict[str, List[Note]] = {
    "zimage_turbo": [
        ("when", "The only text-to-image model; the Reels pipeline draws all pictures with it (one look, no stray text).", "AGENTS.md",
         "Reels draw ALL pictures with Z-Image"),
        ("measured", "768x1344 on the RTX 5060 Ti: 9-14 s per picture (measured 2026-12-04); keeps the stickman style and draws no stray lettering.", "AGENTS.md",
         "Z-Image keeps the stickman style and draws no stray lettering"),
        ("status", "HiDream-I1 Fast was removed on 2026-12-04 (weights deleted); do not offer it.", "AGENTS.md",
         "HiDream-I1 Fast was removed on 2026-12-04"),
        _UNCHECKED,
    ],
    "zimage_edit": [
        ("when", "Image edit: redraws one picture from a description of the finished picture (it does not follow instructions).", "engine/comfyui/art.py",
         "Z-Image edits exactly one picture"),
    ],
    "wan22_14b_i2v_fast": [
        ("when", "The default video clip: from one first picture, about 5 s, silent.", "engine/comfyui/wan_video.py",
         "16 fps, 4k+1 frames, at most 81"),
    ],
    "wan22_14b_flf2v_fast": [
        ("when", "A clip from a first picture to a last picture, or ending on a last picture.", "engine/comfyui/wan_video.py",
         "first + last picture, or the last picture only"),
    ],
    "flux2_klein_4b": [_KLEIN_RETIRED],
    "flux2_klein_4b_ref": [_KLEIN_RETIRED],
    "anime_alpha_matting": [_SDXL_NOTE],
}


@dataclass
class Sources:
    """Where the generators look. Tests pass a small synthetic set; production uses the defaults."""

    registry: str = REGISTRY_PATH
    docs: Dict[str, Tuple[Tuple[str, ...], str]] = field(default_factory=lambda: dict(DOC_SOURCES))
    routers: Dict[str, Tuple[Tuple[str, ...], str]] = field(default_factory=lambda: dict(ROUTER_SOURCES))
    workflow_notes: Dict[str, List[Note]] = field(default_factory=lambda: dict(WORKFLOW_NOTES))
    guides_dir: str = GUIDES_DIR
    tools: bool = True
