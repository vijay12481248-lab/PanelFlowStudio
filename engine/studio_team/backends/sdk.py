"""Google Antigravity SDK backend (Gemini through ``google.antigravity``, v0.1.24, alpha).

Discovery (Task 7 step 1, read from the installed package, no live call made):
  * ``LocalAgentConfig`` takes keyword arguments (and also swallows unknown ones in ``**kwargs``).
    Used here: ``system_instructions``, ``tools``, ``capabilities``, ``policies``, ``mcp_servers``,
    ``workspaces``, ``model``, ``api_key`` (Gemini API key; the SDK would otherwise read GEMINI_API_KEY),
    ``vertex``, ``budget_config``. ``CapabilitiesConfig`` fields used: ``enabled_tools``, ``enable_subagents``.
    NOTE: ``CapabilitiesConfig`` silently ignores unknown kwargs (file_reads, file_writes, command_execution,
    subagents, mcp are NOT fields in 0.1.24); a test compares every kwarg to the declared model fields.
  * ``async with ag.Agent(config) as agent`` starts the compiled Go harness; ``await agent.chat(prompt)``
    returns a ``ChatResponse``; ``await response.text()`` drains the stream into the text.
  * Token usage: ``response.usage_metadata`` is ``UsageMetadata | None`` with ``prompt_token_count``,
    ``candidates_token_count``, ``thoughts_token_count`` (each ``int | None``). Input = prompt tokens,
    output = candidates + thoughts. ``None`` is reported as 0.
  * ``response.stop_reason`` is a ``StopReason``; MAX_OUTPUT_TOKENS_EXCEEDED means the reply was cut off.
  * Not verified: a real call (no Gemini key exists yet). The live test is skipped without the secret.

A brain call must never touch the machine. Exactly what is configured (see ``_build_config``):
  * ``CapabilitiesConfig(enabled_tools=[], enable_subagents=False)``: no builtin tool is exposed to the model;
  * ``policies=[policy.deny_all()]``: every tool call would be denied anyway (defence in depth);
  * ``mcp_servers=[]``, ``tools=[]``, and no subagents, hooks or triggers;
  * ``workspaces=[<fresh empty temp dir>]`` created per call and removed afterwards (never the cwd);
  * ``vertex=False``: GOOGLE_GENAI_USE_VERTEXAI / GOOGLE_GENAI_USE_ENTERPRISE cannot flip the backend.

Error messages raised from here are sanitized by construction: only an exception class name, never the
key, prompt, system text or response. Every BrainError is raised OUTSIDE any except block so ``__cause__``
and ``__context__`` stay None.
"""
from __future__ import annotations

import asyncio
import shutil
import tempfile
import time
from decimal import Decimal
from typing import Any, AsyncContextManager, Callable, Optional

from engine.studio_team.json_extract import extract_json, strip_think
from engine.studio_team.schemas import (
    BrainError,
    BrainProfile,
    BrainRequest,
    BrainResult,
    BrainSchemaError,
    BrainTarget,
)
from engine.studio_team.secret_store import SecretStore

# Its own namespace: a gateway provider that happens to be called "gemini" owns "provider:gemini", and
# deleting that provider must never take the SDK key with it.
GEMINI_SECRET_REF = "sdk:gemini"
_MILLION = Decimal(1_000_000)


def _default_agent_factory(config: Any) -> AsyncContextManager:
    import google.antigravity as ag

    return ag.Agent(config)


