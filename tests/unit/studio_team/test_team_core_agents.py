"""Agent registry: nine roles, short prompts, tools exist, no approval tool anywhere."""
from __future__ import annotations

import dataclasses

import pytest

from engine.studio_team.agents import AGENTS, MAX_PROMPT_CHARS, get_agent, validate_registry
from engine.studio_team.bus import MessageBus
from engine.studio_team.defaults import ROLE_IDS
from engine.studio_team.tools import FORBIDDEN_NAME_PARTS, build_default_registry


@pytest.fixture()
def registry():
    return build_default_registry(MessageBus())


def test_all_nine_roles_defined():
    assert tuple(AGENTS) == ROLE_IDS and len(AGENTS) == 9
    for role, agent in AGENTS.items():
        assert agent.role == role and agent.job and agent.title
        assert get_agent(role) is agent
    with pytest.raises(ValueError):
        get_agent("intern")


def test_prompts_are_short():
    assert all(len(a.system_prompt) <= MAX_PROMPT_CHARS for a in AGENTS.values())


def test_registry_is_valid(registry):
    validate_registry(registry)


def test_every_role_can_ask_atlas_and_message_but_none_can_approve(registry):
    for agent in AGENTS.values():
        assert {"atlas_ask", "send_message"} <= set(agent.tools)
        assert not any(p in t for t in agent.tools for p in FORBIDDEN_NAME_PARTS)
        assert "approve" in agent.system_prompt.lower() and "cannot approve" in agent.system_prompt.lower()


def test_validate_registry_catches_unknown_tool(registry):
    broken = dict(AGENTS)
    broken["editor"] = dataclasses.replace(AGENTS["editor"], tools=("atlas_ask", "no_such_tool"))
    with pytest.raises(ValueError, match="no_such_tool"):
        validate_registry(registry, broken)


def test_validate_registry_catches_approval_like_tool_and_bad_target(registry):
    broken = dict(AGENTS)
    broken["editor"] = dataclasses.replace(AGENTS["editor"], tools=("atlas_ask", "team_approve"), handoff_to=("intern",))
    with pytest.raises(ValueError) as info:
        validate_registry(registry, broken)
    assert "approval-like" in str(info.value) and "intern" in str(info.value)


def test_validate_registry_catches_long_prompt_and_missing_role(registry):
    broken = dict(AGENTS)
    broken["editor"] = dataclasses.replace(AGENTS["editor"], system_prompt="x" * (MAX_PROMPT_CHARS + 1))
    with pytest.raises(ValueError, match="longer"):
        validate_registry(registry, broken)
    del broken["engineer"]
    with pytest.raises(ValueError, match="roles must be"):
        validate_registry(registry, broken)


def test_guides_exist_for_every_declared_guide(registry):
    declared = {g for a in AGENTS.values() for g in a.atlas_guides}
    assert declared  # at least some roles are tied to a decision guide
    validate_registry(registry)
