"""Zero-Token Deterministic Stage Scaffolder for 2D Game Studio.

Bootstraps clean, idiomatic Godot 4.7+ folders, configs, shaders, and baseline JSON skeletons
BEFORE an employee agent runs, eliminating wasted LLM round-trips on boilerplate creation.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List


_DEFAULT_PHYSICS_CONFIG = {
    "preset": "ori_hollow_knight_crisp",
    "move_speed": 310.0,
    "ground_accel": 2400.0,
    "ground_decel": 2800.0,
    "air_accel": 1700.0,
    "air_decel": 1100.0,
    "jump_velocity": -520.0,
    "gravity_rise": 1380.0,
    "gravity_fall": 1820.0,
    "apex_gravity_mult": 0.55,
    "apex_speed_boost": 1.08,
    "jump_cut_mult": 0.48,
    "coyote_time": 0.11,
    "jump_buffer": 0.12,
    "corner_correction_px": 6,
    "dash_speed": 640.0,
    "dash_duration": 0.16,
    "dash_cooldown": 0.45,
    "hit_stop_ms": 55,
    "max_fall_speed": 920.0,
}

_DEFAULT_PALETTES = {
    "style_note": "High-contrast playable foreground against desaturated multi-layer atmospheric background.",
    "far_bg_saturation_max": 0.35,
    "mid_bg_saturation_max": 0.55,
    "foreground_contrast_min": 4.5,
    "biomes": {
        "biome_1": {
            "name": "Verdant Hollow",
            "bg_far": "#141c2b",
            "bg_mid": "#223447",
            "terrain_solid": "#3a4f5e",
            "terrain_edge": "#7dd3fc",
            "hero_accent": "#f8fafc",
            "hazard": "#f43f5e",
            "pickup_glow": "#fbbf24",
        }
    },
}

_DEFAULT_AUDIO_MANIFEST = {
    "target_lufs": -14.0,
    "true_peak_max_db": -1.0,
    "loop_zero_cross_delta_max": 0.05,
    "sample_rate_hz": 44100,
    "buses": {"Master": {"limiter": True}, "BGM": {"duck_on_sfx_db": -4.0}, "SFX": {"pitch_jitter": [0.94, 1.06]}},
    "tracks": {
        "bgm_biome_01": {"path": "assets/audio/bgm_biome_01.ogg", "loop": True, "bpm": 96},
        "bgm_boss": {"path": "assets/audio/bgm_boss.ogg", "loop": True, "bpm": 128},
    },
}

_HIT_FLASH_SHADER = """shader_type canvas_item;

uniform float flash_amount : hint_range(0.0, 1.0) = 0.0;
uniform vec4 flash_color : source_color = vec4(1.0, 1.0, 1.0, 1.0);

void fragment() {
\tvec4 base = texture(TEXTURE, UV);
\tvec3 lit = mix(base.rgb, flash_color.rgb, clamp(flash_amount, 0.0, 1.0));
\tCOLOR = vec4(lit, base.a);
}
"""

_OUTLINE_GLOW_SHADER = """shader_type canvas_item;

uniform vec4 glow_color : source_color = vec4(0.45, 0.9, 1.0, 0.85);
uniform float glow_strength : hint_range(0.0, 2.0) = 0.6;

void fragment() {
\tvec4 tex = texture(TEXTURE, UV);
\tCOLOR = vec4(tex.rgb + glow_color.rgb * glow_strength * tex.a * 0.25, tex.a);
}
"""

_SMOKE_GUT_TEST = """extends GutTest

func test_physics_config_present() -> void:
\tassert_true(FileAccess.file_exists("res://data/physics_config.json"), "physics_config.json must exist")
"""


def _write_if_missing(path: Path, text: str, created: List[str], root: Path) -> None:
    if path.exists():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    created.append(path.relative_to(root).as_posix())


def prescaffold_stage(project_root: Path | str, stage_key: str, project_meta: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Deterministically create missing folders/skeleton files needed for ``stage_key`` with 0 LLM tokens."""
    root = Path(project_root).resolve()
    meta = project_meta or {}
    created: List[str] = []

    for sub in ("docs", "data", "levels", "src", "scenes", "assets/sprites", "assets/tiles", "assets/shaders", "assets/audio", "localization", "tests"):
        d = root / sub
        if not d.exists():
            d.mkdir(parents=True, exist_ok=True)

    if stage_key in ("s1_design_specs", "s2_level1_design", "s2_gameplay"):
        _write_if_missing(root / "data" / "physics_config.json", json.dumps(_DEFAULT_PHYSICS_CONFIG, indent=2), created, root)

    if stage_key in ("s1_art_specs", "s2_art_assets", "s3_full_art"):
        _write_if_missing(root / "data" / "palettes.json", json.dumps(_DEFAULT_PALETTES, indent=2), created, root)
        _write_if_missing(root / "assets" / "shaders" / "hit_flash.gdshader", _HIT_FLASH_SHADER, created, root)
        _write_if_missing(root / "assets" / "shaders" / "rim_glow.gdshader", _OUTLINE_GLOW_SHADER, created, root)

    if stage_key in ("s1_audio_specs", "s2_audio_assets", "s3_full_audio"):
        _write_if_missing(root / "data" / "audio_manifest.json", json.dumps(_DEFAULT_AUDIO_MANIFEST, indent=2), created, root)

    if stage_key in ("s1_narrative_specs", "s3_dialogue_l10n"):
        _write_if_missing(
            root / "localization" / "translations.csv",
            "keys,en,es,ja\nUI_START,Press Start,Pulsa Empezar,スタート\nUI_CONTINUE,Continue,Continuar,つづける\n",
            created,
            root,
        )

    if stage_key in ("s2_gameplay", "s2_qa_gate", "s3_regression_qa"):
        _write_if_missing(root / "tests" / "test_studio_smoke.gd", _SMOKE_GUT_TEST, created, root)

    if stage_key in ("s4_release_kit", "s4_build_export"):
        title = (meta.get("title") or "Untitled 2D Game").replace('"', "'")
        if not (root / "store" / "metadata.json").exists():
            _write_if_missing(
                root / "store" / "metadata.json",
                json.dumps({"title": title, "genre": meta.get("genre", "platformer"), "platforms": meta.get("platforms", ["windows", "web"]), "demo_included": True}, indent=2),
                created,
                root,
            )

    return {"stage_key": stage_key, "scaffolded": created, "count": len(created)}
