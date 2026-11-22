"""Pipeline Adapters: Connects the Scriptwriter & Director outputs into PanelFlow pipelines.

1. screenplay_to_reel_spec: Converts to 9:16 Shorts/Reels spec dictionary for tools/reels/make_reel.py
2. screenplay_to_original_story: Converts to OriginalStory model for engine/original/film.py and chain.py
3. scene_to_scene_plan: Converts individual scenes for engine/original/scene_plan.py
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

from .models import ProductionPackage, Screenplay, ShotBlueprint, TargetFormat


def screenplay_to_reel_spec(package: ProductionPackage) -> Dict[str, Any]:
    """Converts the screenplay and blueprint into a 9:16 Reel spec dictionary.
    
    Compatible with tools/reels/specs.py and engine/studio_team/shorts/stages.py.
    """
    b = package.directorial_brief
    s = package.screenplay
    shots = package.shot_blueprint

    # Clean slug
    clean_title = re.sub(r"[^a-zA-Z0-9]+", "_", b.title.lower()).strip("_")[:24]
    slug = f"reel_{clean_title or 'cinematic'}"

    # Character description
    char_desc = "a relatable character in clean modern attire"
    if s.characters:
        char_desc = s.characters[0].visual_signature

    # Scenes (ensure 5 scenes for reel compatibility)
    scenes: List[Dict[str, str]] = []
    
    # Pair scenes and shots
    num_items = min(len(s.scenes), len(shots))
    if num_items >= 5:
        # Use first 5
        for i in range(5):
            sc = s.scenes[i]
            sh = shots[i]
            # Find dialogue line
            diag = ""
            for elem in sc.elements:
                if elem.type.value == "dialogue":
                    diag = elem.content
                    break
            scenes.append({
                "img": sh.image_prompt,
                "act": sh.video_motion_prompt,
                "line": diag or f"Beat {i + 1} of the story.",
            })
    else:
        # Pad or sample to 5 scenes
        for i in range(5):
            idx = min(i, max(0, len(shots) - 1))
            sh = shots[idx]
            diag = sh.dialogue_or_voiceover.split(":", 1)[-1].strip() if ":" in sh.dialogue_or_voiceover else sh.dialogue_or_voiceover
            scenes.append({
                "img": sh.image_prompt,
                "act": sh.video_motion_prompt,
                "line": diag or f"Scene {i + 1} unfolds with dramatic intensity.",
            })

    is_warm = "warm" in b.tone_and_mood.lower() or b.genre in ("drama", "romance")
    music_style = "soft warm emotional instrumental" if is_warm else "playful quirky comedic instrumental"
    bpm = 92 if is_warm else 118

    # Hook line (capitalized, punchy)
    hook = b.high_concept.split(".")[0].upper()[:40]

    return {
        "slug": slug,
        "title": b.title[:70],
        "hook": hook,
        "voice": "marcus_male" if "male" in char_desc.lower() else "aria_female",
        "music": music_style,
        "bpm": bpm,
        "palette": b.color_palette[:80],
        "chars": char_desc[:240],
        "tags": f"#shorts #{b.genre} #cinematic #story #animation",
        "scenes": scenes,
    }


def screenplay_to_original_story(package: ProductionPackage) -> Any:
    """Converts the screenplay and blueprint into an OriginalStory instance.
    
    Compatible with engine/original/models.py, engine/original/film.py, and chain.py.
    """
    from engine.original.models import (
        Bible,
        Character,
        Line,
        Location,
        OriginalStory,
        Panel,
        Premise,
        Scene,
    )

    b = package.directorial_brief
    s = package.screenplay
    shots = package.shot_blueprint

    # Bible: Premise
    premise = Premise(
        title=s.title,
        genre=b.genre,
        logline=s.logline,
        tone=b.tone_and_mood,
        setting=b.visual_style,
    )

    # Bible: Characters
    characters = [
        Character(
            id=c.id,
            name=c.name,
            role="protagonist" if idx == 0 else "companion",
            age_group="adult",
            look=c.visual_signature,
            personality=c.voice_profile,
            species="human",
            gender="neutral",
        )
        for idx, c in enumerate(s.characters)
    ]
    if not characters:
        characters = [
            Character(
                id="protagonist",
                name="Protagonist",
                role="protagonist",
                age_group="adult",
                look="dark tailored overcoat, measured posture",
                personality="observant, stoic",
                species="human",
                gender="neutral",
            )
        ]

    # Bible: Locations
    locations = [
        Location(
            id=f"loc_{sc.scene_number}",
            name=sc.slugline,
            look=b.color_palette,
        )
        for sc in s.scenes
    ]
    if not locations:
        locations = [Location(id="loc_1", name="Primary Setting", look=b.color_palette)]

    bible = Bible(
        premise=premise,
        characters=characters,
        locations=locations,
        rules=b.cinematic_rules,
    )

    # Scenes
    scenes_list: List[Scene] = []
    panels_list: List[Panel] = []

    for sc_idx, sc in enumerate(s.scenes, start=1):
        char_ids = [c.id for c in characters]
        scenes_list.append(
            Scene(
                id=f"scene_{sc_idx}",
                location_id=f"loc_{sc_idx}" if sc_idx <= len(locations) else locations[0].id,
                character_ids=char_ids,
                summary=sc.slugline,
                mood=b.tone_and_mood,
                bpm=90,
                key="D minor",
                title=f"Part {sc_idx}",
            )
        )

        # Panel for this scene
        matching_shot = shots[sc_idx - 1] if sc_idx - 1 < len(shots) else shots[-1]
        
        # Dialogue lines
        dialogue_lines: List[Line] = []
        caption_text = ""
        for elem in sc.elements:
            if elem.type.value == "dialogue":
                spk = elem.character_id or characters[0].id
                dialogue_lines.append(Line(speaker_id=spk, text=elem.content))
            elif elem.type.value == "action" and not caption_text:
                caption_text = elem.content

        panels_list.append(
            Panel(
                id=f"panel_{sc_idx}",
                scene_id=f"scene_{sc_idx}",
                shot=matching_shot.framing.value,
                angle=matching_shot.camera_angle.value,
                location_id=f"loc_{sc_idx}" if sc_idx <= len(locations) else locations[0].id,
                character_ids=char_ids,
                action=matching_shot.image_prompt,
                dialogue=dialogue_lines,
                caption=caption_text[:120],
                sfx=matching_shot.sound_effects,
                key_visuals=[matching_shot.subject_blocking],
                motion=matching_shot.video_motion_prompt,
                seconds=matching_shot.duration_seconds,
                atmosphere=b.color_palette,
                camera=matching_shot.camera_movement.value,
            )
        )

    return OriginalStory(
        bible=bible,
        scenes=scenes_list,
        panels=panels_list,
        meta={
            "hook": b.high_concept,
            "theme": b.theme,
            "aspect_ratio": b.aspect_ratio,
        },
    )
