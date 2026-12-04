"""Unit tests for Agent #2 (Architect / Planner Agent) consuming Researcher's approved prompt & Memory Capsule."""
from __future__ import annotations

from contextlib import asynccontextmanager
import json
from typing import Any, Dict, List

from fastapi import FastAPI
from fastapi.testclient import TestClient

from engine.api.routers import team_manager
from engine.database.session import SessionLocal, init_db
from engine.mcp.server import MCPServer
from engine.memory.orchestrator import ChatOrchestrator, ProviderCallResult
from engine.memory.store import get_capsule, list_decisions
from engine.studio_team.bus import MessageBus
from engine.studio_team.collab_db import ensure_collab_tables
from engine.studio_team.viral.architect import ArchitectSessionManager
from engine.studio_team.viral.researcher import ResearchSessionManager


def test_architect_consumes_approved_research_capsule_and_runs_council():
    """Researcher -> Approve -> Architect Agent #2 inherits capsule, delegates peer Q&A,
    compresses milestones locally with Ollama SDK, supports $0 local refine, and locks approval in Shared Memory.
    """
    init_db()
    ensure_collab_tables()
    calls: List[Dict[str, str]] = []
    bus = MessageBus()

    async def fake_dispatcher(
        provider_id: str,
        compiled_prompt: str,
        project_id: str,
        reset_session: bool,
        timeout_seconds: float,
    ) -> ProviderCallResult:
        calls.append({"provider": provider_id, "prompt": compiled_prompt})

        # --- Agent #1 Researcher prompts ---
        if "PROJECT CONCEPT:" in compiled_prompt and "APPROVED RESEARCHER PROMPT" not in compiled_prompt:
            return ProviderCallResult(
                success=True,
                provider_id=provider_id,
                text=json.dumps({
                    "summary": "Build an Android offline-first Jetpack Compose task & streak app.",
                    "tech_stack": ["Kotlin", "Jetpack Compose", "Room WAL", "WorkManager"],
                    "project_structure": ["app/ui/", "app/data/", "app/domain/"],
                    "best_practices": ["Unidirectional Data Flow"],
                    "questions_for": [],
                    "vote": "APPROVE",
                    "copy_paste_prompt": "RESEARCH PROMPT: Build Kotlin Compose offline task tracker with Room WAL & WorkManager.",
                }),
                latency_ms=10,
            )
        if "BLIND ARCHITECTURE & EXECUTION PROMPT REVIEW" in compiled_prompt:
            return ProviderCallResult(
                success=True,
                provider_id=provider_id,
                text=json.dumps({
                    "scores": {"feasibility": 9, "architecture_quality": 9, "market_appeal": 9, "execution_clarity": 9},
                    "verdict": "APPROVE",
                    "hard_veto_flags": [],
                    "swipe_away_risks": ["Validate Room migration testing"],
                    "required_fixes": [],
                }),
                latency_ms=8,
            )

        # --- Agent #2 Architect prompts ---
        if "Agent #2 (PanelFlow Architect" in compiled_prompt:
            # Verify Researcher's approved prompt & capsule decisions were injected!
            assert "RESEARCH PROMPT: Build Kotlin Compose offline task tracker" in compiled_prompt
            assert "INHERITED LOCKED DECISIONS:" in compiled_prompt
            qs = (
                [{"to_member": "deepseek", "question": "Should Room migrations run pre-populated or runtime SQL?", "reason": "Upgrade safety"}]
                if provider_id == "chatgpt"
                else []
            )
            return ProviderCallResult(
                success=True,
                provider_id=provider_id,
                text=json.dumps({
                    "summary": f"{provider_id} partitioned app into Domain, Room Data, Sync Worker & Compose UI modules.",
                    "tech_stack": ["Kotlin 2.0", "Room WAL", "Hilt", "WorkManager"],
                    "project_structure": ["core/model/", "core/database/", "feature/tasks/", "sync/worker/"],
                    "modules": [
                        {"module_id": "M1", "name": "Room Data Layer", "path": "core/database/", "responsibility": "SQLite WAL persistence + DAOs", "interfaces": ["TaskDao"]},
                        {"module_id": "M2", "name": "Sync Worker", "path": "sync/worker/", "responsibility": "WorkManager offline sync", "interfaces": ["SyncWorker"]},
                    ],
                    "milestones": [
                        {
                            "milestone_id": "MS1",
                            "order": 1,
                            "title": "Database & Domain Contracts",
                            "depends_on": [],
                            "deliverables": ["TaskEntity", "TaskDao", "Migration test"],
                            "acceptance_checks": ["Room in-memory migration test passes"],
                            "copy_paste_prompt": "Implement core/database TaskEntity + TaskDao with WAL and unit test.",
                        }
                    ],
                    "risk_register": ["Test Room destructive migration fallback"],
                    "questions_for": qs,
                    "vote": "APPROVE",
                    "copy_paste_prompt": "MASTER ARCHITECT PROMPT: Execute MS1 -> MS2 cleanly.",
                }),
                latency_ms=11,
            )

        if "COUNCIL DELEGATION HOP" in compiled_prompt:
            return ProviderCallResult(
                success=True,
                provider_id=provider_id,
                text=json.dumps({
                    "summary": "Runtime SQL Schema migrations with AutoMigrationSpec prevent data loss.",
                    "answers": [{"in_reply_to": "q1", "answer": "Use Room AutoMigration + MigrationTestHelper."}],
                    "locked_recommendations": ["Mandate MigrationTestHelper CI check"],
                    "questions_for": [{"to_member": "owner", "question": "Target minSdk 26 or 24?", "reason": "WorkManager API surface"}],
                    "vote": "APPROVE",
                    "copy_paste_prompt": "ARCHITECT MASTER: Build core/database (AutoMigration) + sync/worker + feature/tasks.",
                }),
                latency_ms=9,
            )

        if "BLIND ARCHITECTURE & MILESTONE SIGN-OFF GATE" in compiled_prompt:
            return ProviderCallResult(
                success=True,
                provider_id=provider_id,
                text=json.dumps({
                    "scores": {"feasibility": 9, "modularity": 9, "testability": 9, "token_efficiency": 9},
                    "verdict": "APPROVE",
                    "hard_veto_flags": [],
                    "swipe_away_risks": ["Keep Hilt modules scoped cleanly"],
                    "required_fixes": [],
                }),
                latency_ms=8,
            )

        return ProviderCallResult(success=False, provider_id=provider_id, error="unexpected prompt")

    # Mock Antigravity SDK local Ollama synthesizer so we test local compression path cleanly too
    sdk_calls: List[str] = []

    class FakeResp:
        def __init__(self, payload: str) -> None:
            self._payload = payload

        async def text(self) -> str:
            return self._payload

    class FakeAgent:
        def __init__(self, _cfg: Any) -> None:
            pass

        async def chat(self, prompt: str) -> FakeResp:
            sdk_calls.append(prompt)
            if "Compress these" in prompt:
                return FakeResp(
                    json.dumps({
                        "recommended_direction": "Build an Android offline-first Jetpack Compose task & streak app.",
                        "tech_stack": ["Kotlin", "Jetpack Compose", "Room WAL", "WorkManager"],
                        "project_structure": ["app/ui/", "app/data/", "app/domain/"],
                        "best_practices": ["Unidirectional Data Flow"],
                        "open_questions": [],
                        "copy_paste_prompt": "RESEARCH PROMPT: Build Kotlin Compose offline task tracker with Room WAL & WorkManager.",
                    })
                )
            if "Apply this local architectural/milestone adjustment" in prompt:
                return FakeResp(
                    json.dumps({
                        "architecture_overview": "Updated for minSdk 26.",
                        "milestones": [
                            {
                                "milestone_id": "MS1",
                                "order": 1,
                                "title": "Database & Domain Contracts (minSdk 26)",
                                "depends_on": [],
                                "deliverables": ["TaskEntity", "TaskDao"],
                                "acceptance_checks": ["MigrationTestHelper passes"],
                                "copy_paste_prompt": "MS1 (minSdk 26): Implement core/database TaskEntity + TaskDao.",
                            },
                            {
                                "milestone_id": "MS2",
                                "order": 2,
                                "title": "Compose Task UI & Sync Worker",
                                "depends_on": ["MS1"],
                                "deliverables": ["TaskScreen", "SyncWorker"],
                                "acceptance_checks": ["UI + worker tests pass"],
                                "copy_paste_prompt": "MS2: Implement TaskScreen + WorkManager SyncWorker.",
                            },
                        ],
                        "copy_paste_prompt": "LOCAL REFINED PROMPT (minSdk 26): Execute MS1 then MS2.",
                    })
                )
            return FakeResp(
                json.dumps({
                    "architecture_overview": "Clean 2-module offline-first Android architecture with strict AutoMigration.",
                    "tech_stack": ["Kotlin 2.0", "Jetpack Compose", "Room WAL", "Hilt", "WorkManager"],
                    "folder_structure": ["core/database/", "sync/worker/", "feature/tasks/"],
                    "modules": [
                        {"module_id": "M1", "name": "Room Data Layer", "path": "core/database/", "responsibility": "SQLite WAL + AutoMigration", "interfaces": ["TaskDao"]},
                        {"module_id": "M2", "name": "Compose UI & Sync", "path": "feature/tasks/", "responsibility": "UDF UI + WorkManager", "interfaces": ["SyncWorker"]},
                    ],
                    "milestones": [
                        {
                            "milestone_id": "MS1",
                            "order": 1,
                            "title": "Database & Domain Contracts",
                            "depends_on": [],
                            "deliverables": ["TaskEntity", "TaskDao"],
                            "acceptance_checks": ["MigrationTestHelper passes"],
                            "copy_paste_prompt": "MS1: Implement core/database TaskEntity + TaskDao with WAL.",
                        },
                        {
                            "milestone_id": "MS2",
                            "order": 2,
                            "title": "Compose UI & Sync Worker",
                            "depends_on": ["MS1"],
                            "deliverables": ["TaskScreen", "SyncWorker"],
                            "acceptance_checks": ["Instrumented UI + worker tests pass"],
                            "copy_paste_prompt": "MS2: Implement TaskScreen + SyncWorker.",
                        },
                    ],
                    "risk_register": ["Verify Room AutoMigration with MigrationTestHelper"],
                    "copy_paste_prompt": "SYNTHESIZED ARCHITECT PROMPT: Execute MS1 -> MS2.",
                })
            )

    @asynccontextmanager
    async def fake_agent_factory(cfg: Any):
        yield FakeAgent(cfg)

    orch = ChatOrchestrator(dispatcher=fake_dispatcher)
    res_mgr = ResearchSessionManager(orchestrator=orch, bus=bus, agent_factory=fake_agent_factory)
    arch_mgr = ArchitectSessionManager(orchestrator=orch, bus=bus, agent_factory=fake_agent_factory)

    app = FastAPI()
    app.include_router(team_manager.router)
    app.include_router(team_manager.writes)
    app.dependency_overrides[team_manager.get_research_session_manager] = lambda: res_mgr
    app.dependency_overrides[team_manager.get_architect_session_manager] = lambda: arch_mgr
    client = TestClient(app)

    # 1. Start Researcher session (4 members)
    r_start = client.post(
        "/api/team/autonomous/research/sessions",
        json={
            "concept": "Offline task & streak tracker",
            "domain_type": "android_app",
            "target_platforms": ["Android"],
            "providers": ["chatgpt", "gemini", "deepseek", "qwen"],
            "max_hops": 1,
            "project_id": "arch_e2e_proj",
        },
    )
    assert r_start.status_code == 200
    res_sid = r_start.json()["session_id"]

    # 2. Verify Architect refuses unapproved Researcher session when require_approved_research=True
    r_blocked = client.post(
        "/api/team/autonomous/architect/sessions",
        json={"research_session_id": res_sid, "require_approved_research": True},
    )
    assert r_blocked.status_code == 422

    # 3. Approve Researcher -> unlock Agent #2 Architect
    r_app = client.post(f"/api/team/autonomous/research/sessions/{res_sid}/approve", json={"approved": True})
    assert r_app.status_code == 200 and r_app.json()["status"] == "APPROVED_AND_HANDED_OFF"

    # 4. Launch Agent #2 Architect from approved Researcher session + capsule
    a_start = client.post(
        "/api/team/autonomous/architect/sessions",
        json={"research_session_id": res_sid, "max_hops": 2},
    )
    assert a_start.status_code == 200
    a1 = a_start.json()
    arch_sid = a1["session_id"]
    assert a1["research_session_id"] == res_sid
    assert a1["domain_type"] == "android_app"
    assert a1["hop_count"] == 1
    assert a1["consensus_status"] == "APPROVED_4_OF_4"
    assert a1["status"] == "NEEDS_CLARIFICATION"  # DeepSeek asked owner about minSdk!
    assert any("minSdk" in q for q in a1["open_questions"])
    assert len(a1["modules"]) == 2 and len(a1["milestones"]) == 2
    assert len(a1["inherited_decisions"]) >= 1
    assert "SYNTHESIZED ARCHITECT PROMPT" in a1["copy_paste_prompt"]

    # 5. Check Architect trace endpoint
    a_trace = client.get(f"/api/team/autonomous/architect/sessions/{arch_sid}/trace")
    assert a_trace.status_code == 200
    trace_kinds = {e["kind"] for e in a_trace.json()["provenance_trace"]}
    assert {"kickoff", "delegated_question", "delegated_answer", "council_vote"} <= trace_kinds

    # 6. Answer owner clarification LOCALLY ($0 frontier cost -> no new frontier dispatcher calls!)
    frontier_count_before_local = len(calls)
    a_rep = client.post(
        f"/api/team/autonomous/architect/sessions/{arch_sid}/reply",
        json={"message": "Use minSdk 26.", "ask_frontier": False},
    )
    assert a_rep.status_code == 200
    assert len(calls) == frontier_count_before_local
    assert a_rep.json()["status"] == "AWAITING_FINAL_APPROVAL"
    assert "minSdk 26" in a_rep.json()["copy_paste_prompt"]
    assert "minSdk 26" in a_rep.json()["milestones"][0]["title"]

    # 7. Final approval locks Architect modules & milestones in Shared Memory & MessageBus
    a_app = client.post(
        f"/api/team/autonomous/architect/sessions/{arch_sid}/approve",
        json={"approved": True, "note": "Hand off MS1 & MS2 to engineer"},
    )
    assert a_app.status_code == 200
    a_final = a_app.json()
    assert a_final["status"] == "APPROVED_AND_HANDED_OFF"
    assert a_final["handoff"]["research_session_id"] == res_sid

    with SessionLocal() as db:
        decs = list_decisions(db, project_id="arch_e2e_proj", active_only=True)
        assert any(d["kind"] == "final_approved_architecture" for d in decs)
        cap = get_capsule(db, arch_sid)
        assert cap is not None and any("Locked 2 modules & 2 milestones" in d for d in cap["decisions"])

    inbox = bus.inbox("engineer")
    assert any(m["kind"] == "handoff" and m["stage_key"] == "architecture" for m in inbox)

    # 8. Verify all 5 Architect MCP tools are registered in 'manager' & 'all' profiles
    mgr_names = {t["name"] for t in MCPServer(profile="manager").exposed_tools()}
    all_names = {t["name"] for t in MCPServer(profile="all").exposed_tools()}
    expected_tools = {
        "panelflow_architect_start",
        "panelflow_architect_reply",
        "panelflow_architect_status",
        "panelflow_architect_trace",
        "panelflow_architect_approve",
    }
    assert expected_tools <= mgr_names
    assert expected_tools <= all_names
