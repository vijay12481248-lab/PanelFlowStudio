"""Tests for the Autonomous Viral Content Crew: Frontier-first -> Local GPU fallback,
multi-agent communication, viral/enjoyable evaluation & revision loop, and API routes."""
from __future__ import annotations

import asyncio
import json
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from engine.api.routers import team, team_manager
from engine.api.routers.browser_bridge import state_manager
from engine.database import session as db_session
from engine.studio_team.backends.web_bridge import WebBridgeBackend
from engine.studio_team.bus import MessageBus
from engine.studio_team.collab_db import ensure_collab_tables
from engine.studio_team.db import ensure_tables
from engine.studio_team.defaults import FrontierFirstProfileStore, default_profile, frontier_first_profile
from engine.studio_team.ledger import Ledger
from engine.studio_team.manager.channels import ChannelStore
from engine.studio_team.router import BrainRouter
from engine.studio_team.schemas import Backend, BrainError, BrainProfile, BrainRequest, BrainResult, BrainTarget, Tier
from engine.studio_team.secret_store import SecretStore
from engine.studio_team.shorts.reel_api import reel_module
from engine.studio_team.stores import ProfileStore, ProviderStore
from engine.studio_team.tools import AGENT_HEADER
from engine.studio_team.viral import ViralProductionRequest, get_viral_dialogue, launch_viral_production
from engine.studio_team.viral import brain as viral_brain
from engine.studio_team.viral import stages as viral_stages
from engine.studio_team.workorders import TEMPLATES, StageContext, WorkOrderStore


@pytest.fixture()
def clean_env(tmp_path):
    ensure_collab_tables()
    ensure_tables()
    with db_session.engine.begin() as conn:
        for table in ("studio_work_orders", "studio_stages", "studio_messages", "studio_approvals", "studio_ledger"):
            conn.execute(text(f"DELETE FROM {table}"))
    yield tmp_path
    mod = reel_module()
    mod.REELS[:] = [r for r in mod.REELS if not r["slug"].startswith("b")]


def _trend_payload():
    return {
        "refined_topic": "Why AI coding tools make debugging feel like detective work",
        "target_audience": "software developers and tech enthusiasts",
        "trending_angles": [
            {"angle": "Confident AI vs 3AM production bug", "viral_trigger": "relatability", "why_trending": "AI coding hype"},
            {"angle": "One typo breaks everything", "viral_trigger": "surprise_twist", "why_trending": "Developer memes"},
        ],
        "chosen_angle": "Confident AI vs 3AM production bug",
        "presentation_format": "relatable_comedy",
        "visual_style": "stickman",
        "hook_candidates": ["AI SAID TRUST ME", "3AM BUG HUNT", "WHY CODE BROKE"],
        "chosen_hook": "AI SAID TRUST ME",
        "enjoyable_factors": ["Instant dev relatability", "Escalating panic", "Unexpected twist ending"],
        "pacing_strategy": "Hook -> Confident fix -> Chaos -> Twist -> Tag a dev friend",
    }


def _spec_payload(*, hook="AI SAID TRUST ME", weak=False):
    line5 = "Okay it is fixed." if weak else "Would you trust AI at three AM? Tag a developer friend."
    return {
        "title": "AI Said Trust Me",
        "hook": hook,
        "mood": "comedy",
        "narrator": "male",
        "palette": "bright flat colours, pale yellow background, one bold red accent",
        "chars": "a stick-figure developer in a dark hoodie with messy hair and glasses, no beard",
        "tags": "#shorts #coding #ai #funny #developer",
        "scenes": [
            {"img": "the guy grins proudly at his glowing laptop screen with green checkmarks", "act": "he nods confidently and clicks deploy", "line": "POV: when the AI says this one line fix is totally safe."},
            {"img": "the guy sips coffee calmly while red warning lights flash behind him", "act": "he takes a sip and freezes as lights flash", "line": "You hit deploy and grab coffee feeling like a genius."},
            {"img": "the guy stares in horror as twenty red alert popups fill his giant monitor", "act": "his eyes go huge and he drops his coffee mug", "line": "Then production catches fire in under four seconds flat."},
            {"img": "the guy frantically hammers the keyboard while smoke curls from the laptop", "act": "his hands blur typing fast as sweat drops fly", "line": "You ask the AI why and it apologizes politely."},
            {"img": "the guy sits peacefully under a tiny desk lamp hugging a rubber duck", "act": "he sighs gently and pats the yellow duck", "line": line5},
        ],
    }


