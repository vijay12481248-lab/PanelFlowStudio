"""Unit tests for Agent #1: Antigravity-backed Multi-Frontier Researcher Agent & 3/3 Consensus Engine."""
from __future__ import annotations

import json
from contextlib import asynccontextmanager
from typing import Any, Dict, List

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from engine.api.routers import team_manager
from engine.database.session import SessionLocal, init_db
from engine.memory import ChatOrchestrator, ProviderCallResult, get_capsule, list_decisions
from engine.studio_team.bus import MessageBus
from engine.studio_team.collab_db import ensure_collab_tables
from engine.studio_team.secret_store import SecretStore
from engine.studio_team.viral.researcher import (
    FRONTIER_PANEL_PROVIDERS,
    FrontierResearcherWorkflow,
    ResearchRunRequest,
)
from engine.studio_team.viral.researcher_pkg.agent_runner import build_antigravity_researcher_config
from engine.studio_team.viral.researcher_pkg.consensus import evaluate_consensus, parse_provider_vote


def test_consensus_engine_enforces_strict_3_of_3_and_recomputes_scores():
    # LLM claims APPROVE even though scores weighted sum is 6.0 -> must be normalized & not approved
    v1 = parse_provider_vote(
        provider="chatgpt",
        gate_kind="angle",
        raw_text=json.dumps({
            "scores": {"trend_velocity": 6, "curiosity_gap": 6, "broad_audience_appeal": 6, "visual_adaptability": 6},
            "verdict": "APPROVE",
            "hard_veto_flags": [],
            "swipe_away_risks": ["Too slow", "Overdone meme"],
            "required_fixes": ["Sharpen hook"],
        }),
    )
    assert v1.weighted_score == 6.0
    assert v1.verdict == "REVISE"

    v2 = parse_provider_vote(
        provider="meta_ai",
        gate_kind="angle",
        raw_text=json.dumps({
            "scores": {"trend_velocity": 9, "curiosity_gap": 8, "broad_audience_appeal": 8, "visual_adaptability": 8},
            "verdict": "APPROVE",
            "hard_veto_flags": [],
            "swipe_away_risks": ["Pacing risk", "Text density"],
            "required_fixes": [],
        }),
    )
    v3 = parse_provider_vote(
        provider="gemini",
        gate_kind="angle",
        raw_text=json.dumps({
            "scores": {"trend_velocity": 8, "curiosity_gap": 9, "broad_audience_appeal": 8, "visual_adaptability": 8},
            "verdict": "APPROVE",
            "hard_veto_flags": [],
            "swipe_away_risks": ["Need punchier outro", "Niche jargon"],
            "required_fixes": [],
        }),
    )

    res_split = evaluate_consensus(
        gate_kind="angle",
        candidate_id="c1",
        revision_num=0,
        votes=[v1, v2, v3],
        expected_providers=FRONTIER_PANEL_PROVIDERS,
    )
    assert res_split.status == "REVISE"
    assert res_split.unanimous_3_of_3 is False
    assert res_split.approve_count == 2

    # Hard veto overrides everything
    v_veto = parse_provider_vote(
        provider="chatgpt",
        gate_kind="angle",
        raw_text=json.dumps({
            "scores": {"trend_velocity": 9, "curiosity_gap": 9, "broad_audience_appeal": 9, "visual_adaptability": 9},
            "verdict": "APPROVE",
            "hard_veto_flags": ["stale_or_unverified_trend"],
            "swipe_away_risks": ["Old 2023 topic", "No novelty"],
        }),
    )
    res_veto = evaluate_consensus(
        gate_kind="angle",
        candidate_id="c1",
        revision_num=0,
        votes=[v_veto, v2, v3],
        expected_providers=FRONTIER_PANEL_PROVIDERS,
    )
    assert res_veto.status == "HARD_VETO"
    assert res_veto.unanimous_3_of_3 is False

    # Missing/unavailable provider produces DEGRADED_QUORUM (never silent 3/3 pass)
    v_down = parse_provider_vote(provider="chatgpt", gate_kind="angle", raw_text="", success=False, error="tab down")
    res_deg = evaluate_consensus(
        gate_kind="angle",
        candidate_id="c1",
        revision_num=0,
        votes=[v_down, v2, v3],
        expected_providers=FRONTIER_PANEL_PROVIDERS,
    )
    assert res_deg.status == "DEGRADED_QUORUM"
    assert res_deg.unavailable_providers == ["chatgpt"]