def _config_kwargs(
    api_key: str, model: str, system: str, max_tokens: int, workspace: str
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Keyword arguments for ``CapabilitiesConfig`` and ``LocalAgentConfig``. Tests check every name against the
    declared model fields, because the SDK ignores unknown ones silently."""
    import google.antigravity as ag
    from google.antigravity.hooks import policy

    caps_kwargs: dict[str, Any] = {"enabled_tools": [], "enable_subagents": False}
    config_kwargs: dict[str, Any] = {
        "system_instructions": system,
        "capabilities": ag.types.CapabilitiesConfig(**caps_kwargs),
        "tools": [],
        "policies": [policy.deny_all()],
        "mcp_servers": [],
        "workspaces": [workspace],
        "model": model,
        "api_key": api_key,
        "vertex": False,
        "budget_config": ag.types.BudgetConfig(max_output_tokens=max_tokens),
    }
    return caps_kwargs, config_kwargs


def _build_config(api_key: str, model: str, system: str, max_tokens: int, workspace: str) -> Any:
    import google.antigravity as ag

    _, config_kwargs = _config_kwargs(api_key, model, system, max_tokens, workspace)
    return ag.LocalAgentConfig(**config_kwargs)


class SdkBackend:
    def __init__(
        self,
        secrets: SecretStore,
        agent_factory: Optional[Callable[..., AsyncContextManager]] = None,
        prices: Optional[dict[str, tuple[Decimal, Decimal]]] = None,
    ):
        self._secrets = secrets
        self._agent_factory = agent_factory or _default_agent_factory
        # USD per million tokens (input, output) keyed by model name. Ships empty: no invented prices.
        self._prices = dict(prices or {})

    def __repr__(self) -> str:  # never show secrets
        return "SdkBackend()"

    def _cost(self, model: str, tokens_in: int, tokens_out: int) -> Decimal:
        price = self._prices.get(model)
        if price is None:
            return Decimal("0")  # cost unknown
        return (Decimal(tokens_in) * price[0] + Decimal(tokens_out) * price[1]) / _MILLION

    async def _run(self, config: Any, prompt: str) -> tuple[str, Any, Any]:
        async with self._agent_factory(config) as agent:
            response = await agent.chat(prompt)
            text = await response.text()
            usage = getattr(response, "usage_metadata", None)
            stop = getattr(response, "stop_reason", None)
        return text, usage, stop

    async def complete(self, target: BrainTarget, profile: BrainProfile, req: BrainRequest) -> BrainResult:
        failure: Optional[str] = None
        key: Optional[str] = None
        try:
            key = self._secrets.get(GEMINI_SECRET_REF)
        except Exception as exc:  # noqa: BLE001 - SecretStoreError text can name a file path; class only
            failure = f"secret store unreadable ({type(exc).__name__})"
        if failure is not None:
            raise BrainError(failure)
        if not key:
            raise BrainError("no Gemini key configured")

        timeout = float(req.timeout_seconds)
        started = time.monotonic()
        outcome: Optional[tuple[str, Any, Any]] = None
        workspace: Optional[str] = None
        try:
            # A fresh empty directory per call: the harness is never pointed at the repo or the cwd.
            workspace = tempfile.mkdtemp(prefix="panelflow-brain-")
            config = _build_config(key, target.model, req.system or "", req.max_tokens or profile.max_tokens, workspace)
            outcome = await asyncio.wait_for(self._run(config, req.prompt), timeout=timeout)
        except asyncio.TimeoutError:
            failure = f"request timed out after {req.timeout_seconds}s (TimeoutError)"
        except Exception as exc:  # noqa: BLE001 - class name only, the SDK may echo prompt or key
            failure = f"SDK call failed ({type(exc).__name__})"
        finally:
            if workspace is not None:
                shutil.rmtree(workspace, ignore_errors=True)
        if failure is not None or outcome is None:
            raise BrainError(failure or "SDK call failed")
        latency_ms = int((time.monotonic() - started) * 1000)
        raw_text, usage, stop = outcome

        tokens_in = tokens_out = 0
        if usage is not None:
            tokens_in = int(getattr(usage, "prompt_token_count", None) or 0)
            tokens_out = int(getattr(usage, "candidates_token_count", None) or 0) + int(
                getattr(usage, "thoughts_token_count", None) or 0
            )

        text = strip_think(raw_text if isinstance(raw_text, str) else "")
        stop_name = getattr(stop, "value", stop)
        if stop_name == "MAX_OUTPUT_TOKENS_EXCEEDED":
            raise BrainError("completion truncated at max_tokens")
        if not text:
            raise BrainError("empty completion")

        data: Optional[dict] = None
        if req.output_schema is not None:
            data = extract_json(text)
            if data is None:
                raise BrainSchemaError("model output was not a JSON object")

        return BrainResult(
            text=text,
            data=data,
            backend=target.backend,
            model=target.model,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            cost_usd=self._cost(target.model, tokens_in, tokens_out),
            latency_ms=latency_ms,
        )
