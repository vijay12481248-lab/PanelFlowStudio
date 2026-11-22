"""Unit tests for Multi-Character Turnaround Sheet Generator (Option 4)."""
from __future__ import annotations

import io
from pathlib import Path
from PIL import Image
import pytest
from fastapi.testclient import TestClient

from engine.api.app import app
from engine.script_director import (
    CharacterDossier,
    CharacterTurnaroundGenerator,
    CharacterTurnaroundPackage,
    MultiCharacterTurnaroundManifest,
    build_turnaround_prompt,
    slice_turnaround_sheet,
)


@pytest.fixture
def client():
    return TestClient(app)


def _create_synthetic_turnaround_sheet(w: int = 1536, h: int = 768) -> Image.Image:
    """Creates a synthetic 4-quadrant character turnaround sheet for testing."""
    img = Image.new("RGB", (w, h), color=(240, 240, 240))
    step = w // 4
    colors = [(220, 80, 80), (80, 220, 80), (80, 80, 220), (220, 220, 80)]
    for idx, col in enumerate(colors):
        # Draw simulated silhouette
        cx = idx * step + step // 2
        cy = h // 2
        for x in range(cx - 50, cx + 50):
            for y in range(cy - 120, cy + 120):
                img.putpixel((x, y), col)
    return img


def test_build_turnaround_prompt_positive_framing():
    char = CharacterDossier(
        id="val",
        name="VAL",
        archetype="Cynical Net-Runner",
        dramatic_want="Survive the dive",
        internal_need="Trust others",
        fatal_flaw="Hyper-paranoia",
        visual_signature="Weathered neoprene flight suit, cyan neon collar trim, chrome neural port, no text",
        voice_profile="Rapid cynical whisper",
        body_language_profile="Tense shoulders, flinching gaze",
    )

    pos, neg = build_turnaround_prompt(char, visual_style="Neon Noir", color_palette="Cyan and Obsidian")
    assert "VAL" in pos
    assert "Cynical Net-Runner" in pos
    assert "front view" in pos
    assert "three-quarter angle view" in pos
    assert "side profile view" in pos
    assert "back view" in pos
    assert "Weathered neoprene flight suit" in pos
    assert "Tense shoulders" in pos
    # Crucial CFG 1.0 rule: 'no text' must be stripped
    assert "no text" not in pos.lower()
    assert neg == ""


def test_slice_turnaround_sheet(tmp_path):
    synthetic_sheet = _create_synthetic_turnaround_sheet(1536, 768)
    sheet_path = tmp_path / "sheet.png"
    synthetic_sheet.save(sheet_path)

    views = slice_turnaround_sheet(sheet_path, out_dir=tmp_path, character_id="test_char")
    assert set(views.keys()) == {"front", "three_quarter", "profile", "back"}

    for name, view in views.items():
        assert Path(view.image_path).exists()
        assert view.width == 384
        assert view.height == 768
        with Image.open(view.image_path) as crop:
            assert crop.size == (384, 768)


def test_single_character_turnaround_generation(tmp_path):
    generator = CharacterTurnaroundGenerator(storage_dir=tmp_path / "turnarounds")
    synthetic_sheet = _create_synthetic_turnaround_sheet(1536, 768)

    char = CharacterDossier(
        id="kai",
        name="KAI",
        archetype="Corporate Defector",
        dramatic_want="Redemption",
        internal_need="Peace",
        fatal_flaw="Martyr complex",
        visual_signature="Reinforced obsidian coat, ruby glowing knuckles, silver neural wire",
        voice_profile="Gravelly baritone",
        body_language_profile="Rigid posture, clenched fists",
    )

    pkg = generator.generate_single_turnaround(
        character=char,
        synthetic_image=synthetic_sheet,
    )

    assert pkg.character_id == "kai"
    assert pkg.character_name == "KAI"
    assert len(pkg.views) == 4
    assert "front" in pkg.views
    assert "three_quarter" in pkg.views
    assert "profile" in pkg.views
    assert "back" in pkg.views
    assert len(pkg.color_palette_swatches) >= 2
    assert "#0B0B0C" in pkg.color_palette_swatches or "#C0C0C0" in pkg.color_palette_swatches
    assert Path(pkg.full_sheet_path).exists()


def test_batch_ensemble_turnarounds(tmp_path):
    generator = CharacterTurnaroundGenerator(storage_dir=tmp_path / "turnarounds")
    synthetic_sheet = _create_synthetic_turnaround_sheet(1536, 768)

    chars = [
        CharacterDossier(
            id="val",
            name="VAL",
            archetype="Net-Runner",
            dramatic_want="Escape",
            internal_need="Trust",
            fatal_flaw="Paranoia",
            visual_signature="Cyan neoprene suit",
            voice_profile="Whisper",
            body_language_profile="Guarded",
        ),
        CharacterDossier(
            id="kai",
            name="KAI",
            archetype="Defector",
            dramatic_want="Redemption",
            internal_need="Peace",
            fatal_flaw="Martyr",
            visual_signature="Obsidian coat",
            voice_profile="Gravelly",
            body_language_profile="Rigid",
        ),
    ]

    manifest = generator.generate_batch_turnarounds(
        characters=chars,
        synthetic_image=synthetic_sheet,
        package_id="pkg_test_123",
    )

    assert manifest.total_characters == 2
    assert len(manifest.characters) == 2
    assert manifest.characters[0].character_id == "val"
    assert manifest.characters[1].character_id == "kai"


def test_api_turnaround_endpoints(client, tmp_path, monkeypatch):
    synthetic_sheet = _create_synthetic_turnaround_sheet(1536, 768)

    # Point global turnaround_generator to tmp_path
    from engine.script_director import turnaround_generator
    monkeypatch.setattr(turnaround_generator, "storage_dir", tmp_path / "turnarounds")
    (tmp_path / "turnarounds").mkdir(parents=True, exist_ok=True)

    # Monkeypatch generate_single_turnaround to use synthetic sheet
    orig_generate = turnaround_generator.generate_single_turnaround
    monkeypatch.setattr(
        turnaround_generator,
        "generate_single_turnaround",
        lambda *args, **kwargs: orig_generate(*args, **{**kwargs, "synthetic_image": synthetic_sheet}),
    )

    # 1. Post single turnaround
    resp = client.post(
        "/api/script-director/characters/turnaround",
        json={
            "character": {
                "id": "val_api",
                "name": "VAL",
                "archetype": "Net-Runner",
                "dramatic_want": "Escape",
                "internal_need": "Trust",
                "fatal_flaw": "Paranoia",
                "visual_signature": "Cyan pilot suit, chrome jack",
                "voice_profile": "Whisper",
                "body_language_profile": "Flinch",
            },
            "visual_style": "Neon Noir",
            "color_palette": "Cyan, Obsidian",
            "workflow_id": "zimage_turbo",
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["character_id"] == "val_api"
    assert "front" in data["views"]

    # 2. Get turnaround metadata
    resp_get = client.get("/api/script-director/characters/val_api/turnaround")
    assert resp_get.status_code == 200
    assert resp_get.json()["character_name"] == "VAL"

    # 3. Get full sheet image
    resp_sheet = client.get("/api/script-director/characters/val_api/sheet")
    assert resp_sheet.status_code == 200
    assert resp_sheet.headers["content-type"] == "image/png"

    # 4. Get individual view crop image
    resp_view = client.get("/api/script-director/characters/val_api/view/front")
    assert resp_view.status_code == 200
    assert resp_view.headers["content-type"] == "image/png"
