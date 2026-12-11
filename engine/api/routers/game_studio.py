"""FastAPI router for PanelFlow 2D Game Studio: projects, Godot launch/verify, Prompt Vault, lineage, and crew."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from engine.config.settings import settings
from engine.database import session as db_session
from engine.game_studio.assets_review import decide_game_asset, stage_candidate_asset
from engine.game_studio.craft_audit import audit_game_craft
from engine.game_studio.crew import (
    CREW_ID,
    GAME_STUDIO_AGENTS,
    ORG_CHART,
    _workorder_token_summary,
    launch_autonomous_game_project,
    launch_game_work_order,
    launch_overnight_game_project,
    register_game_studio_crew,
)
from engine.game_studio.employees import EMPLOYEE_DOSSIERS, list_employee_dossiers
from engine.game_studio.godot_bridge import GodotHeadlessRunner
from engine.game_studio.hierarchy import list_workorder_comms
from engine.game_studio.prompts import (
    PROMPT_CATEGORIES,
    approve_prompt_version,
    ensure_starter_prompts,
    get_prompt_template,
    list_asset_lineage,
    list_prompt_templates,
    render_saved_prompt,
    save_prompt_template,
    search_prompt_templates,
)
from engine.game_studio.workspace import (
    bootstrap_game_project,
    get_game_project,
    list_game_projects,
    list_workspace_files,
    resolve_game_path,
    slugify_title,
)
from engine.studio_team.bus import MessageBus
from engine.studio_team.workorders import WorkOrderStore

router = APIRouter(prefix="/api/game-studio", tags=["game-studio"])


class CreateGameProjectBody(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    target_dir: Optional[str] = None
    genre: str = "platformer"
    theme: str = ""
    style_preset: str = "fantasy_handpainted"
    platforms: List[str] = Field(default_factory=lambda: ["windows", "web"])
    monetization: str = "premium_demo"
    seed_brief: str = ""


class LaunchWorkOrderBody(BaseModel):
    prefer_frontier: bool = True
    budget_usd: float = Field(default=10.0, ge=0.0, le=10000.0)
    overnight: bool = False
    autonomous: bool = True
    brain_mode: str = "lean_company"
    lean_tokens: bool = True


class LaunchOvernightBody(BaseModel):
    brief: str = Field(..., min_length=4, max_length=4000)
    title: str = ""
    target_dir: str = ""
    genre: str = "platformer"
    style_preset: str = "fantasy_handpainted"
    prefer_frontier: bool = True
    brain_mode: str = "lean_company"
    lean_tokens: bool = True
    budget_usd: float = Field(default=15.0, ge=0.0, le=10000.0)


class SavePromptBody(BaseModel):
    slug: str = Field(..., min_length=2, max_length=128)
    title: str = Field(..., min_length=2, max_length=200)
    category: str
    prompt_text: str = Field(..., min_length=5, max_length=8000)
    description: str = ""
    genre: str = "any"
    style_preset: str = "any"
    negative_prompt: str = ""
    system_prompt: str = ""
    default_params: Dict[str, Any] = Field(default_factory=dict)
    tags: List[str] = Field(default_factory=list)
    notes: str = ""
    approved: bool = True
    activate: bool = True


class ApprovePromptBody(BaseModel):
    version: int = Field(..., ge=1)
    activate: bool = True


class RenderPromptBody(BaseModel):
    variables: Dict[str, Any] = Field(default_factory=dict)
    version: Optional[int] = None


class StageAssetBody(BaseModel):
    asset_kind: str = Field(..., pattern="^(sprite|tileset|parallax|bgm)$")
    prompt: str = Field(..., min_length=3, max_length=4000)
    target_rel_path: str = Field(..., min_length=3, max_length=300)
    style: str = "fantasy_handpainted"
    seed: int = 101
    template_id: Optional[str] = None
    bpm: int = 96
    duration_sec: float = 24.0


class DecideAssetBody(BaseModel):
    decision: str = Field(..., pattern="^(accept|reject)$")
    reason: str = ""
    target_rel_path: Optional[str] = None
    improved_prompt: Optional[str] = None
    save_prompt_slug: Optional[str] = None
    run_diagnosis: bool = True


@router.get("/crew")
def get_game_studio_crew() -> dict:
    register_game_studio_crew()
    from engine.api.routers.team import get_services  # noqa: PLC0415

    svc = get_services()
    profiles = {p.agent_id: p for p in svc.profiles.list(crew_id=CREW_ID)}
    roles = []
    for role_id, agent in GAME_STUDIO_AGENTS.items():
        prof = profiles.get(role_id)
        primary = prof.targets[0] if prof and prof.targets else None
        dossier = EMPLOYEE_DOSSIERS.get(role_id)
        roles.append({
            "role": role_id,
            "title": agent.title,
            "job": agent.job,
            "rank": ORG_CHART.get(role_id, {}).get("rank", agent.title),
            "level": ORG_CHART.get(role_id, {}).get("level", 1),
            "reports_to": ORG_CHART.get(role_id, {}).get("reports_to"),
            "seniority": dossier.seniority if dossier else "L1_SPECIALIST",
            "experience_years": dossier.experience_years if dossier else 5,
            "core_skills": list(dossier.core_skills) if dossier else [],
            "owned_deliverables": list(dossier.owned_deliverables) if dossier else [],
            "lean_route": dossier.lean_route if dossier else "local_first",
            "max_tokens_per_turn": dossier.max_tokens_per_turn if dossier else 1400,
            "tier": prof.tier.name if prof else "T2",
            "max_steps": agent.max_steps,
            "tools": list(agent.tools),
            "handoff_to": list(agent.handoff_to),
            "allow_cloud": bool(prof.allow_cloud) if prof else False,
            "brain": {"backend": primary.backend.value, "model": primary.model} if primary else None,
        })
    return {
        "crew_id": CREW_ID,
        "roles": roles,
        "org_chart": ORG_CHART,
        "employee_dossiers": list_employee_dossiers(),
    }


@router.post("/launch-autonomous")
def api_launch_autonomous_studio(body: LaunchOvernightBody) -> dict:
    try:
        return launch_autonomous_game_project(
            body.brief,
            title=body.title,
            target_dir=body.target_dir,
            genre=body.genre,
            style_preset=body.style_preset,
            prefer_frontier=body.prefer_frontier,
            brain_mode=body.brain_mode,
            lean_tokens=body.lean_tokens,
            budget_usd=body.budget_usd,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.post("/launch-overnight")
def api_launch_overnight_studio(body: LaunchOvernightBody) -> dict:
    try:
        return launch_overnight_game_project(
            body.brief,
            title=body.title,
            target_dir=body.target_dir,
            genre=body.genre,
            style_preset=body.style_preset,
            prefer_frontier=body.prefer_frontier,
            brain_mode=body.brain_mode,
            lean_tokens=body.lean_tokens,
            budget_usd=body.budget_usd,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.get("/projects")
def api_list_game_projects() -> list:
    return list_game_projects()


@router.post("/projects")
def api_create_game_project(body: CreateGameProjectBody) -> dict:
    register_game_studio_crew()
    if body.target_dir and body.target_dir.strip():
        dest = Path(body.target_dir.strip()).expanduser()
    else:
        dest = Path(settings.app_data_dir) / "game_projects" / slugify_title(body.title)
    return bootstrap_game_project(
        title=body.title,
        target_dir=dest,
        genre=body.genre,
        theme=body.theme,
        style_preset=body.style_preset,
        platforms=body.platforms,
        monetization=body.monetization,
        seed_brief=body.seed_brief,
    )


@router.get("/projects/{project_id}")
def api_get_game_project(project_id: str) -> dict:
    proj = get_game_project(project_id)
    if proj is None:
        raise HTTPException(status_code=404, detail="game project not found")
    root = Path(proj["root_dir"])
    files = list_workspace_files(root, limit=150) if root.exists() else []
    shot_dir = root / ".panelflow" / "screenshots"
    screenshots = sorted(p.name for p in shot_dir.glob("*.png")) if shot_dir.is_dir() else []

    wo_store = WorkOrderStore()
    orders = [o for o in wo_store.list(limit=30) if o["channel_id"] == proj["id"]]
    latest_board = None
    messages: List[dict] = []
    if orders:
        latest = orders[0]
        latest_board = {
            **latest,
            "stages": wo_store.stages(latest["id"]),
        }
        messages = MessageBus().read_all("producer_pm", work_order_id=latest["id"], limit=100)

    report_dir = root / ".panelflow" / "stage_reports"
    reports: Dict[str, Any] = {}
    if report_dir.is_dir():
        for rp in sorted(report_dir.glob("*.json")):
            try:
                reports[rp.stem] = json.loads(rp.read_text(encoding="utf-8"))
            except ValueError:
                pass

    craft = audit_game_craft(root) if root.exists() else None
    token_economy = _workorder_token_summary(latest_board["id"]) if latest_board else None
    return {
        "project": proj,
        "files": files,
        "screenshots": screenshots,
        "work_order": latest_board,
        "messages": messages,
        "stage_reports": reports,
        "craft_audit": craft,
        "token_economy": token_economy,
    }


@router.post("/projects/{project_id}/launch")
def api_launch_game_work_order(project_id: str, body: LaunchWorkOrderBody) -> dict:
    try:
        return launch_game_work_order(
            project_id,
            prefer_frontier=body.prefer_frontier,
            budget_usd=body.budget_usd,
            overnight=body.overnight,
            autonomous=body.autonomous,
            brain_mode=body.brain_mode,
            lean_tokens=body.lean_tokens,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None


@router.get("/projects/{project_id}/delivery-report")
def api_get_delivery_report(project_id: str) -> dict:
    proj = get_game_project(project_id)
    if proj is None:
        raise HTTPException(status_code=404, detail="game project not found")
    root = Path(proj["root_dir"]).resolve()
    delivery_file = root / "docs" / "DELIVERY_REPORT.md"
    legacy_file = root / "docs" / "MORNING_REPORT.md"
    report_file = delivery_file if delivery_file.is_file() else legacy_file
    wo_store = WorkOrderStore()
    orders = [w for w in wo_store.list(limit=30) if w.get("channel_id") == proj["id"]]
    latest = orders[0] if orders else None
    stages = wo_store.stages(latest["id"]) if latest else []
    comms = list_workorder_comms(proj["id"], latest["id"] if latest else None, limit=120)
    return {
        "project_id": proj["id"],
        "work_order": latest,
        "stages": stages,
        "comms_count": len(comms),
        "recent_comms": comms[-12:],
        "craft_audit": audit_game_craft(root) if root.exists() else None,
        "token_economy": _workorder_token_summary(latest["id"]) if latest else None,
        "report_exists": report_file.is_file(),
        "report_md": report_file.read_text(encoding="utf-8", errors="replace") if report_file.is_file() else "",
    }


@router.post("/projects/{project_id}/craft-audit")
def api_run_craft_audit(project_id: str) -> dict:
    proj = get_game_project(project_id)
    if proj is None:
        raise HTTPException(status_code=404, detail="game project not found")
    root = Path(proj["root_dir"]).resolve()
    if not root.exists():
        raise HTTPException(status_code=404, detail="project workspace directory missing")
    return audit_game_craft(root)


@router.get("/projects/{project_id}/comms")
def api_get_project_comms(
    project_id: str,
    work_order_id: Optional[str] = None,
    limit: int = Query(default=120, ge=1, le=300),
) -> dict:
    proj = get_game_project(project_id)
    if proj is None:
        raise HTTPException(status_code=404, detail="game project not found")
    msgs = list_workorder_comms(proj["id"], work_order_id=work_order_id, limit=limit)
    return {"project_id": proj["id"], "count": len(msgs), "messages": msgs, "org_chart": ORG_CHART}


@router.get("/projects/{project_id}/morning-report")
def api_get_morning_report(project_id: str) -> dict:
    proj = get_game_project(project_id)
    if proj is None:
        raise HTTPException(status_code=404, detail="game project not found")
    root = Path(proj["root_dir"]).resolve()
    report_file = root / "docs" / "MORNING_REPORT.md"
    wo_store = WorkOrderStore()
    orders = [w for w in wo_store.list(limit=30) if w.get("channel_id") == proj["id"]]
    latest = orders[0] if orders else None
    stages = wo_store.stages(latest["id"]) if latest else []
    comms = list_workorder_comms(proj["id"], latest["id"] if latest else None, limit=120)
    return {
        "project_id": proj["id"],
        "work_order": latest,
        "stages": stages,
        "comms_count": len(comms),
        "recent_comms": comms[-12:],
        "report_exists": report_file.is_file(),
        "report_md": report_file.read_text(encoding="utf-8", errors="replace") if report_file.is_file() else "",
    }


@router.post("/projects/{project_id}/open-editor")
def api_open_godot_editor(project_id: str) -> dict:
    proj = get_game_project(project_id)
    if proj is None:
        raise HTTPException(status_code=404, detail="game project not found")
    try:
        return GodotHeadlessRunner().launch_editor(proj["root_dir"])
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None


@router.post("/projects/{project_id}/verify")
def api_verify_game_project(project_id: str) -> dict:
    proj = get_game_project(project_id)
    if proj is None:
        raise HTTPException(status_code=404, detail="game project not found")
    runner = GodotHeadlessRunner()
    try:
        parse = runner.warm_and_parse(proj["root_dir"])
        gut = runner.run_gut_tests(proj["root_dir"])
        toolkit = runner.run_validate_toolkit(proj["root_dir"])
        return {"ok": bool(parse["ok"] and gut["ok"]), "parse": parse, "gut": gut, "toolkit": toolkit}
    except FileNotFoundError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from None


@router.get("/projects/{project_id}/screenshots/{filename}")
def api_get_screenshot(project_id: str, filename: str):
    proj = get_game_project(project_id)
    if proj is None:
        raise HTTPException(status_code=404, detail="game project not found")
    try:
        path = resolve_game_path(proj["root_dir"], f".panelflow/screenshots/{filename}", for_write=False)
    except ValueError:
        raise HTTPException(status_code=400, detail="invalid screenshot filename") from None
    if not path.is_file():
        raise HTTPException(status_code=404, detail="screenshot not found")
    return FileResponse(path, media_type="image/png")


# -- Prompt Vault & Asset Lineage -----------------------------------------------------------------
@router.get("/prompts")
def api_list_prompts(
    q: str = Query(default=""),
    category: Optional[str] = Query(default=None),
    genre: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict:
    with db_session.SessionLocal() as db:
        ensure_starter_prompts(db)
        items = (
            search_prompt_templates(db, q, category=category, genre=genre, limit=limit)
            if q.strip()
            else list_prompt_templates(db, category=category, genre=genre, limit=limit)
        )
        return {"categories": list(PROMPT_CATEGORIES), "templates": items}


@router.get("/prompts/{slug_or_id}")
def api_get_prompt(slug_or_id: str) -> dict:
    with db_session.SessionLocal() as db:
        item = get_prompt_template(db, slug_or_id, include_versions=True)
        if item is None:
            raise HTTPException(status_code=404, detail="prompt template not found")
        return item


@router.post("/prompts")
def api_save_prompt(body: SavePromptBody) -> dict:
    with db_session.SessionLocal() as db:
        try:
            return save_prompt_template(
                db,
                slug=body.slug,
                title=body.title,
                category=body.category,
                prompt_text=body.prompt_text,
                description=body.description,
                genre=body.genre,
                style_preset=body.style_preset,
                negative_prompt=body.negative_prompt,
                system_prompt=body.system_prompt,
                default_params=body.default_params,
                tags=body.tags,
                notes=body.notes,
                approved=body.approved,
                activate=body.activate,
                created_by="owner",
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None


@router.post("/prompts/{slug_or_id}/approve")
def api_approve_prompt(slug_or_id: str, body: ApprovePromptBody) -> dict:
    with db_session.SessionLocal() as db:
        try:
            return approve_prompt_version(db, slug_or_id, body.version, activate=body.activate)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from None


@router.post("/prompts/{slug_or_id}/render")
def api_render_prompt(slug_or_id: str, body: RenderPromptBody) -> dict:
    with db_session.SessionLocal() as db:
        try:
            return render_saved_prompt(db, slug_or_id, body.variables, version=body.version)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from None


@router.get("/lineage")
def api_list_lineage(
    project_id: Optional[str] = Query(default=None),
    asset_kind: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> list:
    with db_session.SessionLocal() as db:
        return list_asset_lineage(db, project_id=project_id, asset_kind=asset_kind, limit=limit)


@router.get("/projects/{project_id}/assets")
def api_list_project_assets(
    project_id: str,
    qa_status: Optional[str] = Query(default=None),
    limit: int = Query(default=80, ge=1, le=200),
) -> list:
    proj = get_game_project(project_id)
    if proj is None:
        raise HTTPException(status_code=404, detail="game project not found")
    with db_session.SessionLocal() as db:
        rows = list_asset_lineage(db, project_id=proj["id"], limit=limit)
    if qa_status:
        rows = [r for r in rows if r["qa_status"] == qa_status]
    return rows


@router.post("/projects/{project_id}/assets/generate")
def api_stage_project_asset(project_id: str, body: StageAssetBody) -> dict:
    try:
        return stage_candidate_asset(
            project_id=project_id,
            asset_kind=body.asset_kind,
            subject_or_prompt=body.prompt,
            target_rel_path=body.target_rel_path,
            style=body.style,
            seed=body.seed,
            template_id=body.template_id,
            bpm=body.bpm,
            duration_sec=body.duration_sec,
        )
    except ValueError as exc:
        code = 404 if "not found" in str(exc) else 422
        raise HTTPException(status_code=code, detail=str(exc)) from None


@router.post("/assets/{lineage_id}/decide")
def api_decide_project_asset(lineage_id: str, body: DecideAssetBody) -> dict:
    try:
        return decide_game_asset(
            lineage_id,
            decision=body.decision,
            reason=body.reason,
            target_rel_path=body.target_rel_path,
            improved_prompt=body.improved_prompt,
            save_prompt_slug=body.save_prompt_slug,
            run_diagnosis=body.run_diagnosis,
        )
    except ValueError as exc:
        code = 404 if "not found" in str(exc) else 422
        raise HTTPException(status_code=code, detail=str(exc)) from None


@router.get("/projects/{project_id}/asset-file")
def api_get_project_asset_file(project_id: str, path: str = Query(..., min_length=1)):
    proj = get_game_project(project_id)
    if proj is None:
        raise HTTPException(status_code=404, detail="game project not found")
    try:
        resolved = resolve_game_path(proj["root_dir"], path, for_write=False)
    except ValueError:
        raise HTTPException(status_code=400, detail="invalid asset path") from None
    if not resolved.is_file():
        raise HTTPException(status_code=404, detail="asset file not found")
    ext = resolved.suffix.lower()
    media = {
        ".png": "image/png",
        ".webp": "image/webp",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".ogg": "audio/ogg",
        ".wav": "audio/wav",
    }.get(ext, "application/octet-stream")
    return FileResponse(resolved, media_type=media)
