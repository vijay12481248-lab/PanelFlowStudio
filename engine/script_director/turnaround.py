"""Multi-Character Turnaround Sheet Generator for Scriptwriter & Director Studio.

Generates canonical 4-view orthographic character turnaround model sheets:
1. Front View (0°)
2. Three-Quarter Angle View (45°)
3. Profile / Side View (90°)
4. Back View (180°)

Operates under CFG 1.0 positive-only framing rules (crucial for HiDream & Z-Image Turbo),
slices sheets into discrete high-resolution view crops, and registers consistency tags.
"""
from __future__ import annotations

import io
import json
import logging
import os
import re
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image

from engine.comfyui.art import ART_WORKFLOW_ID, ZIMAGE_WORKFLOW_ID, ArtEngine
from .models import CharacterDossier
from .turnaround_models import (
    CharacterTurnaroundPackage,
    MultiCharacterTurnaroundManifest,
    TurnaroundView,
)

log = logging.getLogger("panelflow.script_director.turnaround")

TURNAROUND_VIEWS: List[Tuple[str, int]] = [
    ("front", 0),
    ("three_quarter", 45),
    ("profile", 90),
    ("back", 180),
]

_TEXT_NEGATION = re.compile(
    r",?\s*\bno (?:text|letters?|numbers?|words?|speech bubbles?|sound effect lettering|watermarks?|logos?|captions?|subtitles?|signatures?)\b",
    re.I,
)


def _sanitize_positive_prompt(prompt: str) -> str:
    """Removes negative prompt constructs and camera movement words."""
    cleaned = _TEXT_NEGATION.sub("", prompt)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,.")
    return cleaned


def build_turnaround_prompt(
    character: CharacterDossier,
    visual_style: str = "cinematic film aesthetic",
    color_palette: str = "neutral studio lighting",
) -> Tuple[str, str]:
    """Compiles positive-only prompt for a 4-view horizontal character turnaround sheet.
    
    CFG 1.0 safe: returns empty negative prompt for HiDream/Z-Image Turbo.
    """
    clean_sig = _sanitize_positive_prompt(character.visual_signature)
    
    # Positive prompt explicitly detailing the 4 horizontal orthographic views
    positive = (
        f"Professional character turnaround model sheet of {character.name}, {character.archetype}. "
        f"Full-body orthographic reference sheet with 4 distinct horizontal views side by side: "
        f"front view on left, three-quarter angle view, side profile view, and back view on right. "
        f"Standing neutral pose, identical facial structure, haircut, costume and proportions across all 4 views. "
        f"Attire and details: {clean_sig}. "
        f"Default posture: {character.body_language_profile}. "
        f"Clean solid neutral studio backdrop, uniform soft shadowless illumination, master concept art, crisp linework. "
        f"{visual_style}. {color_palette}."
    )
    positive = _sanitize_positive_prompt(positive)
    return positive, ""


def slice_turnaround_sheet(
    image_source: Path | str | bytes | Image.Image,
    out_dir: Path,
    character_id: str,
) -> Dict[str, TurnaroundView]:
    """Slices a 4-view horizontal model sheet into individual view crops."""
    if isinstance(image_source, Image.Image):
        img = image_source.convert("RGB")
    elif isinstance(image_source, bytes):
        img = Image.open(io.BytesIO(image_source)).convert("RGB")
    else:
        p = Path(image_source)
        if not p.is_file():
            raise FileNotFoundError(f"Turnaround sheet image not found: {image_source}")
        img = Image.open(p).convert("RGB")

    w, h = img.size
    step = w // 4
    out_dir.mkdir(parents=True, exist_ok=True)

    result_views: Dict[str, TurnaroundView] = {}

    for idx, (view_name, angle) in enumerate(TURNAROUND_VIEWS):
        crop_box = (idx * step, 0, (idx + 1) * step, h)
        slice_img = img.crop(crop_box)
        filename = f"{character_id}_view_{view_name}.png"
        view_path = out_dir / filename
        slice_img.save(view_path, format="PNG")

        result_views[view_name] = TurnaroundView(
            view_name=view_name,
            relative_angle_deg=angle,
            image_path=str(view_path.resolve()),
            image_url=f"/api/script-director/characters/{character_id}/view/{view_name}",
            width=step,
            height=h,
        )

    return result_views


def extract_character_color_swatches(character: CharacterDossier) -> List[str]:
    """Extracts semantic hex swatches based on costume tags and archetype."""
    text = (character.visual_signature + " " + character.archetype).lower()
    swatches: List[str] = []

    color_map = {
        "cyan": "#00F0FF",
        "neon": "#39FF14",
        "red": "#FF3366",
        "ruby": "#E0115F",
        "blue": "#1E90FF",
        "gold": "#FFD700",
        "amber": "#FFBF00",
        "chrome": "#DCDCDC",
        "silver": "#C0C0C0",
        "black": "#121212",
        "obsidian": "#0B0B0C",
        "white": "#F8F9FA",
        "green": "#2ECC71",
        "emerald": "#50C878",
        "purple": "#9B59B6",
        "leather": "#3D2314",
        "bronze": "#CD7F32",
    }

    for keyword, hex_val in color_map.items():
        if keyword in text and hex_val not in swatches:
            swatches.append(hex_val)

    if not swatches:
        swatches = ["#2B2D42", "#8D99AE", "#EDF2F4", "#EF233C"]

    return swatches[:5]


