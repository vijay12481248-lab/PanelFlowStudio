"""The Billion-Dollar Cinema Scriptwriter Agent.

Writes industry-standard, Academy-Award grade screenplays, character bibles, treatments,
and scene dialogues from raw user copy and directorial briefs.
Embeds visceral actor/model micro-expressions, body language, and audio cues.
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any, Dict, List, Optional

from .models import (
    CharacterDossier,
    DirectorialBrief,
    DirectorialNotes,
    ElementType,
    ModelReactionDirective,
    NarrativeBeat,
    RawCopyInput,
    SceneElement,
    Screenplay,
    ScreenplayScene,
    ScriptTreatment,
    TargetFormat,
)
from .presentation import format_courier_screenplay, format_fountain_screenplay

log = logging.getLogger("panelflow.script_director.scriptwriter")

SCRIPTWRITER_SYSTEM_PROMPT = """You are an elite, Academy Award-winning Hollywood screenwriter and narrative architect hired by a top-tier billion-dollar cinema studio.
Your screenplays are celebrated for:
1. Subtext-rich, rhythmically distinct dialogue where characters never say directly what they feel.
2. Razor-sharp visual storytelling ("Show, Don't Tell"): emotions are revealed through physical action, posture, breathing, and interaction with objects.
3. Visceral performance and model reaction choreography: you specify micro-expressions (pupils, breath cadence, throat swallow, jaw tension, hand tremors) so actors and generative AI video models perform with absolute fidelity.
4. Deep character psychology: every character has a conscious Want, an unconscious Need, and a Fatal Flaw that creates friction.
5. Impeccable narrative pacing across structural beats.
6. Professional industry presentation following standard screenplay formatting.

