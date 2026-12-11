"""Plan F tasks 2 and 4: real stage handlers, role tools, review stage wiring and the made-for-kids link."""
from __future__ import annotations

import inspect
import json
import sys
from pathlib import Path

import pytest
from sqlalchemy import text

from engine.database import session as db_session
from engine.studio_team import shorts
from engine.studio_team.agents import AGENTS, validate_registry
from engine.studio_team.approvals import ApprovalStore
from engine.studio_team.bus import MessageBus
from engine.studio_team.collab_db import ensure_collab_tables
from engine.studio_team.gates.schema import GateResult, Redo
from engine.studio_team.gates.watch import PROFILES, RenderProfile
from engine.studio_team.shorts import review, stages, tools as shorts_tools
from engine.studio_team.shorts.settings import filter_settings
from engine.studio_team.tools import ForbiddenTool, ToolContext, ToolRegistry, ToolSpec, build_default_registry
from engine.studio_team.workorders import STAGE_HANDLERS, StageContext, StageError, TEMPLATES

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools" / "reels"))
sys.path.insert(0, str(ROOT))
import make_reel as mr  # noqa: E402

REEL = dict(slug="rzz_test", title="T", hook="HOOK", voice="v", music="soft piano", bpm=90, palette="p", chars="c", tags="#t",
            scenes=[dict(img="i", act="a", line="One line."), dict(img="i2", act="a2", line="Two line.")])


@pytest.fixture()
def env(tmp_path, monkeypatch):
    ensure_collab_tables()
    with db_session.engine.begin() as conn:
        conn.execute(text("DELETE FROM studio_approvals"))
    monkeypatch.setattr(mr, "REELS", [REEL])
    monkeypatch.setenv("PANELFLOW_SHORTS_OUT", str(tmp_path))
    d = tmp_path / REEL["slug"]
    (d / "audio" / "music").mkdir(parents=True)
    (d / "audio" / "music" / "music_1.wav").write_bytes(b"x")
    (d / f"{REEL['slug']}.mp4").write_bytes(b"x")
    (d / "timing.json").write_text(json.dumps({"starts": [0.0, 4.0], "voice_dur": [3.0, 3.2], "total": 8.0, "has_music": True}))
    (d / "PUBLISH.md").write_text("x " + review.DISCLOSURE_LINE)
    return tmp_path


def _ctx(settings=None, **kw):
    return StageContext(work_order_id="wo1", channel_id="ch1", stage_key=kw.pop("stage_key", "review"), role="quality_reviewer",
                        params={"spec_slug": REEL["slug"]}, upstream=kw.pop("upstream", {}), settings=settings or {}, **kw)


def test_parameterise_real_rewrites_handlers(env):
    plan = shorts.parameterise_real(channel_id="ch1", length_s=28, style="stickman", budget_usd=0, spec_slug=REEL["slug"])
    assert all(s["handler"] == f"shorts.{s['key']}" for s in plan["stages"])
    assert plan["params"]["spec_slug"] == REEL["slug"]
    with pytest.raises(mr.ReelStageError):
        shorts.parameterise_real(channel_id="ch1", length_s=28, style="stickman", budget_usd=0, spec_slug="nope")
    assert [s.handler for s in TEMPLATES["short_stickman"].stages] == ["noop"] * 8  # the template itself is untouched


def test_every_template_handler_is_registered():
    shorts.register_shorts_handlers()
    assert set(shorts.template_handler_names()) <= set(STAGE_HANDLERS)


def test_handler_ignores_unknown_settings():
    assert filter_settings("pictures", {"img_wf": "zimage_turbo", "seed_bump": 3, "auto_repair": True, "evil": "x"}) == {"img_wf": "zimage_turbo", "seed_bump": 3}
    assert filter_settings("pictures", {"img_wf": "../../x", "seed_bump": True}) == {}
    assert filter_settings("review", {"freeze_limit_s": 30.0, "frames": 3}) == {}  # gate thresholds are never offered by a model
    assert filter_settings("nope", {"a": 1}) == {}


