"""FastAPI router for PanelFlow Unified Cross-Provider Chat, Capsules, Search, and Portable Sync."""
from __future__ import annotations

import asyncio
import base64
import json
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from engine.database.session import get_db
from engine.memory.capsule import compile_prompt_for_provider
from engine.memory.distiller import distill_thread_capsule
from engine.memory.media_analysis import resolve_media_file, save_uploaded_media
from engine.memory.orchestrator import ChatOrchestrator
from engine.memory.portable_sync import (
    default_portable_dir,
    export_portable_snapshot,
    import_portable_snapshot,
)
from engine.memory.store import (
    create_thread,
    delete_thread,
    ensure_memory_tables,
    get_capsule,
    get_thread,
    list_decisions,
    list_thread_cursors,
    list_threads,
    list_turns,
    record_decision,
    reset_provider_cooldown_global,
    search_turns_fts,
    update_thread,
    upsert_capsule,
)

router = APIRouter(prefix="/api/chat", tags=["unified-chat"])

_ACTIVE_THREAD_TASKS: Dict[str, set[asyncio.Task[Any]]] = {}


def _track_thread_task(thread_id: str, task: asyncio.Task[Any]) -> None:
    _ACTIVE_THREAD_TASKS.setdefault(thread_id, set()).add(task)


def _untrack_thread_task(thread_id: str, task: asyncio.Task[Any]) -> None:
    bucket = _ACTIVE_THREAD_TASKS.get(thread_id)
    if bucket:
        bucket.discard(task)
        if not bucket:
            _ACTIVE_THREAD_TASKS.pop(thread_id, None)

_default_orchestrator = ChatOrchestrator()


def get_orchestrator() -> ChatOrchestrator:
    return _default_orchestrator


class CreateThreadRequest(BaseModel):
    title: str = Field(default="Untitled Session", min_length=1, max_length=255)
    project_id: str = Field(default="default", min_length=1, max_length=64)
    active_provider: str = Field(default="chatgpt", min_length=1, max_length=32)
    fallback_chain: Optional[List[str]] = None
    auto_failover: bool = True
    objective: str = ""


class SendMessageRequest(BaseModel):
    prompt: str = Field(..., min_length=1)
    provider_id: Optional[str] = None
    model: Optional[str] = None
    auto_failover: Optional[bool] = None
    reset_session: bool = False
    switch_active_on_failover: bool = True
    modality: str = Field(default="text", pattern="^(text|image|video|image_analysis|video_analysis|video_thumbnail)$")
    media_id: Optional[str] = None
    asset_id: Optional[str] = None
    aspect_ratio: str = "16:9"
    style_preset: str = "manga_cinematic"
    flow_project_id: Optional[str] = None
    flow_mode: Optional[str] = None
    camera_motion: Optional[str] = None
    outputs_count: int = 1
    thumb_count: int = Field(default=0, ge=0, le=6)
    thumb_provider: Optional[str] = None
    thumb_style: str = "high_contrast"
    variation_prompts: Optional[List[str]] = None
    agent_mode: bool = False
    crew_mode: bool = False
    workspace_dir: Optional[str] = None


class EnhanceThumbnailPromptsRequest(BaseModel):
    abstract_prompt: str = ""
    thumb_count: int = Field(default=3, ge=1, le=6)
    thumb_style: str = "high_contrast"
    aspect_ratio: str = "16:9"
    asset_id: Optional[str] = None
    media_id: Optional[str] = None


class UploadMediaBase64Request(BaseModel):
    filename: str = "upload.png"
    mime_type: Optional[str] = None
    data_base64: str = Field(..., min_length=4)


class SecondOpinionRequest(BaseModel):
    target_provider: str = Field(..., min_length=1, max_length=32)
    question: str = ""
    switch_active: bool = False


class BroadcastCompareRequest(BaseModel):
    prompt: str = Field(..., min_length=1)
    providers: List[str] = Field(..., min_length=1)


class UpdateCapsuleRequest(BaseModel):
    objective: Optional[str] = None
    summary_md: Optional[str] = None
    decisions: Optional[List[str]] = None
    constraints: Optional[List[str]] = None
    open_questions: Optional[List[str]] = None


class CreateDecisionRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    detail: str = ""
    kind: str = Field(default="decision", pattern="^(decision|constraint|rejection)$")
    provider_id: str = ""
    source_turn_id: Optional[str] = None


class UpdateThreadRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=255)
    active_provider: Optional[str] = Field(default=None, min_length=1, max_length=32)
    auto_failover: Optional[bool] = None
    fallback_chain: Optional[List[str]] = None


class RetryRequest(BaseModel):
    provider_id: Optional[str] = None
    modality: str = Field(default="text", pattern="^(text|image|video|image_analysis|video_analysis)$")


class PortableSyncRequest(BaseModel):
    project_id: Optional[str] = None
    only_if_empty: bool = False


def _ensure_thread_or_404(db: Session, thread_id: str) -> Dict[str, Any]:
    ensure_memory_tables(db.get_bind())
    thread = get_thread(db, thread_id)
    if thread is None:
        raise HTTPException(status_code=404, detail="Chat thread not found")
    return thread


@router.get("/threads")
def api_list_threads(
    project_id: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    ensure_memory_tables(db.get_bind())
    return {"threads": list_threads(db, project_id=project_id, limit=limit)}


@router.post("/threads")
def api_create_thread(req: CreateThreadRequest, db: Session = Depends(get_db)) -> Dict[str, Any]:
    ensure_memory_tables(db.get_bind())
    thread = create_thread(
        db,
        title=req.title,
        project_id=req.project_id,
        active_provider=req.active_provider,
        fallback_chain=req.fallback_chain,
        auto_failover=req.auto_failover,
        objective=req.objective,
    )
    return {"thread": thread, "capsule": get_capsule(db, thread["id"])}


@router.get("/threads/{thread_id}")
def api_get_thread(thread_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    thread = _ensure_thread_or_404(db, thread_id)
    return {
        "thread": thread,
        "turns": list_turns(db, thread_id),
        "capsule": get_capsule(db, thread_id),
        "cursors": list_thread_cursors(db, thread_id),
        "decisions": list_decisions(db, project_id=thread["project_id"], active_only=True),
    }


@router.patch("/threads/{thread_id}")
def api_update_thread(
    thread_id: str,
    req: UpdateThreadRequest,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    _ensure_thread_or_404(db, thread_id)
    updated = update_thread(
        db,
        thread_id,
        title=req.title,
        active_provider=req.active_provider,
        auto_failover=req.auto_failover,
        fallback_chain=req.fallback_chain,
    )
    return {"thread": updated}


@router.delete("/threads/{thread_id}")
def api_delete_thread(thread_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    _ensure_thread_or_404(db, thread_id)
    deleted = delete_thread(db, thread_id)
    return {"deleted": deleted, "thread_id": thread_id}


@router.get("/threads/{thread_id}/export-md")
def api_export_thread_markdown(thread_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    thread = _ensure_thread_or_404(db, thread_id)
    turns = list_turns(db, thread_id)
    cap = get_capsule(db, thread_id) or {}
    lines = [
        f"# {thread['title']}",
        f"- Project: `{thread['project_id']}` | Primary: `{thread['active_provider']}`",
        "",
    ]
    if cap.get("objective") or cap.get("decisions"):
        lines.append("## Handoff Capsule")
        if cap.get("objective"):
            lines.append(f"- **Objective:** {cap['objective']}")
        for d in cap.get("decisions") or []:
            lines.append(f"- **Decision:** {d}")
        lines.append("")
    lines.append("## Conversation")
    for t in turns:
        who = "User" if t["role"] == "user" else (t["provider_id"] or t["role"]).upper()
        lines.append(f"### #{t['seq']} {who}")
        lines.append(t["content"])
        lines.append("")
    return {"thread_id": thread_id, "filename": f"{thread['title'][:40].strip().replace(' ', '_') or thread_id}.md", "markdown": "\n".join(lines)}


@router.post("/threads/{thread_id}/retry-stream")
async def api_retry_latest_stream(
    thread_id: str,
    req: RetryRequest,
    request: Request,
    db: Session = Depends(get_db),
    orch: ChatOrchestrator = Depends(get_orchestrator),
):
    _ensure_thread_or_404(db, thread_id)
    user_turns = [t for t in list_turns(db, thread_id) if t["role"] == "user"]
    if not user_turns:
        raise HTTPException(status_code=400, detail="No user message to retry")
    last_user = user_turns[-1]
    queue: asyncio.Queue[Optional[Dict[str, Any]]] = asyncio.Queue()

    async def on_event(evt: Dict[str, Any]) -> None:
        await queue.put(evt)

    async def runner() -> None:
        try:
            await orch.send_message(
                db,
                thread_id=thread_id,
                user_message=last_user["content"],
                provider_id=req.provider_id,
                modality=req.modality,
                append_user_turn=False,
                on_event=on_event,
            )
        except asyncio.CancelledError:
            await queue.put({"event": "cancelled", "thread_id": thread_id})
        except Exception as exc:
            await queue.put({"event": "error", "error": str(exc)})
        finally:
            await queue.put(None)

    task = asyncio.create_task(runner())
    _track_thread_task(thread_id, task)

    async def event_stream():
        idle_ticks = 0
        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=0.5)
                    idle_ticks = 0
                except asyncio.TimeoutError:
                    idle_ticks += 1
                    if idle_ticks >= 20:
                        idle_ticks = 0
                        yield ": keepalive\n\n"
                    continue
                if item is None:
                    break
                yield f"data: {json.dumps(item, default=str)}\n\n"
        finally:
            from engine.memory.orchestrator import cancel_thread_commands

            _untrack_thread_task(thread_id, task)
            cancel_thread_commands(thread_id)
            if not task.done():
                task.cancel()

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.post("/providers/{provider_id}/reset-cooldown")
def api_reset_provider_cooldown(provider_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    ensure_memory_tables(db.get_bind())
    cleared_cursors = reset_provider_cooldown_global(db, provider_id)
    try:
        from engine.api.routers.browser_bridge import state_manager

        if provider_id in state_manager.providers:
            state_manager.providers[provider_id]["cooldownUntil"] = None
            state_manager.providers[provider_id]["rateLimitReason"] = None
    except Exception:
        pass
    return {"provider_id": provider_id, "cleared_cursors": cleared_cursors}


@router.post("/threads/{thread_id}/preview-compile")
def api_preview_compile(
    thread_id: str,
    req: SendMessageRequest,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    thread = _ensure_thread_or_404(db, thread_id)
    pid = req.provider_id or thread["active_provider"]
    compiled = compile_prompt_for_provider(
        db,
        thread_id=thread_id,
        target_provider=pid,
        user_message=req.prompt,
    )
    return {
        "mode": compiled.mode,
        "target_provider": compiled.target_provider,
        "sync_from_seq": compiled.sync_from_seq,
        "sync_to_seq": compiled.sync_to_seq,
        "used_fts_turn_ids": compiled.used_fts_turn_ids,
        "compiled_text": compiled.compiled_text,
    }


@router.post("/threads/{thread_id}/send")
async def api_send_message(
    thread_id: str,
    req: SendMessageRequest,
    db: Session = Depends(get_db),
    orch: ChatOrchestrator = Depends(get_orchestrator),
) -> Dict[str, Any]:
    _ensure_thread_or_404(db, thread_id)
    return await orch.send_message(
        db,
        thread_id=thread_id,
        user_message=req.prompt,
        provider_id=req.provider_id,
        model=req.model,
        auto_failover=req.auto_failover,
        reset_session=req.reset_session,
        switch_active_on_failover=req.switch_active_on_failover,
        modality=req.modality,
        media_id=req.media_id,
        asset_id=req.asset_id,
        aspect_ratio=req.aspect_ratio,
        style_preset=req.style_preset,
        flow_project_id=req.flow_project_id,
        flow_mode=req.flow_mode,
        camera_motion=req.camera_motion,
        outputs_count=req.outputs_count,
        thumb_count=req.thumb_count,
        thumb_provider=req.thumb_provider,
        thumb_style=req.thumb_style,
        variation_prompts=req.variation_prompts,
        agent_mode=req.agent_mode,
        crew_mode=req.crew_mode,
        workspace_dir=req.workspace_dir,
    )


@router.post("/threads/{thread_id}/enhance-thumbnail-prompts")
async def api_enhance_thumbnail_prompts(
    thread_id: str,
    req: EnhanceThumbnailPromptsRequest,
    db: Session = Depends(get_db),
    orch: ChatOrchestrator = Depends(get_orchestrator),
) -> Dict[str, Any]:
    """Elaborate an abstract prompt (+ optional video frame inspection) into N rich image generation variation prompts."""
    _ensure_thread_or_404(db, thread_id)
    return await orch.enhance_thumbnail_prompts(
        db,
        thread_id=thread_id,
        abstract_prompt=req.abstract_prompt,
        count=req.thumb_count,
        thumb_style=req.thumb_style,
        aspect_ratio=req.aspect_ratio,
        asset_id=req.asset_id,
        media_id=req.media_id,
    )


@router.post("/threads/{thread_id}/send-stream")
async def api_send_message_stream(
    thread_id: str,
    req: SendMessageRequest,
    request: Request,
    db: Session = Depends(get_db),
    orch: ChatOrchestrator = Depends(get_orchestrator),
):
    _ensure_thread_or_404(db, thread_id)
    queue: asyncio.Queue[Optional[Dict[str, Any]]] = asyncio.Queue()

    async def on_event(evt: Dict[str, Any]) -> None:
        await queue.put(evt)

    async def runner() -> None:
        try:
            await orch.send_message(
                db,
                thread_id=thread_id,
                user_message=req.prompt,
                provider_id=req.provider_id,
                model=req.model,
                auto_failover=req.auto_failover,
                reset_session=req.reset_session,
                switch_active_on_failover=req.switch_active_on_failover,
                modality=req.modality,
                media_id=req.media_id,
                asset_id=req.asset_id,
                aspect_ratio=req.aspect_ratio,
                style_preset=req.style_preset,
                flow_project_id=req.flow_project_id,
                flow_mode=req.flow_mode,
                camera_motion=req.camera_motion,
                outputs_count=req.outputs_count,
                thumb_count=req.thumb_count,
                thumb_provider=req.thumb_provider,
                thumb_style=req.thumb_style,
                variation_prompts=req.variation_prompts,
                agent_mode=req.agent_mode,
                crew_mode=req.crew_mode,
                workspace_dir=req.workspace_dir,
                on_event=on_event,
            )
        except asyncio.CancelledError:
            await queue.put({"event": "cancelled", "thread_id": thread_id})
        except Exception as exc:
            await queue.put({"event": "error", "error": str(exc)})
        finally:
            await queue.put(None)

    task = asyncio.create_task(runner())
    _track_thread_task(thread_id, task)

    async def event_stream():
        idle_ticks = 0
        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=0.5)
                    idle_ticks = 0
                except asyncio.TimeoutError:
                    idle_ticks += 1
                    if idle_ticks >= 20:
                        idle_ticks = 0
                        yield ": keepalive\n\n"
                    continue
                if item is None:
                    break
                yield f"data: {json.dumps(item, default=str)}\n\n"
        finally:
            from engine.memory.orchestrator import cancel_thread_commands

            _untrack_thread_task(thread_id, task)
            cancel_thread_commands(thread_id)
            if not task.done():
                task.cancel()

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.post("/threads/{thread_id}/cancel")
def api_cancel_thread_run(thread_id: str, db: Session = Depends(get_db)) -> Dict[str, Any]:
    """Immediately stops in-flight chat tasks and cancels any pending browser bridge commands."""
    _ensure_thread_or_404(db, thread_id)
    from engine.memory.orchestrator import cancel_thread_commands

    tasks = list(_ACTIVE_THREAD_TASKS.get(thread_id, set()))
    cancelled_tasks = 0
    for t in tasks:
        if not t.done():
            t.cancel()
            cancelled_tasks += 1
    cancelled_commands = cancel_thread_commands(thread_id)
    return {
        "success": True,
        "thread_id": thread_id,
        "cancelled_tasks": cancelled_tasks,
        "cancelled_commands": cancelled_commands,
    }


@router.post("/threads/{thread_id}/second-opinion")
async def api_second_opinion(
    thread_id: str,
    req: SecondOpinionRequest,
    db: Session = Depends(get_db),
    orch: ChatOrchestrator = Depends(get_orchestrator),
) -> Dict[str, Any]:
    _ensure_thread_or_404(db, thread_id)
    return await orch.ask_second_opinion(
        db,
        thread_id=thread_id,
        target_provider=req.target_provider,
        question=req.question,
        switch_active=req.switch_active,
    )


@router.post("/threads/{thread_id}/broadcast")
async def api_broadcast_compare(
    thread_id: str,
    req: BroadcastCompareRequest,
    db: Session = Depends(get_db),
    orch: ChatOrchestrator = Depends(get_orchestrator),
) -> Dict[str, Any]:
    _ensure_thread_or_404(db, thread_id)
    return await orch.broadcast_compare(
        db,
        thread_id=thread_id,
        user_message=req.prompt,
        providers=req.providers,
    )


@router.put("/threads/{thread_id}/capsule")
def api_update_capsule(
    thread_id: str,
    req: UpdateCapsuleRequest,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    _ensure_thread_or_404(db, thread_id)
    cap = upsert_capsule(
        db,
        thread_id=thread_id,
        objective=req.objective,
        summary_md=req.summary_md,
        decisions=req.decisions,
        constraints=req.constraints,
        open_questions=req.open_questions,
    )
    return {"capsule": cap}


@router.post("/threads/{thread_id}/distill")
async def api_distill_capsule(
    thread_id: str,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    _ensure_thread_or_404(db, thread_id)
    return await distill_thread_capsule(db, thread_id, check_gpu=True)


@router.post("/threads/{thread_id}/decisions")
def api_create_decision(
    thread_id: str,
    req: CreateDecisionRequest,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    thread = _ensure_thread_or_404(db, thread_id)
    dec = record_decision(
        db,
        project_id=thread["project_id"],
        source_thread_id=thread_id,
        source_turn_id=req.source_turn_id,
        provider_id=req.provider_id,
        kind=req.kind,
        title=req.title,
        detail=req.detail,
    )
    return {"decision": dec}


@router.get("/search")
def api_search_memory(
    q: str = Query(..., min_length=1),
    project_id: Optional[str] = Query(default=None),
    thread_id: Optional[str] = Query(default=None),
    limit: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    ensure_memory_tables(db.get_bind())
    return {
        "results": search_turns_fts(
            db,
            q,
            project_id=project_id,
            thread_id=thread_id,
            limit=limit,
        )
    }


@router.post("/portable/export")
def api_export_portable(req: PortableSyncRequest, db: Session = Depends(get_db)) -> Dict[str, Any]:
    ensure_memory_tables(db.get_bind())
    target_dir = default_portable_dir()
    manifest = export_portable_snapshot(db, target_dir, project_id=req.project_id)
    return {"sync_dir": str(target_dir), "manifest": manifest}


@router.post("/portable/import")
def api_import_portable(req: PortableSyncRequest, db: Session = Depends(get_db)) -> Dict[str, Any]:
    ensure_memory_tables(db.get_bind())
    target_dir = default_portable_dir()
    result = import_portable_snapshot(db, target_dir, only_if_empty=req.only_if_empty)
    return {"sync_dir": str(target_dir), "result": result}


@router.post("/media/upload")
async def api_upload_chat_media(file: UploadFile = File(...)) -> Dict[str, Any]:
    raw = await file.read()
    try:
        return save_uploaded_media(raw, filename=file.filename or "upload.bin", mime_type=file.content_type)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/media/upload-base64")
def api_upload_chat_media_b64(req: UploadMediaBase64Request) -> Dict[str, Any]:
    raw_b64 = req.data_base64.split(",", 1)[-1]
    try:
        raw = base64.b64decode(raw_b64)
        return save_uploaded_media(raw, filename=req.filename, mime_type=req.mime_type)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/media/{media_id}")
def api_get_chat_media(media_id: str):
    try:
        path = resolve_media_file(media_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not path.exists() or not path.is_file():
        raise HTTPException(status_code=404, detail="Media file not found")
    return FileResponse(str(path))
