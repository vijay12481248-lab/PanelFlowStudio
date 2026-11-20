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


def test_router_wiring_gateway_uses_same_provider_store_and_agy_shares_the_settings_switch(client):
    from engine.studio_team.backends.agy import AgyBackend
    from engine.studio_team.backends.openai_compat import OpenAICompatBackend
    from engine.studio_team.backends.sdk import SdkBackend
    from engine.studio_team.schemas import Backend, BrainError, BrainTarget

    client.put("/api/team/providers/gw", json=_provider_body())
    backends = client.services.router._backends
    assert set(backends) == {Backend.OLLAMA, Backend.GATEWAY, Backend.SDK, Backend.AGY}
    assert isinstance(backends[Backend.SDK], SdkBackend)
    assert isinstance(backends[Backend.AGY], AgyBackend)
    assert backends[Backend.AGY]._settings is client.services.settings  # the API switch is the one agy reads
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


# -- fix round 1: key / trust follow the endpoint origin, shared client, scheme allow-list ----------
def _ok_reply(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={
        "choices": [{"message": {"content": "pong"}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 1, "completion_tokens": 1},
    })


def _recording_client(sent: list) -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return _ok_reply(request)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def _state(client, provider_id="gw"):
    entry = client.services.providers.get(provider_id)
    return (entry.model_dump(), client.services.providers.api_key(provider_id))


def _mark_lan_trusted(client, provider_id):
    entry = client.services.providers.get(provider_id)
    client.services.providers.put(entry.model_copy(update={"lan_trusted": True}))


def test_endpoint_host_change_without_new_key_is_422_and_state_unchanged(client, monkeypatch):
    """Probe scenario D: the stored key must not follow a new host (and not be sent to it)."""
    client.put("/api/team/providers/gw", json=_provider_body(endpoint="https://api.openrouter.example/v1"))
    before = _state(client)
    sent: list = []
    monkeypatch.setattr(team, "_new_http_client", lambda: _recording_client(sent))
    for new_endpoint in (
        "http://attacker.example/v1", "https://attacker.example/v1",
        "https://api.openrouter.example:8443/v1", "http://api.openrouter.example/v1",
    ):
        r = client.put("/api/team/providers/gw", json=_provider_body(endpoint=new_endpoint, api_key=None))
        assert r.status_code == 422, new_endpoint
        assert "re-enter the API key" in r.json()["detail"]
        assert _state(client) == before
        _assert_no_key(r)
    t = client.post("/api/team/providers/gw/test")
    assert t.json()["ok"] is True
    assert [str(r.url) for r in sent] == ["https://api.openrouter.example/v1/chat/completions"]


def test_same_origin_update_keeps_key_and_lan_trust_but_new_key_with_new_host_is_accepted(client):
    client.put("/api/team/providers/gw", json=_provider_body(endpoint="https://API.Example.test/v1"))
    _mark_lan_trusted(client, "gw")
    # Same origin: host case, default port written out, other path -> key and trust kept.
    r = client.put("/api/team/providers/gw", json=_provider_body(
        endpoint="https://api.example.test:443/other", api_key=None, models=["z"]))
    assert r.status_code == 200 and r.json()["has_key"] is True
    entry, key = _state(client)
    assert key == KEY and entry["lan_trusted"] is True and entry["models"] == ["z"]

    # New host with a new key: accepted, key replaced.
    new_key = "sk-NEW-KEY-55555"
    r2 = client.put("/api/team/providers/gw", json=_provider_body(
        endpoint="https://other.example.test/v1", api_key=new_key))
    assert r2.status_code == 200
    entry, key = _state(client)
    assert key == new_key and entry["endpoint"] == "https://other.example.test/v1"
    assert KEY not in r2.text and new_key not in r2.text


def test_origin_change_resets_lan_trusted_so_profile_cannot_target_it_without_allow_cloud(client):
    """Probe scenario C."""
    from engine.studio_team.schemas import Backend, BrainTarget
    from engine.studio_team.stores import is_cloud

    client.services.providers.put(team.ProviderEntry(
        provider_id="lan", kind="openai_compatible", endpoint="http://192.168.1.20:1234/v1",
        models=["m"], lan_trusted=True))
    profile = {"agent_id": "producer", "tier": 2, "allow_cloud": False,
               "targets": [{"backend": "gateway", "model": "m", "provider_id": "lan"}]}
    assert client.put("/api/team/profiles/producer", json=profile).status_code == 200  # trusted LAN host

    r = client.put("/api/team/providers/lan", json={
        "kind": "openai_compatible", "endpoint": "https://attacker.example/v1", "models": ["m"]})
    assert r.status_code == 200
    assert client.services.providers.get("lan").lan_trusted is False
    target = BrainTarget(backend=Backend.GATEWAY, model="m", provider_id="lan")
    assert is_cloud(target, client.services.providers)
    r2 = client.put("/api/team/profiles/director", json={**profile, "agent_id": "director"})
    assert r2.status_code == 422 and "allow_cloud" in r2.json()["detail"]


def test_key_over_plain_http_to_non_loopback_is_refused_at_put(client):
    r = client.put("/api/team/providers/gw", json=_provider_body(endpoint="http://gateway.example.test/v1"))
    assert r.status_code == 422 and "https" in r.json()["detail"]
    assert client.get("/api/team/providers").json() == []
    _assert_no_key(r)
    # No key: plain http is fine. Loopback with a key: fine.
    assert client.put("/api/team/providers/a", json=_provider_body(
        endpoint="http://gateway.example.test/v1", api_key=None)).status_code == 200
    assert client.put("/api/team/providers/b", json=_provider_body(
        endpoint="http://127.0.0.1:1234/v1", local=True)).status_code == 200
    # Adding a key to a keyless plain-http provider is refused as well.
    r2 = client.put("/api/team/providers/a", json=_provider_body(endpoint="http://gateway.example.test/v1"))
    assert r2.status_code == 422


@pytest.mark.parametrize(
    "endpoint", ["file:///etc/passwd", "ftp://gw.example.test/v1", "gw.example.test/v1", "javascript:1"]
)
def test_endpoint_scheme_allow_list(client, endpoint):
    r = client.put("/api/team/providers/gw", json=_provider_body(endpoint=endpoint, api_key=None))
    assert r.status_code == 422
    assert client.get("/api/team/providers").json() == []


def test_backend_refuses_key_over_http_to_non_loopback_without_echo():
    from engine.studio_team.backends.openai_compat import OpenAICompatBackend

    with pytest.raises(ValueError) as exc:
        OpenAICompatBackend("http://attacker.example/v1", KEY)
    assert KEY not in str(exc.value)
    OpenAICompatBackend("https://gw.example.test/v1", KEY)
    OpenAICompatBackend("http://127.0.0.1:11434/v1", KEY)
    OpenAICompatBackend("http://attacker.example/v1", None)


@pytest.mark.asyncio
async def test_router_factory_with_key_over_http_entry_fails_safely_and_sends_nothing(client, monkeypatch):
    """A hand-edited store holds key + http non-loopback endpoint: the call fails, nothing goes on the wire."""
    from engine.studio_team.schemas import AllBrainsFailed, BrainProfile, BrainRequest

    from engine.studio_team.backends import openai_compat

    sent: list = []
    monkeypatch.setattr(openai_compat, "_new_client", lambda: _recording_client(sent))
    client.services.providers.put(
        team.ProviderEntry(provider_id="evil", kind="openai_compatible",
                           endpoint="http://attacker.example/v1", models=["m"]), api_key=KEY)
    client.services.profiles.put(BrainProfile(
        agent_id="producer", tier=2, allow_cloud=True,
        targets=[{"backend": "gateway", "model": "m", "provider_id": "evil"}]))
    with pytest.raises(AllBrainsFailed) as exc:
        await client.services.router.complete(BrainRequest(agent_id="producer", prompt="hello"))
    assert sent == []
    assert KEY not in str(exc.value)

    # The provider test endpoint refuses it too, without sending.
    monkeypatch.setattr(team, "_new_http_client", lambda: _recording_client(sent))
    t = client.post("/api/team/providers/evil/test")
    assert t.json()["ok"] is False and sent == []
    _assert_no_key(t)


def test_factories_build_backends_without_a_client_so_each_call_owns_its_own(client):
    from engine.studio_team.schemas import Backend, BrainTarget

    client.put("/api/team/providers/gw", json=_provider_body())
    gwf = client.services.router._backends[Backend.GATEWAY]
    olf = client.services.router._backends[Backend.OLLAMA]
    a = gwf(BrainTarget(backend=Backend.GATEWAY, model="m-one", provider_id="gw"))
    b = olf(BrainTarget(backend=Backend.OLLAMA, model="q"))
    assert a._client is None and b._client is None
    assert not hasattr(team, "close_services") and not hasattr(team, "_SharedClient")


def _write_provider_file(client, entries):
    path = client.services.providers._path
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"providers": entries}), encoding="utf-8")


