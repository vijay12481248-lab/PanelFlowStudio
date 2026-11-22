"""Screenplay formatters and presentation generation for the Scriptwriter & Director system.

Supports:
  - Hollywood industry-standard Courier text layout (standard margins, centered character cues, parentheticals)
  - Industry-standard Fountain script syntax (.fountain)
  - Executive Pitch Presentation in rich Markdown with aesthetic styling, character cards, and shot blueprints
"""
from __future__ import annotations

import textwrap
from typing import List

from .models import (
    ElementType,
    ProductionPackage,
    Screenplay,
    ScreenplayScene,
    ShotBlueprint,
)


def format_courier_screenplay(script: Screenplay) -> str:
    """Formats the screenplay in traditional Courier 12pt industry layout.
    
    Standard industry margins (approximated for monospaced plain text, 65 col width):
      - Scene Headings: Left margin (col 0), ALL CAPS
      - Action Lines: Left margin (col 0), wrapped at 60 chars
      - Character Name: Indented 24 spaces, ALL CAPS
      - Parenthetical: Indented 18 spaces, wrapped at 32 chars
      - Dialogue: Indented 12 spaces, wrapped at 38 chars
      - Transitions: Indented 48 spaces, ALL CAPS
    """
    lines: List[str] = []

    # Title Page
    lines.append("")
    lines.append("")
    lines.append(f"{script.title.upper()}".center(65))
    lines.append("")
    lines.append("Written by".center(65))
    lines.append(f"{script.author}".center(65))
    lines.append("")
    lines.append("Based on".center(65))
    lines.append(f"{script.based_on}".center(65))
    lines.append("")
    lines.append(f"{script.draft_version} - {script.date}".center(65))
    lines.append("=" * 65)
    lines.append("")
    lines.append(f"LOGLINE: {script.logline}")
    lines.append(f"THEME:   {script.theme}")
    lines.append("")
    lines.append("CHARACTERS:")
    for char in script.characters:
        lines.append(f"  * {char.name.upper()} ({char.archetype})")
        lines.append(f"    Want: {char.dramatic_want} | Need: {char.internal_need}")
        lines.append(f"    Visual: {char.visual_signature}")
    lines.append("")
    lines.append("-" * 65)
    lines.append("")

    # Scenes
    for scene in script.scenes:
        lines.append("")
        lines.append(f"SCENE {scene.scene_number}: {scene.slugline.upper()}")
        lines.append("")

        if scene.setting_description:
            wrapped_setting = textwrap.fill(scene.setting_description, width=60)
            lines.append(wrapped_setting)
            lines.append("")

        for elem in scene.elements:
            if elem.type == ElementType.ACTION:
                wrapped_act = textwrap.fill(elem.content, width=60)
                lines.append(wrapped_act)
                lines.append("")

            elif elem.type == ElementType.DIALOGUE:
                char_name = (elem.character_name or elem.character_id or "VOICE").upper()
                lines.append(" " * 24 + char_name)

                if elem.model_reaction:
                    # Parenthetical with performance reaction
                    react_str = f"({elem.model_reaction.emotional_subtext}; {elem.model_reaction.facial_micro_expression})"
                    wrapped_paren = textwrap.fill(react_str, width=32)
                    for pl in wrapped_paren.splitlines():
                        lines.append(" " * 18 + pl)

                wrapped_diag = textwrap.fill(elem.content, width=38)
                for dl in wrapped_diag.splitlines():
                    lines.append(" " * 12 + dl)
                lines.append("")

            elif elem.type == ElementType.PARENTHETICAL:
                paren_text = elem.content if elem.content.startswith("(") else f"({elem.content})"
                wrapped_paren = textwrap.fill(paren_text, width=32)
                for pl in wrapped_paren.splitlines():
                    lines.append(" " * 18 + pl)

            elif elem.type == ElementType.SOUND_CUE:
                sfx_text = f"SFX: {elem.content.upper()}"
                lines.append(" " * 4 + sfx_text)
                lines.append("")

            elif elem.type == ElementType.TRANSITION:
                lines.append(" " * 48 + elem.content.upper())
                lines.append("")

    lines.append("")
    lines.append("FADE OUT.".center(65))
    lines.append("")
    lines.append("THE END".center(65))
    lines.append("=" * 65)

    if script.revision_log:
        lines.append("")
        lines.append("DIRECTORIAL REVISION LOG:")
        for r in script.revision_log:
            lines.append(f"  [x] {r}")
        lines.append("")

    return "\n".join(lines)


