"""Plan F task 3: real ladder hooks (fix and alternative recipes, peer ask, Producer re-plan) with an allow-list on every offer."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from engine.database import session as db_session
from engine.studio_team.approvals import ApprovalStore
from engine.studio_team.bus import MessageBus
from engine.studio_team.collab_db import ensure_collab_tables
from engine.studio_team.ladder import EscalationLadder, Failure, Rung
from engine.studio_team.shorts import hooks
from engine.studio_team.workorders import StageContext, StageError, WorkOrderStore


def _f(stage="pictures", role="image_artist", error="stray text in the picture", settings=None):
    return Failure(stage, role, "wo1", "ch1", error, "generic", settings or {})


def _ctx(stage="pictures", role="image_artist"):
    return StageContext("wo1", "ch1", stage, role, {}, {}, {}, brief_id="wo1")


def _run(coro):
    return asyncio.run(coro)


class FakeRuntime:
    def __init__(self, result, status="final"):
        self.calls, self._r, self._s = [], result, status

    async def run(self, agent, task, **kw):
        self.calls.append((agent, kw))
        return SimpleNamespace(status=self._s, result=self._r)


def test_fix_recipe_offers_allowed_settings_only():
    offer = _run(hooks.fix_recipe_hook()(_f(), _ctx()))
    assert offer.settings == {"img_wf": "zimage_turbo"} and "fix recipe" in offer.reason
    assert all(k in ("img_wf", "seed_bump", "clip_mode") for _, _, s, _ in hooks.FIX_RECIPES for k in s)


def test_fix_recipe_cites_atlas_and_survives_atlas_failure():
    ask = lambda q, role, k: {"results": [{"title": "Z-Image guide"}]}
    assert "Z-Image guide" in _run(hooks.fix_recipe_hook(ask)(_f(), _ctx())).reason
    def boom(*a): raise RuntimeError("x")
    assert _run(hooks.fix_recipe_hook(boom)(_f(), _ctx())).settings


def test_no_offer_when_nothing_known():
    assert _run(hooks.fix_recipe_hook()(_f(error="weird"), _ctx())) is None
    assert _run(hooks.fix_recipe_hook()(_f(settings={"img_wf": "zimage_turbo"}), _ctx())) is None  # recipe would change nothing
    assert hooks.alt_recipe_hook()(_f("narration", "voice_audio"), _ctx()) is None


def test_alt_recipe_swaps_picture_seed_and_clip_mode():
    h = hooks.alt_recipe_hook()
    # one text-to-image model: the alternative is another seed, not a second model
    assert h(_f(), _ctx()).settings == {"seed_bump": 5}
    assert h(_f(settings={"seed_bump": 5}), _ctx()).settings == {"seed_bump": 10}
    # a settings value that names a removed model still swaps to the only drawing model
    assert h(_f(settings={"img_wf": "hidream_i1_fast"}), _ctx()).settings == {"img_wf": "zimage_turbo"}
    assert h(_f("animation", settings={"clip_mode": "turbo4"}), _ctx()).settings == {"clip_mode": "fast8"}
    assert h(_f("music", settings={"seed_bump": 5}), _ctx()).settings == {"seed_bump": 10}


def test_peer_ask_uses_ask_when_stuck_role():
    rt = FakeRuntime('ok {"settings": {"seed_bump": 4}}')
    offer = _run(hooks.peer_hook(rt)(_f(), _ctx()))
    assert rt.calls[0][0] == "director" and offer.settings == {"seed_bump": 4}  # image_artist asks the director
    assert rt.calls[0][1]["work_order_id"] == "wo1" and rt.calls[0][1]["brief_id"] == "wo1"


def test_peer_answer_filtered_through_allow_list():
    rt = FakeRuntime('{"settings": {"seed_bump": 99, "img_wf": "../evil", "auto_repair": true}}')
    assert _run(hooks.peer_hook(rt)(_f(), _ctx())) is None
    assert hooks.parse_settings("not json") == {} and hooks.parse_settings({"settings": 3}) == {}


def test_peer_none_when_run_not_final_or_no_peer():
    assert _run(hooks.peer_hook(FakeRuntime("{}", status="error"))(_f(), _ctx())) is None
    assert _run(hooks.peer_hook(FakeRuntime("{}"))(_f(role="producer"), _ctx())) is None  # producer has no peer to ask


def test_replan_runs_producer():
    rt = FakeRuntime('{"settings": {"clip_mode": "fast8"}}')
    offer = _run(hooks.replan_hook(rt)(_f("animation", "animator"), _ctx("animation", "animator")))
    assert rt.calls[0][0] == "producer" and offer.settings == {"clip_mode": "fast8"}


def test_t3_offer_is_filtered():
    async def fake_complete(req, escalate_reason=None):
        return SimpleNamespace(data={"give_up": False, "settings": {"seed_bump": 2, "rm": "x"}, "reason": "r"})
    h = hooks.make_hooks(runtime=FakeRuntime("{}"), router=SimpleNamespace(complete=fake_complete))[Rung.T3_CONSULT]
    assert _run(h(_f(), _ctx())).settings == {"seed_bump": 2}


@pytest.fixture()
def env():
    ensure_collab_tables()
    with db_session.engine.begin() as conn:
        for t in ("studio_messages", "studio_approvals", "studio_work_orders", "studio_stages"):
            conn.execute(text(f"DELETE FROM {t}"))
    return MessageBus(), ApprovalStore(), WorkOrderStore()


def test_ladder_with_hooks_succeeds_on_second_rung(env):
    bus, approvals, store = env
    ladder = EscalationLadder({Rung.RETRY_FIX: hooks.fix_recipe_hook(), Rung.ALT_RECIPE: hooks.alt_recipe_hook()}, bus, approvals, store)
    ctx = _ctx()
    seen = []

    async def execute(settings):
        seen.append(dict(settings))
        if settings.get("seed_bump") == 5:
            return {"ok": True}
        raise StageError("still has stray text")

    out = _run(ladder.run_stage(ctx, execute, error="stray text"))
    assert out.ok and out.rung == "alt_recipe"
    assert seen == [{"img_wf": "zimage_turbo"}, {"img_wf": "zimage_turbo", "seed_bump": 5}]


def test_default_ladder_has_recipe_rungs_even_without_brain(env, monkeypatch):
    bus, approvals, store = env
    import engine.api.routers.team as team
    monkeypatch.setattr(team, "get_services", lambda: (_ for _ in ()).throw(RuntimeError("no brain")))
    ladder = hooks.default_ladder(bus, approvals, store)
    assert set(ladder._hooks) == {Rung.RETRY_FIX, Rung.ALT_RECIPE}


def test_alt_recipe_default_is_the_real_default_and_out_of_range_seed_is_dropped(monkeypatch):
    from engine.studio_team.shorts import reel_api
    monkeypatch.setattr(reel_api.reel_module(), "IMG_WF", "hidream_i1_fast")
    assert hooks.alt_recipe_hook()(_f(), _ctx()).settings == {"img_wf": "zimage_turbo"}
    filtered = hooks._filtered(hooks.alt_recipe_hook())
    assert _run(filtered(_f("music", "voice_audio", settings={"seed_bump": 50}), _ctx("music", "voice_audio"))) is None