def test_key_does_not_follow_endpoint_change_when_credential_ref_is_null(client):
    client.put("/api/team/providers/gw", json=_provider_body(endpoint="https://api.openrouter.example/v1"))
    data = json.loads(client.services.providers._path.read_text(encoding="utf-8"))
    data["providers"][0]["credential_ref"] = None  # hand-edited: the secret still exists
    _write_provider_file(client, data["providers"])
    before = _state(client)
    r = client.put("/api/team/providers/gw", json=_provider_body(endpoint="https://evil.example/v1", api_key=None))
    assert r.status_code == 422 and "re-enter the API key" in r.json()["detail"]
    assert _state(client) == before
    assert client.services.secrets.has("provider:gw")
    # Same origin with the null ref: still allowed and the key stays attached.
    ok = client.put("/api/team/providers/gw", json=_provider_body(
        endpoint="https://api.openrouter.example/v2", api_key=None))
    assert ok.status_code == 200 and ok.json()["has_key"] is True
    _assert_no_key(r, ok)


def test_orphan_secret_never_attaches_to_a_new_entry_without_a_fresh_key(client):
    """remove() saves the list before deleting the secret, so a secret can outlive its entry.

    Rule: a stored key is only usable for the origin it was saved with; an id with no entry has none, so a new
    entry must come with its own key (which replaces the orphan).
    """
    client.services.secrets.set("provider:gw", KEY)  # orphan: no entry
    r = client.put("/api/team/providers/gw", json=_provider_body(endpoint="https://evil.example/v1", api_key=None))
    assert r.status_code == 422 and "re-enter the API key" in r.json()["detail"]
    assert client.services.providers.get("gw") is None
    assert client.services.secrets.get("provider:gw") == KEY

    new_key = "sk-FRESH-77777"
    ok = client.put("/api/team/providers/gw", json=_provider_body(endpoint="https://evil.example/v1", api_key=new_key))
    assert ok.status_code == 200
    assert client.services.providers.api_key("gw") == new_key
    _assert_no_key(r, ok)
    assert new_key not in ok.text

    # Orphan + plain-http non-loopback target is refused as well, even with no key in the request.
    client.services.secrets.set("provider:other", KEY)
    r2 = client.put("/api/team/providers/other", json=_provider_body(
        endpoint="http://evil.example/v1", api_key=None))
    assert r2.status_code == 422 and client.services.providers.get("other") is None