def format_fountain_screenplay(script: Screenplay) -> str:
    """Formats the screenplay into industry-standard Fountain syntax (.fountain).
    
    Compatible with Final Draft, Highland, Slugline, and Studio Binder.
    """
    fountain_lines: List[str] = [
        f"Title: {script.title}",
        f"Credit: Written by",
        f"Author: {script.author}",
        f"Source: {script.based_on}",
        f"Draft date: {script.date}",
        f"Draft: {script.draft_version}",
        "",
        f"=== LOGLINE: {script.logline} ===",
        f"=== THEME: {script.theme} ===",
        "",
    ]

    for scene in script.scenes:
        slug = scene.slugline.strip()
        # Fountain forces slugline detection if it starts with . or standard INT/EXT
        if not any(slug.upper().startswith(prefix) for prefix in ("INT.", "EXT.", "INT/EXT.", "I/E.")):
            slug = f".{slug}"
        fountain_lines.append("")
        fountain_lines.append(slug.upper())
        fountain_lines.append("")

        if scene.setting_description:
            fountain_lines.append(scene.setting_description)
            fountain_lines.append("")

        for elem in scene.elements:
            if elem.type == ElementType.ACTION:
                fountain_lines.append(elem.content)
                fountain_lines.append("")

            elif elem.type == ElementType.DIALOGUE:
                char_name = (elem.character_name or elem.character_id or "VOICE").upper()
                fountain_lines.append(char_name)

                if elem.model_reaction:
                    paren = f"({elem.model_reaction.emotional_subtext}: {elem.model_reaction.facial_micro_expression})"
                    fountain_lines.append(paren)

                fountain_lines.append(elem.content)
                fountain_lines.append("")

            elif elem.type == ElementType.PARENTHETICAL:
                paren = elem.content if elem.content.startswith("(") else f"({elem.content})"
                fountain_lines.append(paren)

            elif elem.type == ElementType.SOUND_CUE:
                fountain_lines.append(f"[[SFX: {elem.content}]]")
                fountain_lines.append("")

            elif elem.type == ElementType.TRANSITION:
                fountain_lines.append(f"> {elem.content.upper()} <")
                fountain_lines.append("")

    fountain_lines.append("")
    fountain_lines.append("> FADE OUT. <")
    return "\n".join(fountain_lines)


