"""Studio Team settings API (/api/team): providers, profiles, settings, ledger summary."""
from __future__ import annotations

import json
import socket

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from engine.api.routers import team

KEY = "sk-DISTINCT-LEAK-CANARY-98765"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    services = team.build_services(tmp_path / "config")
    monkeypatch.setattr(team, "get_services", lambda: services)
    app = FastAPI()
    app.include_router(team.router)
    c = TestClient(app)
    c.services = services  # type: ignore[attr-defined]
    return c


def _closed_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _provider_body(**over):
    body = {
        "kind": "openai_compatible",
        "endpoint": "https://gateway.example.test/v1",
        "models": ["m-one", "m-two"],
        "local": False,
        "api_key": KEY,
    }
    body.update(over)
    return body


def _assert_no_key(*responses):
    for r in responses:
        assert KEY not in r.text, f"key leaked in {r.request.method} {r.request.url}: {r.text}"


def test_provider_put_then_list_shows_has_key_but_never_the_key(client, monkeypatch):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["auth"] = request.headers.get("authorization")
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "pong"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1},
        })

    monkeypatch.setattr(
        team, "_new_http_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(handler))
    )
    responses = []
    put = client.put("/api/team/providers/gw", json=_provider_body())
    responses.append(put)
    assert put.status_code == 200
    assert put.json() == {
        "provider_id": "gw", "kind": "openai_compatible", "endpoint": "https://gateway.example.test/v1",
        "models": ["m-one", "m-two"], "local": False, "has_key": True,
    }

    listed = client.get("/api/team/providers")
    responses.append(listed)
    assert listed.json() == [put.json()]

    # Re-saving without a key keeps the stored key.
    again = client.put("/api/team/providers/gw", json=_provider_body(api_key=None, models=["m-three"]))
    responses.append(again)
    assert again.status_code == 200 and again.json()["has_key"] is True
    assert again.json()["models"] == ["m-three"]
    assert client.services.providers.api_key("gw") == KEY

    # A body that fails validation must not echo the key back (pydantic puts the whole body in `input`).
    bad = client.put("/api/team/providers/gw", json={"endpoint": "https://x.test/v1", "api_key": KEY})
    responses.append(bad)
    assert bad.status_code == 422

    # Cloud / bad-state errors never carry the key.
    blank = client.put("/api/team/providers/gw", json=_provider_body(api_key="   "))
    responses.append(blank)
    assert blank.status_code == 422

    tested = client.post("/api/team/providers/gw/test")
    responses.append(tested)
    assert tested.json()["ok"] is True
    assert seen["auth"] == f"Bearer {KEY}"  # the backend got the key, the response did not

    for path in ("/api/team/profiles", "/api/team/settings", "/api/team/ledger/summary"):
        responses.append(client.get(path))
    responses.append(client.get("/api/team/providers/nope/x"))
    responses.append(client.delete("/api/team/providers/gw"))
    _assert_no_key(*responses)

    # The key is in neither JSON file nor the delete leaves one behind.
    cfg = client.services.providers._path.parent
    for f in cfg.iterdir():
        if f.name != "studio_team_secrets.json":
            assert KEY not in f.read_text(encoding="utf-8")
    assert client.services.providers.api_key("gw") is None
    assert client.get("/api/team/providers").json() == []


def test_provider_put_rejects_blank_key_and_bad_state_with_422(client):
    blank = client.put("/api/team/providers/gw", json=_provider_body(api_key=""))
    assert blank.status_code == 422
    assert client.get("/api/team/providers").json() == []

    remote_local = client.put(
        "/api/team/providers/gw", json=_provider_body(local=True, endpoint="https://remote.example.test/v1")
    )
    assert remote_local.status_code == 422
    assert "local" in remote_local.json()["detail"]
    _assert_no_key(blank, remote_local)


