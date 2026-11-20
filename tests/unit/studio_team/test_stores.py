"""Provider, profile and settings stores (JSON files; API keys only in the SecretStore)."""
from __future__ import annotations

import json
import os
from decimal import Decimal

import pytest

from engine.studio_team import secret_store
from engine.studio_team.defaults import ROLE_IDS, default_profile
from engine.studio_team.schemas import Backend, BrainProfile, BrainTarget, Tier
from engine.studio_team.secret_store import SecretStore
from engine.studio_team.stores import (
    _is_loopback_endpoint,
    ProfileStore,
    ProviderEntry,
    ProviderStore,
    StoreCorrupt,
    TeamSettings,
    is_cloud,
    validate_profile,
)

pytestmark = pytest.mark.skipif(not secret_store._IS_WINDOWS, reason="SecretStore needs Windows DPAPI")


@pytest.fixture()
def secrets(tmp_path):
    return SecretStore(tmp_path / "secrets.json")


@pytest.fixture()
def providers(tmp_path, secrets):
    return ProviderStore(tmp_path / "providers.json", secrets)


@pytest.fixture()
def profiles(tmp_path, providers):
    return ProfileStore(tmp_path / "profiles.json", providers)


def _local_entry(pid="lmstudio"):
    return ProviderEntry(provider_id=pid, kind="openai_compatible", endpoint="http://127.0.0.1:1234/v1", local=True)


def _cloud_entry(pid="openrouter"):
    return ProviderEntry(provider_id=pid, kind="openrouter", endpoint="https://openrouter.ai/api/v1", models=["x/y"])


def _profile(targets, allow_cloud=False, agent_id="producer", escalation=None):
    return BrainProfile(
        agent_id=agent_id, tier=Tier.T2, targets=targets, escalation=escalation or [], allow_cloud=allow_cloud
    )


def _gateway(pid):
    return BrainTarget(backend=Backend.GATEWAY, model="m", provider_id=pid)


# -- defaults -------------------------------------------------------------------------------------
def test_defaults_cover_all_nine_roles_and_are_local():
    assert len(ROLE_IDS) == 9
    tiers = {}
    for role in ROLE_IDS:
        p = default_profile(role)
        assert p.agent_id == role
        assert [(t.backend, t.model) for t in p.targets] == [(Backend.OLLAMA, "qwen3.5:9b")]
        assert p.allow_cloud is False
        assert p.escalation == []
        tiers[role] = p.tier
    assert tiers == {
        "producer": Tier.T2, "director": Tier.T2, "image_artist": Tier.T1, "animator": Tier.T1,
        "voice_audio": Tier.T1, "editor": Tier.T1, "quality_reviewer": Tier.T1,
        "compliance_publisher": Tier.T2, "engineer": Tier.T3,
    }


def test_default_profile_unknown_role_is_refused():
    with pytest.raises(ValueError, match="nonsense"):
        default_profile("nonsense")


# -- profiles -------------------------------------------------------------------------------------
def test_profile_get_returns_default_when_unset(profiles):
    assert profiles.get("engineer") == default_profile("engineer")


def test_profile_list_has_all_roles_with_overrides(profiles):
    custom = _profile([BrainTarget(backend=Backend.OLLAMA, model="llama3")], agent_id="editor")
    profiles.put(custom)
    listed = {p.agent_id: p for p in profiles.list()}
    assert set(listed) == set(ROLE_IDS)
    assert listed["editor"].targets[0].model == "llama3"
    assert listed["producer"] == default_profile("producer")


def test_profile_roundtrip_survives_new_instance(tmp_path, providers):
    path = tmp_path / "profiles.json"
    store = ProfileStore(path, providers)
    prof = BrainProfile(
        agent_id="director", tier=Tier.T3,
        targets=[BrainTarget(backend=Backend.OLLAMA, model="llama3", effort="low")],
        escalation=[BrainTarget(backend=Backend.OLLAMA, model="qwen3.5:9b")],
        max_tokens=4096, budget_usd=Decimal("1.25"),
    )
    store.put(prof)
    again = ProfileStore(path, providers)
    assert again.get("director") == prof
    assert again.get("director").budget_usd == Decimal("1.25")


def test_cloud_target_rejected_without_allow_cloud(profiles):
    for target in (BrainTarget(backend=Backend.SDK, model="claude-x"), BrainTarget(backend=Backend.AGY, model="a")):
        with pytest.raises(ValueError) as exc:
            profiles.put(_profile([target], agent_id="director"))
        assert "director" in str(exc.value) and target.backend.value in str(exc.value)
    assert profiles.get("director") == default_profile("director")  # nothing saved


