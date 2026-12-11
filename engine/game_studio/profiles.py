"""AI Studio Profiles: isolated studio personas, crew bindings, prompt rules, and conversation scopes."""
from __future__ import annotations

from pathlib import Path
import re
import time
from typing import Any, Dict, List, Optional

from sqlalchemy import Boolean, Column, Float, String, Text, select, text

from engine.config.settings import settings
from engine.database import session as db_session
from engine.database.models import Base

_SLUG_RE = re.compile(r"[^a-z0-9_]+")


class AiStudioProfileRecord(Base):
    __tablename__ = "ai_studio_profiles"

    id = Column(String(64), primary_key=True)
    name = Column(String(128), nullable=False)
    description = Column(Text, default="", nullable=False)
    crew_id = Column(String(32), default="none", nullable=False)  # game_studio | video_crew | none
    default_template = Column(String(64), default="", nullable=False)
    chat_scope_id = Column(String(80), nullable=False, index=True)
    default_provider = Column(String(32), default="gemini", nullable=False)
    system_instructions = Column(Text, default="", nullable=False)
    workspace_dir = Column(String(1024), default="", nullable=False)
    is_builtin = Column(Boolean, default=False, nullable=False)
    is_active = Column(Boolean, default=False, nullable=False)
    created_at = Column(Float, default=time.time, nullable=False)
    updated_at = Column(Float, default=time.time, nullable=False)


BUILTIN_PROFILES: tuple[Dict[str, Any], ...] = (
    {
        "id": "game_studio",
        "name": "2D Game Studio",
        "description": "12 Godot 4.7+ agents, godot-2d-toolkit, Prompt Vault, and visual asset review.",
        "crew_id": "game_studio",
        "default_template": "game_build_2d",
        "chat_scope_id": "profile:game_studio",
        "default_provider": "gemini",
        "system_instructions": (
            "You are operating inside the 2D Game Studio profile. Focus on Godot 4.7+, TileMapLayer, "
            "static GDScript typing, godot-2d-toolkit reuse, -14 LUFS audio loops, and Prompt Vault lineage."
        ),
        "is_builtin": True,
        "is_active": True,
    },
    {
        "id": "reels_shorts",
        "name": "Reels & Shorts",
        "description": "9-role viral Shorts/Reels crew with hook craft, Z-Image stills, and FastH3/ACE-Step.",
        "crew_id": "video_crew",
        "default_template": "viral_short",
        "chat_scope_id": "profile:reels_shorts",
        "default_provider": "chatgpt",
        "system_instructions": (
            "You are operating inside the Reels & Shorts profile. Focus on 20-32s vertical 9:16 hooks, "
            "tight pacing, Z-Image Turbo stills, Qwen3-TTS narration, and -14 LUFS audio."
        ),
        "is_builtin": True,
        "is_active": False,
    },
    {
        "id": "video_longform",
        "name": "Video & Longform",
        "description": "Full original stories, anime review, and ChronoFlow multi-scene video production.",
        "crew_id": "video_crew",
        "default_template": "viral_full",
        "chat_scope_id": "profile:video_longform",
        "default_provider": "claude",
        "system_instructions": (
            "You are operating inside the Video & Longform profile. Focus on multi-scene narrative continuity, "
            "rights-safe anime/story production, and ChronoFlow NLE assembly."
        ),
        "is_builtin": True,
        "is_active": False,
    },
    {
        "id": "general_ai",
        "name": "General AI Studio",
        "description": "General cross-provider AI chat, architecture brainstorming, and memory capsules.",
        "crew_id": "none",
        "default_template": "",
        "chat_scope_id": "default",
        "default_provider": "chatgpt",
        "system_instructions": "General-purpose cross-provider AI Studio workspace.",
        "is_builtin": True,
        "is_active": False,
    },
)


def ensure_profile_tables(db_engine=None) -> None:
    target = db_engine or db_session.engine
    Base.metadata.create_all(bind=target, tables=[AiStudioProfileRecord.__table__])
    try:
        with target.connect() as conn:
            cols = {row[1] for row in conn.execute(text("PRAGMA table_info(ai_studio_profiles)")).fetchall()}
            if "workspace_dir" not in cols:
                conn.execute(text("ALTER TABLE ai_studio_profiles ADD COLUMN workspace_dir VARCHAR(1024) NOT NULL DEFAULT ''"))
                conn.commit()
    except Exception:
        pass


