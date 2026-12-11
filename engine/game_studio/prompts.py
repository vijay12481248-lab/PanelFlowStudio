"""Prompt Vault & Asset Lineage for PanelFlow 2D Game Studio.

Stores versioned prompt templates (role prompts, sprite/tileset/shader/level/audio prompts),
renders ``{{variable}}`` templates safely (without breaking JSON/GDScript braces), indexes them
with SQLite FTS5, and records exact prompt-to-asset lineage (model, seed, params, QA status).
"""
from __future__ import annotations

import re
import time
import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    select,
    text as sql,
)
from sqlalchemy.orm import Session, relationship

from engine.database import session as db_session
from engine.database.models import Base
from engine.studio_team.tools import ToolContext, ToolRegistry, ToolSpec

_VAR_RE = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\s*\}\}")
_FTS_TOKEN_RE = re.compile(r"[A-Za-z0-9_]{2,}")

PROMPT_CATEGORIES = (
    "role",
    "sprite",
    "tileset",
    "parallax",
    "shader",
    "level",
    "dialogue",
    "music",
    "sfx",
    "voice",
    "qa",
)


class GamePromptTemplateRecord(Base):
    __tablename__ = "game_prompt_templates"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    slug = Column(String(128), unique=True, nullable=False, index=True)
    title = Column(String(200), nullable=False)
    category = Column(String(32), nullable=False, index=True)
    description = Column(Text, default="", nullable=False)
    genre = Column(String(64), default="any", nullable=False, index=True)
    style_preset = Column(String(64), default="any", nullable=False)
    variables_json = Column(JSON, default=list, nullable=False)
    tags_json = Column(JSON, default=list, nullable=False)
    active_version = Column(Integer, default=1, nullable=False)
    created_at = Column(Float, default=time.time, nullable=False)
    updated_at = Column(Float, default=time.time, nullable=False)

    versions = relationship(
        "GamePromptVersionRecord",
        back_populates="template",
        cascade="all, delete-orphan",
        order_by="GamePromptVersionRecord.version",
    )


