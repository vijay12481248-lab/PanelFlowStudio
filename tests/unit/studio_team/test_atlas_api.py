"""Atlas API (/api/team/atlas/*), MCP tool and CLI."""
from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from engine.api.routers import team
from engine.studio_team.atlas import service

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("atlas_api")
    service.build(ROOT, out)
    return out


@pytest.fixture()
def client(built, monkeypatch):
    monkeypatch.setattr(team, "_atlas_dir", lambda: built)
    app = FastAPI()
    app.include_router(team.router)
    return TestClient(app)


def test_ask_returns_entries_and_no_secrets(client):
    r = client.get("/api/team/atlas/ask", params={"q": "how do I remove a watermark", "role": "editor"})
    assert r.status_code == 200
    body = r.json()
    assert body["results"][0]["id"] == "guide-watermark-removal"
    assert body["count"] == len(body["results"]) <= 4 and body["chars"] < 4000
    dumped = json.dumps(body).lower()
    for word in ("api_key", "dpapi", "studio_team_secrets", "credential_ref"):
        assert word not in dumped


def test_ask_k_and_validation(client):
    assert len(client.get("/api/team/atlas/ask", params={"q": "music", "k": 2}).json()["results"]) <= 2
    assert client.get("/api/team/atlas/ask", params={"q": "music", "k": 99}).status_code == 422
    assert client.get("/api/team/atlas/ask", params={"q": ""}).status_code == 422
    assert client.get("/api/team/atlas/ask").status_code == 422


def test_unknown_role_is_422(client):
    r = client.get("/api/team/atlas/ask", params={"q": "music", "role": "wizard"})
    assert r.status_code == 422 and "unknown role" in r.json()["detail"]


def test_status_reports_missing_build(tmp_path, monkeypatch):
    monkeypatch.setattr(team, "_atlas_dir", lambda: tmp_path / "none")
    app = FastAPI()
    app.include_router(team.router)
    c = TestClient(app)
    assert c.get("/api/team/atlas/status").json()["built"] is False
    assert c.get("/api/team/atlas/ask", params={"q": "music"}).status_code == 503


def test_status_built_has_counts_and_drift(client):
    st = client.get("/api/team/atlas/status").json()
    assert st["built"] and st["entries"] > 400 and st["drift"]["drift"] is False


def test_atlas_routes_are_read_only():
    methods = {(r.path, m) for r in team.router.routes if "/atlas/" in r.path for m in r.methods}
    assert methods == {("/api/team/atlas/ask", "GET"), ("/api/team/atlas/status", "GET")}


def test_tool_registered_and_calls_endpoint(monkeypatch):
    import engine.mcp.tools  # noqa: F401
    from engine.mcp.registry import registry
    from engine.mcp.server import MCPServer
    from engine.mcp.tools import team_tools

    tool = registry.get_tool("panelflow_team_ask_atlas")
    assert tool is not None and tool.domain == "team"
    assert "panelflow_team_ask_atlas" in {t["name"] for t in MCPServer(profile="all").exposed_tools()}
    for profile in ("creative", "chronoflow"):
        assert "panelflow_team_ask_atlas" not in {t["name"] for t in MCPServer(profile=profile).exposed_tools()}
    seen = {}

    async def fake_get(endpoint, timeout_s=60.0):
        seen["endpoint"] = endpoint
        return {"results": []}

    monkeypatch.setattr(team_tools.bridge, "get", fake_get)
    asyncio.run(registry.call_tool("panelflow_team_ask_atlas", {"question": "remove a watermark & more", "role": "editor", "k": 2}))
    assert seen["endpoint"].startswith("/api/team/atlas/ask?q=remove+a+watermark+%26+more")
    assert "role=editor" in seen["endpoint"] and "k=2" in seen["endpoint"]


def _cli(*args, out):
    return subprocess.run(
        [sys.executable, str(ROOT / "tools/studio_team/atlas.py"), "--out", str(out), *args],
        capture_output=True, text=True, cwd=str(ROOT), timeout=180, encoding="utf-8",
    )


def test_cli_build_ask_check_exit_codes(tmp_path):
    out = tmp_path / "cli_atlas"
    assert _cli("ask", "music", out=out).returncode == 2  # not built yet
    assert _cli("check", out=out).returncode == 2
    built = _cli("build", out=out)
    assert built.returncode == 0 and json.loads(built.stdout)["entries"] > 400
    asked = _cli("ask", "how do I remove a watermark", "--role", "editor", out=out)
    assert asked.returncode == 0 and "Remove a watermark from a video" in asked.stdout
    assert _cli("ask", "music", "--role", "wizard", out=out).returncode == 2
    assert _cli("check", out=out).returncode == 0
    # a deliberate drift: the built file says it was made from a registry with one more workflow
    path = out / "atlas.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    data["manifest"]["registry"]["ids"].append("workflow_that_was_removed")
    path.write_text(json.dumps(data), encoding="utf-8")
    drifted = _cli("check", out=out)
    assert drifted.returncode == 1 and "workflow removed from the registry: workflow_that_was_removed" in drifted.stdout