def test_pictures_handler_never_sets_auto_repair():
    assert "auto_repair=" not in inspect.getsource(stages) and "auto_repair=" not in inspect.getsource(mr)


def test_handler_passes_only_allowed_settings(env, monkeypatch):
    seen = {}
    monkeypatch.setattr(mr, "do_pictures", lambda reel, out, **kw: seen.update(kw) or {"files": []})
    stages.pictures(_ctx({"img_wf": "zimage_turbo", "seed_bump": 2, "rm": "-rf"}, stage_key="pictures"))
    assert seen == {"img_wf": "zimage_turbo", "seed_bump": 2, "redraw": True}
    stages.pictures(_ctx({"img_wf": "hidream_i1_fast"}, stage_key="pictures"))  # removed model: dropped, nothing to redraw
    assert seen == {"img_wf": None, "seed_bump": 0, "redraw": False}


def test_stage_error_category_for_missing_model(env, monkeypatch):
    def boom(*a, **k):
        raise mr.ReelStageError("Qwen3-TTS not found (x)")
    monkeypatch.setattr(mr, "do_narration", boom)
    with pytest.raises(StageError) as e:
        stages.narration(_ctx(stage_key="narration"))
    assert e.value.category == "engine_defect"


def test_concept_rejects_bad_spec(env, monkeypatch):
    monkeypatch.setattr(mr, "REELS", [dict(REEL, hook="")])
    with pytest.raises(StageError, match="missing hook"):
        stages.concept(_ctx(stage_key="concept"))


def test_tools_refuse_approval_names():
    reg = ToolRegistry()
    for name in ("reel_approve", "reel_decide_gate", "reel_override_gates"):
        with pytest.raises(ForbiddenTool):
            reg.register(ToolSpec(name, "x", {"type": "object", "properties": {}}, lambda ctx: {}))


def test_validate_registry_with_shorts_tools():
    reg = build_default_registry(MessageBus())
    assert {"reel_status", "reel_spec_check", "reel_gate_report"} <= set(reg.names())
    validate_registry(reg)
    assert "reel_gate_report" in AGENTS["quality_reviewer"].tools and "reel_spec_check" in AGENTS["director"].tools


def test_role_tools_read_only(env):
    ctx = ToolContext("director")
    assert shorts_tools.reel_spec_check(ctx, REEL["slug"])["ok"] is True
    assert shorts_tools.reel_status(ctx, REEL["slug"])["final"] is True
    assert "none yet" in shorts_tools.reel_gate_report(ctx, REEL["slug"])["report"]


# ----- review stage -----

def _passing_report(spec):
    from engine.studio_team.gates.aggregate import GateReport
    return GateReport(video=str(spec.video), channel_id=spec.channel_id,
                      gates=[GateResult(g, "pass", "ok") for g in ("loudness", "final_watch", "sync_captions", "youtube_policy")])


def test_made_for_kids_none_without_decided_card(env):
    a = ApprovalStore()
    assert review.made_for_kids_declaration(a, "wo1", "ch1") is None
    review.ensure_made_for_kids_card(a, _ctx(), REEL["slug"])
    assert review.made_for_kids_declaration(a, "wo1", "ch1") is None  # pending is not a declaration


def test_made_for_kids_true_only_from_approved_card(env):
    a = ApprovalStore()
    cid = review.ensure_made_for_kids_card(a, _ctx(), REEL["slug"])
    a.decide(cid, "rejected", source="desktop", owner_statement="This is not a video for children at all.")
    assert review.made_for_kids_declaration(a, "wo1", "ch1") is False
    a2 = ApprovalStore()
    c2 = a2.submit(kind="made_for_kids", channel_id="ch1", work_order_id="wo2", title="t", payload={}, requested_by="x")
    a2.decide(c2, "approved", source="desktop", owner_statement="Yes this one is made for kids.")
    assert review.made_for_kids_declaration(a2, "wo2", "ch1") is True


