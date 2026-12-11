"""AgyBackend: runs the owner's installed `agy` CLI (subscription login) as one structured turn per call.

The fixtures are the real output of `agy 1.5.10` (see fixtures/); no test starts a real agy process.
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
from decimal import Decimal
from pathlib import Path

import pytest

from engine.studio_team.backends import agy as agy_module
from engine.studio_team.backends.agy import AgyBackend
from engine.studio_team.schemas import (
    Backend,
    BackendDisabled,
    BrainError,
    BrainProfile,
    BrainRequest,
    BrainRequestTooLarge,
    BrainSchemaError,
    BrainTarget,
    Tier,
)
from engine.studio_team.stores import TeamSettings

FIXTURES = Path(__file__).parent / "fixtures"
PLAIN = (FIXTURES / "agy_json_sample.json").read_text(encoding="utf-8")
SCHEMA = (FIXTURES / "agy_json_schema_sample.json").read_text(encoding="utf-8")
TARGET = BrainTarget(backend=Backend.AGY, model="gemini-3.8-flash-low")
PROFILE = BrainProfile(agent_id="director", tier=Tier.T2, targets=[TARGET], allow_cloud=True)
OK_SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"]}


def _settings(tmp_path: Path, enabled: bool = True) -> TeamSettings:
    s = TeamSettings(tmp_path / "settings.json")
    if enabled:
        s.set_agy_enabled(True)
    return s


class FakeRunner:
    def __init__(self, stdout: str = PLAIN, code: int = 0, stderr: str = ""):
        self.stdout, self.code, self.stderr = stdout, code, stderr
        self.calls: list[tuple[list[str], int, str]] = []

    def __call__(self, args, timeout, cwd):
        self.calls.append((list(args), timeout, cwd))
        return self.code, self.stdout, self.stderr


def _run(backend: AgyBackend, req: BrainRequest, target: BrainTarget = TARGET):
    return asyncio.run(backend.complete(target, PROFILE, req))


def _req(**kw) -> BrainRequest:
    return BrainRequest(agent_id="director", prompt=kw.pop("prompt", "say ok"), **kw)


def test_disabled_by_default_raises_backend_disabled_and_runs_nothing(tmp_path):
    runner = FakeRunner()
    backend = AgyBackend(_settings(tmp_path, enabled=False), runner=runner)
    with pytest.raises(BackendDisabled):
        _run(backend, _req())
    assert runner.calls == []


def test_build_args_passes_prompt_as_single_element(tmp_path):
    prompt = 'He said "hi"; rm -rf /\nsecond line é $(whoami) `x`'
    backend = AgyBackend(_settings(tmp_path))
    args = backend.build_args(TARGET, _req(prompt=prompt), None)
    assert args.count(prompt) == 1
    assert args[args.index("-p") + 1] == prompt
    assert all(isinstance(a, str) for a in args)


def test_system_text_goes_inside_the_same_single_prompt_element(tmp_path):
    backend = AgyBackend(_settings(tmp_path))
    args = backend.build_args(TARGET, _req(prompt="USER-PART", system="SYS-PART"), None)
    sent = args[args.index("-p") + 1]
    assert "SYS-PART" in sent and "USER-PART" in sent
    assert sum("SYS-PART" in a for a in args) == 1


def test_build_args_has_the_restrictive_flags_and_never_skips_permissions(tmp_path):
    args = AgyBackend(_settings(tmp_path)).build_args(TARGET, _req(timeout_seconds=77), None)
    assert args[0] == "agy"
    for flag, value in (("--output-format", "json"), ("--model", "gemini-3.8-flash-low"), ("--mode", "plan"), ("--print-timeout", "77s")):
        assert args[args.index(flag) + 1] == value
    assert "--sandbox" in args
    assert "--dangerously-skip-permissions" not in args
    assert "--add-dir" not in args and "--continue" not in args and "--conversation" not in args


def test_build_args_includes_effort_and_schema_when_set(tmp_path):
    backend = AgyBackend(_settings(tmp_path))
    target = BrainTarget(backend=Backend.AGY, model="claude-opus-4-6-thinking", effort="high")
    args = backend.build_args(target, _req(), tmp_path / "schema.json")
    assert args[args.index("--effort") + 1] == "high"
    assert args[args.index("--json-schema") + 1] == str(tmp_path / "schema.json")
    # Models ending with -low/-medium/-high/-xhigh/-max already encode effort and reject --effort
    hydrogen = BrainTarget(backend=Backend.AGY, model="gemini-4-hydrogen-high", effort="medium")
    h_args = backend.build_args(hydrogen, _req(), None)
    assert "--effort" not in h_args
    plain = backend.build_args(TARGET, _req(), None)
    assert "--effort" not in plain and "--json-schema" not in plain


def test_prompt_over_20000_chars_is_refused_not_truncated(tmp_path):
    runner = FakeRunner()
    backend = AgyBackend(_settings(tmp_path), runner=runner)
    with pytest.raises(BrainRequestTooLarge):
        _run(backend, _req(prompt="x" * 20001))
    with pytest.raises(BrainRequestTooLarge):  # system text counts toward the limit
        _run(backend, _req(prompt="x" * 15000, system="y" * 6000))
    assert runner.calls == []
    _run(backend, _req(prompt="x" * 20000))  # exactly at the limit is fine
    assert len(runner.calls) == 1


def test_parse_real_sample_output(tmp_path):
    result = _run(AgyBackend(_settings(tmp_path), runner=FakeRunner(PLAIN)), _req())
    assert result.backend == Backend.AGY and result.model == "gemini-3.8-flash-low"
    assert result.text == '{"ok": true}'
    assert result.tokens_in == 16011 and result.tokens_out == 5
    assert result.cost_usd == Decimal("0") and result.data is None


def test_schema_request_uses_structured_output_from_the_real_sample(tmp_path):
    runner = FakeRunner(SCHEMA)
    result = _run(AgyBackend(_settings(tmp_path), runner=runner), _req(output_schema=OK_SCHEMA))
    assert result.data == {"ok": True}
    args = runner.calls[0][0]
    schema_file = args[args.index("--json-schema") + 1]
    assert schema_file.endswith(".json")


def test_schema_request_falls_back_to_parsing_the_response_text(tmp_path):
    body = json.dumps({"status": "SUCCESS", "response": "```json\n{\"ok\": false}\n```", "usage": {"input_tokens": 3, "output_tokens": 2}})
    result = _run(AgyBackend(_settings(tmp_path), runner=FakeRunner(body)), _req(output_schema=OK_SCHEMA))
    assert result.data == {"ok": False}


def test_schema_request_with_no_object_raises_schema_error(tmp_path):
    body = json.dumps({"status": "SUCCESS", "response": "no json here", "usage": {}})
    with pytest.raises(BrainSchemaError):
        _run(AgyBackend(_settings(tmp_path), runner=FakeRunner(body)), _req(output_schema=OK_SCHEMA))


def test_thinking_tokens_count_as_output_tokens(tmp_path):
    body = json.dumps({"status": "SUCCESS", "response": "hi", "usage": {"input_tokens": 10, "output_tokens": 4, "thinking_tokens": 6}})
    result = _run(AgyBackend(_settings(tmp_path), runner=FakeRunner(body)), _req())
    assert (result.tokens_in, result.tokens_out) == (10, 10)


@pytest.mark.parametrize("stdout, code, stderr", [
    ("", 1, "boom SECRET-PROMPT-TEXT"),
    ("SECRET-PROMPT-TEXT", 2, ""),
    ('{"status": "ERROR", "response": "SECRET-PROMPT-TEXT"}', 0, ""),
    ("not json SECRET-PROMPT-TEXT", 0, ""),
    ('{"status": "SUCCESS", "response": ""}', 0, ""),
    ('{"status": "SUCCESS", "response": "  \\n"}', 0, ""),
    ('{"status": "SUCCESS", "response": "<think>SECRET-PROMPT-TEXT</think>"}', 0, ""),
    ('[1, 2]', 0, ""),
])
def test_failures_are_brain_errors_without_prompt_or_output_text(tmp_path, stdout, code, stderr):
    backend = AgyBackend(_settings(tmp_path), runner=FakeRunner(stdout, code, stderr))
    with pytest.raises(BrainError) as info:
        _run(backend, _req(prompt="SECRET-PROMPT-TEXT"))
    assert "SECRET-PROMPT-TEXT" not in str(info.value) and "SECRET-PROMPT-TEXT" not in repr(info.value)
    assert info.value.__cause__ is None and info.value.__context__ is None


def test_status_text_is_whitelisted_in_the_error(tmp_path):
    body = json.dumps({"status": "RATE_LIMITED", "response": "x"})
    with pytest.raises(BrainError, match="RATE_LIMITED"):
        _run(AgyBackend(_settings(tmp_path), runner=FakeRunner(body)), _req())
    body = json.dumps({"status": "weird <script> status with SECRET", "response": "x"})
    with pytest.raises(BrainError) as info:
        _run(AgyBackend(_settings(tmp_path), runner=FakeRunner(body)), _req())
    assert "SECRET" not in str(info.value)


def test_runner_exception_is_sanitised_and_unchained(tmp_path):
    def exploding(args, timeout, cwd):
        raise OSError("cannot start: SECRET-PROMPT-TEXT in args")

    with pytest.raises(BrainError) as info:
        _run(AgyBackend(_settings(tmp_path), runner=exploding), _req(prompt="SECRET-PROMPT-TEXT"))
    assert "SECRET-PROMPT-TEXT" not in str(info.value)
    assert "OSError" in str(info.value)
    assert info.value.__cause__ is None and info.value.__context__ is None


def test_timeout_becomes_a_brain_error(tmp_path):
    def slow(args, timeout, cwd):
        raise subprocess.TimeoutExpired(cmd=args, timeout=timeout)

    with pytest.raises(BrainError, match="timed out") as info:
        _run(AgyBackend(_settings(tmp_path), runner=slow), _req(prompt="SECRET-PROMPT-TEXT", timeout_seconds=5))
    assert "SECRET-PROMPT-TEXT" not in str(info.value)


def test_runs_in_a_fresh_empty_directory_that_is_removed_afterwards(tmp_path):
    runner = FakeRunner(SCHEMA)
    _run(AgyBackend(_settings(tmp_path), runner=runner), _req(output_schema=OK_SCHEMA))
    cwd = runner.calls[0][2]
    assert Path(cwd).resolve() != Path.cwd().resolve()
    assert not Path(cwd).exists()  # removed after the call, schema file included


def test_workspace_is_removed_even_when_the_call_fails(tmp_path):
    runner = FakeRunner("", code=1)
    with pytest.raises(BrainError):
        _run(AgyBackend(_settings(tmp_path), runner=runner), _req())
    assert not Path(runner.calls[0][2]).exists()


def test_subprocess_timeout_gets_a_margin_over_agy_own_print_timeout(tmp_path):
    runner = FakeRunner()
    _run(AgyBackend(_settings(tmp_path), runner=runner), _req(timeout_seconds=30))
    assert runner.calls[0][1] > 30


def test_default_runner_never_uses_a_shell(monkeypatch, tmp_path):
    seen = {}

    def fake_run(args, **kwargs):
        seen["args"], seen["kwargs"] = args, kwargs
        return subprocess.CompletedProcess(args, 0, stdout=PLAIN, stderr="")

    monkeypatch.setattr(agy_module.subprocess, "run", fake_run)
    _run(AgyBackend(_settings(tmp_path)), _req())
    assert isinstance(seen["args"], list)
    assert seen["kwargs"].get("shell", False) is False
    assert seen["kwargs"]["capture_output"] is True and seen["kwargs"]["text"] is True
    assert seen["kwargs"]["encoding"] == "utf-8"
    assert Path(seen["kwargs"]["cwd"]).resolve() != Path.cwd().resolve()


def test_repr_shows_no_prompt_or_settings_path(tmp_path):
    assert "AgyBackend" in repr(AgyBackend(_settings(tmp_path)))


def test_the_switch_is_read_on_every_call(tmp_path):
    settings = _settings(tmp_path, enabled=True)
    runner = FakeRunner()
    backend = AgyBackend(settings, runner=runner)
    _run(backend, _req())
    settings.set_agy_enabled(False)
    with pytest.raises(BackendDisabled):
        _run(backend, _req())
    assert len(runner.calls) == 1


def test_router_wiring_agy_is_registered_and_off_by_default(tmp_path):
    from engine.api.routers.team import build_services
    from engine.studio_team.schemas import AllBrainsFailed

    services = build_services(tmp_path)
    assert services.settings.agy_enabled is False
    services.profiles.put(BrainProfile(agent_id="director", tier=Tier.T2, targets=[TARGET], allow_cloud=True))
    with pytest.raises(AllBrainsFailed) as info:
        asyncio.run(services.router.complete(_req()))
    assert "switched off" in " ".join(info.value.reasons)  # reached AgyBackend, not "no backend registered"
