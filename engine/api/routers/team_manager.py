"""Studio Team manager API: briefs, inbox (decide / override), agents, budget, channels.

One state, three doors (spec 6): this is the HTTP door that the desktop Team screen and the MCP ``manager`` profile both use.
Rules enforced here and in ``ApprovalStore``: a call that carries the agent marker header is refused; every decision records
its source (``desktop`` or ``mcp:<client>``, checked against the allow-list); risky kinds carry ``requires_human_prompt``;
``public_publish``, ``made_for_kids`` and a licence answer need ``owner_statement``. No route here reads or returns a key.
"""
from __future__ import annotations

import asyncio
import json
import logging
from pathlib import Path
from typing import Any, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy.orm import Session

from engine.config.settings import settings
from engine.database.session import get_db
from engine.studio_team import approvals as approvals_mod
from engine.studio_team.approvals import ApprovalStore
from engine.studio_team.bus import MessageBus
from engine.studio_team.manager import briefs as briefs_mod
from engine.studio_team.manager.channels import ChannelProfile, ChannelStore
from engine.studio_team.manager.views import agents_view, budget_view, card_view
from engine.studio_team.tools import AGENT_HEADER
from engine.studio_team.workorders import WorkOrderStore, enqueue_work_order

log = logging.getLogger("panelflow.studio_team.manager_api")

BASELINE_FILE = Path(__file__).resolve().parents[2] / "studio_team" / "manager" / "baseline.json"


def refuse_agents(request: Request) -> None:
    """Writes never come from a crew agent: an agent's engine tool sends the marker header and is refused here."""
    if request.headers.get(AGENT_HEADER) is not None:
        raise HTTPException(status_code=403, detail="a crew agent cannot use the manager API")


router = APIRouter(prefix="/api/team", tags=["studio-team-manager"])
writes = APIRouter(dependencies=[Depends(refuse_agents)])  # every non-GET route below is added to this one


# -- services (tests replace these) ----------------------------------------------------------------
def _services() -> Any:
    from engine.api.routers.team import get_services  # noqa: PLC0415

    return get_services()


def _approvals() -> ApprovalStore:
    return ApprovalStore()


def _orders() -> WorkOrderStore:
    return WorkOrderStore()


def _channels() -> ChannelStore:
    return ChannelStore(Path(settings.app_data_dir) / "config" / "studio_team_channels.json")


def _baseline() -> Optional[dict]:
    try:
        return json.loads(BASELINE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


_APPROVAL_STATUS = {
    approvals_mod.UnknownApproval: 404, approvals_mod.AlreadyDecided: 409, approvals_mod.AgentCannotApprove: 403,
    approvals_mod.OwnerStatementRequired: 422, approvals_mod.NotReady: 409, approvals_mod.InvalidApproval: 422,
}


def _approval_error(exc: approvals_mod.ApprovalError) -> HTTPException:
    return HTTPException(status_code=_APPROVAL_STATUS.get(type(exc), 422), detail=str(exc))


def _body(model: type, raw: Any) -> Any:
    try:
        return model.model_validate(raw)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors(include_url=False, include_context=False, include_input=False)) from None


async def _json(request: Request) -> Any:
    try:
        return await request.json()
    except ValueError:
        raise HTTPException(status_code=422, detail="The request body must be JSON.") from None


def _enqueuer(db: Session):
    return lambda wo_id: enqueue_work_order(db, wo_id)


# -- briefs ---------------------------------------------------------------------------------------------
class BriefBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel_id: str = Field(min_length=1, max_length=128)
    format: str = "short_stickman"
    topic: str = Field(min_length=3, max_length=briefs_mod.MAX_TOPIC)
    brief: str = Field(default="", max_length=briefs_mod.MAX_BRIEF)
    budget_usd: float = Field(default=0.0, ge=0, le=1000)
    length_s: int = Field(default=25, ge=15, le=60)


@writes.post("/briefs")
async def submit_brief(request: Request, db: Session = Depends(get_db)) -> dict:
    body = _body(BriefBody, await _json(request))
    try:
        return briefs_mod.submit_brief(channel_id=body.channel_id, fmt=body.format, topic=body.topic, text=body.brief,
                                       budget_usd=body.budget_usd, length_s=body.length_s, channels=_channels(),
                                       enqueue=_enqueuer(db), store=_orders())
    except briefs_mod.BriefError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.get("/briefs")
def list_briefs(limit: int = Query(default=50, ge=1, le=200)) -> List[dict]:
    return briefs_mod.list_briefs(store=_orders(), limit=limit)