def test_builtin_templates_dict_preserved():
    """Keep TEMPLATES backwards-compatible while viral_short is registered."""
    assert list(TEMPLATES) == ["short_stickman"]


def test_frontier_first_profile_orders_frontier_then_local_gpu():
    saved = default_profile("director")
    prof = frontier_first_profile("director", saved_profile=saved, preferred_web_provider="chatgpt")
    assert prof.targets[0] == BrainTarget(backend=Backend.WEB_BRIDGE, model="chatgpt")
    assert prof.targets[-1] == BrainTarget(backend=Backend.OLLAMA, model="qwen3.5:9b")


@pytest.mark.asyncio
async def test_router_frontier_first_falls_back_to_local_gpu_on_failure(clean_env):
    tmp_path = clean_env
    secrets = SecretStore(tmp_path / "secrets.json")
    providers = ProviderStore(tmp_path / "providers.json", secrets)
    profiles = FrontierFirstProfileStore(ProfileStore(tmp_path / "profiles.json", providers), prefer_frontier=True)
    ledger = Ledger()

    class FailingFrontier:
        async def complete(self, target, profile, req):
            raise BrainError("WebBridge unavailable (extension inactive)")

    class LocalGpuOllama:
        async def complete(self, target, profile, req):
            return BrainResult(
                text='{"ok": true}',
                data={"ok": True},
                backend=Backend.OLLAMA,
                model=target.model,
                tokens_in=20,
                tokens_out=30,
                cost_usd=Decimal("0"),
                latency_ms=12,
            )

    router = BrainRouter(
        profiles,
        providers,
        ledger,
        {Backend.WEB_BRIDGE: FailingFrontier(), Backend.OLLAMA: LocalGpuOllama()},
    )
    res = await router.complete(BrainRequest(agent_id="director", prompt="hello", output_schema={"type": "object"}))
    assert res.backend == Backend.OLLAMA
    assert res.model == "qwen3.5:9b"
    assert res.fallback_from == "web_bridge:auto"


@pytest.mark.asyncio
async def test_web_bridge_fast_fails_when_extension_inactive_and_includes_system_prompt(monkeypatch):
    monkeypatch.setattr(state_manager, "extension_active_timestamp", 0.0)
    backend = WebBridgeBackend(timeout_seconds=60.0)
    profile = BrainProfile(agent_id="director", tier=Tier.T2, targets=[BrainTarget(backend=Backend.WEB_BRIDGE, model="auto")])
    req = BrainRequest(
        agent_id="director",
        prompt="Create viral angles",
        system="You are the Director.",
        output_schema={"type": "object", "required": ["title"]},
    )

    async def quick_complete():
        await asyncio.sleep(0.05)
        cmd = state_manager.command_queue.pop(0)
        assert "SYSTEM INSTRUCTIONS:\nYou are the Director." in cmd["rawPrompt"]
        assert "Create viral angles" in cmd["rawPrompt"]
        cmd["status"] = "COMPLETED"
        cmd["text"] = '{"title": "Viral Hit"}'
        state_manager.command_history[cmd["id"]] = cmd
        state_manager.notify_command(cmd["id"])

    asyncio.create_task(quick_complete())
    res = await backend.complete(BrainTarget(backend=Backend.WEB_BRIDGE, model="auto"), profile, req)
    assert res.data == {"title": "Viral Hit"}


