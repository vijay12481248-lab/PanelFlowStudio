"""Plan G task 1: work order list/reset, channel profiles, agents and budget views."""
from __future__ import annotations

import json
import time
from decimal import Decimal

import pytest
from sqlalchemy import text

from engine.database import session as db_session
from engine.studio_team.bus import MessageBus
from engine.studio_team.collab_db import ensure_collab_tables
from engine.studio_team.db import ensure_tables
from engine.studio_team.ledger import Ledger
from engine.studio_team.manager.channels import ChannelProfile, ChannelStore
from engine.studio_team.manager.views import agents_view, budget_view, card_view
from engine.studio_team.schemas import Backend, BrainRequest, BrainResult, BrainTarget, Tier
from engine.studio_team.stores import ProfileStore
from engine.studio_team.workorders import WorkOrderStore, parameterise


@pytest.fixture()
def clean():
    ensure_collab_tables()
    ensure_tables()
    with db_session.engine.begin() as conn:
        for table in ("studio_work_orders", "studio_stages", "studio_messages", "studio_ledger", "studio_approvals"):
            conn.execute(text(f"DELETE FROM {table}"))


def _plan(**kw):
    kw.setdefault("channel_id", "ch1")
    return parameterise("short_stickman", length_s=25, style="stickman", budget_usd=1.0, **kw)


def test_list_orders_newest_first(clean):
    s = WorkOrderStore()
    a = s.create(_plan())
    time.sleep(0.01)
    b = s.create(_plan())
    assert [o["id"] for o in s.list()] == [b, a]


def test_reset_from_resets_downstream_only(clean):
    s = WorkOrderStore()
    wo = s.create(_plan())
    for key in ("concept", "narration", "pictures", "music", "animation", "assembly", "review", "packaging"):
        s.mark_stage(wo, key, "done", result={"k": key})
    s.set_status(wo, "waiting_manager")
    s.set_job(wo, "p", "j")
    n = s.reset_from(wo, "assembly")
    assert n == 3  # assembly, review, packaging
    st = {x["key"]: x["status"] for x in s.stages(wo)}
    assert st["assembly"] == st["review"] == st["packaging"] == "pending"
    assert st["pictures"] == st["narration"] == st["animation"] == "done"
    order = s.get(wo)
    assert order["status"] == "planned" and order["job_id"] is None


def test_reset_refuses_running_order_and_unknown_stage(clean):
    s = WorkOrderStore()
    wo = s.create(_plan())
    with pytest.raises(KeyError):
        s.reset_from(wo, "nope")
    s.set_status(wo, "running")
    with pytest.raises(ValueError):
        s.reset_from(wo, "concept")


def test_channel_privacy_cannot_be_public():
    with pytest.raises(Exception):
        ChannelProfile(channel_id="c", default_privacy="public")  # type: ignore[arg-type]


def test_channel_listing_has_no_tokens(tmp_path):
    lister = lambda: [{"id": "c1", "name": "One", "connected": True, "configured": True, "refresh_token": "SECRET-TOKEN"}]
    store = ChannelStore(tmp_path / "ch.json", lister)
    store.put(ChannelProfile(channel_id="c1", look="flat"))
    out = store.list()
    assert out[0]["profile"]["look"] == "flat" and out[0]["connected"] is True
    assert "SECRET-TOKEN" not in json.dumps(out)
    with pytest.raises(KeyError):
        store.put(ChannelProfile(channel_id="other"))


def _record(ledger, agent, brief, tokens, tier=Tier.T1, cloud=False):
    req = BrainRequest(agent_id=agent, prompt="p", brief_id=brief)
    target = BrainTarget(backend=Backend.OLLAMA, model="m")
    res = BrainResult(text="x", data=None, backend=Backend.OLLAMA, model="m", tokens_in=tokens, tokens_out=tokens,
                      cost_usd=Decimal("0"), latency_ms=1)
    ledger.record(req=req, target=target, tier=tier, ok=True, result=res, error=None, cloud=cloud)


def test_agents_view_has_brain_and_cost(clean, tmp_path):
    ledger = Ledger()
    _record(ledger, "director", "b1", 50)
    MessageBus().send(kind="task", sender="producer", recipient="editor", channel_id="c", subject="x")
    rows = agents_view(ProfileStore(tmp_path / "p.json"), ledger, MessageBus())
    by = {r["role"]: r for r in rows}
    assert len(rows) == 9 and by["director"]["tokens"] == 100 and by["director"]["brain"]["backend"] == "ollama"
    assert by["editor"]["last_activity"] is not None and by["engineer"]["last_activity"] is None


def test_budget_has_frontier_share_and_per_video(clean):
    ledger, store = Ledger(), WorkOrderStore()
    wo = store.create(_plan())
    store.set_status(wo, "done")
    _record(ledger, "director", wo, 100)
    _record(ledger, "engineer", wo, 100, tier=Tier.T3, cloud=True)
    out = budget_view(ledger, store, baseline={"status": "estimated", "tokens": 1})
    assert out["summary"]["frontier_share"] == 0.5 and out["tokens_per_finished_video"] == 400
    assert out["by_role"]["director"]["tokens"] == 200 and out["baseline"]["status"] == "estimated"


def test_card_view_open_flag_for_failed_gates():
    class A:
        def list(self, **kw):
            return []
    card = {"kind": "finished_video", "work_order_id": "w", "payload": {"gates": [{"gate_id": "g", "status": "fail"}], "ready": False}}
    v = card_view(card, A())
    assert v["ready_effective"] is False and v["blockers"]


def test_an_orphaned_running_order_can_be_redone(clean):
    from engine.database.models import Base, JobRecord
    from engine.database.session import SessionLocal

    Base.metadata.create_all(bind=db_session.engine)
    s = WorkOrderStore()
    wo = s.create(_plan())
    s.mark_stage(wo, "concept", "done", result={})
    s.set_status(wo, "running")
    with SessionLocal() as db:  # a recovered job that used up its retry is FAILED while the order still says running
        from engine.projects.service import project_service
        project = project_service.create_project(db, "orphan test", "LOCAL_FOLDER", "USER_OWNED", project_settings={})
        db.add(JobRecord(job_id="orphan-job", project_id=project.id, job_type="STUDIO_WORK_ORDER", status="FAILED", input={}))
        db.commit()
    s.set_job(wo, "p", "orphan-job")
    assert s.holds_live_job(wo) is False
    assert s.reset_from(wo, "narration") >= 1
