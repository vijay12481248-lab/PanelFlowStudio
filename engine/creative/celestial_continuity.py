"""Celestial Astral Monarch Continuity and Cinematic Directing Engine.
Universe: Celestial Shattered Spire / Aetheria Sky Realm.

Enforces:
1. Environmental Landmark Locking (Aetheria Floating Crystalline Spire)
2. Character Profiles & Faction Armor Locking (Ren, Arch-Inquisitor Vane, Solar Inquisitors, Lyra, Sol-Nyx)
3. 180-degree Cinematographic Axis and Camera Choreography
4. Emotional Voiceover Cadence & Exact Time Matching (Edge-TTS)
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging
from pathlib import Path
import subprocess
from typing import Any, Dict, List, Optional

import edge_tts

from engine.creative.continuity import (
    EnvironmentalLandmarks,
    CharacterVisualProfile,
    CinematicShotSpec,
)
from engine.creative.emotion_guider import SomaticEmotionGuiderAgent

logger = logging.getLogger("panelflow.creative.celestial_continuity")

ANCHORS_CHAR_DIR = Path("output/series_3000/character_anchors")
ANCHORS_ENV_DIR = Path("output/series_3000/environment_anchors")
ANCHORS_CHAR_DIR.mkdir(parents=True, exist_ok=True)
ANCHORS_ENV_DIR.mkdir(parents=True, exist_ok=True)


class CelestialSceneContinuityDirector:
    """Master director enforcing environmental, character, and cinematographic continuity for the Celestial Spire universe."""

    def __init__(self):
        # 1. Locked Environment: Celestial Shattered Spire of Aetheria
        self.active_environment = EnvironmentalLandmarks(
            location_name="Celestial Shattered Spire of Aetheria",
            geology="towering vertical floating crystalline monoliths and colossal petrified celestial dragon ribcage suspended above a golden sea of clouds",
            crystal_features="glowing azure and amethyst runic crystal veins pulsing through ancient white marble and floating obsidian stone ledges",
            ground_surface="ancient cracked celestial marble terraces and rain-slick floating obsidian ruins with puddles reflecting starlight",
            sky_and_weather="turbulent storm twilight with a cosmic violet solar eclipse, radiant golden sunbeams piercing heavy storm clouds, swirling starlight mist",
            lighting_sources="luminescent cyan rune braziers on stone spires, volumetric golden ray shafts, ethereal starlight reflections",
        )
        self.env_anchor = ANCHORS_ENV_DIR / "celestial_spire_anchor.png"
        self.emotion_guider = SomaticEmotionGuiderAgent()

        # 2. Locked Character Profiles
        self.entities: Dict[str, CharacterVisualProfile] = {
            "ren_astral": CharacterVisualProfile(
                id="ren_astral",
                name="Ren",
                role="protagonist",
                visual_tags=(
                    "handsome young anime mage, raven-black hair with silver-frosted streaks, "
                    "piercing glowing cyan-gold starlight eyes, jagged rune scar across right temple, "
                    "calm resolute expression, wearing a torn dark sapphire-and-black scholar-mage tunic "
                    "with silver runic embroidery, celestial starlight aura faintly swirling around his hands"
                ),
                negative_tags="blurry, low quality, distorted limbs, bad anatomy, modern clothes, smiling, weak, goofy",
                anchor_image_path=ANCHORS_CHAR_DIR / "ren_astral_anchor.png",
                default_screen_side="left",
            ),
            "arch_inquisitor_vane": CharacterVisualProfile(
                id="arch_inquisitor_vane",
                name="Arch-Inquisitor Vane",
                role="supreme_antagonist",
                visual_tags=(
                    "towering ruthless anime inquisitor lord, cruel aristocratic face with sharp features, "
                    "long golden-blonde hair tied in an ornate warrior crown, wearing gleaming ornate white-and-gold "
                    "filigree plate armor with dragon pauldrons and a flowing torn crimson velvet cape, "
                    "wielding a massive seven-foot twin-bladed sun-halberd crackling with golden solar flames"
                ),
                negative_tags="friendly, soft face, ragged clothes, dark armor, weak, modern",
                anchor_image_path=ANCHORS_CHAR_DIR / "inquisitor_vane_anchor.png",
                default_screen_side="right",
            ),
            "solar_inquisitor": CharacterVisualProfile(
                id="solar_inquisitor",
                name="Solar Inquisitor",
                role="faction_squad",
                visual_tags=(
                    "elite imperial knights clad in uniform gleaming radiant white-and-gold plate armor, "
                    "ornate winged enclosed barbute helmets with single glowing golden horizontal visor slit, "
                    "spiked golden pauldrons, wielding matching glowing celestial halberds and tower shields"
                ),
                negative_tags="bare face, ragged clothes, peasant, dark armor, modern",
                anchor_image_path=ANCHORS_CHAR_DIR / "solar_inquisitor_anchor.png",
                default_screen_side="right",
            ),
            "lyra_scout": CharacterVisualProfile(
                id="lyra_scout",
                name="Lyra",
                role="companion",
                visual_tags=(
                    "fierce young female anime scout, vivid emerald-green eyes, long copper-red hair in side battle-braids, "
                    "determined expression, wearing fitted weathered leather-and-bronze scout armor with dark forest-green cloak, "
                    "holding a glowing crystal-tipped recurrence bow"
                ),
                negative_tags="modern clothes, armor plate, heavy armor, blonde",
                anchor_image_path=ANCHORS_CHAR_DIR / "lyra_scout_anchor.png",
                default_screen_side="left",
            ),
            "sol_nyx_dragon": CharacterVisualProfile(
                id="sol_nyx_dragon",
                name="Sol-Nyx",
                role="celestial_beast",
                visual_tags=(
                    "colossal ancient cosmic eclipse dragon, sleek serpentine body covered in iridescent obsidian scales "
                    "and glowing cyan starlight constellations, colossal feathered dragon wings spanning the stormy sky, "
                    "glowing starlight horns and piercing violet solar eyes, roaring with primordial starlight energy"
                ),
                negative_tags="western cartoon dragon, small, fat, silly, low quality",
                anchor_image_path=ANCHORS_CHAR_DIR / "sol_nyx_anchor.png",
                default_screen_side="center",
            ),
        }

    def compile_shot_prompt(self, shot: CinematicShotSpec) -> tuple[str, str, Optional[List[Path]]]:
        """Compiles an ArtEngine prompt preserving environmental landmarks, character profile, and camera optics."""
        env_tokens = self.active_environment.compile_background_tokens()
        subject_id = shot.subject_entity.lower()

        # Case A: Environmental Establishing Shot (No Characters)
        if subject_id == "environment":
            prompt = (
                f"Masterpiece cinematic anime key visual landscape, {shot.shot_type}, "
                f"{shot.subject_action}. {env_tokens}. "
                f"Atmospheric depth, volumetric golden god rays, dynamic clouds, 8k wallpaper, ufotable anime style."
            )
            neg_prompt = "people, human, face, hands, body, character, crowd, modern structures, blurry, low quality"
            ref_images = [self.env_anchor] if self.env_anchor.exists() else None
            return prompt, neg_prompt, ref_images

        # Case B: Prop / Altar Macro Insert
        if subject_id == "prop":
            prompt = (
                f"Masterpiece cinematic anime macro insert, {shot.shot_type}, {shot.subject_action}, "
                f"resting on the rain-slick crystalline marble terrace with glowing azure rune reflections. "
                f"Dramatic chiaroscuro, volumetric starlight, hyper-detailed textures, 8k key visual."
            )
            neg_prompt = "full body, face, character, people, blurry, low quality, cartoon"
            return prompt, neg_prompt, None

        # Case C: Dynamic Action Clash (Both Striker and Opponent in Frame)
        if subject_id == "action_clash" or (shot.opponent_entity and shot.opponent_entity.lower() != "none"):
            opponent_id = (shot.opponent_entity or "arch_inquisitor_vane").lower()
            opponent = self.entities.get(opponent_id, self.entities["arch_inquisitor_vane"])
            protag = self.entities["ren_astral"]
            opponent_weapon = f", wielding {shot.weapon_in_hand}" if shot.weapon_in_hand else ""
            opponent_reaction = (
                f", staggering in fierce shock: {shot.damage_state}, teeth gritted, armor smoking"
                if shot.damage_state else ""
            )

            prompt = (
                f"Masterpiece cinematic anime dynamic combat action, {shot.shot_type}. "
                f"On SCREEN-LEFT: Protagonist Ren [CHARACTER: {protag.name}: {protag.visual_tags}], "
                f"striking with fierce martial determination, {shot.subject_action}. "
                f"On SCREEN-RIGHT: {opponent.name} [CHARACTER: {opponent.name}: {opponent.visual_tags}{opponent_weapon}{opponent_reaction}]. "
                f"Background: {env_tokens}. "
                f"Volumetric starlight sparks, concussive golden and cyan air shockwaves, high contrast lighting, masterpiece anime keyframe, 8k."
            )
            extra_neg = f", {shot.forbidden_props}" if shot.forbidden_props else ""
            base_neg = f"blurry, low quality, distorted anatomy, modern clothes{extra_neg}"

            prompt, neg_prompt = self.emotion_guider.guide_prompt(
                base_prompt=prompt,
                base_negative_prompt=base_neg,
                emotion_tone=shot.emotion_tone,
                is_victim_receiving_strike=False,
                is_striker_attacking=True,
            )
            ref_images = []
            if protag.anchor_image_path and protag.anchor_image_path.exists():
                ref_images.append(protag.anchor_image_path)
            if opponent.anchor_image_path and opponent.anchor_image_path.exists():
                ref_images.append(opponent.anchor_image_path)
            return prompt, neg_prompt, ref_images or None

        # Case D: Single Character-Focused Shots
        entity = self.entities.get(subject_id)
        if entity:
            facing_dir = "facing screen-right" if entity.default_screen_side == "left" else "facing screen-left"
            if entity.default_screen_side == "center":
                facing_dir = "facing forward toward camera"
            weapon_clause = f", wielding {shot.weapon_in_hand}" if shot.weapon_in_hand else ""
            damage_clause = f", physical state: {shot.damage_state}" if shot.damage_state else ""

            prompt = (
                f"Cinematic anime illustration, {shot.shot_type}, dramatic composition. "
                f"[CHARACTER: {entity.name}: {entity.visual_tags}{weapon_clause}{damage_clause}]. "
                f"{shot.subject_action}, positioned {entity.default_screen_side} of frame, {facing_dir}. "
                f"Background: {env_tokens}. "
                f"High-contrast anime cel-shading, volumetric starlight haze, glowing ethereal eyes, ufotable anime style, masterpiece, 8k."
            )
            extra_neg = f", {shot.forbidden_props}" if shot.forbidden_props else ""
            if shot.damage_state:
                extra_neg += ", clean undamaged armor, pristine cloth"
            neg_prompt = f"{entity.negative_tags}, blurry, distorted limbs, bad anatomy{extra_neg}"

            is_victim = bool(shot.damage_state and any(k in shot.damage_state.lower() for k in ["battered", "bleeding", "cracked", "pain", "shock", "blood"]))
            is_striker = bool(any(k in shot.emotion_tone.lower() for k in ["strike", "wrath", "battle", "clash"]))
            prompt, neg_prompt = self.emotion_guider.guide_prompt(
                base_prompt=prompt,
                base_negative_prompt=neg_prompt,
                emotion_tone=shot.emotion_tone,
                is_victim_receiving_strike=is_victim,
                is_striker_attacking=is_striker,
            )
            ref_images = [entity.anchor_image_path] if entity.anchor_image_path and entity.anchor_image_path.exists() else None
            return prompt, neg_prompt, ref_images

        # Default fallback
        prompt = f"Cinematic anime illustration, {shot.shot_type}, {shot.subject_action}. Background: {env_tokens}. 8k."
        neg_prompt = "blurry, low quality, bad anatomy"
        return prompt, neg_prompt, None

    async def synthesize_continuous_storyteller_audio(
        self,
        shots: List[CinematicShotSpec],
        output_dir: Path,
    ) -> List[tuple[Path, float]]:
        """Synthesizes individual speech segments with dynamic emotional cadence and measures exact durations."""
        output_dir.mkdir(parents=True, exist_ok=True)
        results: List[tuple[Path, float]] = []

        for shot in shots:
            audio_path = output_dir / f"audio_{shot.shot_index:03d}.mp3"
            if not audio_path.exists():
                comm = edge_tts.Communicate(
                    text=shot.narration_line,
                    voice="en-US-ChristopherNeural",
                    rate=shot.tts_rate,
                    pitch=shot.tts_pitch,
                )
                await comm.save(str(audio_path))

            dur = self._get_audio_duration(audio_path)
            results.append((audio_path, dur))

        return results

    def _get_audio_duration(self, audio_path: Path) -> float:
        """Measures exact audio stream duration in seconds using ffprobe."""
        cmd = [
            "ffprobe", "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            str(audio_path),
        ]
        try:
            res = subprocess.run(cmd, capture_output=True, text=True, check=True)
            return float(res.stdout.strip())
        except Exception:
            return 5.0
