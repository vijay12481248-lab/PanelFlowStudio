import pytest
from pydantic import ValidationError

from engine.studio_team.json_extract import extract_json
from engine.studio_team.schemas import (
    AllBrainsFailed,
    Backend,
    BrainError,
    BrainProfile,
    BrainTarget,
    Tier,
    target_label,
)


def test_gateway_target_requires_provider_id():
    with pytest.raises(ValidationError):
        BrainTarget(backend="gateway", model="m")
    ok = BrainTarget(backend="gateway", model="m", provider_id="p")
    assert ok.provider_id == "p"


def test_tiers_order():
    assert Tier.T3 > Tier.T1
    assert Tier.T0 == 0


def test_target_label():
    t = BrainTarget(backend="ollama", model="qwen3.5:9b")
    assert target_label(t) == "ollama:qwen3.5:9b"
    assert t.backend is Backend.OLLAMA


def test_profile_defaults_are_local_first():
    p = BrainProfile(agent_id="a", tier=Tier.T1, targets=[])
    assert p.allow_cloud is False
    assert p.max_tokens == 2048
    assert p.budget_usd is None
    assert p.escalation == []


def test_all_brains_failed_carries_reasons():
    err = AllBrainsFailed(["a failed", "b failed"])
    assert isinstance(err, BrainError)
    assert err.reasons == ["a failed", "b failed"]


def test_extract_json_plain():
    assert extract_json('{"a": 1}') == {"a": 1}


def test_extract_json_fenced():
    assert extract_json('here:\n```json\n{"a":1}\n```\nthanks') == {"a": 1}


def test_extract_json_think_block():
    assert extract_json('<think>maybe {"x":2} hmm</think>{"a":1}') == {"a": 1}


def test_extract_json_garbage_returns_none():
    assert extract_json("no json here") is None
    assert extract_json("{broken") is None
    assert extract_json("") is None


def test_extract_json_unclosed_think_returns_none():
    assert extract_json('<think>I will answer {"x":2} maybe') is None
    assert extract_json('<THINK>draft\n{"x":2}') is None


def test_extract_json_closed_think_then_real_json():
    assert extract_json('<think>draft {"x":2}</think>\n{"a":1}') == {"a": 1}


def test_extract_json_top_level_array_returns_none():
    assert extract_json('[{"a":1}]') is None
    assert extract_json('  \n [{"a":1}]') is None


def test_extract_json_fenced_array_returns_none():
    assert extract_json('```json\n[{"a":1}]\n```') is None


def test_extract_json_prose_then_object_with_inner_array():
    assert extract_json('Here: {"items":[1,2]}') == {"items": [1, 2]}


def _profile_kwargs(**over):
    base = {"agent_id": "a", "tier": 1, "targets": [{"backend": "ollama", "model": "m"}]}
    base.update(over)
    return base


@pytest.mark.parametrize("over", [
    {"max_tokens": 0}, {"max_tokens": -1}, {"max_tokens": 1_000_001}, {"budget_usd": -5},
])
def test_profile_numeric_bounds_are_refused(over):
    with pytest.raises(ValidationError):
        BrainProfile(**_profile_kwargs(**over))


def test_profile_numeric_bounds_accept_edges_and_defaults():
    assert BrainProfile(**_profile_kwargs()).max_tokens == 2048
    assert BrainProfile(**_profile_kwargs(max_tokens=1)).max_tokens == 1
    assert BrainProfile(**_profile_kwargs(max_tokens=1_000_000)).max_tokens == 1_000_000
    assert BrainProfile(**_profile_kwargs(budget_usd=0)).budget_usd == 0
    assert BrainProfile(**_profile_kwargs(budget_usd=None)).budget_usd is None


@pytest.mark.parametrize("over", [
    {"timeout_seconds": 0}, {"timeout_seconds": -3}, {"temperature": 3}, {"temperature": -0.1},
])
def test_request_numeric_bounds_are_refused(over):
    from engine.studio_team.schemas import BrainRequest

    with pytest.raises(ValidationError):
        BrainRequest(agent_id="a", prompt="p", **over)


def test_request_numeric_bounds_accept_edges_and_defaults():
    from engine.studio_team.schemas import BrainRequest

    r = BrainRequest(agent_id="a", prompt="p")
    assert r.temperature == 0.2 and r.timeout_seconds == 180
    assert BrainRequest(agent_id="a", prompt="p", temperature=0).temperature == 0
    assert BrainRequest(agent_id="a", prompt="p", temperature=2, timeout_seconds=1).temperature == 2
