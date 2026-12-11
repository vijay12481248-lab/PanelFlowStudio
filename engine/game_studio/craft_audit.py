"""Zero-Token Commercial 2D Craft & Feel Auditor (Ori / Hollow Knight Benchmark).

Evaluates concrete, measurable Godot 4.7+ engineering, game-feel, combat-juice, layered-art,
and audio benchmarks purely via deterministic local inspection—zero LLM tokens spent.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Dict, List


_SKIP_PREFIXES = ("addons/", ".git/", ".godot/", ".panelflow/")


def _iter_project_files(root: Path, suffix: str) -> List[Path]:
    out: List[Path] = []
    for p in sorted(root.rglob(f"*{suffix}")):
        if not p.is_file():
            continue
        rel = p.relative_to(root).as_posix()
        if rel.startswith(_SKIP_PREFIXES):
            continue
        out.append(p)
    return out


def audit_game_craft(project_root: Path | str, *, min_pass_score: float = 7.0) -> Dict[str, Any]:
    """Deterministically score a 2D Godot workspace across 5 commercial craft pillars (0..10)."""
    root = Path(project_root).resolve()
    gaps: List[Dict[str, str]] = []

    gd_files = _iter_project_files(root, ".gd")
    tscn_files = _iter_project_files(root, ".tscn")
    shader_files = _iter_project_files(root, ".gdshader")
    audio_files = _iter_project_files(root, ".ogg") + _iter_project_files(root, ".wav")
    art_files = _iter_project_files(root, ".png") + _iter_project_files(root, ".webp")

    gd_texts = {p.relative_to(root).as_posix(): p.read_text(encoding="utf-8", errors="ignore") for p in gd_files}
    tscn_texts = {p.relative_to(root).as_posix(): p.read_text(encoding="utf-8", errors="ignore") for p in tscn_files}
    all_gd_blob = "\n".join(gd_texts.values())
    all_tscn_blob = "\n".join(tscn_texts.values())

    # 1. Movement & Game Feel (0..2.0)
    move_pts = 0.0
    phys_path = root / "data" / "physics_config.json"
    if phys_path.is_file():
        try:
            phys = json.loads(phys_path.read_text(encoding="utf-8", errors="replace"))
            coyote = float(phys.get("coyote_time", 0.0))
            buf = float(phys.get("jump_buffer", 0.0))
            jcut = float(phys.get("jump_cut_mult", 1.0))
            if coyote >= 0.08:
                move_pts += 0.6
            else:
                gaps.append({"owner": "level_designer", "issue": "coyote_time in data/physics_config.json should be >= 0.08s"})
            if buf >= 0.09:
                move_pts += 0.5
            else:
                gaps.append({"owner": "level_designer", "issue": "jump_buffer in data/physics_config.json should be >= 0.09s"})
            if jcut < 0.85:
                move_pts += 0.3
        except Exception:
            gaps.append({"owner": "level_designer", "issue": "data/physics_config.json is invalid JSON"})
    else:
        gaps.append({"owner": "level_designer", "issue": "Missing data/physics_config.json for responsive platforming"})

    if "CharacterBody2D" in all_gd_blob or "ToolkitPlayer2D" in all_gd_blob:
        if "_physics_process" in all_gd_blob:
            move_pts += 0.6
        else:
            gaps.append({"owner": "godot_gameplay_dev", "issue": "CharacterBody2D movement must run in _physics_process(delta)"})
    else:
        gaps.append({"owner": "godot_gameplay_dev", "issue": "No player CharacterBody2D or ToolkitPlayer2D controller in src/"})

    # 2. Combat Juice & Responsiveness (0..2.0)
    combat_pts = 0.0
    if any(tok in all_gd_blob for tok in ("Hitbox", "Hurtbox", "ToolkitHealthComponent", "hit_stop", "knockback")):
        combat_pts += 0.8
    else:
        gaps.append({"owner": "godot_gameplay_dev", "issue": "Add Hitbox/Hurtbox or ToolkitHealthComponent + hit_stop feedback"})
    if shader_files:
        combat_pts += 0.6
    else:
        gaps.append({"owner": "art_vfx_director", "issue": "Add hit-flash or glow .gdshader under assets/shaders/"})
    if any(tok in (all_tscn_blob + all_gd_blob) for tok in ("GPUParticles2D", "CPUParticles2D", "Camera2D", "ToolkitCameraRig2D")):
        combat_pts += 0.6
    else:
        gaps.append({"owner": "godot_gameplay_dev", "issue": "Add Camera2D soft-follow rig and particle juice"})

    # 3. Layered Visuals & Godot 4.7+ TileMapLayer (0..2.0)
    vis_pts = 0.0
    deprecated_tilemap = bool(re.search(r'type="TileMap"', all_tscn_blob))
    if deprecated_tilemap:
        gaps.append({"owner": "godot_world_ai_dev", "issue": "Replace deprecated TileMap node with TileMapLayer"})
    elif "TileMapLayer" in (all_tscn_blob + all_gd_blob):
        vis_pts += 0.8
    else:
        gaps.append({"owner": "godot_world_ai_dev", "issue": "Wire TileMapLayer terrain in scenes/levels/"})

    if any(tok in (all_tscn_blob + all_gd_blob) for tok in ("Parallax2D", "ParallaxBackground", "ParallaxLayer")):
        vis_pts += 0.6
    else:
        gaps.append({"owner": "godot_world_ai_dev", "issue": "Add multi-layer Parallax2D / ParallaxBackground depth"})

    if art_files:
        vis_pts += 0.6
    else:
        gaps.append({"owner": "art_vfx_director", "issue": "Generate hero/enemy sprites and Biome 1 tileset in assets/"})

    # 4. Audio Polish (-14 LUFS + Assets) (0..2.0)
    audio_pts = 0.0
    manifest_path = root / "data" / "audio_manifest.json"
    if manifest_path.is_file():
        try:
            am = json.loads(manifest_path.read_text(encoding="utf-8", errors="replace"))
            if float(am.get("target_lufs", 0.0)) <= -13.0 and float(am.get("target_lufs", -99.0)) >= -15.5:
                audio_pts += 1.0
            else:
                gaps.append({"owner": "audio_designer", "issue": "Set data/audio_manifest.json target_lufs to -14.0"})
        except Exception:
            gaps.append({"owner": "audio_designer", "issue": "data/audio_manifest.json is invalid JSON"})
    else:
        gaps.append({"owner": "audio_designer", "issue": "Create data/audio_manifest.json"})

    if audio_files:
        audio_pts += 1.0
    else:
        gaps.append({"owner": "audio_designer", "issue": "Generate seamless .ogg BGM loop under assets/audio/"})

    # 5. Engineering Typing, Localization & Packaging (0..2.0)
    eng_pts = 0.0
    funcs = re.findall(r"^func\s+[A-Za-z0-9_]+\([^)]*\)(?:\s*->\s*[A-Za-z0-9_]+)?", all_gd_blob, flags=re.MULTILINE)
    if funcs:
        typed = sum(1 for f in funcs if "->" in f)
        ratio = typed / len(funcs)
        if ratio >= 0.8:
            eng_pts += 0.8
        else:
            gaps.append({"owner": "godot_architect", "issue": f"Static return types on {typed}/{len(funcs)} GDScript funcs (<80%)"})
    elif gd_files:
        eng_pts += 0.4

    if (root / "localization" / "translations.csv").is_file() or any((root / "localization").glob("*.po")):
        eng_pts += 0.6
    else:
        gaps.append({"owner": "narrative_writer", "issue": "Create localization/translations.csv for Godot tr() keys"})

    if (root / "docs" / "GDD.md").is_file() and (root / "export_presets.cfg").is_file():
        eng_pts += 0.6
    elif (root / "docs" / "GDD.md").is_file():
        eng_pts += 0.3
        gaps.append({"owner": "godot_build_dev", "issue": "Configure export_presets.cfg for Windows/Web exports"})
    else:
        gaps.append({"owner": "game_director", "issue": "Missing docs/GDD.md vision & pillars"})

    total = round(min(10.0, move_pts + combat_pts + vis_pts + audio_pts + eng_pts), 2)
    return {
        "score_out_of_10": total,
        "passed_bar": total >= float(min_pass_score) and not deprecated_tilemap,
        "min_pass_score": min_pass_score,
        "pillars": {
            "movement_feel": round(move_pts, 2),
            "combat_juice": round(combat_pts, 2),
            "visual_depth": round(vis_pts, 2),
            "audio_polish": round(audio_pts, 2),
            "engineering_release": round(eng_pts, 2),
        },
        "gaps": gaps,
        "stats": {
            "gd_scripts": len(gd_files),
            "scenes": len(tscn_files),
            "shaders": len(shader_files),
            "art_assets": len(art_files),
            "audio_assets": len(audio_files),
        },
    }