def test_provider_delete_unknown_404_and_in_use_422(client):
    assert client.delete("/api/team/providers/ghost").status_code == 404
    assert client.post("/api/team/providers/ghost/test").status_code == 404

    client.put("/api/team/providers/gw", json=_provider_body(local=False))
    profile = {
        "agent_id": "producer", "tier": 2, "allow_cloud": True,
        "targets": [{"backend": "gateway", "model": "m-one", "provider_id": "gw"}],
    }
    assert client.put("/api/team/profiles/producer", json=profile).status_code == 200
    r = client.delete("/api/team/providers/gw")
    assert r.status_code == 422
    assert "producer" in r.json()["detail"]
    _assert_no_key(r)


def test_profile_put_cloud_without_allow_returns_422(client):
    profile = {
        "agent_id": "producer", "tier": 2, "allow_cloud": False,
        "targets": [{"backend": "sdk", "model": "claude-x"}],
    }
    r = client.put("/api/team/profiles/producer", json=profile)
    assert r.status_code == 422
    assert "allow_cloud" in r.json()["detail"]

    unknown = {
        "agent_id": "producer", "tier": 2, "allow_cloud": True,
        "targets": [{"backend": "gateway", "model": "m", "provider_id": "missing"}],
    }
    r2 = client.put("/api/team/profiles/producer", json=unknown)
    assert r2.status_code == 422
    assert "unknown provider" in r2.json()["detail"]

    mismatch = client.put("/api/team/profiles/director", json={**profile, "allow_cloud": True})
    assert mismatch.status_code == 422

    # Nothing was saved by the refused calls.
    assert client.get("/api/team/profiles/producer").json()["targets"][0]["backend"] == "ollama"


def test_profile_put_valid_then_get_and_list(client):
    profile = {
        "agent_id": "engineer", "tier": 3, "allow_cloud": True,
        "targets": [{"backend": "sdk", "model": "claude-x"}],
    }
    assert client.put("/api/team/profiles/engineer", json=profile).status_code == 200
    got = client.get("/api/team/profiles/engineer").json()
    assert got["allow_cloud"] is True and got["targets"][0]["backend"] == "sdk"
    listed = {p["agent_id"]: p for p in client.get("/api/team/profiles").json()}
    assert len(listed) == 9
    assert listed["engineer"]["allow_cloud"] is True


def test_default_profile_returned_for_unset_agent(client):
    r = client.get("/api/team/profiles/producer")
    assert r.status_code == 200
    body = r.json()
    assert body["agent_id"] == "producer"
    assert body["allow_cloud"] is False
    assert body["targets"] == [
        {"backend": "ollama", "model": "qwen3.5:9b", "provider_id": None, "effort": None}
    ]
    assert client.get("/api/team/profiles/not_a_role").status_code == 404


def test_settings_agy_disabled_by_default_and_togglable(client):
    assert client.get("/api/team/settings").json() == {"agy_enabled": False}
    r = client.put("/api/team/settings", json={"agy_enabled": True})
    assert r.status_code == 200 and r.json() == {"agy_enabled": True}
    assert client.get("/api/team/settings").json() == {"agy_enabled": True}
    assert client.put("/api/team/settings", json={"agy_enabled": False}).json() == {"agy_enabled": False}
    assert client.put("/api/team/settings", json={"agy_enabled": "yes"}).status_code == 422


def test_ledger_summary_shape(client):
    r = client.get("/api/team/ledger/summary")
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {
        "calls", "tokens_in", "tokens_out", "cost_usd", "by_tier", "by_backend", "frontier_share",
    }
    assert client.get("/api/team/ledger/summary", params={"since": 4102444800}).json()["calls"] == 0
    assert client.get("/api/team/ledger/summary", params={"since": "abc"}).status_code == 422


def test_provider_test_endpoint_reports_failure_for_unreachable_endpoint(client):
    endpoint = f"http://127.0.0.1:{_closed_port()}/v1"
    client.put("/api/team/providers/dead", json=_provider_body(
        endpoint=endpoint, local=True, api_key=KEY, models=["m"]))
    r = client.post("/api/team/providers/dead/test")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is False
    assert set(body) == {"ok", "latency_ms", "error"}
    assert "unreachable" in body["error"]
    _assert_no_key(r)


