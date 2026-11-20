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