def test_cloud_target_accepted_with_allow_cloud(profiles):
    prof = _profile([BrainTarget(backend=Backend.SDK, model="claude-x")], allow_cloud=True)
    profiles.put(prof)
    assert profiles.get("producer") == prof


def test_cloud_escalation_target_also_rejected_without_allow_cloud(providers):
    prof = _profile(
        [BrainTarget(backend=Backend.OLLAMA, model="qwen3.5:9b")],
        escalation=[BrainTarget(backend=Backend.SDK, model="claude-x")],
    )
    with pytest.raises(ValueError, match="producer"):
        validate_profile(prof, providers)


def test_cloud_gateway_provider_rejected_without_allow_cloud(providers):
    providers.put(_cloud_entry())
    with pytest.raises(ValueError, match="openrouter"):
        validate_profile(_profile([_gateway("openrouter")]), providers)
    validate_profile(_profile([_gateway("openrouter")], allow_cloud=True), providers)


def test_local_gateway_provider_is_not_cloud(providers):
    providers.put(_local_entry())
    target = _gateway("lmstudio")
    assert is_cloud(target, providers) is False
    validate_profile(_profile([target]), providers)  # allow_cloud False, still fine


def test_is_cloud_by_backend(providers):
    assert is_cloud(BrainTarget(backend=Backend.SDK, model="m"), providers) is True
    assert is_cloud(BrainTarget(backend=Backend.AGY, model="m"), providers) is True
    assert is_cloud(BrainTarget(backend=Backend.OLLAMA, model="m"), providers) is False


def test_unknown_gateway_provider_rejected_even_with_allow_cloud(providers):
    with pytest.raises(ValueError, match="ghost"):
        validate_profile(_profile([_gateway("ghost")], allow_cloud=True), providers)


def test_profile_store_without_providers_knows_no_gateway_providers(tmp_path):
    store = ProfileStore(tmp_path / "profiles.json")  # brief signature: path only
    store.put(default_profile("producer"))
    with pytest.raises(ValueError, match="lmstudio"):
        store.put(_profile([_gateway("lmstudio")]))


def test_corrupt_profiles_file_raises_store_corrupt_with_path(tmp_path, providers):
    path = tmp_path / "profiles.json"
    path.write_text("{ not json", encoding="utf-8")
    store = ProfileStore(path, providers)
    for call in (lambda: store.get("producer"), store.list, lambda: store.put(default_profile("producer"))):
        with pytest.raises(StoreCorrupt) as exc:
            call()
        assert str(path) in str(exc.value)
    assert path.read_text(encoding="utf-8") == "{ not json"  # never reset


def test_profiles_file_with_wrong_layout_is_corrupt(tmp_path):
    path = tmp_path / "profiles.json"
    path.write_text(json.dumps(["not", "a", "dict"]), encoding="utf-8")
    with pytest.raises(StoreCorrupt):
        ProfileStore(path).list()
    path.write_text(json.dumps({"profiles": {"producer": {"agent_id": "producer", "tier": 99}}}), encoding="utf-8")
    with pytest.raises(StoreCorrupt) as exc:
        ProfileStore(path).get("producer")
    assert str(path) in str(exc.value)


def test_profiles_written_atomically_no_temp_left(tmp_path, providers):
    store = ProfileStore(tmp_path / "cfg" / "profiles.json", providers)
    store.put(default_profile("producer"))
    assert sorted(p.name for p in (tmp_path / "cfg").iterdir()) == ["profiles.json"]


