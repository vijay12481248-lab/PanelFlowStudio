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
_QWEN_RETIRED: Note = (
    "status",
    "Retired: Qwen Image 2.1 was retired (non-commercial licence). Do not choose it.",
    "AGENTS.md",
    "Qwen Image 2.1 was retired earlier (non-commercial licence)",
)
_KLEIN_RETIRED: Note = (
    "status",
    "Retired on 2026-11-16 at the owner's request (kept in the registry as retired_*). Do not choose it.",
    "AGENTS.md",
    "retired on 2026-11-16 at the owner's request",
)
_UNCHECKED: Note = (
    "licence",
    "Licences of HiDream's text encoders and of Z-Image were NOT checked for monetised use: check before monetising.",
    "AGENTS.md",
    "Licences of HiDream's text encoders and of Z-Image were not checked: check before monetising",
)
_H3 = ".claude/skills/minimax-h3-video-production/SKILL.md"
_H3_MODES = "`fastvideo_h3_i2v`, `fastvideo_h3_film_free`, `fastvideo_h3_film_voice`"
_CHAIN_SIZE: Note = (
    "failure",
    "A change of shot size between neighbouring pictures produces a cut or morph inside the clip.",
    "docs/H3_LONG_VIDEO.md",
    "A change of shot size between neighbouring pictures produces a cut or morph inside the clip",
)

# workflow id -> notes. label: when | licence | measured | failure | status
WORKFLOW_NOTES: Dict[str, List[Note]] = {
    "hidream_i1_fast": [
        ("when", "Default art workflow (owner's choice 2026-11-16). Text to image only: no reference pictures, so no Character Lock.", "AGENTS.md",
         "text to image only (no reference pictures, so no Character Lock"),
        ("measured", "768x1344 on the RTX 5060 Ti: 49 s (one run 126 s).", "AGENTS.md", "HiDream 49 s (one run 126 s)"),
        ("failure", "Drew stray lettering despite 'no text' (cfg 1 ignores negatives: state things positively, check pictures).", "AGENTS.md",
         "cfg 1 ignores negatives: state things positively, check pictures"),
        _UNCHECKED,
    ],
    "zimage_turbo": [
        ("when", "Per-job alternative to HiDream; the Reels pipeline draws all pictures with it by default (one look, no stray text).", "AGENTS.md",
         "Reels draw ALL pictures with Z-Image by default"),
        ("measured", "768x1344 on the RTX 5060 Ti: 88-90 s; kept the stickman style and drew no stray text.", "AGENTS.md",
         "Z-Image kept the stickman style and drew none"),
        _UNCHECKED,
    ],
    "minimax_h3_image_edit": [
        ("when", "Image edit; an image job may also name it as its workflow_id (no picture bound = text to image).", "AGENTS.md",
         "an image job may name"),
        ("licence", "Licence excludes the US, EU, UK and South Korea.", "AGENTS.md", "licence excludes the US, EU, UK and South Korea"),
    ],
    "qwen_image_21": [_QWEN_RETIRED],
    "qwen_image_21_inpaint": [_QWEN_RETIRED],
    "flux2_klein_4b": [_KLEIN_RETIRED],
    "flux2_klein_4b_ref": [_KLEIN_RETIRED],
    "anime_sdxl": [_SDXL_NOTE],
    "anime_sdxl_ipa": [_SDXL_NOTE],
    "anime_sdxl_ipa2": [_SDXL_NOTE],
    "anime_sdxl_controlnet": [_SDXL_NOTE],
    "anime_alpha_matting": [_SDXL_NOTE],
    "anime_sdxl_inpaint": [
        _SDXL_NOTE,
        ("measured", "The only inpaint measured on real pictures (Animagine XL inpaint, 2 pictures): the extra hands went but the result was not publishable.",
         "docs/quality_inspector/AUDIT_2026-11-20.md", "Animagine XL inpaint only"),
    ],
    "fastvideo_h3_i2v": [("when", "Image to video, first frame plus text (I2VA): works locally.", _H3, _H3_MODES)],
    "fastvideo_h3_film_free": [("when", "I2VA film clip without an anchored voice.", _H3, _H3_MODES)],
    "fastvideo_h3_film_voice": [("when", "I2VA with an anchored voice (the default for spoken shots).", _H3, _H3_MODES)],
    "fastvideo_h3_film_fl2va": [
        ("when", "First picture to last picture (FL2VA): the last frame is landed (gray diff about 3 of 255).", _H3,
         "the last frame is landed (gray diff ~3 of 255)"),
    ],
    "fastvideo_h3_film_l2va": [("when", "Last-frame mode (L2VA): works locally.", _H3, "`fastvideo_h3_film_fl2va` / `_l2va`")],
    "fastvideo_h3_film_t2va": [
        ("when", "Text to video: nothing is anchored, so the prompt must carry the look (canvas 960x544).", _H3,
         "`fastvideo_h3_film_t2va` (canvas 960x544)"),
    ],
    "fastvideo_h3_omniref": [
        ("when", "Reference-to-video (FastH3 OmniRef, 8 steps), registered; weights were downloaded with the owner's approval.", _H3,
         "`fastvideo_h3_omniref` (FastH3 OmniRef, 8 steps) registered"),
    ],
    "herrgott_h3_chain_start": [
        ("when", "Clip 1 of a chain (FL2VA); chains are for takes longer than one clip.", "docs/H3_LONG_VIDEO.md",
         "A longer take is a chain of clips whose joins carry motion and sound"),
        _CHAIN_SIZE,
    ],
    "herrgott_h3_chain_continue": [
        ("when", "Every later clip of a chain: copies the previous clip's saved video+audio latent and lands on the next picture.", "docs/H3_LONG_VIDEO.md",
         "copies the previous clip's saved"),
        _CHAIN_SIZE,
    ],
    "herrgott_h3_chain_stitch": [
        ("measured", "Driver check: 466 s for 2 clips + stitch (about 210 s per clip, stitch about 25 s).", "docs/H3_LONG_VIDEO.md",
         "466 s for 2 clips + stitch"),
    ],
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
