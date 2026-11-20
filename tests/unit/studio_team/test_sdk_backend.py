"""SdkBackend with a fake agent factory (no network, no Go harness)."""
from __future__ import annotations

import asyncio
import os
from decimal import Decimal
from pathlib import Path

import pytest

from engine.studio_team.backends.sdk import SdkBackend
from engine.studio_team.schemas import (
    Backend,
    BrainError,
    BrainProfile,
    BrainRequest,
    BrainSchemaError,
    BrainTarget,
    Tier,
)
from engine.studio_team.secret_store import SecretStore

KEY = "AIza-secret-KEY-12345"
PROMPT = "UNIQUE-PROMPT-TEXT-xyz"
SYSTEM = "UNIQUE-SYSTEM-TEXT-abc"
TARGET = BrainTarget(backend=Backend.SDK, model="gemini-test-model")
PROFILE = BrainProfile(agent_id="a", tier=Tier.T0, targets=[TARGET], max_tokens=321)
SCHEMA = {"type": "object", "properties": {"n": {"type": "integer"}}}


class FakeSecrets:
    def __init__(self, values=None, error=None):
        self._values = values or {}
        self._error = error

    def get(self, ref):
        if self._error is not None:
            raise self._error
        return self._values.get(ref)


class Usage:
    def __init__(self, p=None, c=None, t=None):
        self.prompt_token_count = p
        self.candidates_token_count = c
        self.thoughts_token_count = t


class FakeResponse:
    def __init__(self, text, usage=None, stop=None):
        self._text = text
        self.usage_metadata = usage
        self.stop_reason = stop

    async def text(self):
        return self._text


class FakeAgent:
    def __init__(self, response=None, chat_error=None, hang=False, seen=None):
        self._response = response
        self._chat_error = chat_error
        self._hang = hang
        self.seen = seen if seen is not None else {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        self.seen["closed"] = True
        return False

    async def chat(self, prompt):
        self.seen["prompt"] = prompt
        if self._hang:
            await asyncio.sleep(3600)
        if self._chat_error is not None:
            raise self._chat_error
        return self._response


def _factory(agent, seen=None):
    def make(config):
        if seen is not None:
            seen["config"] = config
        return agent

    return make


def _backend(agent, seen=None, secrets=None, prices=None):
    return SdkBackend(
        secrets if secrets is not None else FakeSecrets({"sdk:gemini": KEY}),
        agent_factory=_factory(agent, seen),
        prices=prices,
    )


def _req(**kw):
    return BrainRequest(agent_id="a", prompt=PROMPT, **kw)


def _assert_clean(exc: BaseException):
    assert exc.__cause__ is None and exc.__context__ is None
    text = str(exc)
    for secret in (KEY, PROMPT, SYSTEM):
        assert secret not in text


@pytest.mark.asyncio
async def test_missing_key_raises_brain_error():
    backend = _backend(FakeAgent(FakeResponse("x")), secrets=FakeSecrets())
    with pytest.raises(BrainError, match="no Gemini key configured") as info:
        await backend.complete(TARGET, PROFILE, _req())
    _assert_clean(info.value)


@pytest.mark.asyncio
async def test_unreadable_secret_store_is_sanitized():
    boom = RuntimeError("cannot read C:/secret/path " + KEY)
    backend = _backend(FakeAgent(FakeResponse("x")), secrets=FakeSecrets(error=boom))
    with pytest.raises(BrainError) as info:
        await backend.complete(TARGET, PROFILE, _req())
    assert "RuntimeError" in str(info.value) and "C:/secret" not in str(info.value)
    _assert_clean(info.value)


@pytest.mark.asyncio
async def test_returns_text_and_marks_backend_sdk():
    seen = {}
    agent = FakeAgent(FakeResponse("  <think>hmm</think>hello  ", Usage(12, 5, 2)), seen=seen)
    res = await _backend(agent, seen).complete(TARGET, PROFILE, _req(system=SYSTEM))
    assert res.text == "hello"
    assert res.data is None
    assert res.backend == Backend.SDK
    assert res.model == "gemini-test-model"
    assert (res.tokens_in, res.tokens_out) == (12, 7)
    assert res.cost_usd == Decimal("0")  # empty price table: cost unknown
    assert seen["prompt"] == PROMPT and seen["closed"] is True
    config = seen["config"]  # real LocalAgentConfig, real parameter names
    assert config.api_key == KEY
    assert config.system_instructions == SYSTEM
    assert config.tools == []
    assert config.budget_config.max_output_tokens == 321
    assert any(m.name == "gemini-test-model" for m in config.models)


@pytest.mark.asyncio
async def test_missing_usage_counts_zero():
    res = await _backend(FakeAgent(FakeResponse("ok", None))).complete(TARGET, PROFILE, _req())
    assert (res.tokens_in, res.tokens_out) == (0, 0)


@pytest.mark.asyncio
async def test_cost_from_price_table_only_for_known_model():
    prices = {"gemini-test-model": (Decimal("1.00"), Decimal("4.00"))}
    agent = FakeAgent(FakeResponse("ok", Usage(1_000_000, 500_000, 0)))
    res = await _backend(agent, prices=prices).complete(TARGET, PROFILE, _req())
    assert res.cost_usd == Decimal("3.00")
    other = BrainTarget(backend=Backend.SDK, model="unpriced")
    res2 = await _backend(agent, prices=prices).complete(other, PROFILE, _req())
    assert res2.cost_usd == Decimal("0")


@pytest.mark.asyncio
async def test_schema_request_parses_json():
    agent = FakeAgent(FakeResponse('Here you go:\n```json\n{"n": 3}\n```'))
    res = await _backend(agent).complete(TARGET, PROFILE, _req(output_schema=SCHEMA))
    assert res.data == {"n": 3}


@pytest.mark.asyncio
async def test_schema_request_non_object_is_schema_error():
    agent = FakeAgent(FakeResponse("no json here at all"))
    with pytest.raises(BrainSchemaError):
        await _backend(agent).complete(TARGET, PROFILE, _req(output_schema=SCHEMA))


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["", "   ", "<think>only thoughts</think>"])
async def test_empty_completion_is_error(text):
    with pytest.raises(BrainError, match="empty completion") as info:
        await _backend(FakeAgent(FakeResponse(text))).complete(TARGET, PROFILE, _req())
    _assert_clean(info.value)


