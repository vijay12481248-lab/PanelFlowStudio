"""Plan G task 5: Compliance & Publisher (licence question, package, private upload with a fake client)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from engine.api.routers import team_manager
from engine.database import session as db_session
from engine.studio_team.approvals import ApprovalStore, NotReady
from engine.studio_team.collab_db import ensure_collab_tables
from engine.studio_team.shorts import publisher, review
from engine.studio_team.shorts.review import made_for_kids_declaration
from engine.studio_team.workorders import StageContext

SLUG = "bpub_x"
REEL = {"slug": SLUG, "title": "Lost socks", "hook": "LOST SOCK", "voice": "marcus_male", "music": "m", "bpm": 100, "palette": "p", "chars": "c",
        "tags": "#shorts #funny", "scenes": [{"img": "i", "act": "a", "line": "One."}, {"img": "i", "act": "a", "line": "Last line <b>."}]}
GATES = [{"gate_id": "loudness", "status": "pass"}]


class FakeClient:
    def __init__(self, fail_thumb=False):
        self.uploads, self.thumbs, self.fail_thumb = [], [], fail_thumb

    def upload(self, video, meta, progress=None):
        self.uploads.append((video, meta))
        return {"id": "vid123"}

    def set_thumbnail(self, video_id, image):
        if self.fail_thumb:
            raise RuntimeError("nope")
        self.thumbs.append((video_id, image))


@pytest.fixture()
def env(tmp_path, monkeypatch):
    ensure_collab_tables()
    with db_session.engine.begin() as conn:
        conn.execute(text("DELETE FROM studio_approvals"))
    d = tmp_path / SLUG
    (d / "panels").mkdir(parents=True)
    (d / f"{SLUG}.mp4").write_bytes(b"video-bytes")
    from PIL import Image
    Image.new("RGB", (768, 1344), (200, 220, 255)).save(d / "panels" / "s1.png")
    monkeypatch.setenv("PANELFLOW_SHORTS_OUT", str(tmp_path))
    from engine.studio_team.shorts import reel_api
    mod = reel_api.reel_module()
    monkeypatch.setattr(mod, "REELS", [REEL])
    return tmp_path


def _ctx(upstream=None):
    return StageContext("wo1", "ch1", "packaging", "compliance_publisher", {"spec_slug": SLUG}, upstream or {})


def _package(env):
    out = review.packaging(_ctx({"pictures": {"workflow": "zimage_turbo"}, "review": {"verdict": "ready", "card_id": 1}}))
    return out, json.loads((env / SLUG / "package.json").read_text())


def _approve(kind, wo="wo1", decision="approved", payload=None, statement="I am the owner and I confirm this."):
    store = ApprovalStore()
    cid = store.submit(kind=kind, channel_id="ch1", title="t", payload=payload or {}, requested_by="quality_reviewer", work_order_id=wo)
    store.decide(cid, decision, source="desktop", owner_statement=statement)
    return cid


def _ready_to_upload(env):
    _package(env)
    lic = ApprovalStore().list(kind="licence_question")[0]["id"]  # filed by packaging
    ApprovalStore().decide(lic, "approved", source="desktop", owner_statement="I read the licences and accept them.")
    _approve("finished_video", payload={"gates": GATES, "ready": True, "overrides": []})
    _approve("made_for_kids", decision="rejected")


def _upload(env, client, **kw):
    return publisher.upload_private(work_order_id="wo1", channel_id="ch1", slug=SLUG, out=env, approvals=ApprovalStore(),
                                    client_factory=lambda ch: client, made_for_kids=made_for_kids_declaration, **kw)


def test_licence_card_filed_once_with_unchecked_models(env):
    out, pkg = _package(env)
    assert out["licences_open"] == 5 and out["licence_card"] is not None and out["upload"] == "not done"
    again = review.packaging(_ctx({"pictures": {"workflow": "zimage_turbo"}}))
    assert again["licence_card"] is None
    cards = ApprovalStore().list(kind="licence_question")
    assert len(cards) == 1 and cards[0]["requires_human_prompt"] is True
    statuses = {m["model_id"]: m["status"] for m in cards[0]["payload"]["models"]}
    assert statuses["zimage_turbo"] == "unchecked" and "cleared" not in statuses.values()
    assert pkg["privacy"] == "private" and pkg["title"].endswith("#shorts") and "<" not in pkg["description"] and pkg["cover"] == "thumb/cover_auto.jpg"
    assert (env / SLUG / "thumb" / "cover_auto.jpg").stat().st_size < 2_000_000


def test_hidream_picture_model_is_named_when_used(env):
    entries = publisher.licences_for({"pictures": {"workflow": "hidream_i1_fast"}})
    assert entries[0]["model_id"] == "hidream_i1_fast" and "text encoders" in entries[0]["note"]


def test_finished_video_cannot_be_approved_while_licence_open(env):
    store = ApprovalStore()
    vid = store.submit(kind="finished_video", channel_id="ch1", title="v", payload={"gates": GATES, "ready": True, "overrides": []},
                       requested_by="quality_reviewer", work_order_id="wo1")
    lic = store.submit(kind="licence_question", channel_id="ch1", title="q", payload={"models": []}, requested_by="compliance_publisher", work_order_id="wo1")
    with pytest.raises(NotReady):
        store.decide(vid, "approved", source="desktop")
    from engine.studio_team.approvals import OwnerStatementRequired
    with pytest.raises(OwnerStatementRequired):
        store.decide(lic, "approved", source="desktop")
    store.decide(lic, "approved", source="desktop", owner_statement="I read the licences and accept them.")
    assert store.decide(vid, "approved", source="desktop")["state"] == "approved"


def test_upload_refused_without_approved_card(env):
    _package(env)
    with pytest.raises(publisher.PublishRefused, match="finished_video"):
        _upload(env, FakeClient())
    store = ApprovalStore()
    store.submit(kind="finished_video", channel_id="ch1", title="v", payload={"gates": GATES, "ready": True, "overrides": []},
                 requested_by="quality_reviewer", work_order_id="wo1")
    with pytest.raises(publisher.PublishRefused, match="finished_video"):
        _upload(env, FakeClient())  # pending is not approved


def test_upload_refused_with_open_licence(env):
    # an approved card that predates the licence question (packaging re-run after a redo): the open question still blocks the upload
    _approve("finished_video", payload={"gates": GATES, "ready": True, "overrides": []})
    _package(env)
    _approve("made_for_kids", decision="rejected")
    with pytest.raises(publisher.PublishRefused, match="licence"):
        _upload(env, FakeClient())


def test_upload_refused_without_made_for_kids(env):
    _package(env)
    lic = ApprovalStore().list(kind="licence_question")[0]["id"]
    ApprovalStore().decide(lic, "approved", source="desktop", owner_statement="I read the licences and accept them.")
    _approve("finished_video", payload={"gates": GATES, "ready": True, "overrides": []})
    with pytest.raises(publisher.PublishRefused, match="made_for_kids"):
        _upload(env, FakeClient())


def test_upload_refused_when_licence_rejected_or_video_changed(env):
    _approve("finished_video", payload={"gates": GATES, "ready": True, "overrides": []})
    _package(env)
    lic = ApprovalStore().list(kind="licence_question")[0]["id"]
    ApprovalStore().decide(lic, "rejected", source="desktop")
    _approve("made_for_kids", decision="rejected")
    with pytest.raises(publisher.PublishRefused, match="refused"):
        _upload(env, FakeClient())
    (env / SLUG / f"{SLUG}.mp4").write_bytes(b"swapped")
    with pytest.raises(publisher.PublishRefused, match="changed after"):
        _upload(env, FakeClient())


def test_upload_is_private_never_scheduled(env):
    _ready_to_upload(env)
    client = FakeClient()
    rec = _upload(env, client)
    video, meta = client.uploads[0]
    assert meta.privacy == "private" and meta.publish_at is None and meta.synthetic is True and meta.made_for_kids is False
    assert meta.body()["status"]["privacyStatus"] == "private" and "publishAt" not in meta.body()["status"]
    assert rec["video_id"] == "vid123" and rec["thumbnail_set"] is True and client.thumbs[0][0] == "vid123"


def test_upload_with_fake_client_records_result_and_refuses_twice(env):
    _ready_to_upload(env)
    _upload(env, FakeClient())
    up = json.loads((env / SLUG / "upload.json").read_text())
    assert up["privacy"] == "private" and "token" not in json.dumps(up).lower()
    assert json.loads((env / SLUG / "package.json").read_text())["upload"] == "private"
    with pytest.raises(publisher.PublishRefused, match="already uploaded"):
        _upload(env, FakeClient())


def test_thumbnail_failure_does_not_lose_the_upload(env):
    _ready_to_upload(env)
    rec = _upload(env, FakeClient(fail_thumb=True))
    assert rec["video_id"] == "vid123" and rec["thumbnail_set"] is False


def test_upload_route_needs_confirm_and_refuses_agents(env, monkeypatch):
    app = FastAPI()
    app.include_router(team_manager.router)
    c = TestClient(app)
    monkeypatch.setattr(team_manager, "_orders", lambda: type("O", (), {"get": staticmethod(lambda i: {"channel_id": "ch1", "params": {"spec_slug": SLUG}})})())
    monkeypatch.setattr(team_manager, "_client_factory", lambda ch: FakeClient())
    assert c.post("/api/team/briefs/wo1/upload-private", json={"client": "desktop"}).status_code == 422
    assert c.post("/api/team/briefs/wo1/upload-private", json={"client": "desktop", "confirm": True}, headers={"X-PanelFlow-Agent": "editor"}).status_code == 403
    assert c.post("/api/team/briefs/wo1/upload-private", json={"client": "producer", "confirm": True}).status_code == 403
    _package(env)
    r = c.post("/api/team/briefs/wo1/upload-private", json={"client": "desktop", "confirm": True})
    assert r.status_code == 409 and "finished_video" in r.json()["detail"]
    lic = ApprovalStore().list(kind="licence_question")[0]["id"]
    ApprovalStore().decide(lic, "approved", source="desktop", owner_statement="I read the licences and accept them.")
    _approve("finished_video", payload={"gates": GATES, "ready": True, "overrides": []})
    _approve("made_for_kids", decision="rejected")
    ok = c.post("/api/team/briefs/wo1/upload-private", json={"client": "mcp:claude-code", "confirm": True})
    assert ok.status_code == 200 and ok.json()["privacy"] == "private" and ok.json()["video_id"] == "vid123"