def test_build_antigravity_researcher_config_selects_local_openai_or_gemini_sdk(tmp_path, monkeypatch):
    import google.antigravity as ag

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    secrets = SecretStore(tmp_path / "secrets.json")

    def sample_tool(query: str) -> str:
        """Sample PythonTool."""
        return query

    cfg_local, label_local = build_antigravity_researcher_config(
        system_instructions="Test sys",
        workspace=str(tmp_path),
        python_tools=[sample_tool],
        secrets=secrets,
    )
    assert isinstance(cfg_local, ag.LocalOpenAIAgentConfig)
    assert label_local == "antigravity:local_openai:qwen3.5:9b"
    assert cfg_local.base_url == "http://127.0.0.1:11434/v1"
    assert cfg_local.capabilities.enabled_tools == []
    assert len(cfg_local.tools) == 1

    secrets.set("sdk:gemini", "AIza-fake-test-key")
    cfg_sdk, label_sdk = build_antigravity_researcher_config(
        system_instructions="Test sys",
        workspace=str(tmp_path),
        python_tools=[sample_tool],
        secrets=secrets,
    )
    assert isinstance(cfg_sdk, ag.LocalAgentConfig)
    assert label_sdk == "antigravity:sdk:gemini-2.5-flash"
    assert cfg_sdk.vertex is False