def format_executive_presentation(pkg: ProductionPackage) -> str:
    """Generates an executive pitch presentation in rich GitHub Flavored Markdown."""
    b = pkg.directorial_brief
    t = pkg.treatment
    s = pkg.screenplay
    n = pkg.directorial_notes

    md: List[str] = []

    md.append(f"# Executive Pitch Bible & Master Production Package")
    md.append(f"## **{b.title}**")
    md.append(f"> *{b.high_concept}*")
    md.append("")
    md.append(f"**Format:** `{b.target_format.value}` | **Aspect Ratio:** `{b.aspect_ratio}` | **Estimated Runtime:** `{b.target_duration_s:.1f}s` | **Genre:** `{b.genre}`")
    md.append("")

    # Section 1: Executive Brief
    md.append("---")
    md.append("### 1. Directorial Vision & Creative Foundation")
    md.append(f"- **Central Dramatic Question:** {b.dramatic_question}")
    md.append(f"- **Thematic Core:** {b.theme}")
    md.append(f"- **Tone & Atmosphere:** {b.tone_and_mood}")
    md.append(f"- **Visual Aesthetics:** {b.visual_style}")
    md.append(f"- **Color Palette & Lighting Key:** {b.color_palette}")
    md.append("")
    md.append(f"#### Director's Memo to Scriptwriter")
    md.append(f"> {b.directorial_vision_statement}")
    md.append("")

    # Section 2: Character Dossiers
    md.append("---")
    md.append("### 2. Character Dossiers & Casting Profiles")
    for c in t.characters:
        md.append(f"#### {c.name} (`{c.archetype}`)")
        md.append(f"- **Dramatic Want (Objective):** {c.dramatic_want}")
        md.append(f"- **Internal Need (Psychology):** {c.internal_need}")
        md.append(f"- **Fatal Flaw:** {c.fatal_flaw}")
        md.append(f"- **Visual Consistency Signature (AI Model Tag):** `{c.visual_signature}`")
        md.append(f"- **Vocal Profile:** {c.voice_profile}")
        md.append(f"- **Body Language & Micro-Reaction Tell:** {c.body_language_profile}")
        md.append("")

    # Section 3: The Scriptwriter & Director Bilateral Dialogue
    md.append("---")
    md.append("### 3. Bilateral Agent Collaboration Log")
    md.append(f"*(How the Scriptwriter and Director collaborated to polish raw copy into cinema-grade production)*")
    md.append("")
    for turn in pkg.collaboration_transcript.turns:
        sender_badge = turn.sender.upper()
        recipient_badge = turn.recipient.upper()
        md.append(f"**Turn {turn.turn_number}: [{sender_badge} -> {recipient_badge}]** — *{turn.stage.upper()}*")
        md.append(f"> {turn.summary}")
        md.append("")

    # Section 4: Directorial Notes & Revisions
    md.append("---")
    md.append("### 4. Directorial Critique & Approved Revisions")
    md.append(f"**Verdict:** `{n.overall_verdict}`")
    md.append(f"- **Pacing Assessment:** {n.pacing_critique}")
    md.append(f"- **Show, Don't Tell Audit:** {n.visual_storytelling_critique}")
    md.append(f"- **Model Performance Demands:** {n.model_performance_critique}")
    if n.actionable_revision_requests:
        md.append("#### Directorial Revision Mandate:")
        for req in n.actionable_revision_requests:
            md.append(f"1. {req}")
    if s.revision_log:
        md.append("#### Scriptwriter's Executed Revisions:")
        for rev in s.revision_log:
            md.append(f"- [x] {rev}")
    md.append("")

    # Section 5: The Screenplay
    md.append("---")
    md.append("### 5. Production Screenplay (Shooting Draft)")
    md.append("```screenplay")
    md.append(s.formatted_courier_text or format_courier_screenplay(s))
    md.append("```")
    md.append("")

    # Section 6: Director's Shot Blueprint
    md.append("---")
    md.append("### 6. Director's Technical Shot Breakdown & AI Model Performance")
    md.append("| Shot | Framing | Angle | Camera Move | Lens | Lighting & Atmosphere | Blocking | Model Performance / Micro-Reaction | AI Image Prompt | AI Video Motion |")
    md.append("|---|---|---|---|---|---|---|---|---|---|")
    for shot in pkg.shot_blueprint:
        rx = shot.actor_model_reaction
        rx_summary = f"**Face:** {rx.facial_micro_expression}<br>**Breath:** {rx.breath_and_chest}<br>**Body:** {rx.body_posture_dynamics}<br>**Subtext:** *{rx.emotional_subtext}*"
        img_p = shot.image_prompt.replace("|", "/")
        vid_p = shot.video_motion_prompt.replace("|", "/")
        md.append(
            f"| `{shot.shot_id}` | `{shot.framing.value}` | `{shot.camera_angle.value}` | `{shot.camera_movement.value}` | `{shot.lens_choice}` | {shot.lighting_and_atmosphere} | {shot.subject_blocking} | {rx_summary} | `{img_p}` | `{vid_p}` |"
        )
    md.append("")

    md.append("---")
    md.append("*Generated by PanelFlow Studio Autonomous Scriptwriter & Director System.*")

    return "\n".join(md)