def test_viral_crew_multi_agent_dialogue_and_revision_loop(clean_env, monkeypatch):
    """Verify Producer -> Director -> Quality Reviewer communicate on MessageBus,
    revise a weak script, fall back from Frontier to Local GPU, and produce a registered spec."""
    tmp_path = clean_env
    secrets = SecretStore(tmp_path / "secrets.json")
    providers = ProviderStore(tmp_path / "providers.json", secrets)
    profiles = FrontierFirstProfileStore(ProfileStore(tmp_path / "profiles.json", providers), prefer_frontier=True)
    ledger = Ledger()

    class FailingFrontier:
        async def complete(self, target, profile, req):
            raise BrainError("WebBridge offline")

    director_calls = {"n": 0}

    class FakeOllama:
        async def complete(self, target, profile, req):
            if req.agent_id == "director":
                director_calls["n"] += 1
                if director_calls["n"] == 1:
                    payload = _trend_payload()
                elif director_calls["n"] == 2:
                    payload = _spec_payload(weak=True)
                else:
                    payload = _spec_payload(weak=False)
            else:
                # Quality Reviewer: force revision on round 1, approve round 2
                if director_calls["n"] <= 2:
                    payload = {
                        "hook_score": 5, "enjoyable_score": 5, "pacing_score": 6,
                        "watchability_score": 5, "clarity_score": 7, "is_fun_and_watchable": False,
                        "strengths": ["Good relatable setup"],
                        "weaknesses": ["Ending lacks punchy comment bait"],
                        "revision_directives": ["Sharpen final payoff line with a question"],
                        "verdict": "revise",
                    }
                else:
                    payload = {
                        "hook_score": 9, "enjoyable_score": 9, "pacing_score": 8,
                        "watchability_score": 9, "clarity_score": 9, "is_fun_and_watchable": True,
                        "strengths": ["Strong 2s hook", "Funny escalation", "Great comment bait"],
                        "weaknesses": [],
                        "revision_directives": [],
                        "verdict": "approved",
                    }
            return BrainResult(
                text=json.dumps(payload),
                data=payload,
                backend=Backend.OLLAMA,
                model=target.model,
                tokens_in=50,
                tokens_out=80,
                cost_usd=Decimal("0"),
                latency_ms=10,
            )

    router = BrainRouter(profiles, providers, ledger, {Backend.WEB_BRIDGE: FailingFrontier(), Backend.OLLAMA: FakeOllama()})
    monkeypatch.setattr(viral_brain, "ROUTER_FACTORY", lambda **kw: router)
    monkeypatch.setattr(viral_stages, "ROUTER_FACTORY", lambda **kw: router)

    launched = launch_viral_production(ViralProductionRequest(prompt="AI coding assistant debugging at 3AM"))
    wo_id = launched["id"]
    store = WorkOrderStore()
    wo = store.get(wo_id)

    t_ctx = StageContext(wo_id, wo["channel_id"], "trend_research", "producer", wo["params"], {}, brief_id=wo_id)
    trend_out = viral_stages.trend_research(t_ctx)
    store.mark_stage(wo_id, "trend_research", "done", result=trend_out, add_attempt=True)
    assert trend_out["brain_used"] == "ollama:qwen3.5:9b"
    assert trend_out["fallback_from"] == "web_bridge:auto"

    c_ctx = StageContext(wo_id, wo["channel_id"], "concept", "director", wo["params"], {"trend_research": trend_out}, brief_id=wo_id)
    concept_out = viral_stages.concept(c_ctx)
    store.mark_stage(wo_id, "concept", "done", result=concept_out, add_attempt=True)

    assert concept_out["spec_written_by_director"] is True
    assert concept_out["viral_pre_score"] >= 8.0
    assert concept_out["is_fun_and_watchable"] is True
    assert director_calls["n"] == 3  # 1 trend research + 1 weak draft + 1 revised draft

    dialogue = get_viral_dialogue(wo_id, store=store, bus=MessageBus())
    senders_recipients = {(m["sender"], m["recipient"]) for m in dialogue["messages"]}
    assert ("manager", "producer") in senders_recipients
    assert ("producer", "director") in senders_recipients
    assert ("quality_reviewer", "director") in senders_recipients
    assert ("director", "image_artist") in senders_recipients


