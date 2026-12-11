"""Company of Agents for PanelFlow 2D Game Studio: 12 Godot roles + 4-stage gated pipeline."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from engine.studio_team.agents import AgentDef, register_crew_agents
from engine.studio_team.approvals import ApprovalStore
from engine.studio_team.bus import MessageBus
from engine.studio_team.defaults import FrontierFirstProfileStore, LeanCompanyProfileStore, register_crew_roles
from engine.studio_team.router import BrainRouter
from engine.studio_team.runtime import AgentRuntime
from engine.studio_team.schemas import Tier
from engine.studio_team.workorders import (
    StageContext,
    StageError,
    StageSpec,
    Template,
    WorkOrderStore,
    build_work_order_operation,
    register_stage_handler,
    register_template,
)

from .craft_audit import audit_game_craft
from .employees import EMPLOYEE_DOSSIERS, extract_stage_contract
from .godot_bridge import GodotHeadlessRunner
from .hierarchy import (
    ORG_CHART,
    generate_morning_report,
    list_workorder_comms,
    research_game_inspiration,
    reset_active_runtime_context,
    set_active_runtime_context,
)
from .scaffolder import prescaffold_stage
from .tools import build_game_studio_registry
from .workspace import bootstrap_game_project, get_game_project, git_checkpoint, slugify_title

CREW_ID = "game_studio"

GAME_STUDIO_TIERS: Dict[str, Tier] = {
    "game_director": Tier.T3,
    "producer_pm": Tier.T2,
    "level_designer": Tier.T2,
    "narrative_writer": Tier.T2,
    "godot_architect": Tier.T3,
    "godot_gameplay_dev": Tier.T3,
    "godot_world_ai_dev": Tier.T3,
    "godot_build_dev": Tier.T2,
    "art_vfx_director": Tier.T2,
    "audio_designer": Tier.T2,
    "qa_verifier": Tier.T3,
    "release_manager": Tier.T2,
}

_GAME_RULES = (
    "PanelFlow 2D Game Studio (Godot 4.7+, Ori/Hollow Knight commercial craft bar). "
    "Use TileMapLayer, static GDScript typing, _physics_process CharacterBody2D, Toolkit* reuse, Prompt Vault. "
    "Work as a real coordinated company: check read_inbox for upstream specs, consult peers/managers via consult_agent "
    "when aligning mechanics/architecture, batch multi-file writes with game_batch_write, and send a concise "
    "send_message handoff note to your downstream colleague + manager before finishing. Never self-approve release gates."
)

_COMMON = (
    "atlas_ask",
    "send_message",
    "read_inbox",
    "consult_agent",
    "research_reference",
    "panelflow_control",
    "cu_list_windows",
    "cu_inspect_ui",
    "cu_som_snapshot",
    "cu_act",
    "memory_search",
    "memory_get_capsule",
    "memory_record_finding",
    "prompt_search",
    "prompt_render",
    "prompt_save_variant",
    "prompt_record_lineage",
    "game_list_files",
    "game_read_file",
    "game_mkdir",
    "game_grep",
    "mcp_list_servers",
)


def _gagent(
    role: str,
    title: str,
    job: str,
    tools_extra: Tuple[str, ...] = (),
    handoff: Tuple[str, ...] = (),
    ask: Optional[str] = "game_director",
    max_steps: int = 24,
) -> AgentDef:
    org = ORG_CHART.get(role, {})
    dossier = EMPLOYEE_DOSSIERS.get(role)
    rank = org.get("rank", title)
    reports_to = org.get("reports_to") or ask
    sup_line = f" Manager: {reports_to}." if reports_to else " Studio CEO."
    exp_line = f" ({dossier.experience_years}y exp)" if dossier else ""
    prompt = f"{title} [{rank}{exp_line}]. Owns: {job} {_GAME_RULES}{sup_line}"
    if handoff:
        prompt += f" Handoff: {', '.join(handoff)}."
    if ask:
        prompt += f" Escalate blockers: {ask}."
    return AgentDef(
        role=role,
        title=title,
        job=job,
        system_prompt=prompt,
        tools=_COMMON + tuple(tools_extra),
        atlas_roles=(role,),
        atlas_guides=(),
        handoff_to=handoff,
        ask_when_stuck=ask,
        max_steps=max_steps,
    )


GAME_STUDIO_AGENTS: Dict[str, AgentDef] = {
    a.role: a
    for a in (
        _gagent(
            "game_director",
            "Game Director",
            "Define creative vision, 3 Design Pillars, scope lock (docs/GDD.md, docs/SCOPE_LOCK.md), "
            "and score Vertical Slice & Release readiness (>=8/10 rubric).",
            tools_extra=("game_write_file", "game_batch_write", "game_patch_file", "game_craft_audit", "godot_capture_screenshot", "godot_read_logs"),
            handoff=("level_designer", "narrative_writer", "art_vfx_director", "audio_designer", "producer_pm"),
            ask="producer_pm",
            max_steps=20,
        ),
        _gagent(
            "producer_pm",
            "Producer & PM",
            "Maintain docs/MILESTONE_PLAN.md, track cross-team dependencies, clear blockers, "
            "and prepare owner Inbox approval cards at Stage Gates.",
            tools_extra=("game_write_file", "game_batch_write", "game_patch_file", "game_craft_audit", "game_git_checkpoint"),
            handoff=("game_director", "godot_architect", "qa_verifier", "release_manager"),
            ask=None,
            max_steps=16,
        ),
        _gagent(
            "level_designer",
            "Lead Game & Level Designer",
            "Author docs/MECHANICS.md, data/physics_config.json, Kishotenketsu level JSONs (levels/*.json), "
            "and data/boss_phases.json.",
            tools_extra=("game_write_file", "game_batch_write", "game_patch_file", "godot_mcp_call"),
            handoff=("godot_architect", "godot_world_ai_dev", "qa_verifier"),
            max_steps=24,
        ),
        _gagent(
            "narrative_writer",
            "Narrative & Dialogue Writer",
            "Write docs/STORY_BIBLE.md, data/objectives.json, dialogue scripts, tr() localization CSV/PO keys, "
            "and store narrative copy.",
            tools_extra=("game_write_file", "game_batch_write", "game_patch_file"),
            handoff=("godot_architect", "godot_world_ai_dev", "release_manager"),
            max_steps=20,
        ),
        _gagent(
            "godot_architect",
            "Godot Engineering Architect",
            "Author docs/TECH_SPEC.md, enforce Godot 4.7+ static typing & Toolkit* reuse, "
            "and verify parse/class-cache cleanliness.",
            tools_extra=(
                "game_write_file",
                "game_batch_write",
                "game_patch_file",
                "game_move",
                "game_delete",
                "game_git_checkpoint",
                "game_run_command",
                "godot_parse_check",
                "godot_validate_toolkit",
                "game_craft_audit",
                "godot_mcp_call",
                "mcp_call",
            ),
            handoff=("godot_gameplay_dev", "godot_world_ai_dev", "godot_build_dev", "qa_verifier"),
            max_steps=28,
        ),
        _gagent(
            "godot_gameplay_dev",
            "Godot Gameplay & Combat Dev",
            "Implement CharacterBody2D _physics_process FSM, coyote time, jump buffer, combat hitboxes, "
            "and ToolkitCameraRig2D.",
            tools_extra=(
                "game_write_file",
                "game_batch_write",
                "game_patch_file",
                "game_move",
                "game_delete",
                "game_git_checkpoint",
                "game_run_command",
                "godot_parse_check",
                "godot_gut_tests",
                "godot_mcp_call",
                "godot_capture_screenshot",
                "godot_read_logs",
            ),
            handoff=("godot_world_ai_dev", "qa_verifier"),
            ask="godot_architect",
            max_steps=32,
        ),
        _gagent(
            "godot_world_ai_dev",
            "Godot World, TileMapLayer & AI Dev",
            "Build TileMapLayer scenes, level loaders, enemy/3-phase boss FSMs, HUD bindings, "
            "tr() localization, and atomic saves.",
            tools_extra=(
                "game_write_file",
                "game_batch_write",
                "game_patch_file",
                "game_move",
                "game_delete",
                "game_git_checkpoint",
                "game_run_command",
                "godot_parse_check",
                "godot_gut_tests",
                "godot_mcp_call",
                "godot_capture_screenshot",
                "godot_read_logs",
            ),
            handoff=("qa_verifier", "godot_build_dev"),
            ask="godot_architect",
            max_steps=32,
        ),
        _gagent(
            "godot_build_dev",
            "Godot Performance & Build Dev",
            "Optimize <16.6ms p99, configure MultiMeshInstance2D pooling, export_presets.cfg, "
            "and docs/BUILD_MANIFEST.md.",
            tools_extra=(
                "game_write_file",
                "game_batch_write",
                "game_patch_file",
                "game_move",
                "game_delete",
                "game_git_checkpoint",
                "game_run_command",
                "godot_parse_check",
                "godot_validate_toolkit",
                "godot_mcp_call",
                "mcp_call",
            ),
            handoff=("qa_verifier", "producer_pm"),
            ask="godot_architect",
            max_steps=24,
        ),
        _gagent(
            "art_vfx_director",
            "2D Art, Tileset & Shader Director",
            "Create docs/ART_BIBLE.md, data/palettes.json, chroma sprites, seamless TileSet textures, "
            "parallax layers, and CanvasItem .gdshader VFX via PanelFlow ArtEngine.",
            tools_extra=(
                "game_write_file",
                "game_batch_write",
                "game_patch_file",
                "game_generate_sprite",
                "game_generate_tileset",
                "godot_capture_screenshot",
            ),
            handoff=("godot_gameplay_dev", "godot_world_ai_dev", "qa_verifier"),
            max_steps=24,
        ),
        _gagent(
            "audio_designer",
            "Audio & Music Designer",
            "Create docs/AUDIO_SPEC.md, data/audio_manifest.json, and -14 LUFS seamless .ogg BGM loops "
            "via ACE-Step 1.5 SFT with bus ducking.",
            tools_extra=("game_write_file", "game_batch_write", "game_patch_file", "game_generate_bgm"),
            handoff=("godot_world_ai_dev", "qa_verifier"),
            max_steps=20,
        ),
        _gagent(
            "qa_verifier",
            "QA & Compliance Verifier",
            "Run godot_parse_check, godot_gut_tests, godot_validate_toolkit, game_craft_audit, live MCP screenshots & logs_read; "
            "log P0/P1 defects in docs/QA_REPORT.md.",
            tools_extra=(
                "game_write_file",
                "game_batch_write",
                "game_patch_file",
                "game_move",
                "godot_parse_check",
                "godot_gut_tests",
                "godot_validate_toolkit",
                "game_craft_audit",
                "godot_mcp_call",
                "godot_capture_screenshot",
                "godot_read_logs",
                "game_run_command",
            ),
            handoff=("game_director", "producer_pm", "godot_gameplay_dev", "godot_world_ai_dev"),
            ask="producer_pm",
            max_steps=30,
        ),
        _gagent(
            "release_manager",
            "Release & Monetization Manager",
            "Author docs/MARKET_PLAN.md, docs/DEMO_FUNNEL_SPEC.md, store/metadata.json, "
            "docs/LICENSE_AUDIT.md, and store/PRESS_KIT.md.",
            tools_extra=("game_write_file", "game_batch_write", "game_patch_file"),
            handoff=("game_director", "producer_pm", "godot_build_dev"),
            ask="producer_pm",
            max_steps=18,
        ),
    )
}


GAME_BUILD_2D = Template(
    name="game_build_2d",
    rights_status="USER_OWNED",
    params_schema={
        "type": "object",
        "required": ["channel_id", "length_s", "style", "budget_usd"],
        "properties": {
            "channel_id": {"type": "string", "minLength": 1, "maxLength": 128},
            "length_s": {"type": "integer", "minimum": 1, "maximum": 10000},
            "style": {"type": "string", "minLength": 1, "maxLength": 64},
            "budget_usd": {"type": "number", "minimum": 0, "maximum": 10000},
        },
    },
    stages=(
        # Stage 1: Pre-Production & Schema Lock
        StageSpec("s1_market", "release_manager", (), "game.stage"),
        StageSpec("s1_vision", "game_director", ("s1_market",), "game.stage"),
        StageSpec("s1_design_specs", "level_designer", ("s1_vision",), "game.stage"),
        StageSpec("s1_narrative_specs", "narrative_writer", ("s1_vision",), "game.stage"),
        StageSpec("s1_art_specs", "art_vfx_director", ("s1_vision",), "game.stage"),
        StageSpec("s1_audio_specs", "audio_designer", ("s1_vision",), "game.stage"),
        StageSpec(
            "s1_tech_arch",
            "godot_architect",
            ("s1_design_specs", "s1_narrative_specs", "s1_art_specs", "s1_audio_specs"),
            "game.stage",
        ),
        # Stage 2: Vertical Slice (Level 1)
        StageSpec("s2_art_assets", "art_vfx_director", ("s1_tech_arch",), "game.stage"),
        StageSpec("s2_audio_assets", "audio_designer", ("s1_tech_arch",), "game.stage"),
        StageSpec("s2_level1_design", "level_designer", ("s1_tech_arch",), "game.stage"),
        StageSpec("s2_gameplay", "godot_gameplay_dev", ("s1_tech_arch", "s2_art_assets"), "game.stage"),
        StageSpec(
            "s2_world_ui",
            "godot_world_ai_dev",
            ("s2_level1_design", "s2_art_assets", "s2_audio_assets", "s2_gameplay"),
            "game.stage",
        ),
        StageSpec("s2_qa_gate", "qa_verifier", ("s2_world_ui",), "game.qa_gate"),
        StageSpec("s2_director_gate", "game_director", ("s2_qa_gate",), "game.gate_card"),
        # Stage 3: Full Production
        StageSpec("s3_content_scale", "level_designer", ("s2_director_gate",), "game.stage"),
        StageSpec("s3_dialogue_l10n", "narrative_writer", ("s2_director_gate",), "game.stage"),
        StageSpec("s3_full_art", "art_vfx_director", ("s3_content_scale",), "game.stage"),
        StageSpec("s3_full_audio", "audio_designer", ("s3_content_scale",), "game.stage"),
        StageSpec(
            "s3_world_systems",
            "godot_world_ai_dev",
            ("s3_content_scale", "s3_dialogue_l10n", "s3_full_art", "s3_full_audio"),
            "game.stage",
        ),
        StageSpec("s3_regression_qa", "qa_verifier", ("s3_world_systems",), "game.qa_gate"),
        # Stage 4: Polish, Exports & Release Kit
        StageSpec("s4_release_kit", "release_manager", ("s3_regression_qa",), "game.stage"),
        StageSpec("s4_build_export", "godot_build_dev", ("s3_regression_qa", "s4_release_kit"), "game.stage"),
        StageSpec("s4_final_qa", "qa_verifier", ("s4_build_export",), "game.qa_gate"),
        StageSpec("s4_release_signoff", "producer_pm", ("s4_final_qa",), "game.gate_card"),
    ),
)

GAME_OVERNIGHT_2D = Template(
    name="game_overnight_2d",
    rights_status="USER_OWNED",
    params_schema={
        "type": "object",
        "required": ["channel_id", "length_s", "style", "budget_usd"],
        "properties": {
            "channel_id": {"type": "string", "minLength": 1, "maxLength": 128},
            "length_s": {"type": "integer", "minimum": 1, "maximum": 10000},
            "style": {"type": "string", "minLength": 1, "maxLength": 64},
            "budget_usd": {"type": "number", "minimum": 0, "maximum": 10000},
        },
    },
    stages=(
        StageSpec("s0_research", "level_designer", (), "game.research"),
        StageSpec("s1_market", "release_manager", ("s0_research",), "game.stage"),
        StageSpec("s1_vision", "game_director", ("s1_market", "s0_research"), "game.stage"),
        StageSpec("s1_design_specs", "level_designer", ("s1_vision",), "game.stage"),
        StageSpec("s1_narrative_specs", "narrative_writer", ("s1_vision",), "game.stage"),
        StageSpec("s1_art_specs", "art_vfx_director", ("s1_vision",), "game.stage"),
        StageSpec("s1_audio_specs", "audio_designer", ("s1_vision",), "game.stage"),
        StageSpec(
            "s1_tech_arch",
            "godot_architect",
            ("s1_design_specs", "s1_narrative_specs", "s1_art_specs", "s1_audio_specs"),
            "game.stage",
        ),
        StageSpec("s2_art_assets", "art_vfx_director", ("s1_tech_arch",), "game.stage"),
        StageSpec("s2_audio_assets", "audio_designer", ("s1_tech_arch",), "game.stage"),
        StageSpec("s2_level1_design", "level_designer", ("s1_tech_arch",), "game.stage"),
        StageSpec("s2_gameplay", "godot_gameplay_dev", ("s1_tech_arch", "s2_art_assets"), "game.stage"),
        StageSpec(
            "s2_world_ui",
            "godot_world_ai_dev",
            ("s2_level1_design", "s2_art_assets", "s2_audio_assets", "s2_gameplay"),
            "game.stage",
        ),
        StageSpec("s2_qa_gate", "qa_verifier", ("s2_world_ui",), "game.qa_gate"),
        StageSpec("s2_director_gate", "game_director", ("s2_qa_gate",), "game.gate_card"),
        StageSpec("s3_content_scale", "level_designer", ("s2_director_gate",), "game.stage"),
        StageSpec("s3_dialogue_l10n", "narrative_writer", ("s2_director_gate",), "game.stage"),
        StageSpec("s3_full_art", "art_vfx_director", ("s3_content_scale",), "game.stage"),
        StageSpec("s3_full_audio", "audio_designer", ("s3_content_scale",), "game.stage"),
        StageSpec(
            "s3_world_systems",
            "godot_world_ai_dev",
            ("s3_content_scale", "s3_dialogue_l10n", "s3_full_art", "s3_full_audio"),
            "game.stage",
        ),
        StageSpec("s3_regression_qa", "qa_verifier", ("s3_world_systems",), "game.qa_gate"),
        StageSpec("s4_release_kit", "release_manager", ("s3_regression_qa",), "game.stage"),
        StageSpec("s4_build_export", "godot_build_dev", ("s3_regression_qa", "s4_release_kit"), "game.stage"),
        StageSpec("s4_final_qa", "qa_verifier", ("s4_build_export",), "game.qa_gate"),
        StageSpec("s4_morning_report", "producer_pm", ("s4_final_qa",), "game.morning_report"),
        StageSpec("s4_release_signoff", "producer_pm", ("s4_morning_report",), "game.gate_card"),
    ),
)

GAME_COMPANY_2D = Template(
    name="game_company_2d",
    rights_status="USER_OWNED",
    params_schema=GAME_OVERNIGHT_2D.params_schema,
    stages=GAME_OVERNIGHT_2D.stages,
)

# Per-stage minimal tool allowlist so prompts only carry the tools needed for this exact stage (saves 40-60% prompt tokens).
_STAGE_TOOL_SCOPES: Dict[str, Tuple[str, ...]] = {
    "s0_research": ("research_reference", "game_read_file", "game_write_file", "game_batch_write", "consult_agent"),
    "s1_market": ("game_read_file", "game_write_file", "game_batch_write", "consult_agent"),
    "s1_vision": ("game_read_file", "game_write_file", "game_batch_write", "consult_agent"),
    "s1_design_specs": ("game_read_file", "game_write_file", "game_batch_write", "game_patch_file", "consult_agent"),
    "s1_narrative_specs": ("game_read_file", "game_write_file", "game_batch_write", "game_patch_file", "consult_agent"),
    "s1_art_specs": ("game_read_file", "game_write_file", "game_batch_write", "prompt_search", "prompt_save_variant", "consult_agent"),
    "s1_audio_specs": ("game_read_file", "game_write_file", "game_batch_write", "prompt_search", "consult_agent"),
    "s1_tech_arch": ("game_list_files", "game_read_file", "game_write_file", "game_batch_write", "godot_parse_check", "godot_validate_toolkit", "consult_agent"),
    "s2_art_assets": ("game_read_file", "game_write_file", "game_generate_sprite", "game_generate_tileset", "prompt_render", "consult_agent"),
    "s2_audio_assets": ("game_read_file", "game_write_file", "game_generate_bgm", "panelflow_control", "consult_agent"),
    "s2_level1_design": ("game_read_file", "game_write_file", "game_batch_write", "game_patch_file", "consult_agent"),
    "s2_gameplay": ("game_list_files", "game_read_file", "game_write_file", "game_batch_write", "game_patch_file", "godot_parse_check", "godot_gut_tests", "consult_agent"),
    "s2_world_ui": ("game_list_files", "game_read_file", "game_write_file", "game_batch_write", "game_patch_file", "godot_parse_check", "godot_gut_tests", "consult_agent"),
    "s2_qa_gate": ("game_list_files", "game_read_file", "game_write_file", "godot_parse_check", "godot_gut_tests", "godot_validate_toolkit", "game_craft_audit", "cu_list_windows", "cu_inspect_ui", "consult_agent"),
    "s2_director_gate": ("game_read_file", "game_write_file", "game_craft_audit", "panelflow_control", "consult_agent"),
    "s3_content_scale": ("game_read_file", "game_write_file", "game_batch_write", "game_patch_file", "consult_agent"),
    "s3_dialogue_l10n": ("game_read_file", "game_write_file", "game_batch_write", "game_patch_file", "consult_agent"),
    "s3_full_art": ("game_read_file", "game_write_file", "game_generate_sprite", "game_generate_tileset", "panelflow_control", "consult_agent"),
    "s3_full_audio": ("game_read_file", "game_write_file", "game_generate_bgm", "panelflow_control", "consult_agent"),
    "s3_world_systems": ("game_list_files", "game_read_file", "game_write_file", "game_batch_write", "game_patch_file", "godot_parse_check", "godot_gut_tests", "consult_agent"),
    "s3_regression_qa": ("game_list_files", "game_read_file", "game_write_file", "godot_parse_check", "godot_gut_tests", "godot_validate_toolkit", "game_craft_audit", "cu_list_windows", "cu_inspect_ui", "consult_agent"),
    "s4_release_kit": ("game_list_files", "game_read_file", "game_write_file", "game_batch_write", "consult_agent"),
    "s4_build_export": ("game_list_files", "game_read_file", "game_write_file", "game_patch_file", "godot_parse_check", "godot_validate_toolkit", "panelflow_control", "consult_agent"),
    "s4_final_qa": ("game_list_files", "game_read_file", "game_write_file", "godot_parse_check", "godot_gut_tests", "godot_validate_toolkit", "game_craft_audit", "cu_list_windows", "cu_inspect_ui", "consult_agent"),
    "s4_morning_report": ("game_read_file", "game_write_file", "game_craft_audit", "consult_agent"),
    "s4_release_signoff": ("game_read_file", "game_write_file", "game_craft_audit"),
}

_STAGE_INSTRUCTIONS: Dict[str, str] = {
    "s0_research": "Call research_reference on the seed brief/inspiration, synthesize original non-copying Ori/Hollow-Knight-caliber pillars into docs/RESEARCH_NOTES.md. Only consult narrative_writer/game_director if brief is ambiguous.",
    "s1_market": "Write docs/MARKET_PLAN.md covering positioning, demo funnel, and pricing using game_batch_write.",
    "s1_vision": "Write concise docs/GDD.md and docs/SCOPE_LOCK.md with 3 Design Pillars via game_batch_write.",
    "s1_design_specs": "Tune data/physics_config.json (coyote >=0.09, buffer >=0.10, jump_cut <0.85) and write docs/MECHANICS.md.",
    "s1_narrative_specs": "Author original docs/STORY_BIBLE.md, data/objectives.json, and localization/translations.csv via game_batch_write.",
    "s1_art_specs": "Update data/palettes.json and write docs/ART_BIBLE.md (foreground contrast vs desaturated parallax bg).",
    "s1_audio_specs": "Update data/audio_manifest.json (-14 LUFS) and write docs/AUDIO_SPEC.md.",
    "s1_tech_arch": "Write docs/TECH_SPEC.md mapping Toolkit* reuse & TileMapLayer; run godot_parse_check.",
    "s2_art_assets": "Generate Vertical Slice hero/enemy sprites and Biome 1 tileset via game_generate_* tools.",
    "s2_audio_assets": "Generate Biome 1 -14 LUFS seamless .ogg BGM loop via game_generate_bgm.",
    "s2_level1_design": "Write levels/level_01.json and docs/LEVEL_01_PACING.md following Kishotenketsu pacing.",
    "s2_gameplay": "Implement CharacterBody2D _physics_process FSM, combat hit-stop, and Camera2D soft-follow in src/; run godot_parse_check.",
    "s2_world_ui": "Wire scenes/levels/level_01.tscn (TileMapLayer + Parallax), HUD tr(), and run godot_parse_check.",
    "s2_qa_gate": "Run godot_parse_check, godot_gut_tests, game_craft_audit, and log results in docs/QA_REPORT.md.",
    "s2_director_gate": "Run game_craft_audit, review docs/QA_REPORT.md, and score docs/VERTICAL_SLICE_GATE.md (>=8/10).",
    "s3_content_scale": "Write levels/level_02.json and data/boss_phases.json for a 3-phase boss encounter via game_batch_write.",
    "s3_dialogue_l10n": "Update localization/translations.csv and dialogue scripts with tr() keys.",
    "s3_full_art": "Generate remaining campaign/boss sprites and verify .gdshader VFX under assets/shaders/.",
    "s3_full_audio": "Generate boss BGM loop via game_generate_bgm and verify data/audio_manifest.json.",
    "s3_world_systems": "Wire full levels, 3-phase boss FSM, atomic user:// saves, and localization; run godot_parse_check.",
    "s3_regression_qa": "Run full godot_parse_check, godot_gut_tests, game_craft_audit; write docs/QA_REGRESSION_REPORT.md.",
    "s4_release_kit": "Write store/metadata.json, docs/LICENSE_AUDIT.md, and store/PRESS_KIT.md via game_batch_write.",
    "s4_build_export": "Ensure export_presets.cfg exists cleanly and write docs/BUILD_MANIFEST.md.",
    "s4_final_qa": "Run final godot_parse_check, godot_gut_tests, game_craft_audit; write docs/RC_CERTIFICATION.md.",
    "s4_morning_report": "Verify docs/DELIVERY_REPORT.md accurately summarizes craft scores, token usage, comms, and pending gates.",
    "s4_release_signoff": "Write docs/RELEASE_CHECKLIST.md summarizing build readiness for owner sign-off.",
}


def _effective_router(brain_mode_or_frontier: str | bool = "lean_company") -> BrainRouter:
    from engine.api.routers.team import get_services  # noqa: PLC0415
    from engine.studio_team.backends.sdk import GEMINI_SECRET_REF  # noqa: PLC0415
    from engine.studio_team.schemas import Backend, BrainTarget  # noqa: PLC0415

    svc = get_services()
    if isinstance(brain_mode_or_frontier, bool):
        mode = "frontier_all" if brain_mode_or_frontier else "local_only"
    else:
        mode = (brain_mode_or_frontier or getattr(svc.settings, "default_brain_mode", "lean_company") or "lean_company").strip()
    if mode not in ("lean_company", "antigravity", "opencode", "sdk", "frontier_all", "local_only"):
        mode = "lean_company"
    gw_targets = [
        BrainTarget(backend=Backend.GATEWAY, model=e.models[0], provider_id=e.provider_id)
        for e in svc.providers.list()
        if e.models
    ]
    return BrainRouter(
        LeanCompanyProfileStore(
            svc.profiles,
            brain_mode=mode,
            agy_model=getattr(svc.settings, "agy_model", "gemini-4-hydrogen-high"),
            agy_effort=getattr(svc.settings, "agy_effort", "medium"),
            agy_enabled=bool(getattr(svc.settings, "agy_enabled", False)),
            opencode_enabled=bool(getattr(svc.settings, "opencode_enabled", False)),
            opencode_model=getattr(svc.settings, "opencode_model", "freellmapi/auto"),
            sdk_enabled=bool(svc.secrets.has(GEMINI_SECRET_REF)),
            sdk_model=getattr(svc.settings, "sdk_model", "gemini-2.5-pro"),
            gateway_targets=gw_targets,
        ),
        svc.providers,
        svc.ledger,
        svc.router._backends,
    )


def _write_stage_report(project_dir: Path, stage_key: str, payload: Dict[str, Any]) -> None:
    report_dir = project_dir / ".panelflow" / "stage_reports"
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / f"{stage_key}.json").write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")


async def _run_agent_stage(ctx: StageContext, *, task_override: Optional[str] = None, role_override: Optional[str] = None) -> Dict[str, Any]:
    proj = get_game_project(ctx.channel_id)
    if proj is None:
        raise StageError(f"unknown game project {ctx.channel_id}")
    root = Path(proj["root_dir"]).resolve()
    bus = MessageBus()
    reg = build_game_studio_registry(bus)
    brain_mode = str(ctx.params.get("brain_mode") or ("lean_company" if ctx.settings.get("prefer_frontier", True) else "local_only"))
    lean_tokens = bool(ctx.params.get("lean_tokens", True))
    router = _effective_router(brain_mode)
    rt = AgentRuntime(router, reg, agents=GAME_STUDIO_AGENTS, bus=bus)

    # Zero-token deterministic pre-scaffold + compact Dependency Contract
    prescaffold = prescaffold_stage(root, ctx.stage_key, proj)
    active_role = role_override or ctx.role
    contract = extract_stage_contract(root, ctx.stage_key, active_role)
    dossier = EMPLOYEE_DOSSIERS.get(active_role)

    from .profiles import get_studio_profile  # noqa: PLC0415

    prof = get_studio_profile("game_studio")
    profile_rules = f"\nProfile Rule: {prof['system_instructions'][:240]}" if prof and prof.get("system_instructions") else ""
    instruction = task_override or _STAGE_INSTRUCTIONS.get(ctx.stage_key, f"Complete stage {ctx.stage_key} deliverables.")
    handoff_roles = tuple(GAME_STUDIO_AGENTS.get(active_role).handoff_to) if active_role in GAME_STUDIO_AGENTS else ()
    handoff_str = ", ".join(handoff_roles) or "producer_pm"
    task = (
        f"Project: {proj['title']} ({proj['genre']}, {proj['style_preset']})\n"
        f"Brief: {(proj['seed_brief'] or proj['theme'] or 'Original 2D game')[:400]}{profile_rules}\n"
        f"Stage: {ctx.stage_key}\n"
        f"{contract}\n"
        f"Pre-scaffolded (0 tokens): {', '.join(prescaffold['scaffolded']) or 'none'}\n"
        f"Objective: {instruction}\n"
        f"Collaboration: write real deliverables via game_batch_write, consult peers/leads via consult_agent when needed, "
        f"and send a shared-knowledge handoff via send_message to [{handoff_str}] before returning final."
    )
    stage_tools = _STAGE_TOOL_SCOPES.get(ctx.stage_key)
    if stage_tools and "read_inbox" not in stage_tools:
        stage_tools = ("read_inbox", "send_message", *stage_tools)
    max_steps_cap = dossier.lean_max_steps if (lean_tokens and dossier and not task_override) else None
    max_tok_cap = dossier.max_tokens_per_turn if (lean_tokens and dossier) else None
    needs_write = ctx.stage_key not in ("s2_qa_gate", "s3_regression_qa", "s4_final_qa", "s4_morning_report")

    tok = set_active_runtime_context({"bus": bus, "router": router, "registry": reg, "agents": GAME_STUDIO_AGENTS})
    try:
        res = await rt.run(
            active_role,
            task,
            channel_id=proj["id"],
            work_order_id=ctx.work_order_id,
            stage_key=ctx.stage_key,
            brief_id=ctx.work_order_id,
            memory_project_id=proj["id"],
            max_steps=max_steps_cap,
            max_tokens=max_tok_cap,
            tools_override=stage_tools if not task_override else None,
            compact_tools=lean_tokens,
            keep_full_steps=2 if lean_tokens else None,
            max_invalid_in_a_row=4,
            require_mutation=needs_write,
        )
    finally:
        reset_active_runtime_context(tok)
    if res.status == "error":
        raise StageError(res.error or f"agent {active_role} failed at {ctx.stage_key}")
    out = {
        "stage_key": ctx.stage_key,
        "role": active_role,
        "status": res.status,
        "result": res.result,
        "steps": len(res.steps),
        "tokens_in": res.tokens_in,
        "tokens_out": res.tokens_out,
        "scaffolded": prescaffold["scaffolded"],
        "finished_at": time.time(),
    }
    _write_stage_report(root, ctx.stage_key, out)
    return out


async def _run_research_stage(ctx: StageContext) -> Dict[str, Any]:
    proj = get_game_project(ctx.channel_id)
    if proj is None:
        raise StageError(f"unknown game project {ctx.channel_id}")
    root = Path(proj["root_dir"]).resolve()
    seed = (proj.get("seed_brief") or proj.get("title") or "2D platformer").strip()
    research_out = await research_game_inspiration(
        seed,
        focus="core loop, mechanics, level pacing, risk-reward",
        project_root=root,
        save_rel_path="docs/RESEARCH_NOTES.md",
    )
    ctx_with_research = StageContext(
        work_order_id=ctx.work_order_id,
        channel_id=ctx.channel_id,
        stage_key=ctx.stage_key,
        role=ctx.role,
        params=ctx.params,
        upstream={**ctx.upstream, "research": research_out},
        brief_id=ctx.brief_id,
        rights_gated=ctx.rights_gated,
        settings=ctx.settings,
    )
    out = await _run_agent_stage(ctx_with_research)
    out["research_saved_path"] = research_out.get("saved_path")
    return out


async def _run_qa_gate(ctx: StageContext) -> Dict[str, Any]:
    proj = get_game_project(ctx.channel_id)
    if proj is None:
        raise StageError(f"unknown game project {ctx.channel_id}")
    root = Path(proj["root_dir"]).resolve()
    runner = GodotHeadlessRunner()
    autonomous = bool(ctx.params.get("autonomous", ctx.params.get("overnight", False)))
    bus = MessageBus()

    def _run_checks() -> Dict[str, Any]:
        c: Dict[str, Any] = {"craft": audit_game_craft(root)}
        try:
            c["parse"] = runner.warm_and_parse(root)
            c["gut"] = runner.run_gut_tests(root)
            c["toolkit"] = runner.run_validate_toolkit(root)
        except FileNotFoundError as exc:
            c["warning"] = str(exc)
        return c

    checks = _run_checks()
    rework_history: list[Dict[str, Any]] = []
    max_rework = 2 if autonomous else 0
    for attempt in range(1, max_rework + 1):
        parse_bad = checks.get("parse", {}).get("ok") is False
        gut_bad = checks.get("gut", {}).get("ok") is False
        craft_gaps = checks.get("craft", {}).get("gaps") or []
        enforce_craft = ctx.stage_key in ("s3_regression_qa", "s4_final_qa")
        craft_bad = enforce_craft and checks.get("craft", {}).get("score_out_of_10", 10.0) < 6.0 and bool(craft_gaps)
        if not (parse_bad or gut_bad or craft_bad):
            break
        err_diag = json.dumps(
            {
                "parse": checks.get("parse", {}).get("stderr", "")[-900:],
                "gut": checks.get("gut", {}).get("stderr", "")[-900:],
                "craft_score": checks.get("craft", {}).get("score_out_of_10"),
                "craft_gaps": craft_gaps[:4],
            }
        )
        default_dev = "godot_world_ai_dev" if ("world" in ctx.stage_key or "regression" in ctx.stage_key) else "godot_gameplay_dev"
        fix_role = (craft_gaps[0].get("owner") if (not parse_bad and not gut_bad and craft_gaps) else default_dev) or default_dev
        bus.send(
            kind="task",
            sender="qa_verifier",
            recipient=fix_role,
            channel_id=proj["id"],
            work_order_id=ctx.work_order_id,
            stage_key=ctx.stage_key,
            subject=f"QA & Craft auto-rework #{attempt} on {ctx.stage_key}",
            body={"errors": err_diag[:2500]},
        )
        await _run_agent_stage(
            ctx,
            role_override=fix_role,
            task_override=(
                f"QA & Craft verification detected issues during {ctx.stage_key} (attempt #{attempt}):\n{err_diag}\n"
                "Fix the exact listed issues cleanly (use game_batch_write if multiple files), consult godot_architect only if blocked."
            ),
        )
        checks = _run_checks()
        resolved = checks.get("parse", {}).get("ok") is not False and checks.get("gut", {}).get("ok") is not False
        rework_history.append({"stage_key": ctx.stage_key, "attempt": attempt, "fix_role": fix_role, "resolved": resolved})
        git_checkpoint(root, f"qa-rework-{attempt}: {ctx.stage_key}")

    agent_out = await _run_agent_stage(ctx)
    agent_out["checks"] = checks
    agent_out["craft_score"] = checks.get("craft", {}).get("score_out_of_10")
    agent_out["rework_history"] = rework_history
    _write_stage_report(root, ctx.stage_key, agent_out)
    git_checkpoint(root, f"qa: {ctx.stage_key} checkpoint")

    parse_failed = checks.get("parse", {}).get("ok") is False
    gut_failed = checks.get("gut", {}).get("ok") is False
    if parse_failed or gut_failed:
        raise StageError(f"QA gate {ctx.stage_key} detected Godot parse/GUT failures; rework required")
    return agent_out


def _workorder_token_summary(work_order_id: str) -> Dict[str, Any]:
    from sqlalchemy import select  # noqa: PLC0415
    from engine.database import session as db_session  # noqa: PLC0415
    from engine.studio_team.db import StudioLedgerRecord, ensure_tables  # noqa: PLC0415

    ensure_tables()
    tokens_in = tokens_out = total_calls = local_calls = 0
    cost_total = 0.0
    if work_order_id:
        with db_session.SessionLocal() as db:
            rows = db.execute(
                select(
                    StudioLedgerRecord.tokens_in,
                    StudioLedgerRecord.tokens_out,
                    StudioLedgerRecord.cost_usd,
                    StudioLedgerRecord.cloud,
                    StudioLedgerRecord.backend,
                ).where(StudioLedgerRecord.brief_id == work_order_id)
            ).all()
            for t_in, t_out, cost, cloud, backend in rows:
                total_calls += 1
                tokens_in += int(t_in or 0)
                tokens_out += int(t_out or 0)
                cost_total += float(cost or 0.0)
                if not cloud or backend == "ollama":
                    local_calls += 1
    local_pct = round((local_calls / total_calls) * 100.0, 1) if total_calls else 0.0
    return {
        "calls": total_calls,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "local_calls": local_calls,
        "local_call_pct": local_pct,
        "cost_usd": f"{cost_total:.6f}",
    }


async def _run_morning_report_stage(ctx: StageContext) -> Dict[str, Any]:
    proj = get_game_project(ctx.channel_id)
    if proj is None:
        raise StageError(f"unknown game project {ctx.channel_id}")
    root = Path(proj["root_dir"]).resolve()
    wo_store = WorkOrderStore()
    stages = wo_store.stages(ctx.work_order_id) if ctx.work_order_id else []
    comms = list_workorder_comms(proj["id"], ctx.work_order_id, limit=150)
    approvals = ApprovalStore().list(state="pending")
    approvals_proj = [a for a in approvals if a.get("channel_id") == proj["id"]]
    rework_hist = []
    for st in stages:
        res = st.get("result") or {}
        if isinstance(res, dict) and res.get("rework_history"):
            rework_hist.extend(res["rework_history"])
    craft = audit_game_craft(root)
    tok_summary = _workorder_token_summary(ctx.work_order_id or "")
    report = generate_morning_report(
        project=proj,
        work_order_id=ctx.work_order_id or "",
        stages=stages,
        comms=comms,
        approvals=approvals_proj,
        rework_history=rework_hist,
        craft_audit=craft,
        token_summary=tok_summary,
    )
    out = await _run_agent_stage(
        ctx,
        task_override=(
            "Confirm docs/DELIVERY_REPORT.md accurately summarizes the original 2D game, Ori/Hollow-Knight craft score, "
            "dependency comms, token usage, QA results, and pending owner Inbox gates."
        ),
    )
    out["morning_report"] = report
    out["delivery_report"] = report
    out["craft_audit"] = craft
    out["token_summary"] = tok_summary
    return out


async def _run_owner_gate_card(ctx: StageContext) -> Dict[str, Any]:
    agent_out = await _run_agent_stage(ctx)
    store = ApprovalStore()
    kind = "vertical_slice_gate" if ctx.stage_key == "s2_director_gate" else "release_signoff"
    title = (
        f"Vertical Slice Gate ({ctx.channel_id})"
        if kind == "vertical_slice_gate"
        else f"Release Sign-Off ({ctx.channel_id})"
    )
    card_id = store.submit(
        channel_id=ctx.channel_id,
        work_order_id=ctx.work_order_id,
        kind=kind,
        title=title,
        payload={
            "stage_key": ctx.stage_key,
            "summary": agent_out.get("result"),
            "gates": [{"gate_id": ctx.stage_key, "status": "pass", "summary": str(agent_out.get("result") or "ready")}],
        },
        requested_by=ctx.role,
    )
    agent_out["approval_card_id"] = card_id
    return agent_out


_REGISTERED = False


def register_game_studio_crew() -> None:
    """Idempotently register Game Studio roles, agents, template, and stage handlers."""
    global _REGISTERED
    if _REGISTERED:
        return
    register_crew_roles(CREW_ID, GAME_STUDIO_TIERS)
    register_crew_agents(CREW_ID, GAME_STUDIO_AGENTS)
    register_template(GAME_BUILD_2D)
    register_template(GAME_OVERNIGHT_2D)
    register_template(GAME_COMPANY_2D)
    register_stage_handler("game.research", _run_research_stage)
    register_stage_handler("game.stage", _run_agent_stage)
    register_stage_handler("game.qa_gate", _run_qa_gate)
    register_stage_handler("game.morning_report", _run_morning_report_stage)
    register_stage_handler("game.delivery_report", _run_morning_report_stage)
    register_stage_handler("game.gate_card", _run_owner_gate_card)
    _REGISTERED = True


def launch_game_work_order(
    project_id: str,
    *,
    prefer_frontier: bool = True,
    budget_usd: float = 10.0,
    overnight: bool = False,
    autonomous: bool = True,
    brain_mode: Optional[str] = None,
    lean_tokens: bool = True,
) -> Dict[str, Any]:
    """Create and enqueue a durable game studio work order for ``project_id``."""
    register_game_studio_crew()
    proj = get_game_project(project_id)
    if proj is None:
        raise ValueError(f"game project {project_id!r} not found")
    import inspect  # noqa: PLC0415
    from engine.database import session as db_session  # noqa: PLC0415
    from engine.jobs.manager import job_manager  # noqa: PLC0415
    from engine.studio_team.workorders import WorkOrderStore, enqueue_work_order, parameterise  # noqa: PLC0415

    eff_autonomous = bool(autonomous or overnight)
    tpl_name = "game_overnight_2d" if overnight else ("game_company_2d" if eff_autonomous else "game_build_2d")
    eff_mode = brain_mode or ("lean_company" if (prefer_frontier and lean_tokens) else ("frontier_all" if prefer_frontier else "local_only"))
    plan = parameterise(
        tpl_name,
        channel_id=proj["id"],
        length_s=60,
        style=proj["style_preset"] or "fantasy_handpainted",
        budget_usd=float(budget_usd),
    )
    plan["params"]["prefer_frontier"] = bool(prefer_frontier)
    plan["params"]["overnight"] = bool(overnight)
    plan["params"]["autonomous"] = eff_autonomous
    plan["params"]["brain_mode"] = eff_mode
    plan["params"]["lean_tokens"] = bool(lean_tokens)
    sig_params = inspect.signature(enqueue_work_order).parameters
    if "work_order_id" in sig_params and "plan" not in sig_params:
        from engine.database.models import Base  # noqa: PLC0415

        Base.metadata.create_all(bind=db_session.engine)
        wo_id = WorkOrderStore().create(plan)
        with db_session.SessionLocal() as db:
            _track_proj_id, job_id = enqueue_work_order(db, wo_id)
    else:
        wo_id, job_id = enqueue_work_order(plan, project_id=proj["id"], job_manager=job_manager)  # type: ignore[call-arg]
    return {
        "work_order_id": wo_id,
        "job_id": job_id,
        "project_id": proj["id"],
        "template": tpl_name,
        "overnight": bool(overnight),
        "autonomous": eff_autonomous,
        "brain_mode": eff_mode,
        "lean_tokens": bool(lean_tokens),
        "org_chart": ORG_CHART,
    }


def launch_autonomous_game_project(
    brief: str,
    *,
    title: str = "",
    target_dir: str = "",
    genre: str = "platformer",
    style_preset: str = "fantasy_handpainted",
    prefer_frontier: bool = True,
    brain_mode: str = "lean_company",
    lean_tokens: bool = True,
    budget_usd: float = 15.0,
    overnight: bool = False,
) -> Dict[str, Any]:
    """Bootstrap a 2D game project from a natural-language brief and run the 12-employee company autonomously."""
    from engine.config.settings import settings  # noqa: PLC0415

    clean_brief = (brief or "").strip()
    if not clean_brief:
        raise ValueError("brief is required for autonomous studio launch")
    derived_title = (title or "").strip() or (clean_brief.split(".")[0][:48].strip() or "Studio 2D Game")
    slug = slugify_title(derived_title)
    dest = (
        Path(target_dir).expanduser().resolve()
        if (target_dir or "").strip()
        else (Path(settings.app_data_dir) / "game_projects" / f"{slug}-{int(time.time())}").resolve()
    )
    proj = bootstrap_game_project(
        title=derived_title,
        target_dir=dest,
        genre=genre,
        theme=clean_brief[:200],
        style_preset=style_preset,
        seed_brief=clean_brief,
    )
    launched = launch_game_work_order(
        proj["id"],
        prefer_frontier=prefer_frontier,
        budget_usd=budget_usd,
        overnight=overnight,
        autonomous=True,
        brain_mode=brain_mode,
        lean_tokens=lean_tokens,
    )
    return {"project": proj, **launched}


def launch_overnight_game_project(
    brief: str,
    *,
    title: str = "",
    target_dir: str = "",
    genre: str = "platformer",
    style_preset: str = "fantasy_handpainted",
    prefer_frontier: bool = True,
    brain_mode: str = "lean_company",
    lean_tokens: bool = True,
    budget_usd: float = 15.0,
) -> Dict[str, Any]:
    """Alias for ``launch_autonomous_game_project(..., overnight=True)``."""
    return launch_autonomous_game_project(
        brief,
        title=title,
        target_dir=target_dir,
        genre=genre,
        style_preset=style_preset,
        prefer_frontier=prefer_frontier,
        brain_mode=brain_mode,
        lean_tokens=lean_tokens,
        budget_usd=budget_usd,
        overnight=True,
    )


# Ensure build_work_order_operation is imported/usable by job rehydration
__all__ = [
    "CREW_ID",
    "GAME_BUILD_2D",
    "GAME_COMPANY_2D",
    "GAME_OVERNIGHT_2D",
    "GAME_STUDIO_AGENTS",
    "GAME_STUDIO_TIERS",
    "ORG_CHART",
    "build_work_order_operation",
    "launch_autonomous_game_project",
    "launch_game_work_order",
    "launch_overnight_game_project",
    "register_game_studio_crew",
]