@pytest.mark.asyncio
async def test_truncated_completion_is_error():
    agent = FakeAgent(FakeResponse("partial", stop="MAX_OUTPUT_TOKENS_EXCEEDED"))
    with pytest.raises(BrainError, match="truncated") as info:
        await _backend(agent).complete(TARGET, PROFILE, _req())
    _assert_clean(info.value)


@pytest.mark.asyncio
async def test_sdk_exception_is_sanitized_and_unchained():
    agent = FakeAgent(chat_error=ValueError(f"bad request {KEY} {PROMPT} {SYSTEM}"))
    with pytest.raises(BrainError, match="ValueError") as info:
        await _backend(agent).complete(TARGET, PROFILE, _req(system=SYSTEM))
    _assert_clean(info.value)


@pytest.mark.asyncio
async def test_factory_exception_is_sanitized():
    def boom(config):
        raise OSError(f"cannot start harness {KEY}")

    backend = SdkBackend(FakeSecrets({"sdk:gemini": KEY}), agent_factory=boom)
    with pytest.raises(BrainError, match="OSError") as info:
        await backend.complete(TARGET, PROFILE, _req())
    _assert_clean(info.value)


@pytest.mark.asyncio
async def test_timeout_bounds_a_hang():
    seen = {}
    agent = FakeAgent(hang=True, seen=seen)
    req = _req()
    req.timeout_seconds = 1
    started = asyncio.get_running_loop().time()
    with pytest.raises(BrainError, match="timed out") as info:
        await _backend(agent).complete(TARGET, PROFILE, req)
    assert asyncio.get_running_loop().time() - started < 5
    assert seen["closed"] is True  # the agent context was exited on cancel
    _assert_clean(info.value)


def test_repr_hides_secrets():
    assert KEY not in repr(_backend(FakeAgent(FakeResponse("x"))))


# --- the config that reaches the SDK: a brain call must never be able to touch the machine -------------------

def _real_config(tmp_path, **kw):
    from engine.studio_team.backends.sdk import _build_config

    args = dict(api_key="fake-key", model="gemini-test-model", system=SYSTEM, max_tokens=321, workspace=str(tmp_path))
    args.update(kw)
    return _build_config(args["api_key"], args["model"], args["system"], args["max_tokens"], args["workspace"])


def test_real_config_exposes_no_tools(tmp_path):
    from google.antigravity.connections.connection import resolve_active_tools

    config = _real_config(tmp_path)
    assert resolve_active_tools(config.capabilities) == set()
    assert config.capabilities.enable_subagents is False
    assert config.tools == []


def test_real_config_has_no_mcp_subagents_hooks_triggers_and_denies_all(tmp_path):
    config = _real_config(tmp_path)
    assert not config.mcp_servers
    assert not config.subagents
    assert not config.hooks
    assert not config.triggers
    assert [(p.tool, p.decision.name, p.name) for p in config.policies] == [("*", "DENY", "deny_all")]


def test_real_config_workspace_is_the_given_empty_dir_never_cwd(tmp_path):
    config = _real_config(tmp_path)
    assert [os.path.realpath(w) for w in config.workspaces] == [os.path.realpath(tmp_path)]
    assert os.path.realpath(config.workspaces[0]) != os.path.realpath(os.getcwd())
    assert os.listdir(config.workspaces[0]) == []