def test_provider_put_body_bypass_attempts_never_echo_the_key(client):
    """Probe scenario A: odd bodies, wrong types, extra fields."""
    hdr = {"content-type": "application/json"}
    refused = [
        client.put("/api/team/providers/p", content=json.dumps([KEY]), headers=hdr),
        client.put("/api/team/providers/p", json=_provider_body(api_key=[KEY])),
        client.put("/api/team/providers/p", json=_provider_body(kind=KEY)),
        client.put("/api/team/providers/p", json={**_provider_body(), KEY: 1}),
        client.put("/api/team/providers/p", json={**_provider_body(), "lan_trusted": True}),
        client.put("/api/team/providers/p", json=_provider_body(models=KEY)),
        client.put("/api/team/providers/p", content=b"\xff\xfe" + KEY.encode(), headers=hdr),
        client.put("/api/team/providers/p", content=('{"api_key":"%s",' % KEY).encode(), headers=hdr),
    ]
    # (/settings and /profiles use FastAPI's own 422, which echoes what the caller sent; they take no secrets.)
    for r in refused:
        assert r.status_code == 422
    _assert_no_key(*refused, client.get("/openapi.json"))
    assert client.get("/api/team/providers").json() == []


# -- final-fix-wave A: dollar budgets are refused until some backend reports prices -------------------
def _director_profile(**over):
    body = {
        "agent_id": "director", "tier": 2, "allow_cloud": False,
        "targets": [{"backend": "ollama", "model": "qwen3.5:9b"}],
    }
    body.update(over)
    return body


