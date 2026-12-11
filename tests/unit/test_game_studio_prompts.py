"""Phase 2 unit tests: Game Studio Prompt Vault, FTS5 search, safe {{var}} rendering, and asset lineage."""
from __future__ import annotations

import pytest

from engine.database import session as db_session
from engine.game_studio.prompts import (
    approve_prompt_version,
    ensure_prompt_tables,
    ensure_starter_prompts,
    get_prompt_template,
    list_asset_lineage,
    record_asset_lineage,
    register_prompt_tools,
    render_prompt_text,
    render_saved_prompt,
    save_prompt_template,
    search_prompt_templates,
)
from engine.studio_team.tools import ToolContext, ToolRegistry


def test_render_prompt_preserves_json_and_gdscript_braces():
    tpl = 'func _ready() -> void { var cfg = {"biome": "{{biome}}", "hp": {{hp}} }; }'
    rendered = render_prompt_text(tpl, {"biome": "moss_cavern", "hp": 100})
    assert '"biome": "moss_cavern"' in rendered
    assert '"hp": 100' in rendered
    assert "{{missing}}" in render_prompt_text("{{missing}} {{ok}}", {"ok": "yes"})


def test_prompt_vault_versioning_approval_search_and_lineage():
    from sqlalchemy import text as sql_text

    with db_session.SessionLocal() as db:
        ensure_prompt_tables(db.get_bind())
        db.execute(sql_text("DELETE FROM game_asset_lineage"))
        db.execute(sql_text("DELETE FROM game_prompt_versions"))
        db.execute(sql_text("DELETE FROM game_prompt_templates"))
        db.execute(sql_text("DELETE FROM game_prompt_templates_fts"))
        db.commit()
        added = ensure_starter_prompts(db)
        assert added >= 4
        # Idempotent second call
        assert ensure_starter_prompts(db) == 0

        v1 = save_prompt_template(
            db,
            slug="hero.knight.v1",
            title="Hero Knight Sprite",
            category="sprite",
            genre="metroidvania",
            style_preset="cel_anime",
            prompt_text="2D side-view {{hero_name}} knight in {{armor}} armor on #00FF00",
            negative_prompt="blurry, text",
            default_params={"seed": 42, "width": 768},
            approved=True,
            created_by="owner",
        )
        assert v1["active_version"] == 1
        assert v1["variables"] == ["hero_name", "armor"]

        # Agent submits a candidate v2 without activating/approving it
        v2 = save_prompt_template(
            db,
            slug="hero.knight.v1",
            title="Hero Knight Sprite",
            category="sprite",
            genre="metroidvania",
            style_preset="cel_anime",
            prompt_text="2D side-view {{hero_name}} knight with {{weapon}} in {{armor}} armor on #00FF00",
            approved=False,
            activate=False,
            created_by="art_vfx_director",
        )
        assert v2["version_count"] == 2
        assert v2["active_version"] == 1
        assert v2["versions"][1]["approved"] is False

        # Rendering defaults to active v1 until approved
        r1 = render_saved_prompt(db, "hero.knight.v1", {"hero_name": "Aria", "armor": "silver"})
        assert r1["version"] == 1 and "Aria" in r1["rendered_prompt"]

        # Owner approves & activates v2
        approved = approve_prompt_version(db, "hero.knight.v1", 2, activate=True)
        assert approved["active_version"] == 2
        assert approved["active"]["approved"] is True

        # FTS5 search finds it
        hits = search_prompt_templates(db, "knight armor", category="sprite")
        assert any(h["slug"] == "hero.knight.v1" for h in hits)

        # Asset lineage tracking
        lin = record_asset_lineage(
            db,
            project_id="proj_game_1",
            asset_path="assets/sprites/hero.png",
            asset_kind="sprite",
            rendered_prompt=r1["rendered_prompt"],
            role_id="art_vfx_director",
            template_id=v1["id"],
            template_version=1,
            backend="comfyui",
            model="zimage_turbo",
            seed=42,
            qa_status="passed",
        )
        assert lin["seed"] == 42 and lin["model"] == "zimage_turbo"
        rows = list_asset_lineage(db, project_id="proj_game_1")
        assert len(rows) == 1 and rows[0]["asset_path"] == "assets/sprites/hero.png"


def test_prompt_tools_register_and_execute():
    reg = ToolRegistry()
    register_prompt_tools(reg)
    assert {"prompt_search", "prompt_render", "prompt_save_variant", "prompt_record_lineage"} <= set(reg.names())

    ctx = ToolContext("art_vfx_director", channel_id="game_1")
    saved = reg.get("prompt_save_variant").func(
        ctx,
        slug="boss.golem.phase1",
        title="Boss Golem Phase 1",
        category="sprite",
        prompt_text="2D stone golem boss {{element}} core",
    )
    assert saved["approved"] is False

    # Even when inactive, search/get finds template; active version is v1 so render works
    rendered = reg.get("prompt_render").func(ctx, slug_or_id="boss.golem.phase1", variables={"element": "ember"})
    assert "ember core" in rendered["rendered_prompt"]

    lin = reg.get("prompt_record_lineage").func(
        ctx,
        project_id="proj_g1",
        asset_path="assets/sprites/boss.png",
        asset_kind="sprite",
        rendered_prompt=rendered["rendered_prompt"],
        model="zimage_turbo",
        seed=777,
    )
    assert lin["role_id"] == "art_vfx_director"