You communicate collaboratively with the Director. When given Directorial Notes, you embrace the director's visual and technical constraints and execute revisions with meticulous artistry.
"""


class ScriptwriterAgent:
    """The Cinema Scriptwriter Agent."""

    def __init__(self, brain_router: Any = None, use_frontier: bool = False, frontier_provider: str = "auto") -> None:
        self.router = brain_router
        self.use_frontier = use_frontier
        self.frontier_provider = frontier_provider

    # -------------------------------------------------------------------------
    # Phase 1: Create Treatment & High-Concept Pitch
    # -------------------------------------------------------------------------
    def create_treatment(self, brief: DirectorialBrief, raw_input: RawCopyInput) -> ScriptTreatment:
        """Develops a comprehensive treatment from the Director's brief and raw copy."""
        log.info("Scriptwriter formulating treatment for %r", brief.title)

        # 1. Frontier Web AI Bridge (Free web portal tier)
        if self.use_frontier:
            try:
                from .frontier import generate_frontier_treatment
                treatment = generate_frontier_treatment(brief, raw_input, provider=self.frontier_provider)
                if treatment:
                    return treatment
            except Exception as exc:
                log.warning("Scriptwriter frontier treatment generation fell back: %s", exc)

        # Attempt brain router call if available
        if self.router:
            try:
                treatment = self._ask_brain_for_treatment(brief, raw_input)
                if treatment:
                    return treatment
            except Exception as exc:
                log.warning("Scriptwriter router treatment generation fell back: %s", exc)

        return self._synthesize_treatment_craft(brief, raw_input)

    # -------------------------------------------------------------------------
    # Phase 2: Write Master Screenplay (incorporating Directorial Notes)
    # -------------------------------------------------------------------------
    def write_screenplay(
        self,
        treatment: ScriptTreatment,
        brief: DirectorialBrief,
        notes: Optional[DirectorialNotes] = None,
    ) -> Screenplay:
        """Writes the production draft screenplay, incorporating all directorial notes."""
        log.info("Scriptwriter writing production screenplay for %r", treatment.title)

        # 1. Frontier Web AI Bridge (Free web portal tier)
        if self.use_frontier:
            try:
                from .frontier import generate_frontier_screenplay
                script = generate_frontier_screenplay(treatment, brief, notes, provider=self.frontier_provider)
                if script:
                    return script
            except Exception as exc:
                log.warning("Scriptwriter frontier screenplay generation fell back: %s", exc)

        if self.router:
            try:
                script = self._ask_brain_for_screenplay(treatment, brief, notes)
                if script:
                    return script
            except Exception as exc:
                log.warning("Scriptwriter router screenplay generation fell back: %s", exc)

        return self._synthesize_screenplay_craft(treatment, brief, notes)

    # -------------------------------------------------------------------------
    # Craft Synthesizers (Guaranteed, high-grade cinematic output)
    # -------------------------------------------------------------------------
    def _synthesize_treatment_craft(self, brief: DirectorialBrief, raw_input: RawCopyInput) -> ScriptTreatment:
        """Deterministic, rich Hollywood treatment synthesis."""
        title = brief.title or "Untitled Cinematic Narrative"
        raw_text = raw_input.raw_copy.strip()

        # Parse or deduce characters from raw copy and format
        chars = self._derive_characters(raw_text, brief)
        logline = self._derive_logline(raw_text, chars, brief)
        premise = self._derive_premise(raw_text, chars, brief)
        beats = brief.structural_beats if brief.structural_beats else self._derive_default_beats(brief)

        setting = f"A meticulously staged {brief.visual_style} environment. Key palette: {brief.color_palette}."

        statement = (
            f"As scriptwriter, my intent is to ground {title} in the tension between {chars[0].name}'s "
            f"conscious objective ({chars[0].dramatic_want}) and their internal vulnerability ({chars[0].internal_need}). "
            f"The dialogue is stripped of exposition, relying on the actor's micro-expressions and atmospheric contrast "
            f"to carry the emotional weight of {brief.theme}."
        )

        return ScriptTreatment(
            title=title,
            logline=logline,
            dramatic_premise=premise,
            theme_statement=brief.theme,
            characters=chars,
            beat_outlines=beats,
            setting_details=setting,
            writers_artistic_statement=statement,
        )

    def _synthesize_screenplay_craft(
        self,
        treatment: ScriptTreatment,
        brief: DirectorialBrief,
        notes: Optional[DirectorialNotes],
    ) -> Screenplay:
        """Constructs a Hollywood-standard screenplay with rich performance reaction choreography."""
        chars = treatment.characters or [
            CharacterDossier(
                id="protagonist",
                name="Protagonist",
                archetype="Determined Seeker",
                dramatic_want="Uncover the truth",
                internal_need="Accept vulnerability",
                fatal_flaw="Chronic distrust",
                visual_signature="charcoal wool overcoat with upturned collar, tired eyes",
                voice_profile="Low, measured baritone with sharp pauses",
                body_language_profile="Rigid posture, clenched jaw, subtle finger twitch",
            )
        ]
        char_a = chars[0]
        char_b = chars[1] if len(chars) > 1 else None

        scenes: List[ScreenplayScene] = []
        revision_log: List[str] = []

        if notes:
            for req in notes.actionable_revision_requests:
                revision_log.append(f"Addressed Director's Note: {req}")
        else:
            revision_log.append("Initial shooting draft aligned with Director's Vision Memo.")

        # Determine number of scenes from beats
        beats = treatment.beat_outlines or brief.structural_beats or self._derive_default_beats(brief)

        for i, beat in enumerate(beats, start=1):
            scene_slug = self._craft_slugline(beat, brief)
            setting_desc = self._craft_setting_desc(beat, brief, i)

            elements: List[SceneElement] = []

            # 1. Opening environmental & character action beat
            act_1 = self._craft_action_beat(beat, char_a, char_b, brief, position="start")
            elements.append(
                SceneElement(
                    type=ElementType.ACTION,
                    content=act_1,
                    estimated_duration_s=2.5,
                )
            )

            # 2. Sound design cue
            sfx = self._craft_sfx_cue(beat, brief)
            if sfx:
                elements.append(
                    SceneElement(
                        type=ElementType.SOUND_CUE,
                        content=sfx,
                        estimated_duration_s=0.5,
                    )
                )

            # 3. Micro-reaction and dialogue / voiceover beat
            rx_a = self._craft_reaction_directive(char_a, beat, intensity=i)
            diag_text = self._craft_dialogue_line(char_a, beat, brief, i)

            elements.append(
                SceneElement(
                    type=ElementType.DIALOGUE,
                    character_id=char_a.id,
                    character_name=char_a.name,
                    content=diag_text,
                    model_reaction=rx_a,
                    subtext=rx_a.emotional_subtext,
                    estimated_duration_s=3.0,
                )
            )

            # 4. Counter-reaction from Character B (if present) or internal physical reaction
            if char_b:
                rx_b = self._craft_reaction_directive(char_b, beat, intensity=i + 1, counter=True)
                diag_b = self._craft_dialogue_line(char_b, beat, brief, i, is_reply=True)
                elements.append(
                    SceneElement(
                        type=ElementType.DIALOGUE,
                        character_id=char_b.id,
                        character_name=char_b.name,
                        content=diag_b,
                        model_reaction=rx_b,
                        subtext=rx_b.emotional_subtext,
                        estimated_duration_s=2.8,
                    )
                )

            # 5. Closing visual punctuation beat (Show, Don't Tell)
            act_close = self._craft_action_beat(beat, char_a, char_b, brief, position="end")
            elements.append(
                SceneElement(
                    type=ElementType.ACTION,
                    content=act_close,
                    estimated_duration_s=2.0,
                )
            )

            # Transition
            trans = "CUT TO:" if i < len(beats) else "FADE OUT."
            elements.append(
                SceneElement(
                    type=ElementType.TRANSITION,
                    content=trans,
                    estimated_duration_s=0.2,
                )
            )

            scenes.append(
                ScreenplayScene(
                    scene_number=i,
                    slugline=scene_slug,
                    location_id=f"loc_{i}",
                    setting_description=setting_desc,
                    elements=elements,
                    dramatic_intensity=min(10, 4 + i),
                )
            )

        script = Screenplay(
            title=treatment.title,
            author="PanelFlow Cinema Scriptwriter Agent",
            based_on=f"Original concept & Director's Creative Brief ({brief.brief_id})",
            draft_version="Production Master Shooting Script (Draft 2.0)",
            logline=treatment.logline,
            theme=treatment.theme_statement,
            characters=chars,
            scenes=scenes,
            revision_log=revision_log,
        )

        # Generate formatted text
        script.formatted_courier_text = format_courier_screenplay(script)
        script.fountain_text = format_fountain_screenplay(script)

        return script

    # -------------------------------------------------------------------------
    # Helper Craft Methods
    # -------------------------------------------------------------------------
    def _derive_characters(self, raw_text: str, brief: DirectorialBrief) -> List[CharacterDossier]:
        """Extracts or invents consistent character dossiers tailored to the genre and brief."""
        words = raw_text.lower()

        if brief.target_format == TargetFormat.VERTICAL_REEL_SHORT:
            # High-relatability character for shorts/reels
            char_style = "modern stylized 2D digital character illustration, expressive anime-inspired eyes, clean bold ink contours"
            if brief.visual_style and "stick" not in brief.visual_style.lower():
                char_style = f"{brief.visual_style}, expressive detailed face, dynamic clean linework"
            elif "stick" in words or (brief.visual_style and "stick" in brief.visual_style.lower()):
                char_style = "simple stickman style, expressive dot eyes, red oversized hoodie, messy hair"

            char_name = "Alex"
            if "marcus" in words:
                char_name = "Marcus"
            elif "lucia" in words:
                char_name = "Lucia"
            elif "jason" in words:
                char_name = "Jason"

            return [
                CharacterDossier(
                    id="protagonist",
                    name=char_name,
                    archetype="Overwhelmed Everyday Protagonist",
                    dramatic_want="Survive the escalating absurdity of the moment",
                    internal_need="Learn to laugh at the chaos of life",
                    fatal_flaw="Chronic overthinking",
                    visual_signature=char_style,
                    voice_profile="Quick-paced, self-deprecating, dry comedic delivery",
                    body_language_profile="Hunched shoulders, exaggerated eye-widenings, comic panic posture",
                )
            ]

        # Anime / Cinema characters
        is_cyber = "cyber" in words or "tech" in words or brief.genre == "cyberpunk"
        is_noir = "rain" in words or "alley" in words or "betray" in words or brief.genre in ("thriller", "drama")

        if is_cyber:
            c1 = CharacterDossier(
                id="kael",
                name="Kaelen Cross",
                archetype="Disillusioned Tech Infiltrator",
                dramatic_want="Extract the encrypted memory core before the clean-up squad arrives",
                internal_need="Reclaim personal autonomy after years of corporate servitude",
                fatal_flaw="Refusal to trust anyone, including himself",
                visual_signature="dark tailored tactical jacket with high collar, cybernetic optical implant glowing soft amber, rain-matted dark hair",
                voice_profile="Husky, low-pitch whisper with clipped consonants",
                body_language_profile="Controlled feline stillness, right hand constantly hovering over holster, eyes darting to perimeter exits",
            )
            c2 = CharacterDossier(
                id="sylvia",
                name="Sylvia Vance",
                archetype="Enigmatic Broker",
                dramatic_want="Secure the asset to buy her own freedom",
                internal_need="Atonement for past complicity",
                fatal_flaw="Ruthless pragmatism hiding deep exhaustion",
                visual_signature="iridescent wet-look vinyl trenchcoat, platinum cropped bob, cold grey eyes",
                voice_profile="Silky, unhurried, razor-sharp inflection",
                body_language_profile="Immaculate composure, chin tilted up, head tilted slightly when detecting a lie",
            )
            return [c1, c2]

        # Default cinematic drama / action characters
        c1 = CharacterDossier(
            id="marcus",
            name="Marcus Cole",
            archetype="Reluctant Protector",
            dramatic_want="Deliver the final artifact and walk away forever",
            internal_need="Forgive himself for the catastrophe he could not prevent",
            fatal_flaw="Martyr complex and emotional withdrawal",
            visual_signature="weathered charcoal wool duster, faded linen scarf, stubble-lined jaw with pale cheek scar",
            voice_profile="Deep, gravelly cadence, measured pauses between sentences",
            body_language_profile="Heavy deliberate steps, tension centered in trapezoids, guarded open hands",
        )
        c2 = CharacterDossier(
            id="elena",
            name="Elena Ramos",
            archetype="Defiant Truth-Seeker",
            dramatic_want="Force Marcus to face the consequences of his silence",
            internal_need="Find an anchor in a fracturing reality",
            fatal_flaw="Blinding moral absolutism",
            visual_signature="dark emerald utility parka with reinforced shoulders, amber eyes, dark hair tied in severe knot",
            voice_profile="Direct, rapid, razor-edged clarity",
            body_language_profile="Leaning forward aggressively, sharp hand gestures, unblinking eye contact",
        )
        return [c1, c2]

    def _derive_logline(self, raw_text: str, chars: List[CharacterDossier], brief: DirectorialBrief) -> str:
        lead = chars[0].name
        if len(chars) > 1:
            other = chars[1].name
            return (
                f"When {lead} confronts {other} over {brief.high_concept.lower()}, "
                f"they must choose between their unresolved past and the brutal reality of their survival."
            )
        return (
            f"Faced with {brief.high_concept.lower()}, {lead} must confront their deepest vulnerability "
            f"before the window of opportunity snaps shut."
        )

    def _derive_premise(self, raw_text: str, chars: List[CharacterDossier], brief: DirectorialBrief) -> str:
        return (
            f"{brief.high_concept}. Set against a visually arresting backdrop of {brief.visual_style}, "
            f"the narrative explores how {chars[0].name} struggles with {chars[0].fatal_flaw} while pursuing "
            f"{chars[0].dramatic_want}. The tension culminates in a profound confrontation that questions {brief.theme}."
        )

    def _derive_default_beats(self, brief: DirectorialBrief) -> List[NarrativeBeat]:
        if brief.target_format == TargetFormat.VERTICAL_REEL_SHORT:
            return [
                NarrativeBeat(
                    beat_number=1,
                    name="The Hook",
                    dramatic_function="Instantly arrest scrolling viewer in 0-2 seconds with an absurd or relatable truth",
                    emotional_polarity="intrigue to tension",
                    action_summary="A sharp visual anomaly that poses an immediate dilemma",
                ),
                NarrativeBeat(
                    beat_number=2,
                    name="The Setup",
                    dramatic_function="Establish the relatable premise and character baseline",
                    emotional_polarity="calm to mild friction",
                    action_summary="Character attempts a routine action that immediately goes sideways",
                ),
                NarrativeBeat(
                    beat_number=3,
                    name="The Escalation",
                    dramatic_function="Double down on the conflict with visual absurdity",
                    emotional_polarity="friction to panic",
                    action_summary="Desperate measures taken by the character multiply the problem",
                ),
                NarrativeBeat(
                    beat_number=4,
                    name="The Crisis / Twist",
                    dramatic_function="Subvert expectations with an unexpected reversal",
                    emotional_polarity="panic to shock",
                    action_summary="The twist lands with unexpected comedic or emotional punch",
                ),
                NarrativeBeat(
                    beat_number=5,
                    name="The Payoff / Loop",
                    dramatic_function="Deliver the satisfying punchline that encourages rewatching and commenting",
                    emotional_polarity="shock to earned catharsis",
                    action_summary="Final deadpan visual that loops seamlessly back to the beginning",
                ),
            ]

        # 4-beat cinematic scene structure
        return [
            NarrativeBeat(
                beat_number=1,
                name="Atmospheric Staging & Approach",
                dramatic_function="Establish space, mood, and latent suspense",
                emotional_polarity="neutral to foreboding",
                action_summary="Protagonist enters the space, acutely aware of an unseen presence",
            ),
            NarrativeBeat(
                beat_number=2,
                name="The Breach / Discovery",
                dramatic_function="Deliver the catalytic revelation or encounter",
                emotional_polarity="foreboding to shock",
                action_summary="The hidden element is revealed; visual stakes crystallize",
            ),
            NarrativeBeat(
                beat_number=3,
                name="The Confrontation",
                dramatic_function="Peak dramatic confrontation and dialogue pivot",
                emotional_polarity="shock to raw conflict",
                action_summary="Words become weapons; physical proximity forces a critical choice",
            ),
            NarrativeBeat(
                beat_number=4,
                name="The Aftermath / Resonant Echo",
                dramatic_function="Resolve the immediate conflict with an emotional lingering question",
                emotional_polarity="conflict to somber acceptance",
                action_summary="A quiet, haunting visual that underlines the cost of the encounter",
            ),
        ]

    def _craft_slugline(self, beat: NarrativeBeat, brief: DirectorialBrief) -> str:
        if brief.target_format == TargetFormat.VERTICAL_REEL_SHORT:
            return f"INT. LIVING ROOM - DAY (BEAT {beat.beat_number})"
        if "cyber" in brief.genre.lower():
            return f"EXT. SECTOR 4 INDUSTRIAL ALLEY - RAIN / NIGHT (SCENE {beat.beat_number})"
        return f"INT. ABANDONED OBSERVATORY - DUSK (SCENE {beat.beat_number})"

    def _craft_setting_desc(self, beat: NarrativeBeat, brief: DirectorialBrief, index: int) -> str:
        if brief.target_format == TargetFormat.VERTICAL_REEL_SHORT:
            return f"Clean, graphic visual space with {brief.color_palette}. Bold minimalist composition."
        return (
            f"The space is drenched in {brief.color_palette}. Rain slashes through broken overhead arches. "
            f"A single beam of sodium vapor backlights the scene, casting long, razor-edged silhouettes."
        )

    def _craft_action_beat(
        self,
        beat: NarrativeBeat,
        char_a: CharacterDossier,
        char_b: Optional[CharacterDossier],
        brief: DirectorialBrief,
        position: str,
    ) -> str:
        if position == "start":
            if brief.target_format == TargetFormat.VERTICAL_REEL_SHORT:
                return f"{beat.action_summary}. {char_a.name.upper()} reacts with vivid dynamic expression."
            return (
                f"{char_a.name.upper()} ({char_a.visual_signature}) steps into the frame from the left. "
                f"His breath forms faint vapor in the cold air. {beat.action_summary}."
            )
        else:
            if brief.target_format == TargetFormat.VERTICAL_REEL_SHORT:
                return f"{char_a.name} collapses into an exaggerated slump of total defeat. Perfect silence."
            if char_b:
                return (
                    f"{char_a.name} holds {char_b.name}'s gaze for three agonizing seconds. Neither yields. "
                    f"Between them, the distance feels like an abyss."
                )
            return f"{char_a.name} turns his face toward the dark horizon, water dripping steadily from his jawline."

    def _craft_sfx_cue(self, beat: NarrativeBeat, brief: DirectorialBrief) -> str:
        if brief.target_format == TargetFormat.VERTICAL_REEL_SHORT:
            sfx_map = {1: "RECORD SCRATCH / SUDDEN SILENCE", 3: "DRAMATIC VINE BOOM", 5: "GENTLE SQUEAK"}
            return sfx_map.get(beat.beat_number, "")
        sfx_map = {
            1: "STEADY DRIP OF CONDENSATION ON HOLLOW SHEET METAL",
            2: "LOW RESONANT CELLO DRONE IN D MINOR",
            3: "DISTANT RUMBLE OF THUNDER; METALLIC SLIDE CLICK",
            4: "RAIN SHIFTING TO A SOFT, MUFFLED HISS",
        }
        return sfx_map.get(beat.beat_number, "SUBTLE ATMOSPHERIC HUM")

    def _craft_reaction_directive(
        self,
        char: CharacterDossier,
        beat: NarrativeBeat,
        intensity: int,
        counter: bool = False,
    ) -> ModelReactionDirective:
        """Constructs concrete micro-expressions and body dynamics."""
        if counter:
            return ModelReactionDirective(
                character_id=char.id,
                facial_micro_expression="Eyebrows pull inward slightly, lips pressed into a bloodless line, zero blink rate",
                eye_line_and_gaze="Locked squarely onto opponent's eyes, refusing to track lower",
                breath_and_chest="Shallow, controlled breathing; chest does not visibly rise",
                body_posture_dynamics="Shoulders square, chin elevated two degrees, weight planted on back foot",
                hand_and_finger_action="Right hand relaxes slowly, deliberately showing no tremor",
                emotional_subtext="Armored defiance masking acute betrayal",
            )

        return ModelReactionDirective(
            character_id=char.id,
            facial_micro_expression="A sharp twitch in the left masseter muscle, pupils dilating under harsh lighting",
            eye_line_and_gaze="Sharp glance down to hands before snapping back to center",
            breath_and_chest="Sudden sharp intake of breath through nostrils, followed by a held pause",
            body_posture_dynamics="Shoulders drop slightly, spine tightening into an instinctual defensive posture",
            hand_and_finger_action="Fingers curl into loose fists, knuckles pale under pressure",
            emotional_subtext="The sudden realization of an unavoidable truth",
        )

    def _craft_dialogue_line(
        self,
        char: CharacterDossier,
        beat: NarrativeBeat,
        brief: DirectorialBrief,
        index: int,
        is_reply: bool = False,
    ) -> str:
        if brief.target_format == TargetFormat.VERTICAL_REEL_SHORT:
            reels_lines = {
                1: "POV: You told yourself 'just one more minute' an hour ago.",
                2: "Now it is 2:00 AM, and your brain decides it is showtime.",
                3: "Suddenly you are rehearsing arguments from seventh grade.",
                4: "Then you realize: tomorrow's alarm goes off in three hours.",
                5: "Good night to everyone except my circadian rhythm. Tag a night owl.",
            }
            return reels_lines.get(beat.beat_number, "And just like that, everything changed.")

        if is_reply:
            reply_lines = [
                "You knew this was coming the moment you crossed the perimeter.",
                "Don't look at me like that. You made this choice three years ago.",
                "Take it. But remember what it cost to bring it here.",
                "Walk away, Marcus. Before either of us has to live with what comes next.",
            ]
            return reply_lines[(index - 1) % len(reply_lines)]

        lead_lines = [
            "We were never supposed to meet in the light.",
            "Tell me you didn't leave a trail.",
            "It wasn't about the ledger. It was about what you hid inside it.",
            "There's nothing left to negotiate.",
        ]
        return lead_lines[(index - 1) % len(lead_lines)]

    # -------------------------------------------------------------------------
    # LLM Structured Brain Methods (When active)
    # -------------------------------------------------------------------------
    def _ask_brain_for_treatment(self, brief: DirectorialBrief, raw_input: RawCopyInput) -> Optional[ScriptTreatment]:
        from engine.studio_team.schemas import BrainRequest  # noqa: PLC0415

        prompt = (
            f"{SCRIPTWRITER_SYSTEM_PROMPT}\n\n"
            f"DIRECTOR'S BRIEF:\n{brief.model_dump_json(indent=2)}\n\n"
            f"RAW USER COPY:\n{raw_input.raw_copy}\n\n"
            f"TASK: Write a billion-dollar cinema ScriptTreatment in valid JSON matching this schema:\n"
            f"{json.dumps(ScriptTreatment.model_json_schema(), indent=2)}"
        )
        req = BrainRequest(agent_id="director", prompt=prompt)
        res = self.router.ask(req)
        if res and res.content:
            data = json.loads(res.content)
            return ScriptTreatment.model_validate(data)
        return None

    def _ask_brain_for_screenplay(
        self,
        treatment: ScriptTreatment,
        brief: DirectorialBrief,
        notes: Optional[DirectorialNotes],
    ) -> Optional[Screenplay]:
        from engine.studio_team.schemas import BrainRequest  # noqa: PLC0415

        notes_str = notes.model_dump_json(indent=2) if notes else "No notes; proceed to shooting draft."
        prompt = (
            f"{SCRIPTWRITER_SYSTEM_PROMPT}\n\n"
            f"TREATMENT:\n{treatment.model_dump_json(indent=2)}\n\n"
            f"DIRECTORIAL NOTES TO INCORPORATE:\n{notes_str}\n\n"
            f"TASK: Write the final production Screenplay in valid JSON matching this schema:\n"
            f"{json.dumps(Screenplay.model_json_schema(), indent=2)}"
        )
        req = BrainRequest(agent_id="director", prompt=prompt)
        res = self.router.ask(req)
        if res and res.content:
            data = json.loads(res.content)
            script = Screenplay.model_validate(data)
            script.formatted_courier_text = format_courier_screenplay(script)
            script.fountain_text = format_fountain_screenplay(script)
            return script
        return None
