"""AgentRuntime: owns the tool loop for gateway/ollama brains (spec 12.1).

A model without native function calling answers with ONE JSON object per step:
``{"action":"tool","name":...,"args":{...}}`` or ``{"action":"final","result":...}``.
The runtime validates it, runs the tool only if it is on THAT agent's allowlist and the arguments fit the tool's
schema, caps the output before it goes back to the model, and stops at a hard step cap.

Rules kept here:
- every model call goes through ``BrainRouter.complete`` (never a backend), so cloud gating, budgets, fallback and
  the ledger apply; ``contains_rights_gated`` is passed through and becomes sticky once a rights-gated tool ran;
- every tool call runs inside ``agent_context`` so the approval store refuses any decision made from inside it;
- log lines carry the agent id, status, step and token counts, never the task, prompts or tool output.

Limits: a sync tool that times out keeps running in its thread (a late send_message can still land); the SDK's own tool loop is NOT used (an ``sdk`` brain is one completion per step inside this same loop);
``agy`` is one structured turn per step. Steps run strictly one after another.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .agents import AGENTS, AgentDef
from .approvals import agent_context
from .bus import MessageBus
from .schemas import AllBrainsFailed, BrainError, BrainRequest
from .tools import ToolArgError, ToolContext, ToolError, ToolRegistry, cap_result, validate_args

log = logging.getLogger("panelflow.studio_team.runtime")

ACTION_SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": ["tool", "final"]},
        "name": {"type": "string"},
        "args": {"type": "object"},
        "result": {"type": "string"},
    },
    "required": ["action"],
}

PROTOCOL = (
    'Reply with ONE JSON object and nothing else. To use a tool: {"action":"tool","name":"<tool>","args":{...}}. '
    'When the task is done: {"action":"final","result":"<short answer>"}. One tool per reply; its output comes '
    "back as an OBSERVATION. Use only these tools:\n"
)

DEFAULT_MAX_STEPS = 8
MAX_INVALID_IN_A_ROW = 2
TOOL_TIMEOUT_SECONDS = 120
KEEP_FULL_STEPS = 3
_SAFE_MESSAGE_ERRORS = (ToolError, ValueError, PermissionError)


@dataclass
class StepRecord:
    n: int
    action: str  # tool | final | invalid
    tool: Optional[str] = None
    ok: bool = True
    note: str = ""  # sanitised: tool error text or the reason an action was refused
    tokens_in: int = 0
    tokens_out: int = 0
    latency_ms: int = 0


@dataclass
class RunResult:
    status: str  # final | step_cap | invalid_action | error
    result: Any = None
    steps: List[StepRecord] = field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0
    latency_ms: int = 0
    error: Optional[str] = None


class AgentRuntime:
    def __init__(
        self,
        router: Any,
        registry: ToolRegistry,
        agents: Optional[Dict[str, AgentDef]] = None,
        bus: Optional[MessageBus] = None,
        default_max_steps: int = DEFAULT_MAX_STEPS,
    ) -> None:
        self._router = router
        self._registry = registry
        self._agents = agents if agents is not None else AGENTS
        self._bus = bus
        self._default_max_steps = default_max_steps

    # ----- prompt -----

    def _system(self, agent: AgentDef) -> str:
        return agent.system_prompt + "\n\n" + PROTOCOL + self._registry.catalog(agent.tools)

    @staticmethod
    def _prompt(task: str, history: List[dict]) -> str:
        lines = [f"TASK: {task}"]
        for i, step in enumerate(history):
            recent = i >= len(history) - KEEP_FULL_STEPS
            lines.append(f"STEP {step['n']}: {step['call']}")
            lines.append(f"OBSERVATION: {step['obs'] if recent else '(older output omitted)'}")
        lines.append("Your next reply (one JSON object):")
        return "\n".join(lines)

    # ----- one tool call -----

    async def _call_tool(self, spec, ctx: ToolContext, args: dict) -> Any:
        with agent_context(ctx.agent_id):
            if inspect.iscoroutinefunction(spec.func):
                coro = spec.func(ctx, **args)
            else:
                coro = asyncio.to_thread(spec.func, ctx, **args)  # copies the context into the thread
            return await asyncio.wait_for(coro, timeout=TOOL_TIMEOUT_SECONDS)

    # ----- the loop -----

    async def run(
        self,
        agent_id: str,
        task: str,
        *,
        channel_id: Optional[str] = None,
        work_order_id: Optional[str] = None,
        stage_key: Optional[str] = None,
        brief_id: Optional[str] = None,
        contains_rights_gated: bool = False,
        max_steps: Optional[int] = None,
        max_tokens: Optional[int] = None,
        reply_to: Optional[str] = None,
        escalate_reason: Optional[str] = None,
        memory_thread_id: Optional[str] = None,
        memory_project_id: Optional[str] = None,
    ) -> RunResult:
        agent = self._agents.get(agent_id)
        if agent is None:
            raise ValueError(f"unknown agent {agent_id!r}")
        cap = max(1, int(max_steps if max_steps is not None else self._default_max_steps))
        ctx = ToolContext(agent_id, channel_id or "unassigned", work_order_id, stage_key)
        system = self._system(agent)
        if memory_thread_id or memory_project_id:
            from .memory_tools import build_agent_memory_preamble  # noqa: PLC0415

            preamble = build_agent_memory_preamble(
                thread_id=memory_thread_id,
                project_id=memory_project_id,
            )
            if preamble:
                task = f"{preamble}\n\n{task}"
        history: List[dict] = []
        out = RunResult(status="step_cap")
        gated = contains_rights_gated
        invalid_streak = 0
        started = time.monotonic()

        for n in range(1, cap + 1):
            req = BrainRequest(
                agent_id=agent_id, prompt=self._prompt(task, history), system=system, output_schema=ACTION_SCHEMA,
                brief_id=brief_id, channel_id=channel_id, temperature=0.0,
                contains_rights_gated=gated, max_tokens=max_tokens,
            )
            step = StepRecord(n=n, action="invalid")
            observation: Optional[str] = None
            call_text = ""
            try:
                brain = await self._router.complete(req, escalate_reason=escalate_reason) if escalate_reason \
                    else await self._router.complete(req)
            except BrainError as exc:
                text = str(exc) or type(exc).__name__
                tried = [r for r in getattr(exc, "reasons", []) if not r.endswith((": cloud_not_allowed", ": rights_gated"))]
                not_json = isinstance(exc, AllBrainsFailed) and bool(tried) and all("not a JSON object" in r for r in tried)
                if not_json:  # every target answered, none with JSON: the model's fault; costs a step
                    step.note = "reply was not a JSON object"
                    observation = "ERROR: your reply was not a single JSON object. Reply with exactly one JSON object."
                    call_text = "(invalid reply)"
                else:
                    out.status, out.error = "error", text[:200]
                    out.steps.append(step)
                    break
            else:
                step.tokens_in, step.tokens_out, step.latency_ms = brain.tokens_in, brain.tokens_out, brain.latency_ms
                out.tokens_in += brain.tokens_in
                out.tokens_out += brain.tokens_out
                data = brain.data
                action = data.get("action") if isinstance(data, dict) else None
                if action == "final" and "result" in data:
                    step.action = "final"
                    out.status, out.result = "final", data["result"]
                    out.steps.append(step)
                    break
                if action == "tool":
                    name = data.get("name")
                    spec = self._registry.get(name) if isinstance(name, str) else None
                    args = data.get("args", {})
                    step.tool = name if isinstance(name, str) and spec is not None else None
                    if spec is None or name not in agent.tools:
                        step.note = "tool not available to this agent"
                        observation = f"ERROR: tool {str(name)[:40]!r} is not available. Your tools: {', '.join(agent.tools)}."
                    else:
                        try:
                            validate_args(spec.params, args)
                        except ToolArgError as exc:
                            step.note = "arguments refused"
                            observation = f"ERROR: bad arguments for {name}: {exc}"
                        else:
                            step.action = "tool"
                            call_text = f"tool {name} args {cap_result(args, 300)}"
                            if spec.rights_gated_output:
                                gated = True  # before the call: even this tool's error text must not reach a cloud brain
                            try:
                                result = await self._call_tool(spec, ctx, args)
                                observation = cap_result(result, spec.max_result_chars)
                            except asyncio.CancelledError:
                                raise
                            except asyncio.TimeoutError:
                                step.ok, step.note = False, "tool timed out"
                                observation = f"ToolError: {name} timed out"
                            except Exception as exc:  # noqa: BLE001 - the model sees a sanitised line
                                detail = type(exc).__name__
                                if isinstance(exc, _SAFE_MESSAGE_ERRORS) or "Approval" in detail or "Cannot" in detail:
                                    detail += f": {str(exc)[:200]}"
                                step.ok, step.note = False, detail
                                observation = f"ToolError: {detail}"
                else:
                    step.note = "unknown or incomplete action"
                    observation = 'ERROR: "action" must be "tool" (with name and args) or "final" (with result).'
                if not call_text:
                    call_text = "(invalid action)"

            out.steps.append(step)
            if step.action == "invalid":
                invalid_streak += 1
                if invalid_streak >= MAX_INVALID_IN_A_ROW:
                    out.status = "invalid_action"
                    break
            else:
                invalid_streak = 0
            history.append({"n": n, "call": call_text, "obs": observation or ""})
        else:
            out.status = "step_cap"

        out.latency_ms = int((time.monotonic() - started) * 1000)
        log.info("run agent=%s status=%s steps=%d tokens=%d/%d", agent_id, out.status, len(out.steps),
                 out.tokens_in, out.tokens_out)
        if out.status == "final" and reply_to and self._bus is not None and work_order_id:
            try:
                await asyncio.to_thread(
                    self._bus.send, kind="result", sender=agent_id, recipient=reply_to, channel_id=ctx.channel_id,
                    work_order_id=work_order_id, stage_key=stage_key, subject="result",
                    body={"result": cap_result(out.result, 3000)},
                )
            except Exception as exc:  # noqa: BLE001 - a failed notification must not lose the finished run
                log.error("result message failed (%s)", type(exc).__name__)
        return out
