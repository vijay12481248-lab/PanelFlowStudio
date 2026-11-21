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