@router.get("/briefs/{brief_id}")
def get_brief(brief_id: str) -> dict:
    try:
        return briefs_mod.board(brief_id, store=_orders(), approvals=_approvals(), views=card_view)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no brief {brief_id}") from None


class RedoBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    stage: str = Field(min_length=1, max_length=64)
    client: str = Field(min_length=1, max_length=64)
    note: str = Field(default="redo requested", max_length=500)


@writes.post("/briefs/{brief_id}/redo")
async def redo_brief(brief_id: str, request: Request, db: Session = Depends(get_db)) -> dict:
    body = _body(RedoBody, await _json(request))
    try:
        approvals_mod._check_source(body.client)
        return briefs_mod.redo(brief_id, body.stage, source=body.client, approvals=_approvals(), enqueue=_enqueuer(db),
                               store=_orders(), note=body.note)
    except approvals_mod.ApprovalError as exc:
        raise _approval_error(exc) from None
    except briefs_mod.BriefError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


class UploadBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    client: str = Field(min_length=1, max_length=64)
    confirm: bool = False


def _client_factory(channel_id: str) -> Any:
    """The real YouTube client for the channel. Tests replace this with a fake."""
    from engine.studio_team.shorts.publisher import default_client_factory  # noqa: PLC0415

    return default_client_factory(channel_id)


@writes.post("/briefs/{brief_id}/upload-private")
async def upload_private(brief_id: str, request: Request) -> dict:
    """PRIVATE upload of a finished, approved Short (never public, never scheduled). Needs ``confirm: true``; the publisher refuses
    unless the finished_video card is approved, made-for-kids is answered and the licence question is closed."""
    from engine.studio_team.shorts import publisher  # noqa: PLC0415
    from engine.studio_team.shorts.reel_api import out_dir  # noqa: PLC0415
    from engine.studio_team.shorts.review import made_for_kids_declaration  # noqa: PLC0415

    body = _body(UploadBody, await _json(request))
    try:
        approvals_mod._check_source(body.client)
    except approvals_mod.ApprovalError as exc:
        raise _approval_error(exc) from None
    if body.confirm is not True:
        raise HTTPException(status_code=422, detail="confirm must be true: this uploads the video to YouTube as PRIVATE")
    try:
        order = _orders().get(brief_id)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no brief {brief_id}") from None
    slug = (order.get("params") or {}).get("spec_slug")
    if not isinstance(slug, str):
        raise HTTPException(status_code=422, detail="this brief has no video")
    upstream = {s["key"]: s["result"] for s in _orders().stages(brief_id) if s["status"] == "done"}
    try:
        record = await asyncio.to_thread(
            publisher.upload_private, work_order_id=brief_id, channel_id=order["channel_id"], slug=slug, out=out_dir(),
            approvals=_approvals(), client_factory=_client_factory, made_for_kids=made_for_kids_declaration,
            licences=publisher.licences_for(upstream), order_status=order.get("status", "unknown"))
    except publisher.PublishRefused as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from None
    except Exception as exc:  # noqa: BLE001 - class name only: the YouTube client's text can carry request details
        log.error("private upload failed (%s)", type(exc).__name__)
        raise HTTPException(status_code=502, detail=f"the upload failed ({type(exc).__name__}); nothing was published") from None
    log.info("brief %s uploaded private via %s", brief_id, body.client)
    return {**record, "decided_by": body.client}


# -- inbox ----------------------------------------------------------------------------------------------
def _summary(card: dict, approvals: ApprovalStore) -> dict:
    v = card_view(card, approvals)
    return {k: v[k] for k in ("id", "kind", "title", "state", "work_order_id", "requires_human_prompt", "requested_by", "created_at",
                              "decision_source", "blockers", "ready_effective")}


@router.get("/inbox")
def list_inbox(state: Optional[str] = Query(default="pending"), kind: Optional[str] = Query(default=None)) -> List[dict]:
    if state not in (None, "all", *approvals_mod.STATES):
        raise HTTPException(status_code=422, detail="state must be pending, approved, rejected, redo or all")
    store = _approvals()
    cards = store.list(state=None if state in (None, "all") else state, kind=kind)
    return [_summary(c, store) for c in cards]


@router.get("/inbox/{card_id}")
def get_card(card_id: int) -> dict:
    store = _approvals()
    try:
        return card_view(store.get(card_id), store)
    except approvals_mod.ApprovalError as exc:
        raise _approval_error(exc) from None


class DecideBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: str
    client: str = Field(min_length=1, max_length=64, description="'desktop' or 'mcp:<client name>'")
    owner_statement: Optional[str] = Field(default=None, max_length=approvals_mod.MAX_STATEMENT_CHARS)
    note: Optional[str] = Field(default=None, max_length=1000)


@writes.post("/inbox/{card_id}/decide")
async def decide_card(card_id: int, request: Request) -> dict:
    body = _body(DecideBody, await _json(request))
    store = _approvals()
    try:
        out = store.decide(card_id, body.decision, source=body.client, owner_statement=body.owner_statement, note=body.note)
        return card_view(out, store)
    except approvals_mod.ApprovalError as exc:
        raise _approval_error(exc) from None


class OverrideBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    gate_ids: List[str] = Field(min_length=1, max_length=20)
    reason: str = Field(min_length=1, max_length=1000)
    client: str = Field(min_length=1, max_length=64)


@writes.post("/inbox/{card_id}/override")
async def override_gates(card_id: int, request: Request) -> dict:
    body = _body(OverrideBody, await _json(request))
    store = _approvals()
    try:
        return card_view(store.record_override(card_id, body.gate_ids, body.reason, source=body.client), store)
    except approvals_mod.ApprovalError as exc:
        raise _approval_error(exc) from None


# -- agents, budget, channels ----------------------------------------------------------------------------
@router.get("/agents")
def list_agents() -> List[dict]:
    svc = _services()
    return agents_view(svc.profiles, svc.ledger, MessageBus())


@router.get("/budget")
def get_budget() -> dict:
    return budget_view(_services().ledger, _orders(), baseline=_baseline())


@router.get("/channels")
def list_channels() -> List[dict]:
    return _channels().list()


@router.get("/channels/{channel_id}/profile")
def get_channel_profile(channel_id: str) -> dict:
    store = _channels()
    if not store.known(channel_id):
        raise HTTPException(status_code=404, detail=f"unknown channel {channel_id!r}")
    return store.get(channel_id).model_dump(mode="json")


@writes.put("/channels/{channel_id}/profile")
async def put_channel_profile(channel_id: str, request: Request) -> dict:
    raw = await _json(request)
    if isinstance(raw, dict) and raw.get("channel_id", channel_id) != channel_id:
        raise HTTPException(status_code=422, detail="channel_id in the body does not match the URL")
    profile = _body(ChannelProfile, {**(raw if isinstance(raw, dict) else {}), "channel_id": channel_id})
    try:
        return _channels().put(profile).model_dump(mode="json")
    except KeyError:
        raise HTTPException(status_code=404, detail=f"unknown channel {channel_id!r}") from None


router.include_router(writes)


# -- autonomous viral crew (Frontier-first + Local GPU fallback) ----------------------------------------

@writes.post("/autonomous/produce")
async def produce_autonomous_viral(request: Request, db: Session = Depends(get_db)) -> dict:
    """Launch an autonomous multi-agent viral video production from a single sentence or abstract topic."""
    from engine.studio_team.viral.crew import launch_viral_production  # noqa: PLC0415
    from engine.studio_team.viral.models import ViralProductionRequest  # noqa: PLC0415

    body = _body(ViralProductionRequest, await _json(request))
    try:
        return launch_viral_production(
            body,
            channels=_channels(),
            enqueue=_enqueuer(db),
            store=_orders(),
            bus=MessageBus(),
        )
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.get("/autonomous/frontier-status")
def get_autonomous_frontier_status() -> dict:
    """Report Frontier AI readiness (Browser Bridge, Gateway/SDK/AGY) and Local GPU fallback status."""
    import time  # noqa: PLC0415

    svc = _services()
    ext_active = False
    open_portals: List[str] = []
    try:
        from engine.api.routers.browser_bridge import state_manager  # noqa: PLC0415

        ext_active = (time.time() - state_manager.extension_active_timestamp) < 20.0
        for pid, pdata in state_manager.providers.items():
            if isinstance(pdata, dict) and pdata.get("isOpen"):
                open_portals.append(pid)
    except Exception:  # noqa: BLE001
        pass

    cloud_providers = [
        {"provider_id": p.provider_id, "kind": p.kind, "models": list(p.models), "has_key": svc.secrets.has(p.credential_ref or "")}
        for p in svc.providers.list()
        if not p.local
    ]
    from engine.studio_team.backends.sdk import GEMINI_SECRET_REF  # noqa: PLC0415

    sdk_configured = svc.secrets.has(GEMINI_SECRET_REF)
    agy_enabled = svc.settings.agy_enabled

    ollama_ready = False
    try:
        import httpx  # noqa: PLC0415

        r = httpx.get("http://127.0.0.1:11434/api/tags", timeout=1.5)
        ollama_ready = r.status_code == 200
    except Exception:  # noqa: BLE001
        ollama_ready = False

    return {
        "frontier": {
            "browser_bridge_active": ext_active,
            "open_web_portals": open_portals,
            "cloud_gateways": cloud_providers,
            "sdk_configured": sdk_configured,
            "agy_enabled": agy_enabled,
            "ready": ext_active or bool(open_portals) or any(p["has_key"] for p in cloud_providers) or sdk_configured or agy_enabled,
        },
        "local_gpu": {
            "backend": "ollama",
            "model": "qwen3.5:9b",
            "ready": ollama_ready,
        },
    }


