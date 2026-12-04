"""Frontier Web AI integration for Script Director and Screenplay Generation.

Leverages free browser sessions (ChatGPT, Google Gemini, Meta AI) via the
Universal Web AI Bridge without token fees or local GPU VRAM consumption.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any, Dict, List, Optional

from engine.api.routers.browser_bridge import (
    ExecuteTextRequest,
    execute_automated_text_generation,
    state_manager,
)
from engine.script_director.models import (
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
from engine.studio_team.json_extract import extract_json, strip_think

log = logging.getLogger("panelflow.script_director.frontier")


def execute_frontier_text_sync(
    prompt: str,
    provider: str = "auto",
    system_persona: str = "Academy Award-Winning Screenwriter",
    timeout_sec: float = 90.0,
) -> Optional[str]:
    """Synchronously triggers and polls an automated browser text generation command."""
    target_prov = (provider or "auto").lower().strip()
    if target_prov in ("gpt-4o", "chatgpt-4o", "openai", "gpt4"):
        target_prov = "chatgpt"
    elif target_prov in ("gemini-pro", "gemini-2.0", "google"):
        target_prov = "gemini"
    elif target_prov in ("llama", "meta"):
        target_prov = "meta_ai"

    req = ExecuteTextRequest(
        provider_id=target_prov,
        prompt=prompt,
        system_persona=system_persona,
        project_id="script_director",
    )

    res = execute_automated_text_generation(req)
    cmd_id = res.get("command_id")
    if not cmd_id:
        log.warning("Frontier text query failed to register command")
        return None

    started = time.monotonic()
    ext_active = (time.time() - state_manager.extension_active_timestamp) < 20.0
    effective_timeout = timeout_sec if ext_active else min(timeout_sec, 6.0)
    deadline = started + effective_timeout

    while time.monotonic() < deadline:
        cmd = state_manager.command_history.get(cmd_id)
        if cmd:
            status = cmd.get("status")
            if status == "COMPLETED":
                raw_text = (
                    cmd.get("markdown")
                    or cmd.get("text")
                    or (cmd.get("payload") or {}).get("raw_text")
                    or (cmd.get("payload") or {}).get("markdown")
                    or ""
                )
                clean = strip_think(raw_text).strip()
                if clean:
                    return clean
            elif status == "FAILED":
                log.warning("Frontier command %s failed: %s", cmd_id, cmd.get("error"))
                return None
            elif status == "QUEUED" and not ext_active and (time.monotonic() - started) > 5.0:
                log.info("No active extension claimed command %s within 5s; falling back to synthesizer", cmd_id)
                break
        time.sleep(0.4)

    log.warning("Frontier command %s timed out after %.1fs", cmd_id, timeout_sec)
    return None


def generate_frontier_treatment(
    brief: DirectorialBrief,
    raw_input: RawCopyInput,
    provider: str = "auto",
) -> Optional[ScriptTreatment]:
    """Generates a high-concept Hollywood treatment using frontier web AI."""
    schema_hint = {
        "title": "Short Punchy Title",
        "logline": "Single sentence high-concept hook",
        "high_concept_pitch": "2-3 paragraphs describing premise and stakes",
        "theme": brief.theme,
        "characters": [
            {
                "id": "char_1",
                "name": "Character Name",
                "role": "protagonist",
                "visual_signature": "Key visual costume or physical feature",
                "want": "Conscious goal",
                "need": "Unconscious inner transformation",
                "fatal_flaw": "Vulnerability or flaw",
            }
        ],
        "narrative_beats": [
            {
                "beat_number": 1,
                "name": "The Hook",
                "action_summary": "Visceral opening action",
                "emotional_charge": 8,
            }
        ],
    }

    prompt = (
        f"You are an Academy Award-winning Hollywood screenwriter developing a project for a major studio.\n\n"
        f"DIRECTOR'S BRIEF:\n"
        f"- Title: {brief.title}\n"
        f"- Target Format: {brief.target_format.value}\n"
        f"- Genre: {brief.genre}\n"
        f"- Theme: {brief.theme}\n"
        f"- Color Palette & Mood: {brief.color_palette}\n\n"
        f"RAW USER STORY / CONCEPT:\n"
        f"{raw_input.raw_copy}\n\n"
        f"TASK:\n"
        f"Create a high-concept Script Treatment. Return your response as a valid JSON object matching this schema:\n"
        f"{json.dumps(schema_hint, indent=2)}\n"
        f"IMPORTANT: Output ONLY the valid JSON object inside a ```json code block."
    )

    log.info("Requesting frontier treatment via provider: %s", provider)
    text = execute_frontier_text_sync(prompt, provider=provider, system_persona="Screenplay Architect")
    if not text:
        return None

    data = extract_json(text)
    if not data or not isinstance(data, dict):
        log.warning("Failed to extract JSON from frontier treatment response: %r", text[:100])
        return None

    try:
        # Build validated ScriptTreatment
        chars = [
            CharacterDossier(
                id=c.get("id", f"char_{i+1}"),
                name=c.get("name", f"Character {i+1}"),
                archetype=c.get("archetype") or c.get("role", "Protagonist"),
                dramatic_want=c.get("dramatic_want") or c.get("want", "Survival"),
                internal_need=c.get("internal_need") or c.get("need", "Truth"),
                fatal_flaw=c.get("fatal_flaw", "Pride"),
                visual_signature=c.get("visual_signature", "Cinematic attire"),
                voice_profile=c.get("voice_profile", "Measured, resolute cadence"),
                body_language_profile=c.get("body_language_profile", "Tense, alert posture"),
            )
            for i, c in enumerate(data.get("characters", []))
        ] or [
            CharacterDossier(
                id="char_1",
                name="Protagonist",
                archetype="Reluctant Hero",
                dramatic_want="Resolution",
                internal_need="Understanding",
                fatal_flaw="Hesitation",
                visual_signature="Cinematic attire",
                voice_profile="Resolute, grounded tone",
                body_language_profile="Controlled, guarded movement",
            )
        ]

        beats = [
            NarrativeBeat(
                beat_number=b.get("beat_number", i + 1),
                name=b.get("name", f"Beat {i+1}"),
                dramatic_function=b.get("dramatic_function", "Escalate stakes"),
                emotional_polarity=b.get("emotional_polarity", "+ to -"),
                action_summary=b.get("action_summary", "Crucial story development occurs."),
            )
            for i, b in enumerate(data.get("narrative_beats", []))
        ] or [
            NarrativeBeat(
                beat_number=1,
                name="Inciting Incident",
                dramatic_function="Disrupt status quo",
                emotional_polarity="neutral to high tension",
                action_summary="Story begins.",
            )
        ]

        return ScriptTreatment(
            title=data.get("title", brief.title or "Cinematic Narrative"),
            logline=data.get("logline", "A gripping cinematic story."),
            dramatic_premise=data.get("dramatic_premise") or data.get("high_concept_pitch") or raw_input.raw_copy,
            theme_statement=data.get("theme_statement") or data.get("theme") or brief.theme,
            characters=chars,
            beat_outlines=beats,
            setting_details=data.get("setting_details", "Sensory, atmospheric staging."),
            writers_artistic_statement=data.get("writers_artistic_statement", "Focus on emotional subtext and micro-expressions."),
        )
    except Exception as exc:
        log.warning("Error validating frontier treatment data: %s", exc)
        return None


def generate_frontier_screenplay(
    treatment: ScriptTreatment,
    brief: DirectorialBrief,
    notes: Optional[DirectorialNotes] = None,
    provider: str = "auto",
) -> Optional[Screenplay]:
    """Generates a complete production draft screenplay using frontier web AI."""
    notes_context = ""
    if notes:
        notes_context = (
            f"DIRECTOR'S CRITIQUE NOTES TO INCORPORATE:\n"
            f"- Director's Assessment: {getattr(notes, 'overall_verdict', 'approved_with_notes')}\n"
            f"- Mandatory Revisions: {', '.join(getattr(notes, 'actionable_revision_requests', []))}\n\n"
        )

    prompt = (
        f"You are writing the official production shooting draft screenplay for '{treatment.title}'.\n\n"
        f"TREATMENT:\n"
        f"- Logline: {treatment.logline}\n"
        f"- Premise: {treatment.dramatic_premise}\n"
        f"- Characters: {', '.join(c.name for c in treatment.characters)}\n\n"
        f"{notes_context}"
        f"TARGET FORMAT: {brief.target_format.value} ({brief.target_duration_s} seconds)\n"
        f"GENRE: {brief.genre}\n\n"
        f"TASK:\n"
        f"Write a 3 to 5 scene shooting screenplay. For generative AI video and cinematography, each scene MUST include:\n"
        f"1. Slugline (e.g. EXT. RAIN SOAKED ALLEY - NIGHT)\n"
        f"2. Setting visual description\n"
        f"3. Action beat describing physical choreography ('Show, Don't Tell')\n"
        f"4. Realistic actor micro-expressions (pupils, breath cadence, throat swallow, hand tremor)\n"
        f"5. Dialogue line with character name\n\n"
        f"Return as a valid JSON object matching:\n"
        f"{{\n"
        f'  "title": "{treatment.title}",\n'
        f'  "scenes": [\n'
        f"    {{\n"
        f'      "scene_number": 1,\n'
        f'      "slugline": "INT. ARCHIVE ROOM - NIGHT",\n'
        f'      "setting": "Visual environment details",\n'
        f'      "action": "Physical action",\n'
        f'      "character": "{treatment.characters[0].name}",\n'
        f'      "dialogue": "Spoken line of dialogue",\n'
        f'      "micro_expression": "Pupils dilated, sharp intake of breath",\n'
        f'      "sfx": "Low metallic hum"\n'
        f"    }}\n"
        f"  ]\n"
        f"}}\n"
        f"IMPORTANT: Output ONLY the valid JSON object inside a ```json code block."
    )

    log.info("Requesting frontier screenplay via provider: %s", provider)
    text = execute_frontier_text_sync(prompt, provider=provider, system_persona="Master Hollywood Screenwriter")
    if not text:
        return None

    data = extract_json(text)
    if not data or not isinstance(data, dict):
        log.warning("Failed to extract JSON from frontier screenplay response: %r", text[:100])
        return None

    try:
        scenes: List[ScreenplayScene] = []
        raw_scenes = data.get("scenes", [])
        if not raw_scenes:
            return None

        char_map = {c.name.lower(): c for c in treatment.characters}
        default_char = treatment.characters[0]

        for i, sc in enumerate(raw_scenes):
            sc_num = sc.get("scene_number", i + 1)
            slugline = sc.get("slugline", f"SCENE {sc_num}")
            setting_desc = sc.get("setting", "Cinematic environment")
            action_desc = sc.get("action", "Character moves into frame.")
            char_name = sc.get("character", default_char.name)
            dialogue_text = sc.get("dialogue", "...")
            micro_expr = sc.get("micro_expression", "Steady gaze, controlled breathing.")
            sfx_desc = sc.get("sfx", "Atmospheric tone")

            matched_char = char_map.get(char_name.lower(), default_char)

            reaction = ModelReactionDirective(
                character_id=matched_char.id,
                facial_micro_expression=micro_expr,
                eye_line_and_gaze="Focused directly into scene action",
                breath_and_chest="Subtle rhythmic chest rise",
                body_posture_dynamics="Tense, deliberate posture",
                hand_and_finger_action="Grip firm and motionless",
                emotional_subtext="High-stakes focus",
            )

            elements: List[SceneElement] = [
                SceneElement(
                    type=ElementType.ACTION,
                    content=action_desc,
                    estimated_duration_s=2.5,
                ),
                SceneElement(
                    type=ElementType.DIALOGUE,
                    character_id=matched_char.id,
                    character_name=matched_char.name,
                    content=dialogue_text,
                    model_reaction=reaction,
                    subtext=reaction.emotional_subtext,
                    estimated_duration_s=3.0,
                ),
            ]
            if sfx_desc:
                elements.append(
                    SceneElement(
                        type=ElementType.SOUND_CUE,
                        content=sfx_desc,
                    )
                )

            trans = "CUT TO:" if i < len(raw_scenes) - 1 else "FADE OUT."
            elements.append(
                SceneElement(
                    type=ElementType.TRANSITION,
                    content=trans,
                    estimated_duration_s=0.2,
                )
            )

            scene_obj = ScreenplayScene(
                scene_number=sc_num,
                slugline=slugline,
                location_id=f"loc_{sc_num}",
                setting_description=setting_desc,
                elements=elements,
                dramatic_intensity=min(10, 5 + i),
            )
            scenes.append(scene_obj)

        log.info("Successfully constructed frontier screenplay with %d scenes", len(scenes))
        from engine.script_director.presentation import format_courier_screenplay, format_fountain_screenplay
        script = Screenplay(
            title=data.get("title", treatment.title),
            author="PanelFlow Frontier Scriptwriter Agent",
            based_on=f"Original concept & Director's Brief ({brief.brief_id})",
            draft_version="Frontier AI Shooting Draft",
            logline=treatment.logline,
            theme=treatment.theme_statement,
            characters=treatment.characters,
            scenes=scenes,
        )
        script.formatted_courier_text = format_courier_screenplay(script)
        script.fountain_text = format_fountain_screenplay(script)
        return script
    except Exception as exc:
        log.exception("Error parsing frontier screenplay data: %s", exc)
        return None