def test_made_for_kids_files_pending_card_once(env):
    a = ApprovalStore()
    assert review.ensure_made_for_kids_card(a, _ctx(), "s") is not None
    assert review.ensure_made_for_kids_card(a, _ctx(), "s") is None
    assert len(a.list(kind="made_for_kids")) == 1


def test_declarations_not_trusting_pipeline_alone(env):
    a = ApprovalStore()
    spec = review.build_video_spec(REEL, env, approvals=a, ctx=_ctx(), settings={})
    assert "made_for_kids_declared" not in spec.declarations  # no decided card, so the policy gate cannot pass it
    assert spec.declarations["audio_sources_recorded"] is False  # licences not checked by the owner yet
    assert "synthetic_disclosure_set" not in spec.declarations  # nobody has set it on YouTube yet: not verified, never a pass
    assert spec.caption_styles == ["Cap"] and len(spec.scenes) == 2 and spec.has_music


def test_audio_sources_true_only_after_owner_ticks(env):
    r = review.audio_sources(REEL, env)
    assert r["recorded"] is False
    p = env / REEL["slug"] / "audio_sources.json"
    data = json.loads(p.read_text())
    for e in data["entries"]:
        e["licence_checked_by_owner"] = True
    p.write_text(json.dumps(data))
    assert review.audio_sources(REEL, env)["recorded"] is True


def test_stills_profile_freeze_limit_setting(env):
    a = ApprovalStore()
    ctx = _ctx()
    ctx.params["freeze_limit_s"] = 8.0
    spec = review.build_video_spec(REEL, env, approvals=a, ctx=ctx, settings={"freeze_limit_s": 30.0})  # ladder settings are ignored
    assert spec.profile.freeze_limit_s == 8.0
    assert review.build_video_spec(REEL, env, approvals=a, ctx=_ctx(), settings={"freeze_limit_s": 30.0}).profile.freeze_limit_s == 2.5
    plan = shorts.parameterise_real(channel_id="c", length_s=28, style="stickman", budget_usd=0, spec_slug=REEL["slug"], freeze_limit_s=6)
    assert plan["params"]["freeze_limit_s"] == 6.0
    with pytest.raises(ValueError):
        shorts.parameterise_real(channel_id="c", length_s=28, style="stickman", budget_usd=0, spec_slug=REEL["slug"], freeze_limit_s=99)
    assert PROFILES["short_vertical"].freeze_limit_s == 2.5 and RenderProfile("x", 1, 1, 1, 2).freeze_limit_s == 2.5


def test_watch_scan_uses_profile_freeze_limit(monkeypatch):
    from engine.studio_team.gates import watch
    captured = {}
    monkeypatch.setattr(watch.subprocess, "run", lambda args, **kw: captured.update(args=args) or type("R", (), {"returncode": 0, "stderr": ""})())
    watch._detect(Path("x.mp4"), False, 7.5)
    assert "freezedetect=d=7.5" in " ".join(captured["args"])


def test_cpu_only_inspector_pass_is_not_verified(tmp_path, monkeypatch):
    from engine.studio_team.gates import watch
    import engine.inspector.image_inspector as ii

    class Dec:
        incomplete = []
        status = "PASS"
        summary = "ok"
        metadata = {}

    class Insp:
        judges = []
        config = type("C", (), {"enable_vlm": True})()
        def is_ready(self): return True
        def inspect(self, f): return Dec()

    monkeypatch.setattr(ii, "ImageInspector", Insp)
    v = watch.default_picture_check()([tmp_path / "a.png"])
    assert v[0].status == "not_verified"
    Insp.judges = ["j"]
    assert watch.default_picture_check()([tmp_path / "a.png"])[0].status == "pass"
    Dec.metadata = {"skipped_rules": ["x"]}
    assert watch.default_picture_check()([tmp_path / "a.png"])[0].status == "not_verified"