@router.get("/autonomous/{brief_id}/dialogue")
def get_autonomous_dialogue(brief_id: str) -> dict:
    """Read the full agent-to-agent conversation, trending concept, and viral evaluation for a work order."""
    from engine.studio_team.viral.crew import get_viral_dialogue  # noqa: PLC0415

    try:
        return get_viral_dialogue(brief_id, store=_orders(), bus=MessageBus())
    except KeyError:
        raise HTTPException(status_code=404, detail=f"no brief {brief_id}") from None


@writes.post("/autonomous/research")
async def run_researcher_agent(request: Request, db: Session = Depends(get_db)) -> dict:
    """Execute Agent #1 (Antigravity + 3-Frontier Consensus Researcher) and persist Shared Memory decisions."""
    from engine.studio_team.viral.researcher import ResearchRunRequest, run_frontier_researcher  # noqa: PLC0415

    body = _body(ResearchRunRequest, await _json(request))
    handoff, concept = await run_frontier_researcher(body, db=db, bus=MessageBus())
    return {
        "success": True,
        "handoff": handoff.model_dump(mode="json"),
        "trending_concept": concept.model_dump(mode="json"),
    }


@router.get("/autonomous/research/memory")
def get_researcher_memory(
    project_id: str = "viral_researcher",
    query: str = "",
    limit: int = 8,
    db: Session = Depends(get_db),
) -> dict:
    """Inspect Shared Memory approved/rejected decisions and FTS5 context recorded by Researcher Agent."""
    from engine.studio_team.viral.researcher_pkg.memory_adapter import fetch_prior_research_context  # noqa: PLC0415

    return {
        "project_id": project_id,
        **fetch_prior_research_context(db, project_id=project_id, query=query, limit=limit),
    }


def get_research_session_manager():
    from engine.studio_team.viral.researcher_pkg.sessions import ResearchSessionManager  # noqa: PLC0415

    return ResearchSessionManager(bus=MessageBus())


@writes.post("/autonomous/research/sessions")
async def start_research_session(
    request: Request,
    db: Session = Depends(get_db),
    mgr=Depends(get_research_session_manager),
) -> dict:
    """Start an interactive Antigravity <-> Researcher <-> 3-Frontier Council session."""
    from engine.studio_team.viral.researcher import ResearchSessionCreateRequest  # noqa: PLC0415

    body = _body(ResearchSessionCreateRequest, await _json(request))
    state = await mgr.start_session(body, db=db)
    return state.model_dump(mode="json")


@router.get("/autonomous/research/sessions/{session_id}")
def get_research_session(
    session_id: str,
    db: Session = Depends(get_db),
    mgr=Depends(get_research_session_manager),
) -> dict:
    """Inspect compact status, open questions, and current copy-paste execution prompt of a session."""
    state = mgr.get_session(session_id, db=db)
    if state is None:
        raise HTTPException(status_code=404, detail=f"Unknown research session {session_id}")
    return state.model_dump(mode="json")


@router.get("/autonomous/research/sessions/{session_id}/trace")
def get_research_session_trace(
    session_id: str,
    db: Session = Depends(get_db),
    mgr=Depends(get_research_session_manager),
) -> dict:
    """Inspect full Council delegation provenance (who asked whom, msg_id, in_reply_to, timestamp)."""
    state = mgr.get_session(session_id, db=db)
    if state is None:
        raise HTTPException(status_code=404, detail=f"Unknown research session {session_id}")
    return {
        "session_id": state.session_id,
        "thread_id": state.thread_id,
        "hop_count": state.hop_count,
        "council_roster": state.council_roster,
        "provenance_trace": state.provenance_trace,
    }