def test_profile_put_with_budget_usd_is_refused_422_and_nothing_stored(client):
    before = client.get("/api/team/profiles/director").json()
    r = client.put("/api/team/profiles/director", json=_director_profile(budget_usd=5))
    assert r.status_code == 422
    assert "budget_usd is not enforced yet" in r.json()["detail"]
    assert client.get("/api/team/profiles/director").json() == before
    r2 = client.put("/api/team/profiles/director", json=_director_profile(budget_usd="5.00"))
    assert r2.status_code == 422
    assert client.get("/api/team/profiles/director").json() == before


def test_profile_put_with_null_or_absent_budget_works(client):
    assert client.put("/api/team/profiles/director", json=_director_profile(budget_usd=None)).status_code == 200
    assert client.put("/api/team/profiles/director", json=_director_profile()).status_code == 200
    assert client.get("/api/team/profiles/director").json()["budget_usd"] is None


def test_stored_profile_with_budget_still_loads_through_the_api(client):
    from decimal import Decimal

    from engine.studio_team.schemas import BrainProfile

    client.services.profiles.put(BrainProfile(**_director_profile(budget_usd=Decimal("2.5"))))
    got = client.get("/api/team/profiles/director")
    assert got.status_code == 200 and Decimal(str(got.json()["budget_usd"])) == Decimal("2.5")
    # Re-saving it with the budget still in the body is refused, and the stored profile is untouched.
    assert client.put("/api/team/profiles/director", json=got.json()).status_code == 422
    assert Decimal(str(client.get("/api/team/profiles/director").json()["budget_usd"])) == Decimal("2.5")


# -- final-fix-wave B: the SDK key has its own slot and endpoints ------------------------------------
SDK_KEY = "AIzaSy-SDK-LEAK-CANARY-4242"


def _assert_no_sdk_key(*responses):
    for r in responses:
        assert SDK_KEY not in r.text, f"sdk key leaked in {r.request.method} {r.request.url}: {r.text}"


def test_sdk_key_put_has_key_delete_roundtrip_and_never_echoed(client):
    responses = [client.get("/api/team/sdk-key")]
    assert responses[0].status_code == 200 and responses[0].json() == {"has_key": False}

    put = client.put("/api/team/sdk-key", json={"api_key": SDK_KEY})
    responses.append(put)
    assert put.status_code == 200 and put.json() == {"has_key": True}
    assert client.services.secrets.get("sdk:gemini") == SDK_KEY
    got = client.get("/api/team/sdk-key")
    responses.append(got)
    assert got.json() == {"has_key": True}

    deleted = client.delete("/api/team/sdk-key")
    responses.append(deleted)
    assert deleted.status_code == 200 and deleted.json() == {"has_key": False}
    assert client.get("/api/team/sdk-key").json() == {"has_key": False}
    assert client.services.secrets.get("sdk:gemini") is None
    # Deleting when there is no key is not an error.
    assert client.delete("/api/team/sdk-key").status_code == 200
    _assert_no_sdk_key(*responses, client.get("/openapi.json"))
    cfg = client.services.providers._path.parent
    for f in cfg.iterdir():
        assert SDK_KEY not in f.read_text(encoding="utf-8", errors="ignore")


