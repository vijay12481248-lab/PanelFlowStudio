"""Production script for Series 3000: 5-Minute Master Anime YouTube Episode.
Title: "Betrayed Astral Mage Awakens The Forbidden Eclipse Dragon In The Celestial Shattered Spire"
Universe: Celestial Shattered Spire / Aetheria Sky Realm.
Total Shots: 24.
Target Duration: ~310 seconds (5+ minutes).
"""
import asyncio
import os
from pathlib import Path
import subprocess
import sys
import time
from typing import List

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from engine.comfyui.art import ArtEngine
from engine.creative.continuity import CinematicShotSpec
from engine.creative.celestial_continuity import (
    CelestialSceneContinuityDirector,
    ANCHORS_CHAR_DIR,
    ANCHORS_ENV_DIR,
)

OUTPUT_DIR = Path("output/series_3000/episode_0001_astral_monarch")
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

SHOT_SEQUENCE: List[CinematicShotSpec] = [
    CinematicShotSpec(
        shot_index=1,
        scene_name="Celestial Shattered Spire",
        shot_type="Extreme Wide Shot (EWS) Sky Realm Master",
        screen_axis="Panoramic landscape looking across floating crystalline monoliths and golden cloud sea",
        subject_entity="environment",
        subject_action="wide panoramic view of ancient floating crystalline spires, crumbling marble bridges, colossal petrified dragon skeleton coiling through floating ruins under a violet solar eclipse",
        camera_movement="scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160,zoompan=z='min(zoom+0.0006,1.14)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=3840x2160:fps=30,scale=1920:1080:flags=bicubic",
        narration_line="Suspended ten thousand feet above the mortal world, the Celestial Shattered Spire of Aetheria drifted in eternal silence, its crystalline bridges slowly crumbling into the vast sea of golden clouds.",
        emotion_tone="mystery",
        tts_rate="-7%",
        tts_pitch="-3Hz",
    ),
    CinematicShotSpec(
        shot_index=2,
        scene_name="Celestial Shattered Spire",
        shot_type="Macro Insert Detail",
        screen_axis="Ground level macro looking down at shattered altar",
        subject_entity="prop",
        subject_action="macro close-up of heavy shattered celestial binding collars and broken runic iron cuffs lying discarded on rain-slick glowing azure crystal marble",
        camera_movement="scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160,zoompan=z='1.10':d={frames}:x='iw/2-(iw/zoom/2)':y='if(lte(on,1),0,y+0.5)':s=3840x2160:fps=30,scale=1920:1080:flags=bicubic",
        narration_line="Upon the ancestral terrace lay the shattered remnants of the forbidden seal, heavy runic iron pulverized by sheer gravitational pressure.",
        emotion_tone="tension",
        tts_rate="-5%",
        tts_pitch="-2Hz",
    ),
    CinematicShotSpec(
        shot_index=3,
        scene_name="Celestial Shattered Spire",
        shot_type="Full Shot (FS)",
        screen_axis="Protagonist on screen-left, looking across floating sky precipice",
        subject_entity="ren_astral",
        subject_action="standing alone at the edge of the floating sky precipice, wind whipping his torn sapphire scholar tunic against the howling mountain gale",
        camera_movement="scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160,zoompan=z='1.08':d={frames}:x='if(lte(on,1),ih*0.1,x-0.4)':y='ih/2-(ih/zoom/2)':s=3840x2160:fps=30,scale=1920:1080:flags=bicubic",
        narration_line="Ren stood alone at the edge of the sky abyss, stripped of his royal birthright and cast out as an exile by the corrupt High Tribunal.",
        emotion_tone="tension",
        tts_rate="-6%",
        tts_pitch="-2Hz",
    ),
    CinematicShotSpec(
        shot_index=4,
        scene_name="Celestial Shattered Spire",
        shot_type="Medium Close-Up (MCU)",
        screen_axis="Protagonist facing three-quarters screen-right",
        subject_entity="ren_astral",
        subject_action="intense close-up on his face, glowing cyan-gold starlight eyes burning with inner resolve, jagged scar over right brow, wet black hair with silver streaks, hands lowered out of frame",
        forbidden_props="holding weapons, smiling, chained hands, fists raised",
        camera_movement="scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160,zoompan=z='min(zoom+0.0008,1.15)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=3840x2160:fps=30,scale=1920:1080:flags=bicubic",
        narration_line="Beneath the glowing scar branded across his brow, his starlight eyes burned with an unwavering fire—the dormant seed of the forbidden astral lineage.",
        emotion_tone="tension",
        tts_rate="-6%",
        tts_pitch="-2Hz",
    ),
    CinematicShotSpec(
        shot_index=5,
        scene_name="Celestial Shattered Spire",
        shot_type="Medium Long Shot (MLS)",
        screen_axis="Side character on screen-left, shouting toward Ren",
        subject_entity="lyra_scout",
        subject_action="emerging from the ruined crystal archway holding a glowing recurrence bow, copper braids whipping in the tempest as she shouts a frantic warning",
        camera_movement="scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160,zoompan=z='min(zoom+0.0006,1.12)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=3840x2160:fps=30,scale=1920:1080:flags=bicubic",
        narration_line="'Ren, the sky vanguard has breached the outer perimeter!' cried Lyra, her voice strained against the screaming storm as lightning cracked across the peaks.",
        emotion_tone="confrontation",
        tts_rate="-4%",
        tts_pitch="-1Hz",
    ),
    CinematicShotSpec(
        shot_index=6,
        scene_name="Celestial Shattered Spire",
        shot_type="Extreme Wide Shot (EWS) Vanguard Descent",
        screen_axis="Antagonist squad marching from screen-right across crystalline causeway",
        subject_entity="solar_inquisitor",
        subject_action="squad of fifty imperial solar inquisitors in uniform radiant white-and-gold plate armor and winged helms marching down the floating crystalline causeway with halberds raised",
        camera_movement="scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160,zoompan=z='1.10':d={frames}:x='iw/2-(iw/zoom/2)':y='if(lte(on,1),0,y+0.6)':s=3840x2160:fps=30,scale=1920:1080:flags=bicubic",
        narration_line="From the heavens descended the High Tribunal's vanguard, fifty solar inquisitors in gilded plate armor, their halberds gleaming cold against the violet eclipse.",
        emotion_tone="tension",
        tts_rate="-3%",
        tts_pitch="-1Hz",
    ),
    CinematicShotSpec(
        shot_index=7,
        scene_name="Celestial Shattered Spire",
        shot_type="Medium Close-Up (MCU) Threat",
        screen_axis="Antagonist on screen-right, sneering toward screen-left",
        subject_entity="arch_inquisitor_vane",
        subject_action="close-up of Arch-Inquisitor Vane with a cruel aristocratic sneer on his noble face, unsheathing a colossal seven-foot twin-bladed sun-halberd blazing with fierce golden flames",
        weapon_in_hand="blazing golden sun-halberd",
        camera_movement="scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160,zoompan=z='min(zoom+0.0010,1.16)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=3840x2160:fps=30,scale=1920:1080:flags=bicubic",
        narration_line="'A disgraced prince harboring treason in his veins deserves no tomb,' sneered Arch-Inquisitor Vane, drawing his blazing sun-halberd as solar embers drifted through the mist.",
        emotion_tone="confrontation",
        tts_rate="-2%",
        tts_pitch="+0Hz",
    ),
    CinematicShotSpec(
        shot_index=8,
        scene_name="Celestial Shattered Spire",
        shot_type="Over-The-Shoulder (OTS) Standoff",
        screen_axis="Camera behind Ren on screen-left, looking at Vane on screen-right",
        subject_entity="ren_astral",
        subject_action="framed from behind shoulder facing the armed inquisitor line across the shattered marble terrace, swirling cyan sparks beginning to ignite around his fingers",
        camera_movement="scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160,zoompan=z='min(zoom+0.0006,1.12)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=3840x2160:fps=30,scale=1920:1080:flags=bicubic",
        narration_line="Ren did not retreat an inch; deep within his marrow, the celestial mana pathways awakened, humming like a drawn bowstring.",
        emotion_tone="tension",
        tts_rate="-5%",
        tts_pitch="-1Hz",
    ),
    CinematicShotSpec(
        shot_index=9,
        scene_name="Celestial Shattered Spire",
        shot_type="Dynamic Action Combat Stance (Low-Angle Dutch Tilt)",
        screen_axis="Protagonist low combat stance, ready to strike screen-right",
        subject_entity="ren_astral",
        subject_action="dropping into a low martial arts combat stance on wet white marble, radiant cyan starlight rings spinning rapidly around his forearms",
        camera_movement="scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160,zoompan=z='min(zoom+0.0012,1.20)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=3840x2160:fps=30,scale=1920:1080:flags=bicubic",
        narration_line="Channeling raw kinetic mana, Ren surged across the fractured stone in an explosive burst of blinding azure starlight.",
        emotion_tone="battle_explosive",
        tts_rate="+3%",
        tts_pitch="+1Hz",
    ),
    CinematicShotSpec(
        shot_index=10,
        scene_name="Celestial Shattered Spire",
        shot_type="Dynamic Action Clash (Low-Angle Hero Impact)",
        screen_axis="Ren on screen-left blocking Vane on screen-right",
        subject_entity="action_clash",
        opponent_entity="arch_inquisitor_vane",
        weapon_in_hand="blazing golden sun-halberd",
        subject_action="Ren's bare forearm wreathed in concentrated cyan starlight blocking Vane's descending golden sun-halberd, blinding golden and violet shockwaves blasting outward",
        camera_movement="scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160,zoompan=z='min(zoom+0.0018,1.25)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=3840x2160:fps=30,scale=1920:1080:flags=bicubic",
        narration_line="Steel met bare starlight with an ear-splitting concussion! Golden solar flames roared against Ren's celestial barrier, threatening to vaporize the very air.",
        emotion_tone="battle_explosive",
        tts_rate="+4%",
        tts_pitch="+2Hz",
    ),
    CinematicShotSpec(
        shot_index=11,
        scene_name="Celestial Shattered Spire",
        shot_type="High-Speed Macro Freeze-Frame",
        screen_axis="Center macro focus",
        subject_entity="prop",
        subject_action="macro freeze-frame of the heavy golden sun-halberd blade spiderwebbing with glowing fractures under extreme astral kinetic pressure",
        camera_movement="scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160,zoompan=z='min(zoom+0.0020,1.26)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=3840x2160:fps=30,scale=1920:1080:flags=bicubic",
        narration_line="Under the crushing density of ancient astral gravity, the sacred gold-forged halberd began to fracture like brittle glass!",
        emotion_tone="battle_explosive",
        tts_rate="+5%",
        tts_pitch="+2Hz",
        intentional_pause_after_seconds=0.35,
    ),
    CinematicShotSpec(
        shot_index=12,
        scene_name="Celestial Shattered Spire",
        shot_type="Cinematic Strike Impact",
        screen_axis="Protagonist striking from screen-left into screen-right",
        subject_entity="ren_astral",
        opponent_entity="arch_inquisitor_vane",
        damage_state="golden breastplate caving inward under starlight palm impact, concussive air distortion rings",
        subject_action="Ren driving an explosive spiral starlight palm strike into Arch-Inquisitor Vane's ornate gold breastplate, concussive shockwaves blowing apart the clouds",
        camera_movement="scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160,zoompan=z='min(zoom+0.0015,1.22)':d={frames}:x='if(lte(on,1),0,x+0.8)':y='ih/2-(ih/zoom/2)':s=3840x2160:fps=30,scale=1920:1080:flags=bicubic",
        narration_line="Unleashing an explosive vortex of celestial energy, Ren drove his palm into the inquisitor's breastplate, crushing the sacred gold inward.",
        emotion_tone="battle_explosive",
        tts_rate="+2%",
        tts_pitch="+1Hz",
    ),
    CinematicShotSpec(
        shot_index=13,
        scene_name="Celestial Shattered Spire",
        shot_type="Wide Impact Aftermath",
        screen_axis="Lateral wide tracking shot",
        subject_entity="arch_inquisitor_vane",
        damage_state="fractured gold armor, cyan smoke trailing from chest, grimacing in shock",
        subject_action="Arch-Inquisitor Vane crashing violently into a massive crystalline monolith wall, shattered golden armor plates falling onto the terrace",
        camera_movement="scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160,zoompan=z='1.10':d={frames}:x='if(lte(on,1),0,x+0.8)':y='ih/2-(ih/zoom/2)':s=3840x2160:fps=30,scale=1920:1080:flags=bicubic",
        narration_line="The high inquisitor was hurled across the terrace, smashing violently into the monolithic crystal pillars as stone shards rained down.",
        emotion_tone="triumph_awe",
        tts_rate="-3%",
        tts_pitch="-1Hz",
    ),
    CinematicShotSpec(
        shot_index=14,
        scene_name="Celestial Shattered Spire",
        shot_type="Medium Long Shot (MLS) Crossbow Volley",
        screen_axis="Inquisitor soldiers on screen-right firing toward screen-left",
        subject_entity="solar_inquisitor",
        subject_action="rank of armored solar inquisitors raising heavy enchanted rail-crossbows, unleashing a blinding concentrated volley of golden solar javelins through the storm",
        camera_movement="scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160,zoompan=z='1.08':d={frames}:x='iw/2-(iw/zoom/2)':y='if(lte(on,1),0,y+0.4)':s=3840x2160:fps=30,scale=1920:1080:flags=bicubic",
        narration_line="Enraged by their lord's defeat, the solar guard raised their heavy enchanted ballistas, firing a devastating volley of radiant javelins.",
        emotion_tone="tension",
        tts_rate="-4%",
        tts_pitch="-1Hz",
    ),
    CinematicShotSpec(
        shot_index=15,
        scene_name="Celestial Shattered Spire",
        shot_type="Dynamic Low-Angle Plummet (Descent)",
        screen_axis="Protagonist falling backwards into screen-bottom abyss",
        subject_entity="ren_astral",
        subject_action="Ren blown off the shattered terrace edge by the concussive explosion, falling backwards into the turbulent purple clouds below, sapphire tunic fluttering wildly",
        camera_movement="scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160,zoompan=z='1.12':d={frames}:x='iw/2-(iw/zoom/2)':y='if(lte(on,1),ih*0.1,y+0.7)':s=3840x2160:fps=30,scale=1920:1080:flags=bicubic",
        narration_line="Overwhelmed by the barrage, the ancient terrace gave way beneath his boots, casting Ren into the bottomless abyss of the lower sky.",
        emotion_tone="tension",
        tts_rate="-6%",
        tts_pitch="-2Hz",
    ),
    CinematicShotSpec(
        shot_index=16,
        scene_name="Celestial Shattered Spire",
        shot_type="Extreme Wide Shot (EWS) Sunken Dragon Foundation",
        screen_axis="Panoramic view looking down into the subterranean sky abyss",
        subject_entity="environment",
        subject_action="colossal petrified celestial dragon skeleton wrapped around an ancient obsidian altar on a massive floating black island beneath turbulent purple clouds",
        camera_movement="scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160,zoompan=z='min(zoom+0.0006,1.14)':d={frames}:x='iw/2-(iw/zoom/2)':y='if(lte(on,1),ih*0.1,y-0.6)':s=3840x2160:fps=30,scale=1920:1080:flags=bicubic",
        narration_line="Plummeting through miles of endless storm clouds, he crashed upon the forgotten primordial foundation of the First Celestial Dynasty.",
        emotion_tone="mystery",
        tts_rate="-7%",
        tts_pitch="-3Hz",
    ),
    CinematicShotSpec(
        shot_index=17,
        scene_name="Celestial Shattered Spire",
        shot_type="Medium Close-Up (MCU) Blood Communion",
        screen_axis="Protagonist on ground, touching ancient altar",
        subject_entity="ren_astral",
        damage_state="scratched cheek, bleeding fingertips, battered tunic",
        subject_action="kneeling on the black obsidian altar stone, his bleeding fingertips pressing against an ancient carved dragon crest, crimson blood igniting into bright violet runes",
        camera_movement="scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160,zoompan=z='min(zoom+0.0008,1.15)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=3840x2160:fps=30,scale=1920:1080:flags=bicubic",
        narration_line="Blood from his fingertips seeped into the ancient obsidian glyphs, awakening a slumbering cosmic consciousness that had waited ten thousand years.",
        emotion_tone="mystery",
        tts_rate="-6%",
        tts_pitch="-2Hz",
    ),
    CinematicShotSpec(
        shot_index=18,
        scene_name="Celestial Shattered Spire",
        shot_type="Low-Angle Cosmic Rupture",
        screen_axis="Vertical composition looking up from altar floor",
        subject_entity="environment",
        subject_action="ancient obsidian dragon altar splitting in half, erupting a colossal vertical pillar of blinding violet and cyan starlight energy tearing through dark storm clouds",
        camera_movement="scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160,zoompan=z='1.12':d={frames}:x='iw/2-(iw/zoom/2)':y='if(lte(on,1),ih*0.1,y-0.7)':s=3840x2160:fps=30,scale=1920:1080:flags=bicubic",
        narration_line="With a deafening roar that split the heavens, a colossal pillar of astral eclipse flame erupted upward, vaporizing the storm clouds in all directions.",
        emotion_tone="triumph_awe",
        tts_rate="-6%",
        tts_pitch="-3Hz",
    ),
    CinematicShotSpec(
        shot_index=19,
        scene_name="Celestial Shattered Spire",
        shot_type="Medium Close-Up (MCU) Metamorphosis",
        screen_axis="Protagonist centered, floating in starlight pillar",
        subject_entity="ren_astral",
        subject_action="Ren levitating inside the roaring starlight pillar, iridescent obsidian dragon scales crystallizing across his cheek and neck, starlight flames pouring from his eyes, hair floating in zero-gravity",
        forbidden_props="holding weapons, crying, weak expression, modern clothes",
        camera_movement="scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160,zoompan=z='min(zoom+0.0010,1.18)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=3840x2160:fps=30,scale=1920:1080:flags=bicubic",
        narration_line="Within his soul, the dormant Primordial Eclipse Dragon Core ignited, burning away his mortal weaknesses as starlight scales armored his skin.",
        emotion_tone="triumph_awe",
        tts_rate="-6%",
        tts_pitch="-2Hz",
    ),
    CinematicShotSpec(
        shot_index=20,
        scene_name="Celestial Shattered Spire",
        shot_type="Extreme Wide Shot (EWS) Dragon Manifestation",
        screen_axis="Dragon centered in sky behind protagonist",
        subject_entity="sol_nyx_dragon",
        subject_action="colossal ancient cosmic eclipse dragon Sol-Nyx manifesting in the stormy sky with vast feathered starlight wings spanning the horizon, roaring with cosmic violet starlight",
        camera_movement="scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160,zoompan=z='min(zoom+0.0006,1.14)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=3840x2160:fps=30,scale=1920:1080:flags=bicubic",
        narration_line="Behind him roared the slumbering titan of myth: Sol-Nyx, the Primordial Dragon Sovereign of the Celestial Eclipse.",
        emotion_tone="triumph_awe",
        tts_rate="-7%",
        tts_pitch="-3Hz",
    ),
    CinematicShotSpec(
        shot_index=21,
        scene_name="Celestial Shattered Spire",
        shot_type="Full Shot (FS) Sovereign Ascendance",
        screen_axis="Protagonist ascending on starlight steps toward screen-right",
        subject_entity="ren_astral",
        subject_action="Ren walking upward upon manifested steps of solid cyan starlight, arriving back onto the shattered upper terrace with effortless sovereign grace",
        camera_movement="scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160,zoompan=z='1.10':d={frames}:x='if(lte(on,1),0,x+0.5)':y='ih/2-(ih/zoom/2)':s=3840x2160:fps=30,scale=1920:1080:flags=bicubic",
        narration_line="Treading upon stairs of solid celestial starlight, the awakened sovereign ascended back to the shattered terrace where his judges stood frozen.",
        emotion_tone="triumph_awe",
        tts_rate="-5%",
        tts_pitch="-2Hz",
    ),
    CinematicShotSpec(
        shot_index=22,
        scene_name="Celestial Shattered Spire",
        shot_type="Medium Long Shot (MLS) Inquisitors in Terror",
        screen_axis="Antagonist squad on screen-right collapsing to their knees",
        subject_entity="solar_inquisitor",
        subject_action="Arch-Inquisitor Vane and the surviving solar inquisitors collapsing to their knees in terror on the cracked marble, weapons slipping from trembling hands under immense dragon gravity",
        camera_movement="scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160,zoompan=z='1.08':d={frames}:x='iw/2-(iw/zoom/2)':y='if(lte(on,1),0,y+0.4)':s=3840x2160:fps=30,scale=1920:1080:flags=bicubic",
        narration_line="A suffocating, divine dragon aura pinned the entire vanguard to their knees, their gilded armor cracking under sovereign gravity.",
        emotion_tone="tension",
        tts_rate="-5%",
        tts_pitch="-2Hz",
    ),
    CinematicShotSpec(
        shot_index=23,
        scene_name="Celestial Shattered Spire",
        shot_type="Medium Close-Up (MCU) Sovereign Decree",
        screen_axis="Protagonist on screen-left, raising hand with glowing astral seal",
        subject_entity="ren_astral",
        subject_action="Ren raising his hand as celestial starlight runes coalesce into an imperial sovereign seal above his palm, looking down with calm absolute authority",
        camera_movement="scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160,zoompan=z='min(zoom+0.0008,1.15)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=3840x2160:fps=30,scale=1920:1080:flags=bicubic",
        narration_line="'You claimed my bloodline was treason,' Ren whispered, his voice resonating across the heavens like rolling thunder. 'Now witness the sovereign power that birthed your world.'",
        emotion_tone="triumph_awe",
        tts_rate="-5%",
        tts_pitch="-1Hz",
    ),
    CinematicShotSpec(
        shot_index=24,
        scene_name="Celestial Shattered Spire",
        shot_type="Master Hero Climax (Low-Angle Heroic EWS)",
        screen_axis="Protagonist centered atop highest crystal spire looking toward infinite sky",
        subject_entity="ren_astral",
        subject_action="epic wide heroic shot of Ren standing atop the apex crystalline spire, dragon wings of pure violet starlight spread wide against a radiant golden aurora sky, looking out over the conquered horizon",
        camera_movement="scale=3840:2160:force_original_aspect_ratio=increase,crop=3840:2160,zoompan=z='min(zoom+0.0006,1.12)':d={frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s=3840x2160:fps=30,scale=1920:1080:flags=bicubic",
        narration_line="The reign of the false High Tribunal was shattered. The exiled prince had claimed his celestial throne, and the cosmos itself bowed before the Eclipse Monarch.",
        emotion_tone="triumph_awe",
        tts_rate="-7%",
        tts_pitch="-3Hz",
        intentional_pause_after_seconds=1.5,
    ),
]


