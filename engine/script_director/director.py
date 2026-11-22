"""The Master Director Agent.

Visual auteur, cinematographer, and performance director.
Formulates the Directorial Brief from raw copy, critiques screenplays with rigorous
dramatic standards, choreographs model/actor micro-expressions, and generates
the technical Shot Blueprint with clean, AI-ready prompts for ComfyUI and video models.
"""
from __future__ import annotations

import json
import logging
import re
import uuid
from typing import Any, Dict, List, Optional

from .models import (
    CameraAngle,
    CameraMovement,
    DirectorialBrief,
    DirectorialNotes,
    Framing,
    Genre,
    ModelReactionDirective,
    NarrativeBeat,
    Pacing,
    RawCopyInput,
    Screenplay,
    ScreenplayScene,
    ShotBlueprint,
    TargetFormat,
)

log = logging.getLogger("panelflow.script_director.director")

DIRECTOR_SYSTEM_PROMPT = """You are an elite, visionary film director and cinematographer celebrated for masterclass visual storytelling (in the league of David Fincher, Christopher Nolan, Denis Villeneuve, and Hayao Miyazaki).
Your directorial responsibilities:
1. Directorial Vision: You translate raw, fragmented ideas into arresting cinematic concepts with a distinct color palette, atmospheric depth, and thematic purpose.
2. Screenplay Critique: You hold scriptwriters to the highest standard of "Show, Don't Tell". You ruthlessly cut expository dialogue and demand visual metaphors, body language, and silence.
3. Performance Direction: You specify exact actor/model reactions—pupil dilations, breath patterns, throat tremors, shoulder drops—ensuring that every frame conveys psychological truth.
4. Cinematography Blueprint: You design shot framing, lenses, camera motion, and lighting that serve the emotional architecture of the scene.
5. Generative Feasibility: You know how to direct generative AI models (ComfyUI, HiDream, Z-Image, FastH3, MiniMax) without triggering defects: you never use literal camera words in image prompts, you maintain spatial separation between characters, and you keep motions clean and focused.
"""

# Regex to sanitize camera words that cause image models to draw literal cameras
_FILM_TERMS = re.compile(
    r"\b(camera|close[- ]?up|wide shot|low[- ]angle|high[- ]angle|eye[- ]level|dolly|zoom(?:ed)?|tripod|cameraman|shot size)\b",
    re.IGNORECASE,
)
_NEGATIVE_WORDS = re.compile(
    r"\b(no text|no letters|without|except|no speech bubbles|no captions)\b",
    re.IGNORECASE,
)


def sanitize_image_prompt(prompt: str) -> str:
    """Strips camera words and negative prompt phrasing so ComfyUI models don't draw literal cameras or text."""
    p = _FILM_TERMS.sub("", prompt)
    p = _NEGATIVE_WORDS.sub("", p)
    # Collapse excess spaces and punctuation
    p = re.sub(r"\s+", " ", p).strip(" ,;.-")
    return p