class GamePromptVersionRecord(Base):
    __tablename__ = "game_prompt_versions"
    __table_args__ = (UniqueConstraint("template_id", "version", name="uq_game_prompt_ver"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    template_id = Column(
        String(36),
        ForeignKey("game_prompt_templates.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version = Column(Integer, nullable=False)
    prompt_text = Column(Text, nullable=False)
    negative_prompt = Column(Text, default="", nullable=False)
    system_prompt = Column(Text, default="", nullable=False)
    default_params_json = Column(JSON, default=dict, nullable=False)
    notes = Column(Text, default="", nullable=False)
    approved = Column(Boolean, default=False, nullable=False)
    created_by = Column(String(64), default="owner", nullable=False)
    created_at = Column(Float, default=time.time, nullable=False)

    template = relationship("GamePromptTemplateRecord", back_populates="versions")


class GameAssetLineageRecord(Base):
    __tablename__ = "game_asset_lineage"

    id = Column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    project_id = Column(String(64), nullable=False, index=True)
    work_order_id = Column(String(64), nullable=True, index=True)
    stage_key = Column(String(64), nullable=True)
    role_id = Column(String(64), default="", nullable=False)
    asset_path = Column(String(512), nullable=False, index=True)
    asset_kind = Column(String(32), nullable=False, index=True)
    template_id = Column(String(36), nullable=True, index=True)
    template_version = Column(Integer, nullable=True)
    rendered_prompt = Column(Text, default="", nullable=False)
    negative_prompt = Column(Text, default="", nullable=False)
    backend = Column(String(64), default="", nullable=False)
    model = Column(String(128), default="", nullable=False)
    seed = Column(Integer, nullable=True)
    params_json = Column(JSON, default=dict, nullable=False)
    qa_status = Column(String(24), default="pending", nullable=False)
    approved_by_owner = Column(Boolean, default=False, nullable=False)
    created_at = Column(Float, default=time.time, nullable=False)


_PROMPT_TABLES = [
    GamePromptTemplateRecord.__table__,
    GamePromptVersionRecord.__table__,
    GameAssetLineageRecord.__table__,
]


def ensure_prompt_tables(db_engine=None) -> None:
    target = db_engine or db_session.engine
    Base.metadata.create_all(bind=target, tables=_PROMPT_TABLES)
    with target.begin() as conn:
        conn.exec_driver_sql(
            "CREATE VIRTUAL TABLE IF NOT EXISTS game_prompt_templates_fts "
            "USING fts5(template_id UNINDEXED, slug, title, category, genre, style_preset, prompt_text)"
        )


def extract_variables(text: str) -> List[str]:
    seen: List[str] = []
    for match in _VAR_RE.findall(text or ""):
        if match not in seen:
            seen.append(match)
    return seen


def render_prompt_text(template_text: str, variables: Optional[Dict[str, Any]] = None) -> str:
    """Substitute ``{{var}}`` tokens safely without touching single braces."""
    vars_map = variables or {}

    def _sub(match: re.Match[str]) -> str:
        name = match.group(1)
        if name in vars_map and vars_map[name] is not None:
            return str(vars_map[name])
        return match.group(0)

    return _VAR_RE.sub(_sub, template_text or "")


def _fts_upsert(db: Session, tpl: GamePromptTemplateRecord, prompt_text: str) -> None:
    db.execute(sql("DELETE FROM game_prompt_templates_fts WHERE template_id = :tid"), {"tid": tpl.id})
    db.execute(
        sql(
            "INSERT INTO game_prompt_templates_fts "
            "(template_id, slug, title, category, genre, style_preset, prompt_text) "
            "VALUES (:tid, :slug, :title, :cat, :genre, :style, :body)"
        ),
        {
            "tid": tpl.id,
            "slug": tpl.slug,
            "title": tpl.title,
            "cat": tpl.category,
            "genre": tpl.genre,
            "style": tpl.style_preset,
            "body": prompt_text,
        },
    )


def _version_dict(v: GamePromptVersionRecord) -> Dict[str, Any]:
    return {
        "id": v.id,
        "template_id": v.template_id,
        "version": v.version,
        "prompt_text": v.prompt_text,
        "negative_prompt": v.negative_prompt,
        "system_prompt": v.system_prompt,
        "default_params": v.default_params_json or {},
        "notes": v.notes,
        "approved": bool(v.approved),
        "created_by": v.created_by,
        "created_at": v.created_at,
    }


def _template_dict(tpl: GamePromptTemplateRecord, *, include_versions: bool = False) -> Dict[str, Any]:
    versions = sorted(tpl.versions or [], key=lambda x: x.version)
    active = next((v for v in versions if v.version == tpl.active_version), versions[-1] if versions else None)
    out: Dict[str, Any] = {
        "id": tpl.id,
        "slug": tpl.slug,
        "title": tpl.title,
        "category": tpl.category,
        "description": tpl.description,
        "genre": tpl.genre,
        "style_preset": tpl.style_preset,
        "variables": tpl.variables_json or [],
        "tags": tpl.tags_json or [],
        "active_version": tpl.active_version,
        "active": _version_dict(active) if active else None,
        "version_count": len(versions),
        "created_at": tpl.created_at,
        "updated_at": tpl.updated_at,
    }
    if include_versions:
        out["versions"] = [_version_dict(v) for v in versions]
    return out


def _lineage_dict(rec: GameAssetLineageRecord) -> Dict[str, Any]:
    return {
        "id": rec.id,
        "project_id": rec.project_id,
        "work_order_id": rec.work_order_id,
        "stage_key": rec.stage_key,
        "role_id": rec.role_id,
        "asset_path": rec.asset_path,
        "asset_kind": rec.asset_kind,
        "template_id": rec.template_id,
        "template_version": rec.template_version,
        "rendered_prompt": rec.rendered_prompt,
        "negative_prompt": rec.negative_prompt,
        "backend": rec.backend,
        "model": rec.model,
        "seed": rec.seed,
        "params": rec.params_json or {},
        "qa_status": rec.qa_status,
        "approved_by_owner": bool(rec.approved_by_owner),
        "created_at": rec.created_at,
    }


def save_prompt_template(
    db: Session,
    *,
    slug: str,
    title: str,
    category: str,
    prompt_text: str,
    description: str = "",
    genre: str = "any",
    style_preset: str = "any",
    negative_prompt: str = "",
    system_prompt: str = "",
    default_params: Optional[Dict[str, Any]] = None,
    tags: Optional[List[str]] = None,
    notes: str = "",
    approved: bool = False,
    activate: bool = True,
    created_by: str = "owner",
) -> Dict[str, Any]:
    ensure_prompt_tables(db.get_bind())
    clean_slug = slug.strip().lower().replace(" ", "_")
    if not clean_slug:
        raise ValueError("slug is required")
    if category not in PROMPT_CATEGORIES:
        raise ValueError(f"category must be one of {', '.join(PROMPT_CATEGORIES)}")
    if not prompt_text.strip():
        raise ValueError("prompt_text is required")

    now = time.time()
    vars_found = extract_variables(f"{system_prompt}\n{prompt_text}\n{negative_prompt}")
    tpl = db.execute(select(GamePromptTemplateRecord).where(GamePromptTemplateRecord.slug == clean_slug)).scalar_one_or_none()
    if tpl is None:
        tpl = GamePromptTemplateRecord(
            id=str(uuid.uuid4()),
            slug=clean_slug,
            title=title.strip() or clean_slug,
            category=category,
            description=description,
            genre=genre or "any",
            style_preset=style_preset or "any",
            variables_json=vars_found,
            tags_json=list(tags or []),
            active_version=1,
            created_at=now,
            updated_at=now,
        )
        db.add(tpl)
        db.flush()
        next_ver = 1
    else:
        max_ver = max((v.version for v in (tpl.versions or [])), default=0)
        next_ver = max_ver + 1
        tpl.title = title.strip() or tpl.title
        tpl.category = category
        if description:
            tpl.description = description
        tpl.genre = genre or tpl.genre
        tpl.style_preset = style_preset or tpl.style_preset
        tpl.variables_json = vars_found
        if tags is not None:
            tpl.tags_json = list(tags)
        tpl.updated_at = now
        if activate:
            tpl.active_version = next_ver

    ver = GamePromptVersionRecord(
        template_id=tpl.id,
        version=next_ver,
        prompt_text=prompt_text,
        negative_prompt=negative_prompt or "",
        system_prompt=system_prompt or "",
        default_params_json=dict(default_params or {}),
        notes=notes,
        approved=bool(approved),
        created_by=created_by or "owner",
        created_at=now,
    )
    db.add(ver)
    db.flush()
    db.refresh(tpl)
    _fts_upsert(db, tpl, f"{prompt_text}\n{system_prompt}")
    db.commit()
    db.refresh(tpl)
    return _template_dict(tpl, include_versions=True)


def get_prompt_template(db: Session, slug_or_id: str, *, include_versions: bool = True) -> Optional[Dict[str, Any]]:
    ensure_prompt_tables(db.get_bind())
    tpl = db.execute(
        select(GamePromptTemplateRecord).where(
            (GamePromptTemplateRecord.id == slug_or_id) | (GamePromptTemplateRecord.slug == slug_or_id)
        )
    ).scalar_one_or_none()
    if tpl is None:
        return None
    return _template_dict(tpl, include_versions=include_versions)


def list_prompt_templates(
    db: Session,
    *,
    category: Optional[str] = None,
    genre: Optional[str] = None,
    limit: int = 50,
) -> List[Dict[str, Any]]:
    ensure_prompt_tables(db.get_bind())
    stmt = select(GamePromptTemplateRecord).order_by(GamePromptTemplateRecord.updated_at.desc())
    if category:
        stmt = stmt.where(GamePromptTemplateRecord.category == category)
    if genre:
        stmt = stmt.where(GamePromptTemplateRecord.genre == genre)
    rows = db.execute(stmt.limit(max(1, min(int(limit), 200)))).scalars().all()
    return [_template_dict(r, include_versions=False) for r in rows]


def search_prompt_templates(
    db: Session,
    query: str,
    *,
    category: Optional[str] = None,
    genre: Optional[str] = None,
    limit: int = 10,
) -> List[Dict[str, Any]]:
    ensure_prompt_tables(db.get_bind())
    tokens = _FTS_TOKEN_RE.findall(query or "")
    if not tokens:
        return list_prompt_templates(db, category=category, genre=genre, limit=limit)
    fts_query = " OR ".join(f'"{t}"' for t in tokens[:10])
    where = ["game_prompt_templates_fts MATCH :q"]
    params: Dict[str, Any] = {"q": fts_query, "lim": max(1, min(int(limit), 50))}
    if category:
        where.append("category = :cat")
        params["cat"] = category
    if genre:
        where.append("genre = :genre")
        params["genre"] = genre
    rows = db.execute(
        sql(
            f"SELECT template_id FROM game_prompt_templates_fts "
            f"WHERE {' AND '.join(where)} ORDER BY bm25(game_prompt_templates_fts) LIMIT :lim"
        ),
        params,
    ).fetchall()
    out: List[Dict[str, Any]] = []
    for (tid,) in rows:
        item = get_prompt_template(db, tid, include_versions=False)
        if item is not None:
            out.append(item)
    return out


def approve_prompt_version(
    db: Session,
    slug_or_id: str,
    version: int,
    *,
    activate: bool = True,
) -> Dict[str, Any]:
    ensure_prompt_tables(db.get_bind())
    tpl = db.execute(
        select(GamePromptTemplateRecord).where(
            (GamePromptTemplateRecord.id == slug_or_id) | (GamePromptTemplateRecord.slug == slug_or_id)
        )
    ).scalar_one_or_none()
    if tpl is None:
        raise ValueError(f"prompt template {slug_or_id!r} not found")
    ver = next((v for v in tpl.versions if v.version == version), None)
    if ver is None:
        raise ValueError(f"version {version} not found for {slug_or_id!r}")
    ver.approved = True
    if activate:
        tpl.active_version = version
        _fts_upsert(db, tpl, f"{ver.prompt_text}\n{ver.system_prompt}")
    tpl.updated_at = time.time()
    db.commit()
    db.refresh(tpl)
    return _template_dict(tpl, include_versions=True)


def render_saved_prompt(
    db: Session,
    slug_or_id: str,
    variables: Optional[Dict[str, Any]] = None,
    *,
    version: Optional[int] = None,
) -> Dict[str, Any]:
    tpl = get_prompt_template(db, slug_or_id, include_versions=True)
    if tpl is None:
        raise ValueError(f"prompt template {slug_or_id!r} not found")
    versions = tpl.get("versions") or []
    target_v = version if version is not None else tpl["active_version"]
    chosen = next((v for v in versions if v["version"] == target_v), tpl.get("active"))
    if chosen is None:
        raise ValueError(f"no version found for {slug_or_id!r}")
    return {
        "template_id": tpl["id"],
        "slug": tpl["slug"],
        "version": chosen["version"],
        "rendered_prompt": render_prompt_text(chosen["prompt_text"], variables),
        "rendered_negative": render_prompt_text(chosen["negative_prompt"], variables),
        "rendered_system": render_prompt_text(chosen["system_prompt"], variables),
        "default_params": chosen["default_params"],
    }


def record_asset_lineage(
    db: Session,
    *,
    project_id: str,
    asset_path: str,
    asset_kind: str,
    rendered_prompt: str,
    role_id: str = "",
    work_order_id: Optional[str] = None,
    stage_key: Optional[str] = None,
    template_id: Optional[str] = None,
    template_version: Optional[int] = None,
    negative_prompt: str = "",
    backend: str = "",
    model: str = "",
    seed: Optional[int] = None,
    params: Optional[Dict[str, Any]] = None,
    qa_status: str = "pending",
    approved_by_owner: bool = False,
) -> Dict[str, Any]:
    ensure_prompt_tables(db.get_bind())
    rec = GameAssetLineageRecord(
        id=str(uuid.uuid4()),
        project_id=project_id,
        work_order_id=work_order_id,
        stage_key=stage_key,
        role_id=role_id,
        asset_path=asset_path,
        asset_kind=asset_kind,
        template_id=template_id,
        template_version=template_version,
        rendered_prompt=rendered_prompt,
        negative_prompt=negative_prompt or "",
        backend=backend,
        model=model,
        seed=seed,
        params_json=dict(params or {}),
        qa_status=qa_status,
        approved_by_owner=bool(approved_by_owner),
        created_at=time.time(),
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return _lineage_dict(rec)


def list_asset_lineage(
    db: Session,
    *,
    project_id: Optional[str] = None,
    asset_kind: Optional[str] = None,
    limit: int = 50,
) -> List[Dict[str, Any]]:
    ensure_prompt_tables(db.get_bind())
    stmt = select(GameAssetLineageRecord).order_by(GameAssetLineageRecord.created_at.desc())
    if project_id:
        stmt = stmt.where(GameAssetLineageRecord.project_id == project_id)
    if asset_kind:
        stmt = stmt.where(GameAssetLineageRecord.asset_kind == asset_kind)
    rows = db.execute(stmt.limit(max(1, min(int(limit), 200)))).scalars().all()
    return [_lineage_dict(r) for r in rows]


_STARTER_TEMPLATES = (
    {
        "slug": "sprite.character.side_scroller",
        "title": "Side-Scroller Character Sprite",
        "category": "sprite",
        "genre": "platformer",
        "style_preset": "fantasy_handpainted",
        "prompt_text": (
            "full-body 2D side-scroller {{role}} standing on a single baseline facing right, "
            "{{subject}}, {{style_details}}, isolated on solid #00FF00 chroma green background, "
            "wide empty margin all around, crisp silhouette, no text"
        ),
        "default_params": {"workflow_id": "zimage_turbo", "width": 768, "height": 768, "chroma_hex": "#00FF00"},
        "notes": "Starter template aligned with engine/game_assets/pipeline.py",
    },
    {
        "slug": "tileset.biome.seamless",
        "title": "Seamless Biome Terrain Tileset",
        "category": "tileset",
        "genre": "any",
        "style_preset": "fantasy_handpainted",
        "prompt_text": (
            "modular 2D game platformer terrain surface texture, {{biome}} {{surface}}, "
            "{{style_details}}, flat orthographic front view, edge-to-edge seamless pattern, no sky, no characters"
        ),
        "default_params": {"workflow_id": "zimage_turbo", "make_seamless": True, "width": 768, "height": 768},
        "notes": "Starter seamless tileset prompt",
    },
    {
        "slug": "bgm.loop.acestep",
        "title": "Loopable Game BGM (ACE-Step 1.5)",
        "category": "music",
        "genre": "any",
        "style_preset": "warm_orchestral",
        "prompt_text": (
            "warm cohesive 2D game {{mood}} theme, {{instruments}}, steady {{bpm}} BPM groove, "
            "smooth melodic phrasing suitable for seamless looping"
        ),
        "default_params": {"model": "acestep-v15-sft", "inference_steps": 50, "use_adg": True, "guidance_scale": 7.5, "thinking": True},
        "notes": "Follows ACE-Step 1.5 SFT warm loop prompt hygiene (-14 LUFS)",
    },
    {
        "slug": "level.kishotenketsu.json",
        "title": "Kishotenketsu 2D Level Layout Spec",
        "category": "level",
        "genre": "platformer",
        "style_preset": "any",
        "prompt_text": (
            "Design level {{level_id}} for {{game_title}} ({{biome}}) following 4-beat Kishotenketsu pacing: "
            "Introduction (safe mechanic teach), Development (variation), Twist (escalation), Resolution (goal/reward). "
            "Reference Toolkit* classes and TileMapLayer coords only."
        ),
        "default_params": {"format": "json"},
        "notes": "Level JSON layout specification prompt",
    },
    {
        "slug": "shader.hit_flash.canvas_item",
        "title": "Godot 4 CanvasItem Hit-Flash Shader",
        "category": "shader",
        "genre": "any",
        "style_preset": "any",
        "prompt_text": (
            "Write a Godot 4.3+ `shader_type canvas_item;` shader implementing {{effect_name}} "
            "with uniform parameters, zero branching hot-paths, and clean pixel-art alpha preservation."
        ),
        "default_params": {"engine": "godot_4.7"},
        "notes": "CanvasItem shader prompt template",
    },
)


def ensure_starter_prompts(db: Session) -> int:
    """Seed starter templates once if the vault is empty. Returns count added."""
    ensure_prompt_tables(db.get_bind())
    existing = db.execute(select(GamePromptTemplateRecord.id).limit(1)).first()
    if existing is not None:
        return 0
    added = 0
    for item in _STARTER_TEMPLATES:
        save_prompt_template(db, approved=True, created_by="system", **item)
        added += 1
    return added


def register_prompt_tools(registry: ToolRegistry) -> None:
    """Register read/render/save-variant/lineage prompt tools for Game Studio agents."""

    def prompt_search(ctx: ToolContext, query: str, category: str = "", genre: str = "", limit: int = 5) -> dict:
        with db_session.SessionLocal() as db:
            items = search_prompt_templates(db, query, category=category or None, genre=genre or None, limit=limit)
            return {"count": len(items), "templates": items}

    registry.register(
        ToolSpec(
            name="prompt_search",
            description="Search saved reusable game prompt templates in the Prompt Vault via FTS5.",
            params={
                "type": "object",
                "required": ["query"],
                "properties": {
                    "query": {"type": "string", "minLength": 2, "maxLength": 200},
                    "category": {"type": "string", "maxLength": 32},
                    "genre": {"type": "string", "maxLength": 64},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 15},
                },
            },
            func=prompt_search,
            max_result_chars=3500,
        )
    )

    def prompt_render(ctx: ToolContext, slug_or_id: str, variables: Optional[dict] = None, version: Optional[int] = None) -> dict:
        with db_session.SessionLocal() as db:
            return render_saved_prompt(db, slug_or_id, variables or {}, version=version)

    registry.register(
        ToolSpec(
            name="prompt_render",
            description="Render a saved Prompt Vault template with {{variables}} for reproducible generation.",
            params={
                "type": "object",
                "required": ["slug_or_id"],
                "properties": {
                    "slug_or_id": {"type": "string", "minLength": 1, "maxLength": 128},
                    "variables": {"type": "object"},
                    "version": {"type": "integer", "minimum": 1},
                },
            },
            func=prompt_render,
            max_result_chars=3500,
        )
    )

    def prompt_save_variant(
        ctx: ToolContext,
        slug: str,
        title: str,
        category: str,
        prompt_text: str,
        genre: str = "any",
        style_preset: str = "any",
        negative_prompt: str = "",
        notes: str = "",
    ) -> dict:
        with db_session.SessionLocal() as db:
            # Agent-saved variants are always pending owner approval (`approved=False`, `activate=False`)
            saved = save_prompt_template(
                db,
                slug=slug,
                title=title,
                category=category,
                prompt_text=prompt_text,
                genre=genre,
                style_preset=style_preset,
                negative_prompt=negative_prompt,
                notes=notes,
                approved=False,
                activate=False,
                created_by=ctx.agent_id,
            )
            return {
                "id": saved["id"],
                "slug": saved["slug"],
                "version_count": saved["version_count"],
                "approved": False,
            }

    registry.register(
        ToolSpec(
            name="prompt_save_variant",
            description="Save a new candidate prompt template or version to the Prompt Vault (pending owner approval).",
            params={
                "type": "object",
                "required": ["slug", "title", "category", "prompt_text"],
                "properties": {
                    "slug": {"type": "string", "minLength": 2, "maxLength": 128},
                    "title": {"type": "string", "minLength": 2, "maxLength": 200},
                    "category": {"type": "string", "enum": list(PROMPT_CATEGORIES)},
                    "prompt_text": {"type": "string", "minLength": 5, "maxLength": 4000},
                    "genre": {"type": "string", "maxLength": 64},
                    "style_preset": {"type": "string", "maxLength": 64},
                    "negative_prompt": {"type": "string", "maxLength": 2000},
                    "notes": {"type": "string", "maxLength": 1000},
                },
            },
            func=prompt_save_variant,
        )
    )

    def prompt_record_lineage(
        ctx: ToolContext,
        project_id: str,
        asset_path: str,
        asset_kind: str,
        rendered_prompt: str,
        model: str = "",
        backend: str = "",
        seed: Optional[int] = None,
        template_id: str = "",
        qa_status: str = "pending",
    ) -> dict:
        with db_session.SessionLocal() as db:
            return record_asset_lineage(
                db,
                project_id=project_id,
                asset_path=asset_path,
                asset_kind=asset_kind,
                rendered_prompt=rendered_prompt,
                role_id=ctx.agent_id,
                work_order_id=ctx.work_order_id,
                stage_key=ctx.stage_key,
                template_id=template_id or None,
                backend=backend,
                model=model,
                seed=seed,
                qa_status=qa_status,
                approved_by_owner=False,
            )

    registry.register(
        ToolSpec(
            name="prompt_record_lineage",
            description="Record exact prompt, model, and seed lineage for a generated game asset.",
            params={
                "type": "object",
                "required": ["project_id", "asset_path", "asset_kind", "rendered_prompt"],
                "properties": {
                    "project_id": {"type": "string", "minLength": 1, "maxLength": 64},
                    "asset_path": {"type": "string", "minLength": 1, "maxLength": 512},
                    "asset_kind": {"type": "string", "minLength": 2, "maxLength": 32},
                    "rendered_prompt": {"type": "string", "minLength": 1, "maxLength": 4000},
                    "model": {"type": "string", "maxLength": 128},
                    "backend": {"type": "string", "maxLength": 64},
                    "seed": {"type": "integer"},
                    "template_id": {"type": "string", "maxLength": 36},
                    "qa_status": {"type": "string", "enum": ["pending", "passed", "failed", "reworked"]},
                },
            },
            func=prompt_record_lineage,
        )
    )