def test_real_config_budget_key_prompt_model(tmp_path):
    config = _real_config(tmp_path, max_tokens=777)
    assert config.budget_config.max_output_tokens == 777
    assert config.api_key == "fake-key"
    assert config.system_instructions == SYSTEM
    assert any(m.name == "gemini-test-model" for m in config.models)
    assert config.vertex is False


@pytest.mark.parametrize("flag", ["GOOGLE_GENAI_USE_VERTEXAI", "GOOGLE_GENAI_USE_ENTERPRISE"])
def test_environment_cannot_flip_to_vertex(tmp_path, monkeypatch, flag):
    monkeypatch.setenv(flag, "true")
    assert _real_config(tmp_path).vertex is False


def test_every_kwarg_is_a_declared_field(tmp_path):
    """The SDK silently ignores unknown kwargs; a typo must fail here instead of becoming a no-op."""
    import inspect

    import google.antigravity as ag
    from engine.studio_team.backends.sdk import _config_kwargs

    caps_kwargs, config_kwargs = _config_kwargs("fake-key", "m", "s", 5, str(tmp_path))
    assert caps_kwargs and config_kwargs
    assert not set(caps_kwargs) - set(ag.types.CapabilitiesConfig.model_fields)
    declared = set(ag.LocalAgentConfig.model_fields)
    explicit = {
        n for n, p in inspect.signature(ag.LocalAgentConfig).parameters.items() if p.kind is not p.VAR_KEYWORD
    }
    assert not set(config_kwargs) - declared
    assert not set(config_kwargs) - explicit
    # and the guard itself works: a made-up name is caught
    assert "file_reads" not in ag.types.CapabilitiesConfig.model_fields


def test_agent_construction_starts_nothing(tmp_path):
    """Agent.__init__ (read in agent.py) only deep-copies the config and creates an AsyncExitStack: no process,
    no network. Constructing it without entering it must work and leave it unstarted."""
    import google.antigravity as ag

    agent = ag.Agent(_real_config(tmp_path))
    assert agent._strategy is None and agent._conversation is None


@pytest.mark.asyncio
async def test_complete_uses_a_fresh_empty_workspace_and_removes_it():
    seen = {}

    def make(config):
        ws = config.workspaces[0]
        seen["ws"] = ws
        seen["empty"] = os.path.isdir(ws) and os.listdir(ws) == []
        seen["cwd"] = os.path.realpath(ws) == os.path.realpath(os.getcwd())
        return FakeAgent(FakeResponse("ok"))

    await SdkBackend(FakeSecrets({"sdk:gemini": KEY}), agent_factory=make).complete(TARGET, PROFILE, _req())
    assert seen["empty"] is True and seen["cwd"] is False
    assert not os.path.exists(seen["ws"])


@pytest.mark.asyncio
async def test_workspace_removed_after_failure_too():
    seen = {}

    def make(config):
        seen["ws"] = config.workspaces[0]
        return FakeAgent(chat_error=ValueError("x"))

    with pytest.raises(BrainError):
        await SdkBackend(FakeSecrets({"sdk:gemini": KEY}), agent_factory=make).complete(TARGET, PROFILE, _req())
    assert not os.path.exists(seen["ws"])


def _live_store():
    path = os.environ.get("PANELFLOW_STUDIO_SECRETS")
    if not path or not Path(path).exists():
        return None
    try:
        store = SecretStore(Path(path))
        return store if store.has("sdk:gemini") else None
    except Exception:  # noqa: BLE001 - no usable store means skip
        return None


@pytest.mark.live
@pytest.mark.asyncio
async def test_live_gemini_call():
    store = _live_store()
    if store is None:
        pytest.skip("no sdk:gemini secret (set PANELFLOW_STUDIO_SECRETS to the secret file)")
    model = os.environ.get("PANELFLOW_GEMINI_MODEL", "gemini-2.5-flash")
    target = BrainTarget(backend=Backend.SDK, model=model)
    req = BrainRequest(agent_id="a", prompt="Reply with one word: hello", timeout_seconds=90)
    res = await SdkBackend(store).complete(target, PROFILE, req)
    assert res.text.strip()
    assert res.backend == Backend.SDK


@pytest.mark.asyncio
async def test_sdk_backend_never_consults_the_gateway_provider_slot():
    """A gateway provider named gemini owns provider:gemini; the SDK must not read it (nor delete it)."""
    from engine.studio_team.backends.sdk import GEMINI_SECRET_REF

    assert GEMINI_SECRET_REF == "sdk:gemini"
    backend = SdkBackend(FakeSecrets({"provider:gemini": KEY}), agent_factory=_factory(None))
    with pytest.raises(BrainError, match="no Gemini key configured"):
        await backend.complete(TARGET, PROFILE, _req())
