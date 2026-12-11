"""Studio Employee Dossiers, Dependency Contracts, and Token Budgets for 2D Game Studio.

Models each of the 12 agents like an experienced specialist employee:
- Clear single-responsibility deliverables and craft standards (Ori / Hollow Knight bar)
- Autonomous silent execution by default; inter-agent calls ONLY for real missing dependencies
- 0-token Python contract extraction between stages to eliminate massive prompt context dumps
"""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


@dataclass(frozen=True)
class EmployeeDossier:
    role_id: str
    employee_title: str
    department: str
    seniority: str  # L4_CEO | L3_MANAGER | L2_LEAD | L1_SPECIALIST
    experience_years: int
    core_skills: Tuple[str, ...]
    owned_deliverables: Tuple[str, ...]
    craft_benchmarks: Tuple[str, ...]
    depends_on_roles: Tuple[str, ...]
    lean_route: str  # "local_first" | "frontier_first"
    max_tokens_per_turn: int
    lean_max_steps: int


EMPLOYEE_DOSSIERS: Dict[str, EmployeeDossier] = {
    "game_director": EmployeeDossier(
        role_id="game_director",
        employee_title="Creative Director & Studio Head",
        department="Direction",
        seniority="L4_CEO",
        experience_years=14,
        core_skills=("2D game vision", "3-pillar scope lock", "Ori/Hollow Knight pacing & feel rubric"),
        owned_deliverables=("docs/GDD.md", "docs/SCOPE_LOCK.md", "docs/VERTICAL_SLICE_GATE.md"),
        craft_benchmarks=("3 crisp pillars", "No scope creep", "Vertical Slice >=8/10 across Feel/Visuals/Audio"),
        depends_on_roles=("release_manager", "qa_verifier"),
        lean_route="frontier_first",
        max_tokens_per_turn=1800,
        lean_max_steps=6,
    ),
    "producer_pm": EmployeeDossier(
        role_id="producer_pm",
        employee_title="Executive Producer / PM",
        department="Production",
        seniority="L3_MANAGER",
        experience_years=11,
        core_skills=("Dependency unblocking", "Token/cost control", "Release gating & stakeholder brief"),
        owned_deliverables=("docs/MILESTONE_PLAN.md", "docs/RELEASE_CHECKLIST.md", "docs/DELIVERY_REPORT.md"),
        craft_benchmarks=("Zero unresolved blockers", "Budget & token economy verified", "Clear owner gates"),
        depends_on_roles=("qa_verifier", "godot_architect", "release_manager"),
        lean_route="local_first",
        max_tokens_per_turn=1200,
        lean_max_steps=5,
    ),
    "level_designer": EmployeeDossier(
        role_id="level_designer",
        employee_title="Principal Gameplay & Level Designer",
        department="Design",
        seniority="L2_LEAD",
        experience_years=10,
        core_skills=("Kishotenketsu room flow", "Metroidvania traversal curves", "Boss phase choreography"),
        owned_deliverables=("docs/MECHANICS.md", "data/physics_config.json", "levels/level_01.json", "levels/level_02.json", "data/boss_phases.json"),
        craft_benchmarks=("coyote_time >= 0.09s", "jump_buffer >= 0.10s", "Variable jump + apex hang", "Twist-escalating room layouts"),
        depends_on_roles=("game_director", "narrative_writer"),
        lean_route="frontier_first",
        max_tokens_per_turn=1800,
        lean_max_steps=7,
    ),
    "narrative_writer": EmployeeDossier(
        role_id="narrative_writer",
        employee_title="Lead World & Localization Writer",
        department="Narrative",
        seniority="L1_SPECIALIST",
        experience_years=8,
        core_skills=("Environmental storytelling", "Punchy 2-line dialogue", "Godot tr() CSV localization"),
        owned_deliverables=("docs/STORY_BIBLE.md", "data/objectives.json", "localization/translations.csv"),
        craft_benchmarks=("Original IP only", "No raw English UI strings", "Concise atmospheric barks"),
        depends_on_roles=("game_director", "level_designer"),
        lean_route="local_first",
        max_tokens_per_turn=1200,
        lean_max_steps=5,
    ),
    "godot_architect": EmployeeDossier(
        role_id="godot_architect",
        employee_title="Principal Godot 4.7+ Engine Architect",
        department="Engineering",
        seniority="L2_LEAD",
        experience_years=12,
        core_skills=("Godot 4.7+ component architecture", "Toolkit* reuse", "Static typing & signal contracts"),
        owned_deliverables=("docs/TECH_SPEC.md",),
        craft_benchmarks=("100% static GDScript types", "TileMapLayer only", "Zero circular deps", "Class cache clean"),
        depends_on_roles=("level_designer", "art_vfx_director", "audio_designer"),
        lean_route="frontier_first",
        max_tokens_per_turn=1800,
        lean_max_steps=7,
    ),
    "godot_gameplay_dev": EmployeeDossier(
        role_id="godot_gameplay_dev",
        employee_title="Senior Gameplay & Combat Engineer",
        department="Engineering",
        seniority="L1_SPECIALIST",
        experience_years=8,
        core_skills=("CharacterBody2D FSM", "Hitbox/Hurtbox & hit-stop", "Camera2D soft-follow & screen shake"),
        owned_deliverables=("src/player/", "src/combat/", "scenes/player.tscn"),
        craft_benchmarks=("move_and_slide inside _physics_process", "40-70ms combat hit-stop", "Coyote + buffer wired to physics_config.json"),
        depends_on_roles=("godot_architect", "level_designer", "art_vfx_director"),
        lean_route="frontier_first",
        max_tokens_per_turn=2000,
        lean_max_steps=9,
    ),
    "godot_world_ai_dev": EmployeeDossier(
        role_id="godot_world_ai_dev",
        employee_title="Senior World, TileMapLayer & Boss AI Engineer",
        department="Engineering",
        seniority="L1_SPECIALIST",
        experience_years=8,
        core_skills=("TileMapLayer terrains", "3-phase Boss FSM", "Atomic user:// save & tr() HUD wiring"),
        owned_deliverables=("scenes/levels/", "src/enemies/", "src/ui/"),
        craft_benchmarks=("VisibleOnScreenNotifier2D culling", "3-layer parallax depth", "Atomic tmp+rename saves"),
        depends_on_roles=("godot_architect", "godot_gameplay_dev", "art_vfx_director", "audio_designer"),
        lean_route="frontier_first",
        max_tokens_per_turn=2000,
        lean_max_steps=10,
    ),
    "godot_build_dev": EmployeeDossier(
        role_id="godot_build_dev",
        employee_title="Performance & Release Build Engineer",
        department="Engineering",
        seniority="L1_SPECIALIST",
        experience_years=7,
        core_skills=("<16.6ms profiling", "MultiMeshInstance2D pooling", "Godot export_presets.cfg & Store SDK"),
        owned_deliverables=("export_presets.cfg", "docs/BUILD_MANIFEST.md"),
        craft_benchmarks=("<16.6ms frame target", "Zero export errors", "Clean Windows/Web presets"),
        depends_on_roles=("godot_architect", "release_manager"),
        lean_route="local_first",
        max_tokens_per_turn=1200,
        lean_max_steps=6,
    ),
    "art_vfx_director": EmployeeDossier(
        role_id="art_vfx_director",
        employee_title="Lead 2D Art, Tileset & Shader Director",
        department="Art & VFX",
        seniority="L2_LEAD",
        experience_years=11,
        core_skills=("Silhouette readability", "Chroma sprites & seamless TileSets", "CanvasItem hit-flash & atmospheric shaders"),
        owned_deliverables=("docs/ART_BIBLE.md", "data/palettes.json", "assets/sprites/", "assets/tiles/", "assets/shaders/"),
        craft_benchmarks=("Desaturated far bg vs bright foreground", "Hit-flash & glow .gdshader", "GPUParticles2D ambient dust"),
        depends_on_roles=("game_director",),
        lean_route="local_first",
        max_tokens_per_turn=1400,
        lean_max_steps=7,
    ),
    "audio_designer": EmployeeDossier(
        role_id="audio_designer",
        employee_title="Lead Game Audio & Music Designer",
        department="Audio",
        seniority="L2_LEAD",
        experience_years=9,
        core_skills=("ACE-Step 1.5 adaptive loops", "-14 LUFS mastering", "Pitch-randomized combat SFX & bus ducking"),
        owned_deliverables=("docs/AUDIO_SPEC.md", "data/audio_manifest.json", "assets/audio/"),
        craft_benchmarks=("-14.0 LUFS target", "Zero-crossing seamless .ogg loops", "Pitch-varied combat/footstep SFX"),
        depends_on_roles=("game_director", "level_designer"),
        lean_route="local_first",
        max_tokens_per_turn=1200,
        lean_max_steps=6,
    ),
    "qa_verifier": EmployeeDossier(
        role_id="qa_verifier",
        employee_title="Lead QA & Game-Feel Compliance Engineer",
        department="QA",
        seniority="L1_SPECIALIST",
        experience_years=9,
        core_skills=("Headless Godot parse & GUT suites", "Ori/Hollow Knight craft scoring", "Soft-lock & P0/P1 triage"),
        owned_deliverables=("docs/QA_REPORT.md", "docs/QA_REGRESSION_REPORT.md", "docs/RC_CERTIFICATION.md"),
        craft_benchmarks=("0 Godot parse errors", "All GUT tests pass", "Craft audit >= 7.5/10 before gate"),
        depends_on_roles=("producer_pm", "godot_gameplay_dev", "godot_world_ai_dev"),
        lean_route="local_first",
        max_tokens_per_turn=1200,
        lean_max_steps=6,
    ),
    "release_manager": EmployeeDossier(
        role_id="release_manager",
        employee_title="Commercial Release & Store Manager",
        department="Publishing",
        seniority="L1_SPECIALIST",
        experience_years=8,
        core_skills=("Steam/Itch positioning", "Playable demo funnel", "OSS license hygiene"),
        owned_deliverables=("docs/MARKET_PLAN.md", "store/metadata.json", "docs/LICENSE_AUDIT.md", "store/PRESS_KIT.md"),
        craft_benchmarks=("Clear demo hook", "MIT/CC0 attribution clean", "Zero placeholder store copy"),
        depends_on_roles=("game_director", "narrative_writer"),
        lean_route="local_first",
        max_tokens_per_turn=1200,
        lean_max_steps=5,
    ),
}