@writes.post("/autonomous/research/sessions/{session_id}/reply")
async def reply_research_session(
    session_id: str,
    request: Request,
    db: Session = Depends(get_db),
    mgr=Depends(get_research_session_manager),
) -> dict:
    """Send clarification answers or follow-up questions locally (`ask_frontier=False`) or to the 3-Frontier Council."""
    from engine.studio_team.viral.researcher import ResearchSessionReplyRequest  # noqa: PLC0415

    body = _body(ResearchSessionReplyRequest, await _json(request))
    try:
        state = await mgr.reply_session(session_id, body, db=db)
        return state.model_dump(mode="json")
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Unknown research session {session_id}") from None


@writes.post("/autonomous/research/sessions/{session_id}/approve")
async def approve_research_session(
    session_id: str,
    request: Request,
    db: Session = Depends(get_db),
    mgr=Depends(get_research_session_manager),
) -> dict:
    """Explicit final approval gate before locking decisions in Shared Memory and handing off."""
    from engine.studio_team.viral.researcher import ResearchSessionApproveRequest  # noqa: PLC0415

    body = _body(ResearchSessionApproveRequest, await _json(request))
    try:
        state = mgr.approve_session(session_id, body, db=db)
        return state.model_dump(mode="json")
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Unknown research session {session_id}") from None


# -- Agent #2: Architect / Planner Agent -----------------------------------------------------------------


def get_architect_session_manager():
    from engine.studio_team.viral.architect_pkg.sessions import ArchitectSessionManager  # noqa: PLC0415

    return ArchitectSessionManager(bus=MessageBus())


@writes.post("/autonomous/architect/sessions")
async def start_architect_session(
    request: Request,
    db: Session = Depends(get_db),
    mgr=Depends(get_architect_session_manager),
) -> dict:
    """Start Agent #2 (Architect / Planner) from an approved Researcher session & Memory Capsule."""
    from engine.studio_team.viral.architect import ArchitectSessionCreateRequest  # noqa: PLC0415

    body = _body(ArchitectSessionCreateRequest, await _json(request))
    try:
        state = await mgr.start_session(body, db=db)
        return state.model_dump(mode="json")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.get("/autonomous/architect/sessions/{session_id}")
def get_architect_session(
    session_id: str,
    db: Session = Depends(get_db),
    mgr=Depends(get_architect_session_manager),
) -> dict:
    """Inspect compact modules, ordered milestones, open_questions, and copy_paste_prompt."""
    state = mgr.get_session(session_id, db=db)
    if state is None:
        raise HTTPException(status_code=404, detail=f"Unknown architect session {session_id}")
    return state.model_dump(mode="json")


@router.get("/autonomous/architect/sessions/{session_id}/trace")
def get_architect_session_trace(
    session_id: str,
    db: Session = Depends(get_db),
    mgr=Depends(get_architect_session_manager),
) -> dict:
    """Inspect full Architect Council provenance trace (sender, recipient, msg_id, in_reply_to, timestamp)."""
    state = mgr.get_session(session_id, db=db)
    if state is None:
        raise HTTPException(status_code=404, detail=f"Unknown architect session {session_id}")
    return {
        "session_id": state.session_id,
        "thread_id": state.thread_id,
        "research_session_id": state.research_session_id,
        "hop_count": state.hop_count,
        "council_roster": state.council_roster,
        "provenance_trace": state.provenance_trace,
    }


@writes.post("/autonomous/architect/sessions/{session_id}/reply")
async def reply_architect_session(
    session_id: str,
    request: Request,
    db: Session = Depends(get_db),
    mgr=Depends(get_architect_session_manager),
) -> dict:
    """Refine Architect milestones locally (`ask_frontier=False`) or via targeted Council members."""
    from engine.studio_team.viral.architect import ArchitectSessionReplyRequest  # noqa: PLC0415

    body = _body(ArchitectSessionReplyRequest, await _json(request))
    try:
        state = await mgr.reply_session(session_id, body, db=db)
        return state.model_dump(mode="json")
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Unknown architect session {session_id}") from None


@writes.post("/autonomous/architect/sessions/{session_id}/approve")
async def approve_architect_session(
    session_id: str,
    request: Request,
    db: Session = Depends(get_db),
    mgr=Depends(get_architect_session_manager),
) -> dict:
    """Explicit final approval gate locking Architect modules & milestones into Shared Memory."""
    from engine.studio_team.viral.architect import ArchitectSessionApproveRequest  # noqa: PLC0415

    body = _body(ArchitectSessionApproveRequest, await _json(request))
    try:
        state = mgr.approve_session(session_id, body, db=db)
        return state.model_dump(mode="json")
    except KeyError:
        raise HTTPException(status_code=404, detail=f"Unknown architect session {session_id}") from None