def _to_dict(rec: AiStudioProfileRecord) -> Dict[str, Any]:
    return {
        "id": rec.id,
        "name": rec.name,
        "description": rec.description,
        "crew_id": rec.crew_id,
        "default_template": rec.default_template,
        "chat_scope_id": rec.chat_scope_id,
        "default_provider": rec.default_provider,
        "system_instructions": rec.system_instructions,
        "workspace_dir": getattr(rec, "workspace_dir", "") or "",
        "is_builtin": bool(rec.is_builtin),
        "is_active": bool(rec.is_active),
        "created_at": rec.created_at,
        "updated_at": rec.updated_at,
    }


def ensure_builtin_profiles() -> None:
    with db_session.SessionLocal() as db:
        ensure_profile_tables(db.get_bind())
        existing_ids = {
            row[0] for row in db.execute(select(AiStudioProfileRecord.id)).all()
        }
        has_active = (
            db.execute(select(AiStudioProfileRecord.id).where(AiStudioProfileRecord.is_active.is_(True))).first()
            is not None
        )
        now = time.time()
        changed = False
        for item in BUILTIN_PROFILES:
            if item["id"] in existing_ids:
                continue
            db.add(
                AiStudioProfileRecord(
                    id=item["id"],
                    name=item["name"],
                    description=item["description"],
                    crew_id=item["crew_id"],
                    default_template=item["default_template"],
                    chat_scope_id=item["chat_scope_id"],
                    default_provider=item["default_provider"],
                    system_instructions=item["system_instructions"],
                    is_builtin=True,
                    is_active=bool(item["is_active"] and not has_active),
                    created_at=now,
                    updated_at=now,
                )
            )
            if item["is_active"]:
                has_active = True
            changed = True
        if changed:
            db.commit()


def list_studio_profiles() -> List[Dict[str, Any]]:
    ensure_builtin_profiles()
    with db_session.SessionLocal() as db:
        rows = db.execute(
            select(AiStudioProfileRecord).order_by(AiStudioProfileRecord.is_builtin.desc(), AiStudioProfileRecord.created_at.asc())
        ).scalars().all()
        return [_to_dict(r) for r in rows]


def get_studio_profile(profile_id: str) -> Optional[Dict[str, Any]]:
    ensure_builtin_profiles()
    with db_session.SessionLocal() as db:
        rec = db.get(AiStudioProfileRecord, profile_id)
        return _to_dict(rec) if rec else None


def get_active_studio_profile() -> Dict[str, Any]:
    profiles = list_studio_profiles()
    for p in profiles:
        if p["is_active"]:
            return p
    return profiles[0]


def activate_studio_profile(profile_id: str) -> Dict[str, Any]:
    ensure_builtin_profiles()
    with db_session.SessionLocal() as db:
        target = db.get(AiStudioProfileRecord, profile_id)
        if target is None:
            raise ValueError(f"studio profile {profile_id!r} not found")
        rows = db.execute(select(AiStudioProfileRecord)).scalars().all()
        now = time.time()
        for r in rows:
            r.is_active = r.id == profile_id
            if r.id == profile_id:
                r.updated_at = now
        db.commit()
        db.refresh(target)
        return _to_dict(target)