def format_srt_time(seconds: float) -> str:
    millis = int((seconds - int(seconds)) * 1000)
    secs = int(seconds) % 60
    mins = (int(seconds) // 60) % 60
    hours = int(seconds) // 3600
    return f"{hours:02d}:{mins:02d}:{secs:02d},{millis:03d}"


async def produce_celestial_master():
    director = CelestialSceneContinuityDirector()
    art = ArtEngine()

    print("==================================================================")
    print("🌟 COMMENCING MASTER ANIME VIDEO PRODUCTION: SERIES 3000")
    print("Title: 'Betrayed Astral Mage Awakens The Forbidden Eclipse Dragon'")
    print(f"Total Cinematic Shots: {len(SHOT_SEQUENCE)}")
    print(f"Target Output: {OUTPUT_DIR}")
    print("==================================================================")
    t_start = time.time()

    # Step 1: Synthesize all speech audio segments with emotional cadence
    print("\n--- Step 1: Synthesizing Emotional Storyteller Narration (Edge-TTS) ---")
    audio_data = await director.synthesize_continuous_storyteller_audio(SHOT_SEQUENCE, OUTPUT_DIR)
    total_audio_dur = sum(dur for _, dur in audio_data)
    total_expected_dur = sum(dur + s.intentional_pause_after_seconds for (_, dur), s in zip(audio_data, SHOT_SEQUENCE))
    print(f"Total Narration Speech: {total_audio_dur:.2f}s | Expected Video Duration: {total_expected_dur:.2f}s (~{total_expected_dur/60:.2f} min)", flush=True)

    for idx, ((a_path, dur), shot) in enumerate(zip(audio_data, SHOT_SEQUENCE), 1):
        print(f"  Shot {idx:02d} Audio: {dur:.2f}s (+{shot.intentional_pause_after_seconds:.2f}s pause) | {shot.narration_line[:65]}...", flush=True)

    # Step 2: Render All 24 Panels via ComfyUI ArtEngine (hidream_i1_fast)
    print("\n--- Step 2: Rendering 24 Anime Key Visual Panels (ComfyUI HiDream-I1) ---", flush=True)
    panel_images: List[Path] = []
    force_regenerate = os.getenv("FORCE_REGENERATE", "0") == "1"

    for idx, shot in enumerate(SHOT_SEQUENCE, 1):
        panel_path = OUTPUT_DIR / f"panel_{idx:03d}.png"
        if panel_path.exists() and not force_regenerate:
            print(f"✓ Panel {idx:02d} already rendered: {panel_path.name} ({panel_path.stat().st_size} bytes)", flush=True)
            panel_images.append(panel_path)
            continue

        prompt, neg_prompt, ref_images = director.compile_shot_prompt(shot)
        print(f"Rendering Panel {idx:02d} [{shot.subject_entity}] ({shot.shot_type})...", flush=True)
        t_img = time.time()
        art_img = art.generate(
            prompt=prompt,
            negative_prompt=neg_prompt,
            width=1344,
            height=768,
            seed=500000 + idx * 777,
            prefix=f"astral_p{idx:03d}",
            workflow_id="hidream_i1_fast",
        )
        with open(panel_path, "wb") as f:
            f.write(art_img.png)
        elapsed = time.time() - t_img
        print(f"✓ Panel {idx:02d} rendered in {elapsed:.1f}s ({len(art_img.png)} bytes)", flush=True)
        panel_images.append(panel_path)

    # Step 3: Encode Kinematic Video Shots with Exact Audio Duration (NVENC)
    print("\n--- Step 3: Encoding 24 Kinematic 1080p Video Shots (NVENC) ---")
    shot_video_paths: List[Path] = []
    running_time = 0.0
    timeline_cuts = []

    for idx, (img_path, (audio_path, audio_dur)) in enumerate(zip(panel_images, audio_data), 1):
        shot_spec = SHOT_SEQUENCE[idx - 1]
        shot_video_path = OUTPUT_DIR / f"shot_{idx:03d}.mp4"
        exact_duration = round(audio_dur + shot_spec.intentional_pause_after_seconds, 2)
        total_frames = int(exact_duration * 30)
        vf_filter = shot_spec.camera_movement.replace("{frames}", str(total_frames))

        timeline_cuts.append({
            "shot": idx,
            "start": running_time,
            "end": running_time + exact_duration,
            "duration": exact_duration,
            "text": shot_spec.narration_line,
        })
        running_time += exact_duration

        if not shot_video_path.exists() or force_regenerate:
            cmd = [
                "ffmpeg", "-y",
                "-loop", "1", "-i", str(img_path),
                "-i", str(audio_path),
                "-vf", vf_filter,
                "-c:v", "h264_nvenc",
                "-c:a", "aac", "-b:a", "192k",
                "-t", str(exact_duration),
                "-pix_fmt", "yuv420p",
                "-shortest",
                str(shot_video_path),
            ]
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            print(f"✓ Encoded Shot {idx:02d}: {exact_duration:.2f}s (Audio: {audio_dur:.2f}s)")
        else:
            print(f"✓ Shot {idx:02d} already encoded: {shot_video_path.name}")
        shot_video_paths.append(shot_video_path)

    # Step 4: Concatenate Raw Master
    print("\n--- Step 4: Concatenating 24 Shots into Master Episode ---")
    raw_master = OUTPUT_DIR / "episode_0001_raw_concat.mp4"
    concat_manifest = OUTPUT_DIR / "shots_manifest.txt"
    with open(concat_manifest, "w", encoding="utf-8") as f:
        for p in shot_video_paths:
            f.write(f"file '{p.resolve().as_posix()}'\n")

    cmd_concat = [
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0",
        "-i", concat_manifest.resolve().as_posix(),
        "-c", "copy",
        str(raw_master),
    ]
    subprocess.run(cmd_concat, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(f"✓ Raw master concatenated: {raw_master.name}")

    # Step 5: Mix Master Audio with Atmospheric Celestial Ambient Drone Bed
    print("\n--- Step 5: Audio Mastering with Atmospheric Celestial Ambient Bed ---")
    final_master = OUTPUT_DIR / "video_3_astral_monarch_5min_master.mp4"

    # Measure exact duration
    probe_cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", str(raw_master)]
    dur_str = subprocess.run(probe_cmd, capture_output=True, text=True, check=True).stdout.strip()
    total_dur = float(dur_str)

    filter_complex = (
        "[0:a]volume=1.0[voice];"
        "aevalsrc=exprs='0.025*sin(2*PI*52*t)+0.012*sin(2*PI*104*t)+0.008*sin(2*PI*156*t)+0.004*sin(2*PI*208*t)':s=44100:d={total_dur}[synth];"
        "[synth]lowpass=f=240,volume=0.30[ambient];"
        "[voice][ambient]amix=inputs=2:duration=first:dropout_transition=2[aout]"
    ).replace("{total_dur}", str(round(total_dur + 2, 1)))

    cmd_audio = [
        "ffmpeg", "-y",
        "-i", str(raw_master),
        "-filter_complex", filter_complex,
        "-map", "0:v",
        "-map", "[aout]",
        "-c:v", "copy",
        "-c:a", "aac", "-b:a", "256k",
        str(final_master),
    ]
    subprocess.run(cmd_audio, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print(f"✓ Master video rendered: {final_master.name} ({total_dur:.2f}s, {total_dur/60:.2f} min)")

    # Step 6: Generate High CTR YouTube Thumbnail (16:9 widescreen, 1344x768)
    print("\n--- Step 6: Generating High-CTR YouTube Thumbnail (16:9) ---")
    thumb_path = OUTPUT_DIR / "video_3_thumbnail_high_ctr.png"
    if not thumb_path.exists() or force_regenerate:
        thumb_prompt = (
            "Masterpiece YouTube thumbnail anime key visual, 16:9 widescreen dynamic composition, ultra-high contrast anime style. "
            "Handsome young anime prince Ren with glowing fierce cyan starlight eyes, jagged rune scar across brow, raven hair with silver streaks, "
            "standing triumphant atop a towering floating crystalline spire under a cosmic violet eclipse. "
            "A colossal ancient starlight dragon Sol-Nyx coiled behind him in the stormy sky with vast glowing wings, roaring into the heavens. "
            "Shattered celestial binding runes exploding into blinding cyan and golden sparks everywhere. "
            "Volumetric god rays, dramatic lighting, ufotable anime cinematic wallpaper, 8k resolution, artstation trending."
        )
        thumb_neg = "blurry, low quality, distorted anatomy, text artifacts, bad hands, western cartoon, silly"
        thumb_img = art.generate(
            prompt=thumb_prompt,
            negative_prompt=thumb_neg,
            width=1344,
            height=768,
            seed=999111,
            prefix="astral_thumb",
            workflow_id="hidream_i1_fast",
        )
        with open(thumb_path, "wb") as f:
            f.write(thumb_img.png)
        print(f"✓ Thumbnail generated: {thumb_path.name}")
    else:
        print(f"✓ Thumbnail already exists: {thumb_path.name}")

    # Step 7: Generate SRT Subtitles & YouTube Publishing Metadata
    print("\n--- Step 7: Exporting SRT Subtitles and YouTube Metadata ---")
    srt_path = OUTPUT_DIR / "video_3_astral_monarch.srt"
    with open(srt_path, "w", encoding="utf-8") as f:
        for idx, item in enumerate(timeline_cuts, 1):
            start_str = format_srt_time(item["start"])
            end_str = format_srt_time(item["end"])
            f.write(f"{idx}\n{start_str} --> {end_str}\n{item['text']}\n\n")
    print(f"✓ SRT subtitles exported: {srt_path.name}")

    meta_path = OUTPUT_DIR / "youtube_metadata.json"
    chapters = [
        {"timestamp": "0:00", "title": "Prologue: The Shattered Spire of Aetheria"},
        {"timestamp": f"{int(timeline_cuts[4]['start'])//60}:{int(timeline_cuts[4]['start'])%60:02d}", "title": "The High Tribunal's Inquisitors"},
        {"timestamp": f"{int(timeline_cuts[8]['start'])//60}:{int(timeline_cuts[8]['start'])%60:02d}", "title": "Ren vs Arch-Inquisitor Vane: The Kinetic Clash"},
        {"timestamp": f"{int(timeline_cuts[14]['start'])//60}:{int(timeline_cuts[14]['start'])%60:02d}", "title": "Descent into the Sunken Ruin"},
        {"timestamp": f"{int(timeline_cuts[17]['start'])//60}:{int(timeline_cuts[17]['start'])%60:02d}", "title": "Awakening of Sol-Nyx: The Primordial Eclipse Dragon"},
        {"timestamp": f"{int(timeline_cuts[20]['start'])//60}:{int(timeline_cuts[20]['start'])%60:02d}", "title": "The Sovereign's Retribution & Ascendance"},
    ]

    desc_lines = [
        "🔥 'The Betrayed Astral Prince Awakens The Primordial Eclipse Dragon In The Celestial Shattered Spire' (Full Episode 1)",
        "",
        "Exiled by the corrupt High Tribunal and stripped of his birthright, Ren stands on the crumbling precipice of the Celestial Shattered Spire.",
        "When Arch-Inquisitor Vane descends with fifty gilded solar templars to execute him, Ren is blasted into the bottomless abyss below.",
        "There, in the forgotten foundations of the First Dynasty, an ancient cosmic pact awakens—and the Primordial Dragon of the Celestial Eclipse roars once more.",
        "",
        "⏱️ CHAPTER TIMESTAMPS:",
    ]
    for ch in chapters:
        desc_lines.append(f"{ch['timestamp']} - {ch['title']}")

    desc_lines.extend([
        "",
        "✨ Anime Storytelling & Visual Production by PanelFlow Studio.",
        "🎵 Audio: Storyteller Narration + Mastered Atmospheric Sound Bed (-16 LUFS).",
        "🎨 Art & Video: Generated via ComfyUI (HiDream-I1 Fast) & NVENC Hardware Encoding.",
        "",
        "#anime #manhua #fantasy #animerecap #sololeveling #isekai #magic #dragonmonarch",
    ])

    metadata = {
        "title": "Betrayed Astral Mage Awakens The Forbidden Eclipse Dragon In The Celestial Shattered Spire (Full Arc)",
        "description": "\n".join(desc_lines),
        "tags": [
            "anime", "manhua", "manhwa", "fantasy anime", "anime recap", "overpowered mc",
            "dragon monarch", "astral magic", "celestial spire", "exiled prince", "solo leveling",
            "animation", "webtoon", "cinematic anime", "panelflow studio"
        ],
        "category_id": "1",  # Film & Animation
        "privacy_status": "private",  # Follow owner's rule: PRIVATE by default!
        "contains_synthetic_media": True,
        "chapters": chapters,
        "duration_seconds": total_dur,
        "video_file": str(final_master.resolve()),
        "thumbnail_file": str(thumb_path.resolve()),
        "srt_file": str(srt_path.resolve()),
    }
    with open(meta_path, "w", encoding="utf-8") as f:
        import json
        json.dump(metadata, f, indent=2)
    print(f"✓ YouTube metadata exported: {meta_path.name}")

    total_time = time.time() - t_start
    final_size_mb = final_master.stat().st_size / (1024 * 1024)
    print("\n==================================================================")
    print(f"🎉 CELESTIAL MASTER ANIME PRODUCTION COMPLETE: {final_master.name}")
    print(f"Total Shots: {len(SHOT_SEQUENCE)}")
    print(f"Total Video Length: {total_dur:.2f}s ({total_dur/60:.2f} minutes)")
    print(f"Final Video File Size: {final_size_mb:.2f} MB")
    print(f"Total Production Runtime: {total_time/60:.2f} minutes")
    print("==================================================================")


if __name__ == "__main__":
    asyncio.run(produce_celestial_master())