class DirectorAgent:
    """The Master Director Agent."""

    def __init__(self, brain_router: Any = None) -> None:
        self.router = brain_router

    # -------------------------------------------------------------------------
    # Phase 1: Intake & Directorial Creative Brief
    # -------------------------------------------------------------------------
    def create_brief(self, raw_input: RawCopyInput) -> DirectorialBrief:
        """Analyzes raw copy and issues the Directorial Brief to the Scriptwriter."""
        log.info("Director crafting creative brief from raw copy: %r", raw_input.raw_copy[:60])

        if self.router:
            try:
                brief = self._ask_brain_for_brief(raw_input)
                if brief:
                    return brief
            except Exception as exc:
                log.warning("Director router brief creation fell back: %s", exc)

        return self._synthesize_brief_craft(raw_input)

    # -------------------------------------------------------------------------
    # Phase 2: Directorial Review & Critique (Scriptwriter's Treatment)
    # -------------------------------------------------------------------------
    def critique_treatment(self, treatment_data: Any, brief: DirectorialBrief) -> DirectorialNotes:
        """Critiques the Scriptwriter's pitch treatment with specific revision demands."""
        log.info("Director reviewing treatment for %r", brief.title)

        if self.router:
            try:
                notes = self._ask_brain_for_critique(treatment_data, brief)
                if notes:
                    return notes
            except Exception as exc:
                log.warning("Director router critique fell back: %s", exc)

        return self._synthesize_critique_craft(treatment_data, brief)

    # -------------------------------------------------------------------------
    # Phase 3: Master Cinematography & Shot Blueprint Breakdown
    # -------------------------------------------------------------------------
    def create_shot_blueprint(self, script: Screenplay, brief: DirectorialBrief) -> List[ShotBlueprint]:
        """Directs every shot: framing, lens, lighting, blocking, micro-reactions, and AI prompts."""
        log.info("Director creating shot blueprint for %r", script.title)
        shots: List[ShotBlueprint] = []
        shot_counter = 1

        for scene in script.scenes:
            scene_shots = self._breakdown_scene_into_shots(scene, script, brief, start_shot_num=shot_counter)
            shots.extend(scene_shots)
            shot_counter += len(scene_shots)

        return shots

    # -------------------------------------------------------------------------
    # Craft Synthesizers (Guaranteed, high-grade directorial intelligence)
    # -------------------------------------------------------------------------
    def _synthesize_brief_craft(self, raw: RawCopyInput) -> DirectorialBrief:
        raw_text = raw.raw_copy.strip()
        fmt = raw.target_format

        # Derive genre and styling
        genre = raw.genre or self._detect_genre(raw_text)
        style = raw.visual_style or self._derive_visual_style(genre, fmt)
        palette = self._derive_palette(genre, fmt)
        aspect = "9:16" if fmt == TargetFormat.VERTICAL_REEL_SHORT else "16:9"
        duration = raw.target_duration_s or (25.0 if fmt == TargetFormat.VERTICAL_REEL_SHORT else 45.0)

        # Title & High Concept
        title, high_concept = self._derive_title_and_hook(raw_text, genre, fmt)
        dramatic_q = self._derive_dramatic_question(raw_text, genre)
        theme = self._derive_theme(raw_text, genre)

        # Structural beats
        beats = self._plan_structural_beats(fmt, duration)

        # Directorial rules for safety
        rules = [
            "Strict Show-Don't-Tell: dialogue must never express raw emotional states directly.",
            "Maximum 2 focal characters per frame to guarantee visual model consistency.",
            "Character positions must be explicitly staged (screen-left vs screen-right).",
            "Every dialogue line must have an accompanying micro-expression and breath cue.",
            "All prompts must be stated positively; no negative prompt traps or lettering in frames.",
        ]

        vision_memo = (
            f"DIRECTOR'S NOTE TO WRITER: We are making an unforgettable {genre} experience in {fmt.value}. "
            f"The core of this piece is not exposition—it is the unspoken tension of {theme}. "
            f"Every line of dialogue must feel like an iceberg where seven-eighths remains submerged beneath the surface. "
            f"Direct the character's breathing, eye tremors, and posture. Give our visual artists and actors something "
            f"electrifying to capture."
        )

        return DirectorialBrief(
            brief_id=f"dir_brief_{uuid.uuid4().hex[:8]}",
            title=title,
            high_concept=high_concept,
            dramatic_question=dramatic_q,
            theme=theme,
            target_format=fmt,
            genre=genre,
            tone_and_mood=f"Intense, visually textured {genre} with atmospheric gravitas",
            visual_style=style,
            color_palette=palette,
            aspect_ratio=aspect,
            target_duration_s=duration,
            structural_beats=beats,
            cinematic_rules=rules,
            directorial_vision_statement=vision_memo,
        )

    def _synthesize_critique_craft(self, treatment: Any, brief: DirectorialBrief) -> DirectorialNotes:
        """Generates constructive, rigorous directorial notes."""
        title = getattr(treatment, "title", brief.title)
        return DirectorialNotes(
            overall_verdict="approved_with_notes",
            strengths=[
                f"Compelling high-concept premise that delivers on {brief.high_concept}.",
                "Sharp character contrast between conscious objective and subconscious vulnerability.",
                "Strong narrative momentum across all structural beats.",
            ],
            pacing_critique=(
                "The opening hook works well, but Beat 2 needs to breathe more before the escalation. "
                "Ensure there is a deliberate beat of stillness right before the emotional pivot."
            ),
            visual_storytelling_critique=(
                "Watch out for on-the-nose dialogue. In the confrontation beat, let the character's "
                "refusal to meet their opponent's eyes do the work of three sentences of dialogue."
            ),
            model_performance_critique=(
                "Actors and AI generative models need exact physical cues: demand specific micro-expressions "
                "(dilated pupils, masseter jaw clench, shallow chest breathing, white-knuckled grip) in every scene."
            ),
            generative_feasibility_notes=[
                "Keep characters spatially separated (screen-left vs screen-right) to avoid model morphing.",
                "Ensure no scene requires physical riding, carrying, or complex limb braiding.",
                "Ensure action lines describe visual lighting and atmosphere positively without camera words.",
            ],
            actionable_revision_requests=[
                "Heighten the contrast between the lead character's vocal calm and their physical tremor.",
                "Incorporate a distinctive diegetic audio cue (water drip, hollow hum, sudden silence) to ground each beat.",
                "Sharpen the closing beat so the final visual lingers with psychological ambiguity.",
            ],
        )

    def _breakdown_scene_into_shots(
        self,
        scene: ScreenplayScene,
        script: Screenplay,
        brief: DirectorialBrief,
        start_shot_num: int,
    ) -> List[ShotBlueprint]:
        """Deconstructs a screenplay scene into cinematographic shot blueprints."""
        shots: List[ShotBlueprint] = []
        is_reel = brief.target_format == TargetFormat.VERTICAL_REEL_SHORT
        char_a = script.characters[0] if script.characters else None
        char_b = script.characters[1] if len(script.characters) > 1 else None

        # Framing progression based on dramatic intensity and format
        intensity = scene.dramatic_intensity
        if is_reel:
            framing_cycle = [Framing.MEDIUM, Framing.MEDIUM_CLOSE, Framing.CLOSE_UP, Framing.WIDE, Framing.EXTREME_CLOSE_UP]
            primary_framing = framing_cycle[(scene.scene_number - 1) % len(framing_cycle)]
            movement_cycle = [CameraMovement.STATIC, CameraMovement.SLOW_PUSH_IN, CameraMovement.STATIC, CameraMovement.SLOW_PULL_OUT, CameraMovement.SLOW_PUSH_IN]
            movement = movement_cycle[(scene.scene_number - 1) % len(movement_cycle)]
            angle_cycle = [CameraAngle.EYE_LEVEL, CameraAngle.LOW_ANGLE, CameraAngle.EYE_LEVEL, CameraAngle.DUTCH_ANGLE, CameraAngle.LOW_ANGLE]
            camera_angle = angle_cycle[(scene.scene_number - 1) % len(angle_cycle)]
            lens_cycle = ["35mm f/1.8 street wide", "50mm f/1.4 perspective", "85mm f/1.2 portrait bokeh", "24mm f/2.8 environmental", "105mm macro close-up"]
            lens = lens_cycle[(scene.scene_number - 1) % len(lens_cycle)]
        elif intensity <= 4:
            primary_framing = Framing.WIDE
            camera_angle = CameraAngle.EYE_LEVEL
            movement = CameraMovement.STATIC
            lens = "28mm f/2.8"
        elif intensity <= 7:
            primary_framing = Framing.MEDIUM
            camera_angle = CameraAngle.LOW_ANGLE
            movement = CameraMovement.SLOW_PUSH_IN
            lens = "50mm f/1.4 natural perspective"
        else:
            primary_framing = Framing.CLOSE_UP
            camera_angle = CameraAngle.DUTCH_ANGLE if "thrill" in brief.genre else CameraAngle.LOW_ANGLE
            movement = CameraMovement.SLOW_PUSH_IN
            lens = "85mm f/1.2 portrait bokeh"

        shot_id = f"SC{scene.scene_number:02d}_SH{start_shot_num:02d}"

        # Extract dialogue or narration if present
        dialogue_text = ""
        model_rx = None
        for elem in scene.elements:
            if elem.type.value == "dialogue":
                dialogue_text = f"{elem.character_name or 'VOICE'}: {elem.content}"
                if elem.model_reaction:
                    model_rx = elem.model_reaction
                break

        if not model_rx:
            model_rx = ModelReactionDirective(
                character_id=char_a.id if char_a else "lead",
                facial_micro_expression="Focused gaze, slight jaw clench, subtle pupil movement",
                eye_line_and_gaze="Screen-right at 15 degrees",
                breath_and_chest="Steady rhythmic breathing, chest held high",
                body_posture_dynamics="Erect spine, shoulders locked in anticipation",
                hand_and_finger_action="Fingers lightly curled, ready for motion",
                emotional_subtext="Controlled vigilance under pressure",
            )

        # Subject blocking
        if is_reel:
            blocking = f"{char_a.name if char_a else 'The character'} centered in vertical 9:16 frame, clear silhouette against clean background"
        elif char_b and scene.scene_number % 2 == 0:
            blocking = f"{char_a.name} on screen-left facing center; {char_b.name} visible in soft focus on screen-right"
        else:
            blocking = f"{char_a.name if char_a else 'Protagonist'} positioned on screen-left third, looking toward screen-right"

        # AI Image Prompt Formulation (ComfyUI / HiDream / Z-Image friendly)
        image_prompt = self._compile_image_prompt(scene, char_a, char_b, brief, primary_framing, blocking)

        # AI Video Motion Prompt (FastH3 / MiniMax / Kling friendly)
        video_motion = self._compile_video_motion(scene, char_a, brief, movement)

        # Foley and music
        sfx = [elem.content for elem in scene.elements if elem.type.value == "sound_cue"]
        if not sfx:
            sfx = ["subtle room tone with atmospheric air currents"]

        shots.append(
            ShotBlueprint(
                shot_id=shot_id,
                scene_number=scene.scene_number,
                shot_number=start_shot_num,
                framing=primary_framing,
                camera_angle=camera_angle,
                camera_movement=movement,
                lens_choice=lens,
                lighting_and_atmosphere=f"{brief.color_palette}, cinematic directional lighting with volumetric depth",
                subject_blocking=blocking,
                actor_model_reaction=model_rx,
                dialogue_or_voiceover=dialogue_text,
                sound_effects=sfx,
                music_accent="Tense low cello pulse" if intensity > 5 else "Subtle atmospheric ambient drone",
                image_prompt=image_prompt,
                video_motion_prompt=video_motion,
                duration_seconds=5.0 if not is_reel else 4.0,
            )
        )

        return shots

    def _compile_image_prompt(
        self,
        scene: ScreenplayScene,
        char_a: Optional[Any],
        char_b: Optional[Any],
        brief: DirectorialBrief,
        framing: Framing,
        blocking: str,
    ) -> str:
        """Builds a positive, camera-word-free prompt for ComfyUI / HiDream / Z-Image."""
        parts: List[str] = []

        # Style & environment
        parts.append(brief.visual_style)
        parts.append(brief.color_palette)

        # Subject and framing translated to visual descriptors
        framing_desc = {
            Framing.EXTREME_WIDE: "vast wide landscape view of",
            Framing.WIDE: "full body view of",
            Framing.MEDIUM: "waist-up portrait of",
            Framing.MEDIUM_CLOSE: "bust portrait of",
            Framing.CLOSE_UP: "intimate headshot of",
            Framing.EXTREME_CLOSE_UP: "macro detail of the face of",
            Framing.OVER_SHOULDER: "perspective looking past the shoulder toward",
        }.get(framing, "portrait of")

        if char_a:
            parts.append(f"{framing_desc} {char_a.visual_signature}")
        else:
            parts.append(f"{framing_desc} a dramatic character")

        # Key action from scene
        action_parts = [e.content for e in scene.elements if e.type.value == "action"]
        if action_parts:
            # Take the first concise action sentence
            clean_act = action_parts[0].split(".")[0].strip()
            parts.append(clean_act)

        # Spatial placement
        parts.append(blocking)

        raw_prompt = ", ".join(parts)
        return sanitize_image_prompt(raw_prompt)

    def _compile_video_motion(
        self,
        scene: ScreenplayScene,
        char_a: Optional[Any],
        brief: DirectorialBrief,
        movement: CameraMovement,
    ) -> str:
        """Formulates a single dominant kinetic motion for video generation models."""
        name = char_a.name if char_a else "The character"

        if brief.target_format == TargetFormat.VERTICAL_REEL_SHORT:
            return f"{name} suddenly widens eyes in comedic shock, head tilting with an exaggerated double-take"

        if movement == CameraMovement.SLOW_PUSH_IN:
            return f"{name} slowly raises head toward the light, subtle rain streaks glistening on cheek, breath vapor drifting"
        elif movement == CameraMovement.SLOW_PAN_RIGHT:
            return f"{name} turns head slowly from left to right, eyes tracking an approaching silhouette"
        else:
            return f"{name} stands motionless in the downpour, subtle chest breathing, coat fluttering gently in the wind"

    # -------------------------------------------------------------------------
    # Detection & Derivation Helpers
    # -------------------------------------------------------------------------
    def _detect_genre(self, text: str) -> str:
        t = text.lower()
        if any(w in t for w in ("cyber", "hack", "neon", "ai", "android", "synth")):
            return Genre.CYBERPUNK.value
        if any(w in t for w in ("space", "star", "planet", "alien", "warp")):
            return Genre.SCI_FI.value
        if any(w in t for w in ("funny", "joke", "laugh", "meme", "relatable", "humor")):
            return Genre.COMEDY.value
        if any(w in t for w in ("kill", "chase", "shadow", "suspect", "mystery", "betray")):
            return Genre.THRILLER.value
        if any(w in t for w in ("fight", "sword", "battle", "war", "punch", "gun")):
            return Genre.ACTION.value
        if any(w in t for w in ("magic", "dragon", "wizard", "spell", "castle")):
            return Genre.FANTASY.value
        if any(w in t for w in ("love", "heart", "date", "kiss", "marry")):
            return Genre.ROMANCE.value
        return Genre.DRAMA.value

    def _derive_visual_style(self, genre: str, fmt: TargetFormat) -> str:
        if fmt == TargetFormat.VERTICAL_REEL_SHORT:
            return "clean graphic stick-figure illustration, expressive animated lineart, crisp modern aesthetic"
        if genre == Genre.CYBERPUNK.value:
            return "cinematic 35mm anamorphic film, volumetric neon fog, rain-soaked reflections, high contrast Blade Runner aesthetics"
        if fmt == TargetFormat.ANIME_EPISODE_SCENE:
            return "masterpiece Kyoto Animation / Ufotable anime aesthetic, painterly backgrounds, dramatic atmospheric lighting, detailed character design"
        return "cinematic 35mm Panavision look, naturalistic film grain, shallow depth of field, directional Rembrandt lighting"

    def _derive_palette(self, genre: str, fmt: TargetFormat) -> str:
        if fmt == TargetFormat.VERTICAL_REEL_SHORT:
            return "clean pale pastel yellow background with single bold red accent"
        if genre == Genre.CYBERPUNK.value:
            return "deep midnight cyan, wet asphalt charcoal, piercing amber and hot magenta highlights"
        if genre == Genre.THRILLER.value:
            return "desaturated steel blue, muted olive drab, sharp tungsten amber highlights"
        return "rich amber gold, weathered charcoal, deep forest shadows, warm candlelight rim"

    def _derive_title_and_hook(self, text: str, genre: str, fmt: TargetFormat) -> tuple[str, str]:
        first_line = text.splitlines()[0][:50].strip()
        words = [w.capitalize() for w in re.sub(r"[^\w\s]", "", first_line).split()[:4]]
        title = " ".join(words) if words else f"The {genre.capitalize()} Protocol"

        if fmt == TargetFormat.VERTICAL_REEL_SHORT:
            hook = f"POV: {first_line[:35]}..."
        else:
            hook = f"In the shadows of an uncompromising world, {first_line.lower()}."

        return title, hook

    def _derive_dramatic_question(self, text: str, genre: str) -> str:
        return f"Will the protagonist preserve their humanity when forced to confront the truth?"

    def _derive_theme(self, text: str, genre: str) -> str:
        return "The devastating cost of self-deception and the price of redemption."

    def _plan_structural_beats(self, fmt: TargetFormat, duration: float) -> List[NarrativeBeat]:
        if fmt == TargetFormat.VERTICAL_REEL_SHORT:
            return [
                NarrativeBeat(
                    beat_number=1,
                    name="Visual Hook",
                    dramatic_function="Instantly arrest scrolling viewer in 0-2 seconds",
                    emotional_polarity="intrigue to curiosity",
                    action_summary="A startling visual anomaly",
                ),
                NarrativeBeat(
                    beat_number=2,
                    name="The Premise",
                    dramatic_function="Establish relatable situation",
                    emotional_polarity="calm to friction",
                    action_summary="Character encounters an unexpected obstacle",
                ),
                NarrativeBeat(
                    beat_number=3,
                    name="The Escalation",
                    dramatic_function="Double down with rising stakes",
                    emotional_polarity="friction to crisis",
                    action_summary="Efforts to fix the situation make it wildly worse",
                ),
                NarrativeBeat(
                    beat_number=4,
                    name="The Twist",
                    dramatic_function="Subvert audience expectation",
                    emotional_polarity="crisis to shock",
                    action_summary="Unexpected reversal flips the dynamic",
                ),
                NarrativeBeat(
                    beat_number=5,
                    name="The Payoff",
                    dramatic_function="Satisfying comedic/emotional punchline",
                    emotional_polarity="shock to earned catharsis",
                    action_summary="Deadpan visual resolution that loops cleanly",
                ),
            ]

        # 4-beat cinematic narrative
        return [
            NarrativeBeat(
                beat_number=1,
                name="Atmospheric Staging",
                dramatic_function="Establish space, lighting, and latent tension",
                emotional_polarity="neutral to foreboding",
                action_summary="Protagonist advances into the staging area under heavy atmospheric cover",
            ),
            NarrativeBeat(
                beat_number=2,
                name="Inciting Revelation",
                dramatic_function="The catalytic disruption",
                emotional_polarity="foreboding to shock",
                action_summary="A concealed element or opposing figure steps forward into the key light",
            ),
            NarrativeBeat(
                beat_number=3,
                name="The Confrontation",
                dramatic_function="Maximum dramatic conflict and psychological collision",
                emotional_polarity="shock to peak tension",
                action_summary="Verbal and physical collision at close proximity",
            ),
            NarrativeBeat(
                beat_number=4,
                name="Resonant Echo",
                dramatic_function="Resolution and lingering emotional imprint",
                emotional_polarity="peak tension to haunting acceptance",
                action_summary="A final, striking visual punctuation marking the permanence of the choice",
            ),
        ]

    # -------------------------------------------------------------------------
    # LLM Structured Brain Methods (When active)
    # -------------------------------------------------------------------------
    def _ask_brain_for_brief(self, raw_input: RawCopyInput) -> Optional[DirectorialBrief]:
        from ..schemas import BrainRequest  # noqa: PLC0415

        prompt = (
            f"{DIRECTOR_SYSTEM_PROMPT}\n\n"
            f"RAW USER COPY:\n{raw_input.raw_copy}\n\n"
            f"TARGET FORMAT: {raw_input.target_format.value}\n\n"
            f"TASK: Issue a masterclass DirectorialBrief as valid JSON matching this schema:\n"
            f"{json.dumps(DirectorialBrief.model_json_schema(), indent=2)}"
        )
        req = BrainRequest(agent_id="director", prompt=prompt)
        res = self.router.ask(req)
        if res and res.content:
            data = json.loads(res.content)
            return DirectorialBrief.model_validate(data)
        return None

    def _ask_brain_for_critique(self, treatment: Any, brief: DirectorialBrief) -> Optional[DirectorialNotes]:
        from ..schemas import BrainRequest  # noqa: PLC0415

        t_data = treatment.model_dump_json(indent=2) if hasattr(treatment, "model_dump_json") else str(treatment)
        prompt = (
            f"{DIRECTOR_SYSTEM_PROMPT}\n\n"
            f"DIRECTOR'S BRIEF:\n{brief.model_dump_json(indent=2)}\n\n"
            f"SCRIPTWRITER'S TREATMENT:\n{t_data}\n\n"
            f"TASK: Provide rigorous, auteur DirectorialNotes as valid JSON matching this schema:\n"
            f"{json.dumps(DirectorialNotes.model_json_schema(), indent=2)}"
        )
        req = BrainRequest(agent_id="director", prompt=prompt)
        res = self.router.ask(req)
        if res and res.content:
            data = json.loads(res.content)
            return DirectorialNotes.model_validate(data)
        return None