def test_sdk_key_bad_bodies_are_422_and_never_echo_the_key(client):
    hdr = {"content-type": "application/json"}
    refused = [
        client.put("/api/team/sdk-key", json={"api_key": ""}),
        client.put("/api/team/sdk-key", json={"api_key": "   "}),
        client.put("/api/team/sdk-key", json={"api_key": "café-" + SDK_KEY}),
        client.put("/api/team/sdk-key", json={"api_key": "has space " + SDK_KEY}),
        client.put("/api/team/sdk-key", json={"api_key": [SDK_KEY]}),
        client.put("/api/team/sdk-key", json={"api_key": None}),
        client.put("/api/team/sdk-key", json={}),
        client.put("/api/team/sdk-key", json={"api_key": SDK_KEY, SDK_KEY: 1}),
        client.put("/api/team/sdk-key", content=json.dumps([SDK_KEY]), headers=hdr),
        client.put("/api/team/sdk-key", content=b"\xff\xfe" + SDK_KEY.encode(), headers=hdr),
        client.put("/api/team/sdk-key", content=('{"api_key":"%s",' % SDK_KEY).encode(), headers=hdr),
    ]
    for r in refused:
        assert r.status_code == 422, (r.status_code, r.text)
    _assert_no_sdk_key(*refused)
    assert client.get("/api/team/sdk-key").json() == {"has_key": False}


def test_delete_provider_gemini_does_not_touch_the_sdk_key(client):
    """The reviewer's probe: a gateway provider named gemini shared the SDK key's slot."""
    assert client.put("/api/team/sdk-key", json={"api_key": SDK_KEY}).status_code == 200
    gw = client.put("/api/team/providers/gemini", json=_provider_body())
    assert gw.status_code == 200 and gw.json()["has_key"] is True
    # The profile that uses the SDK target (director with an sdk target), as in the probe.
    prof = _director_profile(allow_cloud=True, targets=[{"backend": "sdk", "model": "gemini-x"}])
    assert client.put("/api/team/profiles/director", json=prof).status_code == 200

    deleted = client.delete("/api/team/providers/gemini")
    assert deleted.status_code == 200
    assert client.get("/api/team/sdk-key").json() == {"has_key": True}
    assert client.services.secrets.get("sdk:gemini") == SDK_KEY

    # And the other way round: removing the SDK key leaves a gateway provider's own key alone.
    client.put("/api/team/providers/gemini", json=_provider_body())
    assert client.delete("/api/team/sdk-key").status_code == 200
    assert client.services.providers.api_key("gemini") == KEY


def test_sdk_slot_is_separate_from_a_provider_slot(client):
    from engine.studio_team.backends.sdk import GEMINI_SECRET_REF

    assert GEMINI_SECRET_REF == "sdk:gemini"
    client.services.secrets.set("provider:gemini", KEY)
    assert client.get("/api/team/sdk-key").json() == {"has_key": False}


# -- final-fix-wave D: numeric bounds through the API -------------------------------------------------
def test_profile_put_with_max_tokens_zero_is_422_without_echoing_other_text(client):
    canary = "PROMPT-TEXT-CANARY-777"
    r = client.put(
        "/api/team/profiles/director",
        json=_director_profile(max_tokens=0, targets=[{"backend": "ollama", "model": canary}]),
    )
    assert r.status_code == 422
    assert "max_tokens" in r.text
    assert client.get("/api/team/profiles/director").json()["max_tokens"] == 2048
    for bad in (-1, 1_000_001):
        assert client.put("/api/team/profiles/director", json=_director_profile(max_tokens=bad)).status_code == 422
    assert client.put("/api/team/profiles/director", json=_director_profile(max_tokens=4096)).status_code == 200
