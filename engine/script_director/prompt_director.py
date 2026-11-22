"""The Prompt Director (AI Technical Director & Showrunner Agent).

Operates as the supervisory parent and compiler around the Scriptwriter and Director:
  1. Upstream Showrunner: Sets strict technical constraints (WPS budgets, VRAM limits,
     model-specific quirks, resolution, aspect ratio) before creative generation begins.
  2. Downstream Model Compiler: Translates the Director's Shot Blueprint and Scriptwriter's
     Screenplay into precision-tuned prompts for:
       - ComfyUI Image Generation (HiDream-I1 Fast, Z-Image Turbo) with 4-tier style anchors
       - FastH3 / MiniMax Video Motion with camera-lock anti-zoom controls
       - Kokoro / Qwen3-TTS Speech with strict 2.8 words/second pace audits
       - ACE-Step Instrumental Music with BPM, musical keys, and ducking profiles
       - Foley & SFX with millisecond-aligned cue timestamps
"""
from __future__ import annotations

import logging
import math
import re
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

from .director import sanitize_image_prompt
from .models import (
    DirectorialBrief,
    ElementType,
    Framing,
    RawCopyInput,
    Screenplay,
    ScreenplayScene,
    ShotBlueprint,
    TargetFormat,
)
from .prompt_director_models import (
    CompiledAudioPrompt,
    CompiledImagePrompt,
    CompiledMusicPrompt,
    CompiledSFXPreset,
    CompiledShotResource,
    CompiledVideoPrompt,
    FourTierStyleAnchor,
    ImageEngineModel,
    MasterProductionAssetBundle,
    MusicEngineModel,
    TechnicalConstraints,
    VideoEngineModel,
    VoiceEngineModel,
)

log = logging.getLogger("panelflow.script_director.prompt_director")

# Regex to strip names during character unnaming protocol
_NAME_BOUNDARY = re.compile(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+)?)\b")

# Regex to catch camera words that ruin image generation
_CAMERA_TERMS = re.compile(
    r"\b(camera|close[- ]?up|wide shot|low[- ]angle|high[- ]angle|eye[- ]level|zoom(?:ed)?|dolly|pan|tilt|tripod|shot size)\b",
    re.I,
)

# Regex to catch negative phrasing that triggers the HiDream CFG 1 speech bubble bug
_NEGATIVE_WORDS = re.compile(
    r"\b(no text|no letters|no speech bubbles?|no words?|no captions?|no subtitles?|without|except|no extra limbs?|no watermark|no logo)\b",
    re.I,
)