def create_studio_profile(
    *,
    name: str,
    description: str = "",
    crew_id: str = "none",
    default_template: str = "",
    default_provider: str = "chatgpt",
    system_instructions: str = "",
    workspace_dir: str = "",
    activate: bool = True,
) -> Dict[str, Any]:
    ensure_builtin_profiles()
    if crew_id not in ("game_studio", "video_crew", "none"):
        raise ValueError("crew_id must be one of game_studio, video_crew, none")
    base_slug = _SLUG_RE.sub("_", (name or "custom").strip().lower()).strip("_") or "custom_profile"
    base_slug = base_slug[:48]
    with db_session.SessionLocal() as db:
        slug = base_slug
        n = 2
        while db.get(AiStudioProfileRecord, slug) is not None:
            slug = f"{base_slug}_{n}"
            n += 1
        now = time.time()
        if activate:
            for row in db.execute(select(AiStudioProfileRecord)).scalars().all():
                row.is_active = False
        rec = AiStudioProfileRecord(
            id=slug,
            name=name.strip(),
            description=description.strip(),
            crew_id=crew_id,
            default_template=default_template.strip(),
            chat_scope_id=f"profile:{slug}",
            default_provider=default_provider.strip() or "chatgpt",
            system_instructions=system_instructions.strip(),
            workspace_dir=(workspace_dir or "").strip(),
            is_builtin=False,
            is_active=bool(activate),
            created_at=now,
            updated_at=now,
        )
        db.add(rec)
        db.commit()
        db.refresh(rec)
        return _to_dict(rec)


def update_studio_profile(
    profile_id: str,
    *,
    name: Optional[str] = None,
    description: Optional[str] = None,
    crew_id: Optional[str] = None,
    default_template: Optional[str] = None,
    default_provider: Optional[str] = None,
    system_instructions: Optional[str] = None,
    workspace_dir: Optional[str] = None,
) -> Dict[str, Any]:
    ensure_builtin_profiles()
    with db_session.SessionLocal() as db:
        rec = db.get(AiStudioProfileRecord, profile_id)
        if rec is None:
            raise ValueError(f"studio profile {profile_id!r} not found")
        if name is not None and name.strip():
            rec.name = name.strip()
        if description is not None:
            rec.description = description.strip()
        if crew_id is not None:
            if crew_id not in ("game_studio", "video_crew", "none"):
                raise ValueError("crew_id must be one of game_studio, video_crew, none")
            rec.crew_id = crew_id
        if default_template is not None:
            rec.default_template = default_template.strip()
        if default_provider is not None and default_provider.strip():
            rec.default_provider = default_provider.strip()
        if system_instructions is not None:
            rec.system_instructions = system_instructions.strip()
        if workspace_dir is not None:
            rec.workspace_dir = workspace_dir.strip()
        rec.updated_at = time.time()
        db.commit()
        db.refresh(rec)
        return _to_dict(rec)


def delete_studio_profile(profile_id: str) -> bool:
    ensure_builtin_profiles()
    with db_session.SessionLocal() as db:
        rec = db.get(AiStudioProfileRecord, profile_id)
        if rec is None:
            raise ValueError(f"studio profile {profile_id!r} not found")
        if rec.is_builtin:
            raise ValueError("built-in studio profiles cannot be deleted")
        was_active = bool(rec.is_active)
        db.delete(rec)
        db.commit()
        if was_active:
            first = db.execute(select(AiStudioProfileRecord).order_by(AiStudioProfileRecord.created_at.asc())).scalars().first()
            if first is not None:
                first.is_active = True
                db.commit()
        return True


VIDEO_CREW_TITLES: Dict[str, str] = {
    "producer": "Producer",
    "director": "Creative Director",
    "image_artist": "Visual & Image Artist",
    "animator": "Animator & Motion Lead",
    "voice_audio": "Voice & Audio Designer",
    "editor": "Video Editor",
    "quality_reviewer": "Quality Reviewer",
    "compliance_publisher": "Compliance & Publisher",
    "engineer": "Pipeline Engineer",
}

_LIVE_CHAT_AGENTS: Dict[str, Dict[str, Any]] = {}


def set_live_chat_agent(
    thread_id: str,
    *,
    role: Optional[str],
    title: Optional[str],
    crew_id: str = "none",
    provider_id: Optional[str] = None,
) -> None:
    if not role and not title:
        return
    _LIVE_CHAT_AGENTS[thread_id] = {
        "role": role or "assistant",
        "title": title or role or "Agent",
        "crew_id": crew_id,
        "provider_id": provider_id,
        "source": "chat",
        "is_working": True,
        "updated_at": time.time(),
    }


def clear_live_chat_agent(thread_id: str) -> None:
    _LIVE_CHAT_AGENTS.pop(thread_id, None)