@pytest.mark.asyncio
async def test_researcher_workflow_4_phase_consensus_antigravity_and_memory(tmp_path):
    init_db()
    ensure_collab_tables()
    bus = MessageBus()
    observed_calls: List[Dict[str, str]] = []

    async def fake_dispatcher(
        provider_id: str,
        compiled_prompt: str,
        project_id: str,
        reset_session: bool,
        timeout_seconds: float,
    ) -> ProviderCallResult:
        observed_calls.append({"provider": provider_id, "prompt": compiled_prompt})
        if "What are the top trending topics today" in compiled_prompt:
            payload = {
                "topics": [
                    {
                        "topic": "Tired Old AI Joke",
                        "hook": "AI JOKE",
                        "angle": "Same recycled cliché",
                        "why_trending": "Weak novelty",
                    },
                    {
                        "topic": "Local AI Agents Building Chrome Videos Zero Cost",
                        "hook": "FREE AI STUDIO",
                        "angle": "How local agents + free frontier tabs outproduce $200/mo SaaS",
                        "why_trending": "Creator shift toward local-first workflows",
                    },
                ]
            }
            return ProviderCallResult(success=True, provider_id=provider_id, text=json.dumps(payload), latency_ms=10)

        if "BLIND AUDIENCE RETENTION REVIEW" in compiled_prompt:
            # Candidate 1 gets hard vetoed by Gemini; Candidate 2 passes 3/3!
            if "Tired Old AI Joke" in compiled_prompt and provider_id == "gemini":
                vote = {
                    "scores": {"trend_velocity": 4, "curiosity_gap": 4, "broad_audience_appeal": 5, "visual_adaptability": 5},
                    "verdict": "REJECT",
                    "hard_veto_flags": ["saturated_cliche"],
                    "swipe_away_risks": ["Viewers saw this 100 times", "Zero curiosity hook"],
                    "required_fixes": ["Pick fresh angle"],
                    "rationale": "Overdone topic",
                }
            else:
                vote = {
                    "scores": {"trend_velocity": 9, "curiosity_gap": 9, "broad_audience_appeal": 8, "visual_adaptability": 8},
                    "verdict": "APPROVE",
                    "hard_veto_flags": [],
                    "swipe_away_risks": ["Show real output by second 2", "Avoid tech jargon"],
                    "required_fixes": [],
                    "rationale": "Strong hook and mass creator curiosity",
                }
            return ProviderCallResult(success=True, provider_id=provider_id, text=json.dumps(vote), latency_ms=12)

        if "BLIND PRODUCTION SCRIPT SIGN-OFF GATE" in compiled_prompt:
            vote = {
                "scores": {"hook_stopping_power": 9, "pacing_and_retention": 8, "visual_script_sync": 9, "payoff_and_cta": 8},
                "verdict": "APPROVE",
                "hard_veto_flags": [],
                "swipe_away_risks": ["Keep scene 2 under 5s", "Big subtitle contrast"],
                "required_fixes": [],
                "rationale": "Crisp pacing and animate-ready visuals",
            }
            return ProviderCallResult(success=True, provider_id=provider_id, text=json.dumps(vote), latency_ms=11)

        return ProviderCallResult(success=False, provider_id=provider_id, error="unexpected prompt")

    seen_agent_tools: List[int] = []

    class FakeResp:
        def __init__(self, txt: str) -> None:
            self._txt = txt

        async def text(self) -> str:
            return self._txt

    class FakeAgent:
        def __init__(self, cfg: Any) -> None:
            seen_agent_tools.append(len(cfg.tools))

        async def chat(self, prompt: str) -> FakeResp:
            if "Write a" in prompt and "script" in prompt:
                return FakeResp(json.dumps({
                    "title": "Free Local AI Video Studio",
                    "hook_line": "STOP PAYING $200/MO",
                    "angle_thesis": "Show how local agents orchestrate free frontier web tabs",
                    "scenes": [
                        {"scene_id": 1, "duration_sec": 3.5, "narration": "Stop paying two hundred bucks a month for AI video tools.", "on_screen_text": "$0 STUDIO", "visual_intent": "Stickman tears giant cloud bill in half", "pattern_interrupt": "Snap zoom"},
                        {"scene_id": 2, "duration_sec": 5.5, "narration": "Three free browser tabs plus one local brain can agree on viral ideas.", "on_screen_text": "3/3 VOTE", "visual_intent": "Stickman conducts three glowing orbs labeled GPT, Meta, Gemini", "pattern_interrupt": "Color flash"},
                        {"scene_id": 3, "duration_sec": 6.0, "narration": "If even one disagrees, the bad script dies before wasting render time.", "on_screen_text": "NO FLOPS", "visual_intent": "Stamp slams REJECTED onto boring script card", "pattern_interrupt": "Stamp thud"},
                        {"scene_id": 4, "duration_sec": 5.0, "narration": "Every rejection gets saved to shared memory so your crew gets smarter.", "on_screen_text": "MEMORY", "visual_intent": "Glowing brain timeline stores cards and hands off to director", "pattern_interrupt": "Loop cut"},
                    ],
                    "cta_line": "Want agent #2 next? Comment DIRECTOR below.",
                }))
            return FakeResp(json.dumps({
                "ranked_candidates": [
                    {
                        "topic": "Tired Old AI Joke",
                        "hook": "AI JOKE",
                        "angle": "Recycled meme",
                        "why_trending": "Weak",
                    },
                    {
                        "topic": "Local AI Agents Building Chrome Videos Zero Cost",
                        "hook": "STOP PAYING $200/MO",
                        "angle": "Local agents + free frontier tabs outproduce $200/mo SaaS",
                        "why_trending": "High creator demand right now",
                    },
                ]
            }))

    @asynccontextmanager
    async def fake_agent_factory(cfg: Any):
        yield FakeAgent(cfg)

    orch = ChatOrchestrator(dispatcher=fake_dispatcher)
    wf = FrontierResearcherWorkflow(orchestrator=orch, bus=bus, agent_factory=fake_agent_factory)

    with SessionLocal() as db:
        handoff = await wf.run(
            ResearchRunRequest(
                niche_hint="AI automation workflows",
                channel_id="ch_test",
                project_id="res_e2e_proj",
                work_order_id="wo_test_1",
                max_candidates=2,
                max_revisions=1,
            ),
            db=db,
        )

        assert handoff.consensus_status == "APPROVED_3_OF_3"
        assert handoff.chosen_topic == "Local AI Agents Building Chrome Videos Zero Cost"
        assert handoff.human_tiebreak_required is False
        assert len(handoff.rejected_candidates) == 1
        assert handoff.rejected_candidates[0]["topic"] == "Tired Old AI Joke"
        assert len(handoff.scenes) == 4
        assert handoff.agent_runtime_used.startswith("antigravity:")
        assert seen_agent_tools and all(n == 2 for n in seen_agent_tools)

        # Verify Shared Memory persistence: Decisions + Capsule + FTS/MessageBus
        decs = list_decisions(db, project_id="res_e2e_proj", active_only=True)
        kinds = {d["kind"] for d in decs}
        assert {"trend_shortlist", "angle_rejected", "angle_approved", "script_approved"} <= kinds

        cap = get_capsule(db, handoff.thread_id)
        assert cap is not None and any("APPROVED_3_OF_3" in d for d in cap["decisions"])

        inbox = bus.inbox("director")
        assert any(m["kind"] == "handoff" and m["work_order_id"] == "wo_test_1" for m in inbox)

        # Verify Memory REST inspection endpoint works cleanly
        app = FastAPI()
        app.include_router(team_manager.router)
        client = TestClient(app)
        mem = client.get("/api/team/autonomous/research/memory", params={"project_id": "res_e2e_proj"})
        assert mem.status_code == 200
        assert "Tired Old AI Joke" in mem.json()["avoided_topics"]
        assert "Free Local AI Video Studio" in mem.json()["past_approved"]