def get_employee_dossier(role_id: str) -> Optional[EmployeeDossier]:
    return EMPLOYEE_DOSSIERS.get(role_id)


def list_employee_dossiers() -> Dict[str, Dict[str, Any]]:
    return {
        rid: {
            "role_id": d.role_id,
            "employee_title": d.employee_title,
            "department": d.department,
            "seniority": d.seniority,
            "experience_years": d.experience_years,
            "core_skills": list(d.core_skills),
            "owned_deliverables": list(d.owned_deliverables),
            "craft_benchmarks": list(d.craft_benchmarks),
            "depends_on_roles": list(d.depends_on_roles),
            "lean_route": d.lean_route,
            "max_tokens_per_turn": d.max_tokens_per_turn,
            "lean_max_steps": d.lean_max_steps,
        }
        for rid, d in EMPLOYEE_DOSSIERS.items()
    }


def extract_stage_contract(project_root: Path | str, stage_key: str, role_id: str) -> str:
    """Zero-token deterministic summary of ONLY the workspace contracts relevant to this employee & stage."""
    root = Path(project_root).resolve()
    dossier = EMPLOYEE_DOSSIERS.get(role_id)
    facts: List[str] = []

    phys_file = root / "data" / "physics_config.json"
    if phys_file.is_file():
        try:
            phys = json.loads(phys_file.read_text(encoding="utf-8", errors="replace"))
            facts.append(
                f"physics(speed={phys.get('move_speed')},jump={phys.get('jump_velocity')},"
                f"coyote={phys.get('coyote_time')},buffer={phys.get('jump_buffer')})"
            )
        except Exception:
            facts.append("physics_config.json=present")

    for doc_name in ("RESEARCH_NOTES.md", "GDD.md", "MECHANICS.md", "TECH_SPEC.md", "ART_BIBLE.md", "AUDIO_SPEC.md"):
        doc_path = root / "docs" / doc_name
        if doc_path.is_file():
            # Include only first non-empty heading line to keep contract ultra-compact (~40 chars)
            first_line = next((ln.strip("# ").strip() for ln in doc_path.read_text(encoding="utf-8", errors="ignore").splitlines() if ln.strip()), doc_name)
            facts.append(f"docs/{doc_name}:{first_line[:45]}")

    existing_levels = sorted(p.name for p in (root / "levels").glob("*.json")) if (root / "levels").is_dir() else []
    if existing_levels:
        facts.append(f"levels={','.join(existing_levels[:4])}")

    existing_src = []
    if (root / "src").is_dir():
        existing_src = sorted(p.relative_to(root).as_posix() for p in (root / "src").rglob("*.gd"))[:8]
    if existing_src:
        facts.append(f"gd_scripts={','.join(existing_src)}")

    missing_own: List[str] = []
    if dossier:
        for rel in dossier.owned_deliverables:
            p = root / rel.rstrip("/")
            if not p.exists():
                missing_own.append(rel)

    lines = [
        f"Role Contract: {dossier.employee_title if dossier else role_id} | Own={', '.join(dossier.owned_deliverables) if dossier else stage_key}",
        f"Missing Your Targets: {', '.join(missing_own) if missing_own else 'refine existing deliverables'}",
    ]
    if facts:
        lines.append("Workspace Facts: " + " ; ".join(facts[:8]))
    if dossier and dossier.craft_benchmarks:
        lines.append("Quality Bar: " + "; ".join(dossier.craft_benchmarks))
    return "\n".join(lines)[:900]