def test_autonomous_http_endpoints_and_agent_guard(clean_env, monkeypatch):
    tmp_path = clean_env
    services = team.build_services(tmp_path / "config")
    monkeypatch.setattr(team, "get_services", lambda: services)
    chans = ChannelStore(tmp_path / "ch.json", lambda: [{"id": "c_viral", "name": "Viral Main", "connected": True, "configured": True}])
    monkeypatch.setattr(team_manager, "_channels", lambda: chans)
    queued = []
    monkeypatch.setattr(team_manager, "enqueue_work_order", lambda db, wo: queued.append(wo) or ("p1", "job-v1"))

    app = FastAPI()
    app.include_router(team_manager.router)
    client = TestClient(app)

    status = client.get("/api/team/autonomous/frontier-status")
    assert status.status_code == 200
    assert "frontier" in status.json() and "local_gpu" in status.json()

    # Crew agents cannot self-launch
    forbidden = client.post(
        "/api/team/autonomous/produce",
        json={"prompt": "Trending AI video"},
        headers={AGENT_HEADER: "producer"},
    )
    assert forbidden.status_code == 403

    res = client.post("/api/team/autonomous/produce", json={"prompt": "Trending AI coding tools in 2026"})
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["channel_id"] == "c_viral"
    assert data["template"] == "viral_short"
    assert data["job_id"] == "job-v1"
    assert queued == [data["id"]]

    dlg = client.get(f"/api/team/autonomous/{data['id']}/dialogue")
    assert dlg.status_code == 200
    assert dlg.json()["work_order_id"] == data["id"]
    assert len(dlg.json()["messages"]) >= 1
    assert client.get("/api/team/autonomous/nonexistent/dialogue").status_code == 404

    both = client.post(
        "/api/team/autonomous/produce",
        json={"prompt": "Trending AI topics today", "format_mode": "both", "avoid_local_gpu": True},
    )
    assert both.status_code == 200, both.text
    assert both.json()["template"] == "viral_both"
    assert both.json()["avoid_local_gpu"] is True


def test_cpu_bgm_synth_and_bridge_provider_pick(tmp_path):
    from engine.studio_team.viral.bridge_client import pick_open_provider
    from engine.studio_team.viral.media_cpu import synth_cpu_bgm

    wav = synth_cpu_bgm(10.0, tmp_path / "bgm.wav", mood="comedy", bpm=115)
    assert wav.is_file() and wav.stat().st_size > 10000

    st = {
        "extension_active": True,
        "providers": {
            "meta_ai": {"isOpen": True, "authState": "unknown", "capabilities": {"textToImage": True, "textGeneration": True}},
            "gemini": {"isOpen": True, "authState": "unknown", "capabilities": {"textToImage": True, "textGeneration": True, "multimodalVision": True}},
        },
    }
    assert pick_open_provider("text", status=st) == "gemini"
    assert pick_open_provider("image", aspect_ratio="9:16", status=st) == "gemini"
    assert pick_open_provider("image", aspect_ratio="16:9", status=st) == "gemini"
    st_no_gem = {"extension_active": True, "providers": {"chatgpt": {"isOpen": True, "authState": "unknown", "capabilities": {"textToImage": True, "textGeneration": True}}}}
    assert pick_open_provider("image", aspect_ratio="16:9", status=st_no_gem) == "chatgpt"
    assert pick_open_provider("vision", status=st) == "gemini"
    assert pick_open_provider("video", status=st) is None