def test_interactive_council_session_game_and_mcp_approval_gate():
    """Antigravity <-> Researcher <-> 3-Frontier Council loop handles Game/Android domains, Q&A, Copy-Paste prompts & approval gate."""
    from engine.mcp.server import MCPServer
    from engine.studio_team.viral.researcher import ResearchSessionManager

    init_db()
    ensure_collab_tables()
    calls: List[str] = []

    async def fake_dispatcher(
        provider_id: str,
        compiled_prompt: str,
        project_id: str,
        reset_session: bool,
        timeout_seconds: float,
    ) -> ProviderCallResult:
        calls.append(provider_id)
        if "PROJECT CONCEPT:" in compiled_prompt:
            return ProviderCallResult(
                success=True,
                provider_id=provider_id,
                text=json.dumps({
                    "recommended_direction": "Build an extraction survival roguelite using Godot 4 with stylized cell-shading for Android & Steam.",
                    "tech_stack": ["Godot 4.3", "GDScript", "Steamworks SDK", "Android Vulkan/GLES3"],
                    "project_structure": ["scenes/", "scripts/player/", "scripts/combat/", "autoload/"],
                    "best_practices": ["Decouple input via event bus", "Fixed 60Hz physics tick"],
                    "open_questions": ["Should multiplayer be co-op or async leaderboards?"],
                    "copy_paste_prompt": "Create a Godot 4 survival roguelite skeleton in scenes/ & scripts/ with fixed 60Hz physics and Android touch controls.",
                }),
                latency_ms=10,
            )
        if "BLIND ARCHITECTURE & EXECUTION PROMPT REVIEW" in compiled_prompt:
            return ProviderCallResult(
                success=True,
                provider_id=provider_id,
                text=json.dumps({
                    "scores": {"feasibility": 9, "architecture_quality": 9, "market_appeal": 8, "execution_clarity": 9},
                    "verdict": "APPROVE",
                    "hard_veto_flags": [],
                    "swipe_away_risks": ["Clarify multiplayer mode first", "Profile mid-tier Android thermals"],
                    "required_fixes": [],
                }),
                latency_ms=9,
            )
        if "FOLLOW-UP CLARIFICATION ROUND" in compiled_prompt:
            return ProviderCallResult(
                success=True,
                provider_id=provider_id,
                text=json.dumps({
                    "updated_decisions": ["Singleplayer + async leaderboard ghosts for fast Android & Steam launch"],
                    "open_questions": [],
                    "copy_paste_prompt": "FINAL PROMPT: Build Godot 4 extraction roguelite (Android + Steam) with singleplayer core loop and async ghost leaderboards.",
                    "scores": {"feasibility": 9, "architecture_quality": 9, "market_appeal": 9, "execution_clarity": 9},
                    "verdict": "APPROVE",
                    "hard_veto_flags": [],
                    "swipe_away_risks": ["Lock 30fps battery saver on Android", "Test controller + touch input"],
                    "required_fixes": [],
                }),
                latency_ms=8,
            )
        return ProviderCallResult(success=False, provider_id=provider_id, error="unexpected")

    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def no_local_sdk(_cfg):
        raise RuntimeError("offline in unit test")
        yield  # pragma: no cover

    mgr = ResearchSessionManager(
        orchestrator=ChatOrchestrator(dispatcher=fake_dispatcher),
        bus=MessageBus(),
        agent_factory=no_local_sdk,
    )

    app = FastAPI()
    app.include_router(team_manager.router)
    app.include_router(team_manager.writes)
    app.dependency_overrides[team_manager.get_research_session_manager] = lambda: mgr
    client = TestClient(app)

    # 1. Start session -> queries ChatGPT, Meta AI, Gemini -> pauses with open_questions + initial copy_paste_prompt
    r1 = client.post(
        "/api/team/autonomous/research/sessions",
        json={
            "concept": "Viral AAA-style sci-fi survival game",
            "domain_type": "game",
            "target_platforms": ["Android", "Windows", "Steam"],
            "project_id": "game_arch_proj",
        },
    )
    assert r1.status_code == 200
    s1 = r1.json()
    sid = s1["session_id"]
    assert s1["status"] == "NEEDS_CLARIFICATION"
    assert s1["consensus_status"] == "APPROVED_3_OF_3"
    assert "Godot 4" in s1["copy_paste_prompt"]
    assert any("co-op" in q.lower() for q in s1["open_questions"])

    frontier_calls_before_local = len(calls)

    # 2. Simple local clarification (ask_frontier=False) -> ZERO frontier calls consumed!
    r2_local = client.post(
        f"/api/team/autonomous/research/sessions/{sid}/reply",
        json={"message": "Use portrait-friendly HUD buttons too.", "ask_frontier": False},
    )
    assert r2_local.status_code == 200
    assert len(calls) == frontier_calls_before_local
    assert "portrait-friendly HUD" in r2_local.json()["copy_paste_prompt"]

    # 3. Follow-up reasoning clarification to 3-Frontier Council (ask_frontier=True) -> awaits final approval
    r3_council = client.post(
        f"/api/team/autonomous/research/sessions/{sid}/reply",
        json={"message": "Let's do singleplayer + async leaderboards first.", "ask_frontier": True},
    )
    assert r3_council.status_code == 200
    s3 = r3_council.json()
    assert s3["status"] == "AWAITING_FINAL_APPROVAL"
    assert s3["open_questions"] == []
    assert "FINAL PROMPT:" in s3["copy_paste_prompt"]

    # 4. Explicit final approval locks plan in Shared Memory & completes session
    r4_app = client.post(
        f"/api/team/autonomous/research/sessions/{sid}/approve",
        json={"approved": True, "note": "Proceed to coding"},
    )
    assert r4_app.status_code == 200
    s4 = r4_app.json()
    assert s4["status"] == "APPROVED_AND_HANDED_OFF"

    with SessionLocal() as db:
        decs = list_decisions(db, project_id="game_arch_proj", active_only=True)
        assert any(d["kind"] == "final_approved_plan" for d in decs)

    # 5. Verify all 5 Researcher MCP tools are registered in both 'manager' and 'all' profiles
    mgr_names = {t["name"] for t in MCPServer(profile="manager").exposed_tools()}
    assert {
        "panelflow_researcher_start",
        "panelflow_researcher_reply",
        "panelflow_researcher_status",
        "panelflow_researcher_trace",
        "panelflow_researcher_approve",
    } <= mgr_names