def test_review_handler_files_pending_finished_video_card(env, monkeypatch):
    monkeypatch.setattr(review, "run_gates", _passing_report)
    out = review.review(_ctx())
    assert out["ready"] is True and out["verdict"] == "ready"
    card = ApprovalStore().get(out["card_id"])
    assert card["state"] == "pending" and card["kind"] == "finished_video"
    assert (env / REEL["slug"] / "gate_report.json").is_file()
    assert out["made_for_kids_card"] is not None


def test_review_failed_verdict_does_not_raise(env, monkeypatch):
    from engine.studio_team.gates.aggregate import GateReport
    monkeypatch.setattr(review, "run_gates", lambda spec: GateReport(
        video=str(spec.video), channel_id="ch1", gates=[GateResult("loudness", "fail", "quiet", {}, [Redo("voice_audio", "louder")])]))
    out = review.review(_ctx())
    assert out["verdict"] == "failed" and out["redo"] == [{"role": "voice_audio", "what": "louder"}]


def test_review_without_video_is_a_stage_error(env):
    (env / REEL["slug"] / f"{REEL['slug']}.mp4").unlink()
    with pytest.raises(StageError):
        review.review(_ctx())


def test_packaging_never_uploads(env):
    out = review.packaging(_ctx(stage_key="packaging", upstream={"review": {"verdict": "ready", "card_id": 5}}))
    assert out["upload"] == "not done" and out["privacy"] == "private"
    pkg = json.loads((env / REEL["slug"] / "package.json").read_text())
    assert pkg["privacy"] == "private" and pkg["upload"] == "not done"
    assert "youtube" not in inspect.getsource(review).lower().replace("youtube policy", "")


def test_rereview_after_owner_answers(env, monkeypatch):
    monkeypatch.setattr(review, "run_gates", _passing_report)
    first = review.review(_ctx())
    kids = ApprovalStore().list(kind="made_for_kids")[0]["id"]
    ApprovalStore().decide(kids, "rejected", source="desktop", owner_statement="Not for kids, it is for adults.")
    seen = {}
    monkeypatch.setattr(review, "run_gates", lambda spec: seen.update(d=dict(spec.declarations)) or _passing_report(spec))
    second = shorts.rereview(slug=REEL["slug"], channel_id="ch1", work_order_id="wo1")
    assert seen["d"]["made_for_kids_declared"] is False and second["card_id"] != first["card_id"] and second["made_for_kids_card"] is None


def test_audio_tick_lost_when_file_regenerated(env):
    review.audio_sources(REEL, env)
    p = env / REEL["slug"] / "audio_sources.json"
    data = json.loads(p.read_text())
    for e in data["entries"]:
        e["licence_checked_by_owner"] = True
    p.write_text(json.dumps(data))
    assert review.audio_sources(REEL, env)["recorded"] is True
    (env / REEL["slug"] / "audio" / "music" / "music_1.wav").write_bytes(b"regenerated, longer")
    assert review.audio_sources(REEL, env)["recorded"] is False


def test_changed_settings_redraw_everything_and_errors_lose_folders(env, monkeypatch):
    seen = {}
    monkeypatch.setattr(mr, "do_pictures", lambda reel, out, **kw: seen.update(kw) or {"files": []})
    stages.pictures(_ctx({"seed_bump": 2}, stage_key="pictures"))
    assert seen["redraw"] is True
    stages.pictures(_ctx({}, stage_key="pictures"))
    assert seen["redraw"] is False
    def boom(*a, **k):
        raise mr.ReelStageError(r"voice reference missing: C:\Users\x\voice_references\a.wav")
    monkeypatch.setattr(mr, "do_narration", boom)
    with pytest.raises(StageError) as e:
        stages.narration(_ctx(stage_key="narration"))
    assert "Users" not in str(e.value) and "a.wav" in str(e.value)
