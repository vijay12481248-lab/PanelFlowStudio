"""Unit tests for Google Flow Knowledge Base & Adaptive Page Inspection."""
from __future__ import annotations

import base64
import json

from fastapi.testclient import TestClient

from engine.api.app import app
from engine.mcp.registry import registry


def test_flow_knowledge_persistence_drift_and_secrets(monkeypatch, tmp_path):
    monkeypatch.setenv("PANELFLOW_APP_DATA", str(tmp_path))
    from engine.browser_bridge.flow_knowledge import (
        get_account_matrix,
        record_observation,
        record_ui_snapshot,
        search_knowledge,
        update_account_capability,
        upsert_recipe,
    )

    # Seeded documented knowledge loads cleanly
    seeded = search_knowledge("Omni Flash")
    assert len(seeded["observations"]) >= 1
    assert seeded["observations"][0]["verification_status"] == "documented"

    # Record live observation
    obs = record_observation(
        category="feature_registry",
        feature_name="Test Live Button",
        summary="Verified in Flow composer",
        source="live_inspection",
        verification_status="verified_live",
        confidence=0.95,
    )
    assert obs["id"].startswith("obs_")
    assert any(o["id"] == obs["id"] for o in search_knowledge("Test Live Button")["observations"])

    # UI drift detection between snapshots
    s1 = record_ui_snapshot(
        provider_id="google_flow",
        page_state="flow_collection_editor",
        url="https://flow.google.com/project/p1/collection/c1",
        fingerprint="aaa11111",
        profile_id="prof_test",
    )
    assert s1["drift_detected"] is False
    s2 = record_ui_snapshot(
        provider_id="google_flow",
        page_state="flow_collection_editor",
        url="https://flow.google.com/project/p1/collection/c1",
        fingerprint="bbb22222",
        profile_id="prof_test",
    )
    assert s2["drift_detected"] is True
    assert s2["drift_event"]["previous_fingerprint"] == "aaa11111"
    assert s2["drift_event"]["new_fingerprint"] == "bbb22222"

    # Versioned recipe preserves prior version
    r1 = upsert_recipe(recipe_id="flow_demo", steps=["step 1"])
    r2 = upsert_recipe(recipe_id="flow_demo", steps=["step 1", "step 2"])
    assert r1["version"] == 1
    assert r2["version"] == 2
    assert len(r2["history"]) == 1
    assert r2["history"][0]["steps"] == ["step 1"]

    # Account matrix strips any secret-like keys
    update_account_capability(
        "prof_test",
        {"tier": "google_ai_pro", "password": "nope", "cookie": "nope", "session_token": "nope", "video_gen": True},
    )
    acc = get_account_matrix()["accounts"]["prof_test"]
    assert acc["tier"] == "google_ai_pro"
    assert "password" not in acc
    assert "cookie" not in acc
    assert "session_token" not in acc


def test_inspect_page_endpoint_and_mcp_tools(monkeypatch, tmp_path):
    monkeypatch.setenv("PANELFLOW_APP_DATA", str(tmp_path))
    client = TestClient(app)

    res = client.post("/api/browser-bridge/inspect-page", json={
        "provider_id": "google_flow",
        "profile_id": "prof_1c7b2b3b",
        "capture_screenshot": True,
    })
    assert res.status_code == 200
    cmd_id = res.json()["command_id"]

    poll = client.get("/api/browser-bridge/poll-commands?profile_id=prof_1c7b2b3b")
    assert any(c["id"] == cmd_id and c["type"] == "INSPECT_PAGE_STATE" for c in poll.json()["commands"])

    fake_png = base64.b64encode(b"\x89PNG\r\n\x1a\nFAKE").decode("ascii")
    payload = {
        "command_id": cmd_id,
        "success": True,
        "provider_id": "google_flow",
        "text": json.dumps({
            "profileId": "prof_1c7b2b3b",
            "screenshotBase64": fake_png,
            "snapshot": {
                "url": "https://flow.google.com/",
                "pageState": "flow_dashboard",
                "fingerprint": "1234abcd",
                "authState": "authenticated",
                "alerts": [],
                "controls": [{"tag": "button", "role": "", "text": "New project"}],
            },
        }),
    }
    r_done = client.post("/api/browser-bridge/command-result", json=payload)
    assert r_done.status_code == 200

    st = client.get(f"/api/browser-bridge/command-status/{cmd_id}").json()["command"]
    assert st["screenshot_path"] is not None
    assert st["drift_detected"] is False

    # Knowledge endpoints & MCP tools
    assert client.get("/api/browser-bridge/knowledge/search?query=Veo").status_code == 200
    assert client.get("/api/browser-bridge/knowledge/accounts").status_code == 200
    assert registry.get_tool("panelflow_browser_bridge_inspect_page") is not None
    assert registry.get_tool("panelflow_flow_knowledge_search") is not None
    assert registry.get_tool("panelflow_flow_record_observation") is not None
    assert registry.get_tool("panelflow_flow_account_matrix") is not None