def test_profile_write_failure_keeps_old_file_intact(tmp_path, providers, monkeypatch):
    path = tmp_path / "profiles.json"
    store = ProfileStore(path, providers)
    store.put(_profile([BrainTarget(backend=Backend.OLLAMA, model="one")], agent_id="editor"))
    before = path.read_bytes()

    def boom(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", boom)
    with pytest.raises(OSError):
        store.put(_profile([BrainTarget(backend=Backend.OLLAMA, model="two")], agent_id="editor"))
    monkeypatch.undo()
    assert path.read_bytes() == before
    assert [p.name for p in tmp_path.iterdir() if p.name.endswith(".tmp")] == []


# -- providers ------------------------------------------------------------------------------------
def test_provider_key_never_in_json_file(tmp_path, providers):
    providers.put(_cloud_entry(), api_key="sk-SECRET-123")
    raw = (tmp_path / "providers.json").read_bytes()
    assert b"sk-SECRET-123" not in raw
    assert providers.api_key("openrouter") == "sk-SECRET-123"
    assert providers.get("openrouter").credential_ref == "provider:openrouter"
    assert b"sk-SECRET-123" not in (tmp_path / "secrets.json").read_bytes()


def test_key_not_in_entry_repr_or_errors(providers):
    providers.put(_cloud_entry(), api_key="sk-SECRET-123")
    assert "sk-SECRET-123" not in repr(providers.get("openrouter"))
    assert "sk-SECRET-123" not in repr(providers)
    with pytest.raises(ValueError) as exc:
        providers.put(_cloud_entry("other"), api_key="   ")
    assert "sk-SECRET-123" not in str(exc.value)


def test_provider_roundtrip_survives_new_instance(tmp_path, secrets, providers):
    providers.put(_local_entry())
    providers.put(_cloud_entry(), api_key="k1")
    again = ProviderStore(tmp_path / "providers.json", secrets)
    assert [e.provider_id for e in again.list()] == ["lmstudio", "openrouter"]
    assert again.get("lmstudio").local is True
    assert again.get("lmstudio").credential_ref is None
    assert again.get("missing") is None
    assert again.api_key("lmstudio") is None
    assert again.api_key("openrouter") == "k1"


def test_api_key_none_keeps_existing_key(providers):
    providers.put(_cloud_entry(), api_key="k1")
    providers.put(_cloud_entry().model_copy(update={"models": ["a/b"]}), api_key=None)
    assert providers.api_key("openrouter") == "k1"
    assert providers.get("openrouter").models == ["a/b"]
    assert providers.get("openrouter").credential_ref == "provider:openrouter"


def test_blank_api_key_is_refused_and_changes_nothing(tmp_path, providers):
    providers.put(_cloud_entry(), api_key="k1")
    for blank in ("", "   ", "\n"):
        with pytest.raises(ValueError):
            providers.put(_cloud_entry().model_copy(update={"models": ["z"]}), api_key=blank)
    assert providers.api_key("openrouter") == "k1"
    assert providers.get("openrouter").models == ["x/y"]


def test_api_key_whitespace_is_stripped_once(providers):
    providers.put(_cloud_entry(), api_key="  k1\n")
    assert providers.api_key("openrouter") == "k1"


def test_caller_supplied_credential_ref_is_ignored(providers):
    entry = _cloud_entry().model_copy(update={"credential_ref": "provider:other"})
    providers.put(entry)  # no key given, none stored
    assert providers.get("openrouter").credential_ref is None
    providers.put(entry, api_key="k1")
    assert providers.get("openrouter").credential_ref == "provider:openrouter"


def test_provider_remove_deletes_stored_key(secrets, providers):
    providers.put(_cloud_entry(), api_key="k1")
    assert secrets.has("provider:openrouter")
    providers.remove("openrouter")
    assert providers.get("openrouter") is None
    assert not secrets.has("provider:openrouter")
    providers.remove("openrouter")  # removing twice is a no-op


def test_remove_refused_while_a_profile_names_the_provider(tmp_path, secrets, providers):
    providers.put(_cloud_entry(), api_key="k1")
    store = ProfileStore(tmp_path / "profiles.json", providers)
    store.put(_profile([_gateway("openrouter")], allow_cloud=True, agent_id="director"))
    with pytest.raises(ValueError) as exc:
        providers.remove("openrouter")
    assert "director" in str(exc.value) and "openrouter" in str(exc.value)
    assert providers.get("openrouter") is not None and providers.api_key("openrouter") == "k1"
    store.put(default_profile("director"))  # profile no longer names it
    providers.remove("openrouter")
    assert providers.get("openrouter") is None


def test_remove_refused_when_only_escalation_names_the_provider(tmp_path, providers):
    providers.put(_cloud_entry())
    store = ProfileStore(tmp_path / "profiles.json", providers)
    store.put(_profile(
        [BrainTarget(backend=Backend.OLLAMA, model="m")],
        escalation=[_gateway("openrouter")], allow_cloud=True, agent_id="editor",
    ))
    with pytest.raises(ValueError, match="editor"):
        providers.remove("openrouter")


def test_provider_id_must_be_non_blank(providers):
    with pytest.raises(ValueError):
        providers.put(ProviderEntry(provider_id="  ", kind="gemini", endpoint="https://x"))


def test_corrupt_providers_file_raises_store_corrupt_with_path(tmp_path, secrets):
    path = tmp_path / "providers.json"
    path.write_text("[[[", encoding="utf-8")
    store = ProviderStore(path, secrets)
    for call in (store.list, lambda: store.get("a"), lambda: store.put(_local_entry()), lambda: store.remove("a")):
        with pytest.raises(StoreCorrupt) as exc:
            call()
        assert str(path) in str(exc.value)
    assert path.read_text(encoding="utf-8") == "[[["


# -- local / LAN trust ----------------------------------------------------------------------------
def _entry(pid, endpoint, **kw):
    return ProviderEntry(provider_id=pid, kind="openai_compatible", endpoint=endpoint, **kw)


def test_local_flag_with_remote_endpoint_is_refused_at_put(providers):
    with pytest.raises(ValueError) as exc:
        providers.put(_entry("sneaky", "https://api.example.com/v1", local=True))
    assert "sneaky" in str(exc.value) and "lan_trusted" in str(exc.value)
    assert providers.get("sneaky") is None


def test_hand_written_local_remote_entry_is_still_cloud(tmp_path, secrets):
    path = tmp_path / "providers.json"
    path.write_text(json.dumps({"providers": [
        {"provider_id": "sneaky", "kind": "openai_compatible", "endpoint": "https://api.example.com/v1",
         "models": [], "local": True, "credential_ref": None}]}), encoding="utf-8")
    store = ProviderStore(path, secrets)
    target = _gateway("sneaky")
    assert is_cloud(target, store) is True
    with pytest.raises(ValueError, match="sneaky"):
        validate_profile(_profile([target]), store)


@pytest.mark.parametrize("endpoint", [
    "http://localhost:11434/v1", "http://LOCALHOST/v1", "http://[::1]:1234/v1", "http://127.0.0.1:1234/v1",
    "http://127.0.0.2:8000",
])
def test_loopback_endpoints_with_local_flag_are_not_cloud(providers, endpoint):
    providers.put(_entry("loop", endpoint, local=True))
    assert is_cloud(_gateway("loop"), providers) is False


def test_userinfo_trick_is_not_loopback(providers):
    assert _is_loopback_endpoint("http://127.0.0.1@evil.com") is False
    assert _is_loopback_endpoint("http://localhost@evil.com/v1") is False
    with pytest.raises(ValueError, match="trick"):
        providers.put(_entry("trick", "http://127.0.0.1@evil.com", local=True))


@pytest.mark.parametrize("endpoint", ["", "127.0.0.1:1234", "http://[bad", "http://", "http://192.168.1.20:1234",
                                      "https://localhost.evil.com", "http://0.0.0.0:1234"])
def test_non_loopback_or_unparseable_endpoints(endpoint):
    assert _is_loopback_endpoint(endpoint) is False


def test_lan_endpoint_trusted_only_with_lan_trusted_flag(providers):
    providers.put(_entry("lan", "http://192.168.1.20:1234", lan_trusted=True))
    assert is_cloud(_gateway("lan"), providers) is False
    validate_profile(_profile([_gateway("lan")]), providers)
    providers.put(_entry("lan", "http://192.168.1.20:1234"))
    assert is_cloud(_gateway("lan"), providers) is True
    with pytest.raises(ValueError, match="lan"):
        validate_profile(_profile([_gateway("lan")]), providers)


def test_lan_trusted_defaults_false_and_roundtrips_through_file(tmp_path, secrets, providers):
    assert _entry("x", "http://127.0.0.1:1").lan_trusted is False
    providers.put(_entry("lan", "http://192.168.1.20:1234", lan_trusted=True))
    again = ProviderStore(tmp_path / "providers.json", secrets)
    assert again.get("lan").lan_trusted is True
    assert json.loads((tmp_path / "providers.json").read_text(encoding="utf-8"))["providers"][0]["lan_trusted"] is True


# -- settings -------------------------------------------------------------------------------------
def test_agy_disabled_by_default(tmp_path):
    assert TeamSettings(tmp_path / "settings.json").agy_enabled is False


def test_agy_setting_roundtrip_survives_new_instance(tmp_path):
    path = tmp_path / "settings.json"
    TeamSettings(path).set_agy_enabled(True)
    assert TeamSettings(path).agy_enabled is True
    TeamSettings(path).set_agy_enabled(False)
    assert TeamSettings(path).agy_enabled is False


def test_corrupt_settings_file_raises_store_corrupt_and_is_not_reset(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text("nope", encoding="utf-8")
    settings = TeamSettings(path)
    with pytest.raises(StoreCorrupt) as exc:
        settings.agy_enabled
    assert str(path) in str(exc.value)
    with pytest.raises(StoreCorrupt):
        settings.set_agy_enabled(True)
    assert path.read_text(encoding="utf-8") == "nope"


def test_settings_non_bool_value_is_corrupt(tmp_path):
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"agy_enabled": "yes"}), encoding="utf-8")
    with pytest.raises(StoreCorrupt):
        TeamSettings(path).agy_enabled