def role_title_for_crew(role: Optional[str], crew_id: str = "game_studio") -> str:
    if not role:
        return "Game Director" if crew_id == "game_studio" else ("Creative Director" if crew_id == "video_crew" else "Assistant")
    if crew_id == "video_crew" and role in VIDEO_CREW_TITLES:
        return VIDEO_CREW_TITLES[role]
    try:
        from engine.game_studio.crew import GAME_STUDIO_AGENTS  # noqa: PLC0415

        if role in GAME_STUDIO_AGENTS:
            return GAME_STUDIO_AGENTS[role].title
    except Exception:
        pass
    if role in VIDEO_CREW_TITLES:
        return VIDEO_CREW_TITLES[role]
    return role.replace("_", " ").title()


def _crew_id_for_project_scope(project_id: Optional[str]) -> str:
    scope = (project_id or "").strip()
    if scope:
        ensure_builtin_profiles()
        for prof in list_studio_profiles():
            if prof.get("chat_scope_id") == scope:
                return str(prof.get("crew_id") or "none")
    active = get_active_studio_profile()
    return str(active.get("crew_id") or "none")


def _running_workorder_agent(preferred_crew: Optional[str] = None) -> Optional[Dict[str, Any]]:
    try:
        from engine.studio_team.workorders import WorkOrderStore  # noqa: PLC0415

        store = WorkOrderStore()
        orders = store.list(limit=15)
        for wo in orders:
            if wo.get("status") not in ("running", "queued"):
                continue
            tpl = str(wo.get("template") or "")
            wo_crew = "game_studio" if tpl.startswith("game_") else "video_crew"
            if preferred_crew and preferred_crew != "none" and wo_crew != preferred_crew:
                continue
            for st in store.stages(wo["id"]):
                if st.get("status") == "running":
                    role = str(st.get("role") or "")
                    return {
                        "role": role,
                        "title": role_title_for_crew(role, wo_crew),
                        "crew_id": wo_crew,
                        "stage_key": st.get("stage_key"),
                        "work_order_id": wo["id"],
                        "source": "work_order",
                        "is_working": True,
                    }
    except Exception:
        pass
    return None


def resolve_turn_agent(
    project_id: Optional[str],
    prompt: str = "",
    modality: str = "text",
) -> Dict[str, Any]:
    """Resolve the active crew agent role & human title handling a direct AI Studio turn."""
    crew_id = _crew_id_for_project_scope(project_id)
    live_wo = _running_workorder_agent(crew_id if crew_id != "none" else None)
    if live_wo:
        return live_wo

    low = (prompt or "").lower()
    mod = (modality or "text").lower()

    if crew_id == "game_studio":
        if mod in ("image", "image_analysis", "video_thumbnail") or any(
            k in low for k in ("sprite", "tileset", "shader", "palette", "art", "pixel", "parallax", "keyframe", "chroma")
        ):
            role = "art_vfx_director"
        elif any(k in low for k in ("audio", "music", "bgm", "sfx", "sound", "lufs", "ogg", "ace-step")):
            role = "audio_designer"
        elif any(k in low for k in ("qa", "test", "bug", "verify", "lint", "gut", "soft-lock", "compliance")):
            role = "qa_verifier"
        elif any(k in low for k in ("export", "build", "steam", "itch", "perf", "pool", "multimesh")):
            role = "godot_build_dev"
        elif any(k in low for k in ("story", "narrative", "dialogue", "lore", "ending", "tr(", "localization")):
            role = "narrative_writer"
        elif any(k in low for k in ("level", "boss", "mechanics", "kishotenketsu", "balance")):
            role = "level_designer"
        elif any(k in low for k in ("player", "coyote", "jump", "combat", "hitbox", "hurtbox", "physics", "camera")):
            role = "godot_gameplay_dev"
        elif any(k in low for k in ("tilemap", "enemy", "ai", "fsm", "save", "hud", "checkpoint")):
            role = "godot_world_ai_dev"
        elif any(k in low for k in ("tech", "architecture", "spec", "toolkit", "gdscript", "autoload", "mcp", "godot")):
            role = "godot_architect"
        else:
            role = "game_director"
        return {
            "role": role,
            "title": role_title_for_crew(role, "game_studio"),
            "crew_id": "game_studio",
            "source": "chat",
            "is_working": True,
        }

    if crew_id == "video_crew":
        if mod in ("image", "image_analysis", "video_thumbnail") or any(k in low for k in ("image", "thumbnail", "art", "frame")):
            role = "image_artist"
        elif mod == "video" or any(k in low for k in ("animate", "video", "motion", "clip", "render", "h3")):
            role = "animator"
        elif any(k in low for k in ("voice", "audio", "tts", "music", "sfx", "bgm", "sound")):
            role = "voice_audio"
        elif any(k in low for k in ("edit", "cut", "timeline", "chronoflow", "subtitle")):
            role = "editor"
        elif any(k in low for k in ("review", "qa", "anatomy", "check", "judge")):
            role = "quality_reviewer"
        elif any(k in low for k in ("publish", "upload", "youtube", "rights", "license")):
            role = "compliance_publisher"
        else:
            role = "director"
        return {
            "role": role,
            "title": role_title_for_crew(role, "video_crew"),
            "crew_id": "video_crew",
            "source": "chat",
            "is_working": True,
        }

    return {
        "role": "assistant",
        "title": "AI Studio Assistant",
        "crew_id": "none",
        "source": "chat",
        "is_working": True,
    }