def test_extensible_5_member_council_delegation_and_provenance():
    """5-member council (ChatGPT, Meta AI, Gemini, DeepSeek, Qwen) delegates peer questions in batches with full provenance."""
    from contextlib import asynccontextmanager
    from engine.studio_team.viral.researcher import ResearchSessionManager

    init_db()
    ensure_collab_tables()
    dispatched: List[Dict[str, str]] = []

    async def fake_dispatcher(
        provider_id: str,
        compiled_prompt: str,
        project_id: str,
        reset_session: bool,
        timeout_seconds: float,
    ) -> ProviderCallResult:
        dispatched.append({"provider": provider_id, "prompt": compiled_prompt})
        if "COUNCIL DELEGATION HOP" in compiled_prompt:
            # Verify ChatGPT & Gemini's questions to DeepSeek were batched into ONE DeepSeek call
            if provider_id == "deepseek":
                assert "FROM chatgpt" in compiled_prompt and "FROM gemini" in compiled_prompt
                return ProviderCallResult(
                    success=True,
                    provider_id="deepseek",
                    text=json.dumps({
                        "summary": "Offline Room DB + WorkManager sync resolves offline consistency cleanly.",
                        "answers": [{"in_reply_to": "batch", "answer": "Use Room SQLite WAL + WorkManager exponential backoff."}],
                        "locked_recommendations": ["Use Android Room WAL + WorkManager offline sync"],
                        "questions_for": [{"to_member": "owner", "question": "Support WearOS companion or phone-only?", "reason": "Scope"}],
                        "vote": "APPROVE",
                        "copy_paste_prompt": "Build Android Kotlin Jetpack Compose app with Room WAL + WorkManager.",
                    }),
                    latency_ms=10,
                )
            return ProviderCallResult(
                success=True,
                provider_id=provider_id,
                text=json.dumps({
                    "summary": f"{provider_id} resolved delegated peer questions.",
                    "answers": [{"in_reply_to": "q", "answer": "Verified clean startup under 600ms"}],
                    "locked_recommendations": ["Enable Baseline Profiles for cold-start speed"],
                    "questions_for": [],
                    "vote": "APPROVE",
                    "copy_paste_prompt": "Build Android Kotlin Compose app with Room WAL, WorkManager, Baseline Profiles.",
                }),
                latency_ms=9,
            )

        if "BLIND ARCHITECTURE & EXECUTION PROMPT REVIEW" in compiled_prompt:
            return ProviderCallResult(
                success=True,
                provider_id=provider_id,
                text=json.dumps({
                    "scores": {"feasibility": 9, "architecture_quality": 9, "market_appeal": 9, "execution_clarity": 9},
                    "verdict": "APPROVE",
                    "hard_veto_flags": [],
                    "swipe_away_risks": ["Check Android 15 foreground service rules", "Keep APK under 25MB"],
                    "required_fixes": [],
                }),
                latency_ms=8,
            )

        # Hop 0 Kickoff per member role
        q_map = {
            "chatgpt": [{"to_member": "deepseek", "question": "How to guarantee offline-first Room DB sync without conflicts?", "reason": "Offline sync risk"}],
            "gemini": [{"to_member": "deepseek", "question": "Best encryption overhead tradeoff for Room on mid-tier Android?", "reason": "Battery/CPU"}],
            "meta_ai": [{"to_member": "qwen", "question": "How fast can Jetpack Compose cold-start on 4GB RAM devices?", "reason": "Retention"}],
            "deepseek": [],
            "qwen": [],
        }
        return ProviderCallResult(
            success=True,
            provider_id=provider_id,
            text=json.dumps({
                "summary": f"{provider_id} initial pitch ready.",
                "tech_stack": ["Kotlin", "Jetpack Compose", "Room DB", "Hilt"],
                "project_structure": ["app/ui/", "app/data/", "app/domain/", "app/workers/"],
                "best_practices": ["Clean Architecture MVVM + UDF"],
                "questions_for": q_map.get(provider_id, []),
                "vote": "APPROVE",
                "copy_paste_prompt": "Create Kotlin Jetpack Compose Android app scaffold.",
            }),
            latency_ms=11,
        )

    @asynccontextmanager
    async def no_sdk(_cfg):
        raise RuntimeError("offline")
        yield  # pragma: no cover

    mgr = ResearchSessionManager(
        orchestrator=ChatOrchestrator(dispatcher=fake_dispatcher),
        bus=MessageBus(),
        agent_factory=no_sdk,
    )
    app = FastAPI()
    app.include_router(team_manager.router)
    app.include_router(team_manager.writes)
    app.dependency_overrides[team_manager.get_research_session_manager] = lambda: mgr
    client = TestClient(app)

    roster = ["chatgpt", "meta_ai", "gemini", "deepseek", "qwen"]
    res = client.post(
        "/api/team/autonomous/research/sessions",
        json={
            "concept": "AI habit coach Android app with offline widgets",
            "domain_type": "android_app",
            "target_platforms": ["Android"],
            "providers": roster,
            "max_hops": 2,
            "project_id": "android_5m_proj",
        },
    )
    assert res.status_code == 200
    data = res.json()
    sid = data["session_id"]
    assert data["hop_count"] == 1
    assert len(data["council_roster"]) == 5
    assert data["consensus_status"] == "APPROVED_5_OF_5"
    assert data["status"] == "NEEDS_CLARIFICATION"  # DeepSeek asked owner about WearOS!
    assert any("WearOS" in q for q in data["open_questions"])

    # Verify DeepSeek received ONE batched delegation call (not two separate calls!)
    deepseek_hops = [d for d in dispatched if d["provider"] == "deepseek" and "COUNCIL DELEGATION HOP" in d["prompt"]]
    assert len(deepseek_hops) == 1

    # Verify full provenance trace endpoint records kickoff -> delegated_question -> delegated_answer -> council_vote
    tr = client.get(f"/api/team/autonomous/research/sessions/{sid}/trace")
    assert tr.status_code == 200
    trace = tr.json()["provenance_trace"]
    kinds = {e["kind"] for e in trace}
    assert {"kickoff", "delegated_question", "delegated_answer", "council_vote"} <= kinds
    assert any(e["from_member"] == "deepseek" and e["to_member"] == "owner" and "WearOS" in e["summary"] for e in trace)

    # Answer owner clarification locally & approve
    rep = client.post(f"/api/team/autonomous/research/sessions/{sid}/reply", json={"message": "Phone-only for v1.", "ask_frontier": False})
    assert rep.status_code == 200 and rep.json()["status"] == "AWAITING_FINAL_APPROVAL"
    app_res = client.post(f"/api/team/autonomous/research/sessions/{sid}/approve", json={"approved": True})
    assert app_res.status_code == 200 and app_res.json()["status"] == "APPROVED_AND_HANDED_OFF"