@pytest.mark.asyncio
async def test_default_image_and_video_workflows_zimage_and_google_flow(monkeypatch):
    """Default image workflow routes to local zimage_turbo and default video workflow routes to google_flow."""
    from engine.api.routers.browser_bridge import ExecuteAutomatedRequest, execute_automated_browser_generation
    from engine.studio_team.viral.bridge_client import (
        DEFAULT_IMAGE_PROVIDER,
        DEFAULT_VIDEO_PROVIDER,
        execute_bridge_image,
        execute_bridge_video,
    )

    assert DEFAULT_IMAGE_PROVIDER == "gemini"
    assert DEFAULT_VIDEO_PROVIDER == "google_flow"
    req_v = ViralProductionRequest(prompt="Test viral defaults")
    assert req_v.image_workflow == "zimage_turbo"
    assert req_v.video_workflow == "google_flow"
    assert req_v.use_frontier_images is False
    assert req_v.use_frontier_media is True

    state_manager.command_queue.clear()
    monkeypatch.setattr(state_manager, "extension_active_timestamp", 9e12)

    # browser_bridge "auto" resolves image -> gemini and video -> google_flow
    r_img = execute_automated_browser_generation(
        ExecuteAutomatedRequest(provider_id="auto", modality="image", prompt="Neon cat", project_id="p_def")
    )
    img_cmd = state_manager.command_history[r_img["command_id"]]
    assert img_cmd["providerId"] == "gemini"

    r_vid = execute_automated_browser_generation(
        ExecuteAutomatedRequest(provider_id="auto", modality="video", prompt="Neon cat runs", project_id="p_def")
    )
    vid_cmd = state_manager.command_history[r_vid["command_id"]]
    assert vid_cmd["providerId"] == "google_flow"

    # bridge_client auto-targets gemini (when web bridge requested) and google_flow (video) even when tabs aren't open yet
    state_manager.command_queue.clear()

    async def complete_latest():
        await asyncio.sleep(0.03)
        while state_manager.command_queue:
            cmd = state_manager.command_queue.pop(0)
            cmd["status"] = "COMPLETED"
            if cmd["modality"] == "image":
                cmd["images"] = [{"dataBase64": "AQID"}]
            else:
                cmd["videos"] = [{"dataBase64": "BAUG"}]
            state_manager.command_history[cmd["id"]] = cmd
            state_manager.notify_command(cmd["id"])

    monkeypatch.setattr(
        "engine.studio_team.viral.bridge_client.get_bridge_status",
        lambda: {"extension_active": True, "providers": {}, "proxied": False},
    )
    t1 = asyncio.create_task(complete_latest())
    img_bytes, img_prov = await execute_bridge_image("Draw a cat", timeout_s=5.0)
    await t1
    assert img_prov == "web_bridge:gemini" and img_bytes == b"\x01\x02\x03"

    t2 = asyncio.create_task(complete_latest())
    vid_bytes, vid_prov = await execute_bridge_video("Animate cat", first_frame_bytes=b"\x01", timeout_s=5.0)
    await t2
    assert vid_prov == "web_bridge:google_flow" and vid_bytes == b"\x04\x05\x06"


def test_extract_clean_bridge_text_prefers_plain_text_over_html():
    from engine.studio_team.viral.bridge_client import extract_clean_bridge_text

    cmd = {
        "markdown": '<div _ngcontent="1"><code-block><span class="hljs-attr">"ok"</span></code-block></div>',
        "text": 'JSON\n{\n  "ok": true\n}',
    }
    assert extract_clean_bridge_text(cmd) == 'JSON\n{\n  "ok": true\n}'
    assert extract_clean_bridge_text({"markdown": "<div><p>Hello &amp; world</p></div>"}) == "Hello & world"


@pytest.mark.asyncio
async def test_extract_image_bytes_skips_excluded_hashes_and_square_logos():
    import base64
    import hashlib
    import io
    from PIL import Image
    from engine.studio_team.viral.bridge_client import _extract_image_bytes

    def png_bytes(color, size):
        buf = io.BytesIO()
        Image.new("RGB", size, color).save(buf, "PNG")
        return buf.getvalue()

    old_landscape = png_bytes((10, 20, 30), (1024, 576))
    square_logo = png_bytes((255, 255, 255), (720, 720))
    fresh_landscape = png_bytes((40, 80, 120), (1024, 576))

    cmd = {
        "images": [
            {"dataBase64": base64.b64encode(old_landscape).decode()},
            {"dataBase64": base64.b64encode(square_logo).decode()},
            {"dataBase64": base64.b64encode(fresh_landscape).decode()},
        ]
    }
    excluded = {hashlib.sha256(old_landscape).hexdigest()}
    picked = await _extract_image_bytes(cmd, proxied=False, exclude_hashes=excluded, aspect_ratio="16:9")
    assert picked == fresh_landscape

    # Only square logo or excluded duplicate available -> returns None rather than polluting a 16:9 scene
    cmd_bad_only = {
        "images": [
            {"dataBase64": base64.b64encode(old_landscape).decode()},
            {"dataBase64": base64.b64encode(square_logo).decode()},
        ]
    }
    assert await _extract_image_bytes(cmd_bad_only, proxied=False, exclude_hashes=excluded, aspect_ratio="16:9") is None

    from engine.studio_team.viral.bridge_client import _has_extractable_media

    assert _has_extractable_media({"images": [{"sourceUrl": "blob:https://gemini.google.com/123"}]}) is False
    assert _has_extractable_media({"imported_assets": [{"asset_id": "a1", "filename": "x.webp"}]}) is True