def get_current_active_agent(profile_id: Optional[str] = None) -> Dict[str, Any]:
    """Return the currently working studio agent (from running work order, live chat, or profile lead)."""
    prof = get_studio_profile(profile_id) if profile_id else get_active_studio_profile()
    if prof is None:
        prof = get_active_studio_profile()
    crew_id = str(prof.get("crew_id") or "none")

    live_wo = _running_workorder_agent(crew_id if crew_id != "none" else None)
    if live_wo:
        return live_wo

    if _LIVE_CHAT_AGENTS:
        candidates = sorted(_LIVE_CHAT_AGENTS.values(), key=lambda x: x.get("updated_at", 0.0), reverse=True)
        for cand in candidates:
            if crew_id == "none" or cand.get("crew_id") == crew_id:
                return dict(cand)
        return dict(candidates[0])

    if crew_id == "game_studio":
        return {
            "role": "game_director",
            "title": "Game Director",
            "crew_id": "game_studio",
            "source": "standby",
            "is_working": False,
        }
    if crew_id == "video_crew":
        return {
            "role": "director",
            "title": "Creative Director",
            "crew_id": "video_crew",
            "source": "standby",
            "is_working": False,
        }
    return {
        "role": None,
        "title": None,
        "crew_id": "none",
        "source": "none",
        "is_working": False,
    }


def resolve_ai_studio_workspace(project_id: Optional[str], explicit_dir: Optional[str] = None) -> Path:
    """Resolve the writable workspace directory for AI Studio Agent Mode."""
    raw = (explicit_dir or "").strip()
    if raw:
        p = Path(raw).expanduser().resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p

    ensure_builtin_profiles()
    scope = (project_id or "").strip()
    matched_prof: Optional[Dict[str, Any]] = None
    for prof in list_studio_profiles():
        if scope and prof.get("chat_scope_id") == scope:
            matched_prof = prof
            break
    if matched_prof is None:
        matched_prof = get_active_studio_profile()

    prof_dir = str((matched_prof or {}).get("workspace_dir") or "").strip()
    if prof_dir:
        p = Path(prof_dir).expanduser().resolve()
        p.mkdir(parents=True, exist_ok=True)
        return p

    if (matched_prof or {}).get("crew_id") == "game_studio":
        try:
            from engine.game_studio.workspace import list_game_projects  # noqa: PLC0415

            projects = list_game_projects(limit=5)
            if projects and projects[0].get("root_dir"):
                p = Path(projects[0]["root_dir"]).resolve()
                p.mkdir(parents=True, exist_ok=True)
                return p
        except Exception:
            pass

    safe_scope = _SLUG_RE.sub("_", (matched_prof or {}).get("id") or scope or "default").strip("_") or "default"
    sandbox = (Path(settings.app_data_dir) / "ai_studio_workspaces" / safe_scope).resolve()
    sandbox.mkdir(parents=True, exist_ok=True)
    return sandbox