@pytest.mark.asyncio
async def test_local_qwen_compression_bypasses_sdk_wrapper_with_think_false(monkeypatch):
    """When no Gemini SDK key or custom factory is given, local qwen3.5:9b calls /api/chat with think=False & format schema."""
    import httpx
    from engine.studio_team.viral.researcher_pkg import agent_runner

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(agent_runner, "_resolve_gemini_sdk_key", lambda secrets=None: "")

    captured: Dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["url"] = str(request.url)
        captured["body"] = json.loads(request.content.decode("utf-8"))
        return httpx.Response(
            200,
            json={
                "message": {
                    "role": "assistant",
                    "content": json.dumps({"recommended_direction": "Fast local", "copy_paste_prompt": "DONE"}),
                }
            },
        )

    orig_helper = agent_runner._call_ollama_direct_json

    async def patched_direct(**kw: Any):
        kw["transport"] = httpx.MockTransport(handler)
        return await orig_helper(**kw)

    monkeypatch.setattr(agent_runner, "_call_ollama_direct_json", patched_direct)

    schema = {"type": "object", "required": ["copy_paste_prompt"]}
    parsed, rt, _raw = await agent_runner.run_antigravity_research_step(
        prompt="Compress plan",
        system_instructions="Be concise",
        response_schema=schema,
    )
    assert rt == "ollama:direct:qwen3.5:9b"
    assert parsed == {"recommended_direction": "Fast local", "copy_paste_prompt": "DONE"}
    assert captured["url"].endswith("/api/chat")
    assert captured["body"]["think"] is False
    assert captured["body"]["format"] == schema