def test_provider_test_endpoint_reports_success_and_http_error_via_fake_transport(client, monkeypatch):
    client.put("/api/team/providers/gw", json=_provider_body())
    calls = []

    def ok_handler(request: httpx.Request) -> httpx.Response:
        payload = json.loads(request.content)
        calls.append(payload)
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "pong"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1},
        })

    monkeypatch.setattr(team, "_new_http_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(ok_handler)))
    r = client.post("/api/team/providers/gw/test")
    body = r.json()
    assert body["ok"] is True and body["error"] is None and isinstance(body["latency_ms"], int)
    assert calls[0]["model"] == "m-one"  # the provider's first listed model
    assert calls[0]["messages"][-1]["content"] == "ping"

    def bad_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": f"bad key {KEY}"})

    monkeypatch.setattr(team, "_new_http_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(bad_handler)))
    r2 = client.post("/api/team/providers/gw/test")
    assert r2.json()["ok"] is False and "401" in r2.json()["error"]
    _assert_no_key(r, r2)


def test_provider_test_without_models_is_400(client):
    client.put("/api/team/providers/empty", json=_provider_body(models=[]))
    assert client.post("/api/team/providers/empty/test").status_code == 400


def test_corrupt_store_file_gives_500_naming_only_the_file(client):
    client.services.providers._path.parent.mkdir(parents=True, exist_ok=True)
    client.services.providers._path.write_text("{not json", encoding="utf-8")
    r = client.get("/api/team/providers")
    assert r.status_code == 500
    assert "studio_team_providers.json" in r.json()["detail"]
    assert str(client.services.providers._path.parent) not in r.json()["detail"]


def test_router_wiring_gateway_uses_same_provider_store_and_agy_is_not_wired(client):
    from engine.studio_team.backends.openai_compat import OpenAICompatBackend
    from engine.studio_team.backends.sdk import SdkBackend
    from engine.studio_team.schemas import Backend, BrainError, BrainTarget

    client.put("/api/team/providers/gw", json=_provider_body())
    backends = client.services.router._backends
    assert set(backends) == {Backend.OLLAMA, Backend.GATEWAY, Backend.SDK}
    assert isinstance(backends[Backend.SDK], SdkBackend)
    gw = backends[Backend.GATEWAY](BrainTarget(backend=Backend.GATEWAY, model="m-one", provider_id="gw"))
    assert isinstance(gw, OpenAICompatBackend)
    assert gw._base_url == "https://gateway.example.test/v1" and gw._api_key == KEY
    with pytest.raises(BrainError):
        backends[Backend.GATEWAY](BrainTarget(backend=Backend.GATEWAY, model="m", provider_id="gone"))
    ollama = backends[Backend.OLLAMA](BrainTarget(backend=Backend.OLLAMA, model="qwen3.5:9b"))
    assert ollama._base_url == "http://127.0.0.1:11434/v1"
    assert client.services.router._providers is client.services.providers
    assert client.services.profiles._providers is client.services.providers


def test_get_services_is_a_cached_singleton_under_app_data_config(tmp_path, monkeypatch):
    monkeypatch.setattr(team, "_SERVICES", None)
    monkeypatch.setattr(team.settings, "app_data_dir", tmp_path)
    a = team.get_services()
    assert team.get_services() is a
    assert a.providers._path == tmp_path / "config" / "studio_team_providers.json"
    assert a.profiles._path == tmp_path / "config" / "studio_team_profiles.json"
    assert a.settings._path == tmp_path / "config" / "studio_team_settings.json"


def test_full_app_registers_team_routes():
    from engine.api.app import app

    # FastAPI wraps included routers, so ask the generated schema which paths exist.
    paths = set(app.openapi()["paths"])
    assert "/api/team/providers" in paths
    assert "/api/team/settings" in paths