class CharacterTurnaroundGenerator:
    """Orchestrates character turnaround model sheet generation across ensemble casts."""

    def __init__(
        self,
        storage_dir: Optional[Path] = None,
        art_engine: Optional[ArtEngine] = None,
    ) -> None:
        self.storage_dir = storage_dir or (Path("output") / "turnarounds")
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        self.art_engine = art_engine

    def generate_single_turnaround(
        self,
        character: CharacterDossier,
        visual_style: str = "cinematic film aesthetic",
        color_palette: str = "neutral studio lighting",
        workflow_id: str = "zimage_turbo",
        seed: Optional[int] = None,
        synthetic_image: Optional[Image.Image] = None,
    ) -> CharacterTurnaroundPackage:
        """Generates a complete 4-view turnaround package for a single character."""
        char_dir = self.storage_dir / character.id
        char_dir.mkdir(parents=True, exist_ok=True)

        pos_prompt, neg_prompt = build_turnaround_prompt(
            character=character,
            visual_style=visual_style,
            color_palette=color_palette,
        )

        sheet_filename = f"{character.id}_full_turnaround.png"
        sheet_path = char_dir / sheet_filename
        actual_seed = seed or int(time.time()) % 100000

        if synthetic_image is not None:
            # Synthetic / test mode
            synthetic_image.save(sheet_path, format="PNG")
        else:
            # Host GPU generation through ComfyUI ArtEngine
            engine = self.art_engine or ArtEngine()
            art_image = engine.generate(
                prompt=pos_prompt,
                negative_prompt=neg_prompt,
                width=1536,
                height=768,
                seed=actual_seed,
                prefix=f"turnaround_{character.id}",
                workflow_id=workflow_id,
                timeout=300.0,
            )
            sheet_path.write_bytes(art_image.png)
            actual_seed = art_image.seed

        # Slice sheet into 4 orthogonal views
        views = slice_turnaround_sheet(sheet_path, out_dir=char_dir, character_id=character.id)
        swatches = extract_character_color_swatches(character)

        # Derive consistency tags
        tokens = [
            f"char_{character.id}",
            character.archetype.lower().replace(" ", "_"),
            *[w.strip() for w in character.visual_signature.split(",")[:4]],
        ]

        package = CharacterTurnaroundPackage(
            character_id=character.id,
            character_name=character.name,
            archetype=character.archetype,
            full_sheet_path=str(sheet_path.resolve()),
            full_sheet_url=f"/api/script-director/characters/{character.id}/sheet",
            views=views,
            positive_prompt=pos_prompt,
            negative_prompt=neg_prompt,
            seed=actual_seed,
            workflow_id=workflow_id,
            consistency_tags=[t for t in tokens if t],
            color_palette_swatches=swatches,
        )

        # Persist turnaround package JSON
        pkg_file = char_dir / f"{character.id}_package.json"
        pkg_file.write_text(package.model_dump_json(indent=2), encoding="utf-8")

        return package

    def generate_batch_turnarounds(
        self,
        characters: List[CharacterDossier],
        visual_style: str = "cinematic film aesthetic",
        color_palette: str = "neutral studio lighting",
        workflow_id: str = "zimage_turbo",
        package_id: Optional[str] = None,
        synthetic_image: Optional[Image.Image] = None,
    ) -> MultiCharacterTurnaroundManifest:
        """Generates turnaround sheets for an entire ensemble cast."""
        manifest_id = f"manifest_{uuid.uuid4().hex[:10]}"
        packages: List[CharacterTurnaroundPackage] = []

        for idx, char in enumerate(characters):
            seed = 5000 + idx * 17
            pkg = self.generate_single_turnaround(
                character=char,
                visual_style=visual_style,
                color_palette=color_palette,
                workflow_id=workflow_id,
                seed=seed,
                synthetic_image=synthetic_image,
            )
            packages.append(pkg)

        manifest = MultiCharacterTurnaroundManifest(
            manifest_id=manifest_id,
            package_id=package_id,
            workflow_id=workflow_id,
            characters=packages,
            total_characters=len(packages),
        )

        manifest_file = self.storage_dir / f"{manifest_id}.json"
        manifest_file.write_text(manifest.model_dump_json(indent=2), encoding="utf-8")

        return manifest


# Global singleton
turnaround_generator = CharacterTurnaroundGenerator()