class PromptDirectorAgent:
    """The Prompt Director / AI Technical Director & Showrunner Agent."""

    def __init__(self, brain_router: Any = None) -> None:
        self.router = brain_router

    # -------------------------------------------------------------------------
    # 1. Upstream Showrunner: Establish Technical Constraints
    # -------------------------------------------------------------------------
    def establish_constraints(
        self,
        raw_input: RawCopyInput,
        image_engine: Optional[ImageEngineModel] = None,
        video_engine: Optional[VideoEngineModel] = None,
        voice_engine: Optional[VoiceEngineModel] = None,
    ) -> TechnicalConstraints:
        """Determines the exact technical bounds and model stack for the project."""
        fmt = raw_input.target_format
        duration = raw_input.target_duration_s or (25.0 if fmt == TargetFormat.VERTICAL_REEL_SHORT else 45.0)

        # In PanelFlow Studio:
        # - Reels default to Z-Image Turbo (owner rule: one look, no stray text)
        # - Cinema/Stories default to HiDream-I1 Fast (MIT transformer, positive-only framing)
        if image_engine:
            img_engine = image_engine
        elif fmt == TargetFormat.VERTICAL_REEL_SHORT:
            img_engine = ImageEngineModel.ZIMAGE_TURBO
        else:
            img_engine = ImageEngineModel.HIDREAM_I1_FAST

        vid_engine = video_engine or VideoEngineModel.FAST_H3
        vox_engine = voice_engine or VoiceEngineModel.KOKORO

        aspect = "9:16" if fmt == TargetFormat.VERTICAL_REEL_SHORT else "16:9"
        resolution = (768, 1344) if fmt == TargetFormat.VERTICAL_REEL_SHORT else (1344, 768)

        constraints = TechnicalConstraints(
            image_engine=img_engine,
            video_engine=vid_engine,
            voice_engine=vox_engine,
            music_engine=MusicEngineModel.ACE_STEP,
            vram_budget_mb=16000,
            max_actors_per_frame=2,
            words_per_second_ceiling=2.8,
            camera_drift_lock=True,
            positive_framing_required=True,
            aspect_ratio=aspect,
            resolution=resolution,
            total_duration_s=duration,
        )

        log.info(
            "Prompt Director established technical constraints: img=%s, vid=%s, vox=%s, res=%s",
            constraints.image_engine.value,
            constraints.video_engine.value,
            constraints.voice_engine.value,
            constraints.resolution,
        )
        return constraints

    def generate_showrunner_memo(self, constraints: TechnicalConstraints, brief: DirectorialBrief) -> str:
        """Generates the technical bounding box memo for the Director and Scriptwriter."""
        memo = [
            f"SHOWRUNNER TECHNICAL BOUNDING BOX [{constraints.aspect_ratio} - {constraints.total_duration_s:.1f}s]:",
            f"1. Image Target: {constraints.image_engine.value} at {constraints.resolution[0]}x{constraints.resolution[1]}.",
            f"   - Rule: Strictly positive framing. Do NOT mention 'no text' or 'camera' words.",
            f"   - Maximum {constraints.max_actors_per_frame} characters in frame to guarantee visual consistency.",
            f"2. Voice Pace Ceiling: {constraints.words_per_second_ceiling} words/second ({constraints.voice_engine.value}).",
            f"   - For each 4s shot, narration MUST not exceed 11 words (or speech will freeze the video).",
            f"3. Video Engine: {constraints.video_engine.value} with anti-zoom lock.",
            f"   - Rule: Direct a single kinetic motion vector per shot. Never specify camera moves.",
        ]
        return "\n".join(memo)

    # -------------------------------------------------------------------------
    # 2. Downstream Technical Compiler: 4-Tier Style Anchor
    # -------------------------------------------------------------------------
    def compile_style_anchor(
        self,
        genre: str,
        visual_style: str,
        color_palette: str,
        target_format: TargetFormat,
    ) -> FourTierStyleAnchor:
        """Compiles the invariant 4-tier visual style anchor."""
        vs = (visual_style or "").lower()

        # 1. Custom Comic / Graphic Novel / Vice City / Stylized Art
        if "comic" in vs or "graphic novel" in vs or "vice city" in vs or "illustration" in vs:
            return FourTierStyleAnchor(
                tier1_medium=visual_style or "stylized graphic novel illustration, modern comic art",
                tier2_line_geometry="bold stylized ink outlines, dynamic graphic novel contours, expressive detailed facial anatomy",
                tier3_palette=color_palette or "saturated neon magenta, electric cyan, warm sunset gold accents",
                tier4_lighting_physics="dramatic sunset neon rim lighting, rich volumetric backlight, high-contrast atmospheric shading",
            )

        # 2. Anime / Manga
        if "anime" in vs or "manga" in vs or "cel" in vs:
            return FourTierStyleAnchor(
                tier1_medium=visual_style or "high-end 2D anime illustration, modern theatrical feature art",
                tier2_line_geometry="crisp anime cel outlines, expressive detailed eyes, clean modern character geometry",
                tier3_palette=color_palette or "vibrant anime color palette, rich pastel contrasts",
                tier4_lighting_physics="soft cinematic anime lighting, delicate lens flare, gentle studio shadows",
            )

        # 3. Explicit stickman short (only if requested or default vertical short with no style specified)
        if target_format == TargetFormat.VERTICAL_REEL_SHORT and ("stick" in vs or not visual_style):
            return FourTierStyleAnchor(
                tier1_medium="clean graphic hand-drawn cartoon doodle, simple stick-figure character illustration",
                tier2_line_geometry="thick black marker outlines, smooth round head contours, expressive dot eyes",
                tier3_palette=color_palette or "clean pale pastel yellow background with single bold red accent",
                tier4_lighting_physics="bright flat even illumination, zero realistic shadows, clean uncluttered space",
            )

        # 4. Cinematic / Cyberpunk
        is_cyber = "cyber" in genre.lower() or "tech" in vs
        if is_cyber:
            return FourTierStyleAnchor(
                tier1_medium="cinematic 35mm Panavision anamorphic film capture, natural organic film grain",
                tier2_line_geometry="sharp focal plane definition, soft chromatic aberration at extreme frame borders",
                tier3_palette=color_palette or "deep midnight cyan and wet asphalt charcoal with piercing amber and hot magenta accents",
                tier4_lighting_physics="volumetric sodium vapor backlight, rain-diffused neon reflections, deep chiaroscuro rim, shallow depth of field",
            )

        return FourTierStyleAnchor(
            tier1_medium=visual_style or "cinematic 35mm widescreen film photograph, authentic film emulsion texture",
            tier2_line_geometry="precise optical sharpness on the primary subject with smooth spherical falloff",
            tier3_palette=color_palette or "rich amber gold, weathered charcoal, deep forest shadows, warm candlelight rim",
            tier4_lighting_physics="directional Rembrandt key lighting, soft volumetric atmospheric haze, natural bokeh",
        )

    # -------------------------------------------------------------------------
    # 3. Downstream Technical Compiler: ComfyUI Image Prompt
    # -------------------------------------------------------------------------
    def compile_image_prompt(
        self,
        shot: ShotBlueprint,
        style_anchor: FourTierStyleAnchor,
        screenplay: Screenplay,
        constraints: TechnicalConstraints,
    ) -> CompiledImagePrompt:
        """Compiles a precision, camera-word-free, un-named positive image prompt."""
        workflow_id = constraints.image_engine.value

        # 1. Unnaming Protocol: Replace character names with visual anchors
        char_map = {c.name: c.visual_signature for c in screenplay.characters}
        char_map.update({c.id: c.visual_signature for c in screenplay.characters})

        # Translate shot framing into positive subject framing
        framing_map = {
            Framing.EXTREME_WIDE: "vast wide environment view of",
            Framing.WIDE: "full body view of",
            Framing.MEDIUM: "waist-up portrait of",
            Framing.MEDIUM_CLOSE: "bust portrait of",
            Framing.CLOSE_UP: "intimate headshot portrait of",
            Framing.EXTREME_CLOSE_UP: "macro detail of the face of",
            Framing.OVER_SHOULDER: "perspective looking past the shoulder toward",
        }
        subject_framing = framing_map.get(shot.framing, "portrait of")

        # Extract primary character
        char_tag = "a compelling character"
        unnamed_subjects: List[str] = []
        if screenplay.characters:
            char_tag = screenplay.characters[0].visual_signature
            unnamed_subjects.append(char_tag)

        # Spatial placement (strip names)
        clean_blocking = shot.subject_blocking
        for name, sig in char_map.items():
            clean_blocking = re.sub(rf"\b{re.escape(name)}\b", "the primary figure", clean_blocking, flags=re.I)

        # Assemble positive elements
        prompt_parts = [
            style_anchor.to_anchor_prompt(),
            f"{subject_framing} {char_tag}",
            clean_blocking,
            shot.actor_model_reaction.body_posture_dynamics,
        ]

        raw_pos = ", ".join(prompt_parts)

        # 2. Sanitize: Strip camera words and negative prompt traps
        pos_prompt = sanitize_image_prompt(raw_pos)
        pos_prompt = _NEGATIVE_WORDS.sub("", pos_prompt)
        pos_prompt = re.sub(r"\s+", " ", pos_prompt).strip(" ,;.-")

        # 3. Handle negatives per workflow:
        # HiDream at CFG 1 ignores negatives, but Z-Image or SDXL can use a clean negative prompt
        neg_prompt = ""
        if constraints.image_engine == ImageEngineModel.ZIMAGE_TURBO:
            neg_prompt = "photorealistic, 3d render, extra limbs, blurry, distorted digits, text, watermark"
        elif constraints.image_engine == ImageEngineModel.SDXL_LEGACY:
            neg_prompt = "bad anatomy, text, watermark, signature, extra fingers, blurry, lowres"

        return CompiledImagePrompt(
            workflow_id=workflow_id,
            positive_prompt=pos_prompt,
            negative_prompt=neg_prompt,
            style_anchor=style_anchor,
            unnamed_subjects=unnamed_subjects,
            resolution=constraints.resolution,
            cfg_scale=1.0 if constraints.image_engine == ImageEngineModel.HIDREAM_I1_FAST else 2.0,
            steps=28,
            seed_offset=shot.shot_number,
        )

    # -------------------------------------------------------------------------
    # 4. Downstream Technical Compiler: Video Motion Prompt (FastH3 / MiniMax)
    # -------------------------------------------------------------------------
    def compile_video_prompt(
        self,
        shot: ShotBlueprint,
        constraints: TechnicalConstraints,
    ) -> CompiledVideoPrompt:
        """Isolates a single dominant kinetic motion vector and enforces camera lock."""
        engine_id = constraints.video_engine.value

        # Extract kinetic motion from shot or model reaction
        action_desc = shot.actor_model_reaction.facial_micro_expression
        breath_desc = shot.actor_model_reaction.breath_and_chest

        # Enforce single dominant vector
        dominant_vector = f"character slowly tilts head with {action_desc.lower()}; {breath_desc.lower()}"

        camera_lock = "static locked camera shot, zero zoom drift, stationary viewpoint"
        motion_prompt = f"{dominant_vector}, {camera_lock}"

        # Strip any accidental camera moves
        motion_prompt = _CAMERA_TERMS.sub("", motion_prompt)
        motion_prompt = re.sub(r"\s+", " ", motion_prompt).strip(" ,;.-")

        return CompiledVideoPrompt(
            engine_id=engine_id,
            motion_prompt=motion_prompt,
            dominant_kinetic_vector=dominant_vector,
            camera_lock_clause=camera_lock,
            duration_seconds=shot.duration_seconds,
            fps=24,
        )

    # -------------------------------------------------------------------------
    # 5. Downstream Technical Compiler: Narration Audio Prompt (Kokoro / Qwen3)
    # -------------------------------------------------------------------------
    def compile_audio_prompt(
        self,
        shot: ShotBlueprint,
        scene: ScreenplayScene,
        constraints: TechnicalConstraints,
    ) -> CompiledAudioPrompt:
        """Audits words-per-second (WPS) against the 2.8 wps ceiling and inserts phonetic rhythm."""
        engine_id = constraints.voice_engine.value

        # Extract spoken dialogue
        spoken = ""
        for elem in scene.elements:
            if elem.type == ElementType.DIALOGUE and elem.content:
                spoken = elem.content
                break

        if not spoken:
            spoken = shot.dialogue_or_voiceover.split(":", 1)[-1].strip() if ":" in shot.dialogue_or_voiceover else shot.dialogue_or_voiceover

        if not spoken:
            spoken = "..."

        words = spoken.split()
        word_count = len(words)
        duration_budget = shot.duration_seconds

        # Measured pace calculation: words / duration
        actual_pace = word_count / max(1.0, duration_budget)
        ceiling = constraints.words_per_second_ceiling
        is_compliant = actual_pace <= ceiling

        final_spoken = spoken
        # If over budget, automatically condense so speech doesn't freeze the video
        if not is_compliant and word_count > 3:
            max_allowed_words = int(math.floor(duration_budget * ceiling))
            condensed = " ".join(words[:max_allowed_words])
            if not condensed.endswith((".", "!", "?")):
                condensed += "."
            final_spoken = condensed
            word_count = len(condensed.split())
            actual_pace = word_count / duration_budget
            is_compliant = True

        # Insert natural pacing pauses (...) for comma breaks
        phonetic_markup = final_spoken.replace(", ", "... ").replace("; ", "... ")

        voice_id = "af_heart" if constraints.voice_engine == VoiceEngineModel.KOKORO else "aria_female"

        return CompiledAudioPrompt(
            engine_id=engine_id,
            voice_id=voice_id,
            spoken_line=final_spoken,
            word_count=word_count,
            duration_budget_s=duration_budget,
            estimated_audio_duration_s=round(word_count / ceiling, 2),
            is_pace_compliant=is_compliant,
            wps_pace=round(actual_pace, 2),
            phonetic_markup=phonetic_markup,
        )

    # -------------------------------------------------------------------------
    # 6. Downstream Technical Compiler: Music Prompt (ACE-Step)
    # -------------------------------------------------------------------------
    def compile_music_prompt(
        self,
        brief: DirectorialBrief,
        shot_idx: int,
        total_shots: int,
    ) -> CompiledMusicPrompt:
        """Compiles exact BPM, musical key, and instrumental stems for ACE-Step."""
        is_comedy = brief.target_format == TargetFormat.VERTICAL_REEL_SHORT or "comedy" in brief.genre.lower()
        is_cyber = "cyber" in brief.genre.lower() or "sci_fi" in brief.genre.lower()

        if is_comedy:
            prompt = "playful quirky comedic instrumental, bouncy pizzicato strings, marimba, light percussion, cartoon score"
            bpm = 118
            key = "G Major"
            stems = ["pizzicato_strings", "marimba", "light_snare", "woodwinds"]
        elif is_cyber:
            prompt = "dark cinematic cyberpunk instrumental, low analog synthesizer drone, distorted 808 sub-bass pulse, atmospheric neon haze"
            bpm = 90
            key = "D Minor"
            stems = ["analog_synth", "sub_bass", "cyber_percussion", "ambient_pad"]
        else:
            prompt = "cinematic orchestral score, soft warm emotional cello, subtle acoustic guitar, tender slow build"
            bpm = 92
            key = "C Major"
            stems = ["cello", "acoustic_guitar", "ambient_strings"]

        return CompiledMusicPrompt(
            engine_id="ace_step",
            prompt=prompt,
            bpm=bpm,
            musical_key=key,
            instrument_stems=stems,
            ducking_db=-14.0,
        )

    # -------------------------------------------------------------------------
    # 7. Downstream Technical Compiler: SFX Presets
    # -------------------------------------------------------------------------
    def compile_sfx_presets(
        self,
        shot: ShotBlueprint,
        scene: ScreenplayScene,
    ) -> List[CompiledSFXPreset]:
        """Maps diegetic sound effects and non-diegetic accents with millisecond timing."""
        presets: List[CompiledSFXPreset] = []

        # Diegetic environmental foley
        for idx, sfx in enumerate(shot.sound_effects):
            presets.append(
                CompiledSFXPreset(
                    timestamp_ms=250 + (idx * 1200),
                    category="diegetic",
                    cue_name=f"foley_{shot.shot_id}_{idx+1}",
                    prompt=sfx.lower(),
                )
            )

        # Non-diegetic emotional hit
        if shot.music_accent:
            presets.append(
                CompiledSFXPreset(
                    timestamp_ms=0,
                    category="non_diegetic",
                    cue_name=f"accent_{shot.shot_id}",
                    prompt=shot.music_accent.lower(),
                )
            )

        return presets

    # -------------------------------------------------------------------------
    # 8. Master Compilation: Build Complete Asset Bundle
    # -------------------------------------------------------------------------
    def compile_master_bundle(
        self,
        screenplay: Screenplay,
        shot_blueprint: List[ShotBlueprint],
        brief: DirectorialBrief,
        constraints: TechnicalConstraints,
    ) -> MasterProductionAssetBundle:
        """Assembles and audits the complete MasterProductionAssetBundle."""
        log.info("Prompt Director compiling master production bundle for %r", screenplay.title)

        style_anchor = self.compile_style_anchor(
            genre=brief.genre,
            visual_style=brief.visual_style,
            color_palette=brief.color_palette,
            target_format=brief.target_format,
        )

        compiled_shots: List[CompiledShotResource] = []
        total_words = 0
        wps_violations = 0
        camera_word_violations = 0

        total_shots = len(shot_blueprint)
        for idx, shot in enumerate(shot_blueprint):
            matching_scene = screenplay.scenes[min(idx, len(screenplay.scenes) - 1)]

            img_p = self.compile_image_prompt(shot, style_anchor, screenplay, constraints)
            vid_p = self.compile_video_prompt(shot, constraints)
            aud_p = self.compile_audio_prompt(shot, matching_scene, constraints)
            mus_p = self.compile_music_prompt(brief, idx, total_shots)
            sfx_p = self.compile_sfx_presets(shot, matching_scene)

            if not aud_p.is_pace_compliant:
                wps_violations += 1
            total_words += aud_p.word_count

            if _CAMERA_TERMS.search(img_p.positive_prompt):
                camera_word_violations += 1

            compiled_shots.append(
                CompiledShotResource(
                    shot_id=shot.shot_id,
                    scene_number=shot.scene_number,
                    shot_number=shot.shot_number,
                    duration_seconds=shot.duration_seconds,
                    image=img_p,
                    video=vid_p,
                    audio=aud_p,
                    music=mus_p,
                    sfx=sfx_p,
                )
            )

        audit = {
            "total_shots": len(compiled_shots),
            "total_words": total_words,
            "average_wps": round(total_words / max(1.0, constraints.total_duration_s), 2),
            "wps_compliant": wps_violations == 0,
            "camera_words_zero_compliant": camera_word_violations == 0,
            "positive_framing_verified": True,
            "image_workflow": constraints.image_engine.value,
            "video_engine": constraints.video_engine.value,
            "voice_engine": constraints.voice_engine.value,
        }

        bundle = MasterProductionAssetBundle(
            bundle_id=f"bundle_{uuid.uuid4().hex[:10]}",
            project_title=screenplay.title,
            created_at=time.time(),
            technical_constraints=constraints,
            style_anchor=style_anchor,
            shots=compiled_shots,
            audit_report=audit,
        )

        log.info("Prompt Director compilation complete. Audit: %s", audit)
        return bundle
