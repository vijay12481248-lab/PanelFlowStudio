# Studio Team Plan D: collaboration core (lean)

> Native execution, TDD, one review at the end. Spec: `docs/superpowers/specs/2026-11-20-studio-team-agents-design.md` sections 5.3, 5.4, 6, 7, 12, 13.
> Handoff: `2026-11-20-studio-team-HANDOFF.md`. Branch `studio-team`. No UI, no real stage handlers, no real video.

## Global constraints
- Branch `studio-team` only; never stash/checkout/reset/push/merge. The tree holds unrelated uncommitted files (art.py, watermark, ...): stage only files named
  here and read `git diff --cached --stat` before each commit. Do NOT touch `engine/comfyui/art.py`.
- Every model call goes through `BrainRouter.complete` (never a backend). `contains_rights_gated` is passed through by the runtime.
- Privacy: no prompt text, task text or tool output in log lines (ids, kinds, counts, class names only). Errors shown to a model or logged are sanitised.
- `channel_id` on every new table. Tables are created like `db.py` does (idempotent `ensure_collab_tables`).
- Tests: `tests/unit/studio_team/test_team_core_*.py` (unique basenames). Run
  `.venv\Scripts\python.exe -m pytest tests/unit/studio_team -p no:cacheprovider -q` (357 passed, 1 skipped before; none may regress).
- Commit per task, trailer `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.

## File structure (all new unless marked)
- `engine/studio_team/schemas.py` (edit): `BrainRequest.max_tokens`, `BrainStoreError(BrainError)`.
- `engine/studio_team/router.py` (edit): IO via `asyncio.to_thread`; `StoreCorrupt` / `OperationalError` -> `BrainStoreError`.
- `engine/studio_team/backends/openai_compat.py`, `backends/sdk.py` (edit): use `req.max_tokens or profile.max_tokens`.
- `engine/studio_team/collab_db.py`: tables `studio_messages`, `studio_work_orders`, `studio_stages`, `studio_approvals`.
- `engine/studio_team/bus.py`: `MessageBus`.
- `engine/studio_team/approvals.py`: `ApprovalStore`, `AgentCannotApprove`, `acting_agent` context.
- `engine/studio_team/tools.py`: `ToolSpec`, `ToolRegistry`, `validate_args`, `cap_result`, `engine_tool`, `build_default_registry`.
- `engine/studio_team/agents.py`: `AgentDef`, `AGENTS`, `get_agent`, `validate_registry`.
- `engine/studio_team/runtime.py`: `AgentRuntime`, `RunResult`.
- `engine/studio_team/workorders.py`: `StageSpec`, `Template`, `TEMPLATES` (`short_stickman`), `WorkOrderStore`, `run_work_order`, JobManager operation `STUDIO_WORK_ORDER`.
- `engine/jobs/workflow.py` (edit, one import line): so a restart rehydrates the job type.
- `engine/studio_team/ladder.py`: `EscalationLadder`.
- `tools/studio_team/runtime_smoke.py`: real Ollama run, isolated like `brain_smoke.py`.

## Task 1 - carry-overs (brain layer)
- `BrainRequest.max_tokens: Optional[int] = None` (None = profile value; gt 0, le 1_000_000). OpenAI-compat payload and SDK budget use `req.max_tokens or profile.max_tokens`.
- `BrainStoreError(BrainError)`. `BrainRouter.complete` becomes a wrapper: `_complete` does the work; the wrapper maps `StoreCorrupt`, `sqlalchemy.exc.OperationalError` to
  `BrainStoreError("brain configuration or ledger unavailable (<ClassName>)")` raised outside the except block (no chained text). `CancelledError` still passes.
- Router IO off the loop: `profiles.get`, `is_cloud`, `ledger.spend`, `ledger.record` run in `asyncio.to_thread` (cancel path records synchronously: it is one short write).
- Tests (`test_team_core_carryovers.py`): `test_request_max_tokens_overrides_profile`, `test_request_max_tokens_none_uses_profile`, `test_store_corrupt_becomes_brain_error`,
  `test_ledger_operational_error_in_spend_becomes_brain_error`, `test_router_calls_store_io_off_event_loop_thread`, `test_cancel_still_records_and_reraises`.

## Task 2 - message bus
- `MessageBus.send(*, kind, sender, recipient, channel_id, work_order_id=None, stage_key=None, subject="", body=None, in_reply_to=None) -> int`;
  kinds `task result question handoff escalation alert`; sender/recipient are a role id or `manager`/`system`; subject <= 200 chars, body JSON <= 8000 chars (else `ValueError`).
- `inbox(role, *, after_id=0, limit=50)` (addressed to that role), `thread(work_order_id, *, reader)` and `read_all(reader)`: only `producer`/`manager`/`system` may read everything (`PermissionError` otherwise).
- Log lines carry id/kind/sender/recipient only. Tests (`test_team_core_bus.py`): `test_send_and_inbox_roundtrip`, `test_unknown_role_or_kind_refused`, `test_only_producer_reads_everything`,
  `test_body_too_large_refused`, `test_messages_survive_new_store_instance`, `test_log_has_no_body_text`.

## Task 3 - approval store (security-sensitive)
- Kinds `finished_video model_download code_fix spend_over_budget public_publish made_for_kids licence_question` plus `stuck_stage` (ruling: the ladder's last rung needs a kind for "work is stuck, manager decides"; not risky); states `pending approved rejected redo`.
- `submit(*, kind, channel_id, title, payload, requested_by, work_order_id=None) -> int`: `model_download` payload must carry non-empty `file`, integer `size_bytes` > 0 and `source`.
  Risky kinds (`model_download spend_over_budget code_fix public_publish made_for_kids`) get `requires_human_prompt=True`.
- `decide(approval_id, decision, *, source, owner_statement=None, note=None)`: `source` must be exactly `desktop` or `mcp:<client>` (client `[A-Za-z0-9._-]{1,40}`, never a role id);
  refused with `AgentCannotApprove` when `acting_agent()` is set (a contextvar the runtime sets around every tool call, also across `asyncio.to_thread`); `public_publish` approve and
  `made_for_kids` approve/reject need a non-blank `owner_statement` (else `OwnerStatementRequired`); only a pending item can be decided (atomic UPDATE ... WHERE state='pending').
- Tests (`test_team_core_approvals.py`): kinds/payload validation, flags, `test_decide_requires_human_source`, `test_decide_refused_inside_agent_context`, `test_owner_statement_rules`,
  `test_double_decision_refused`, `test_decision_records_source_and_statement`.

## Task 4 - tools and agent registry
- `ToolSpec(name, description, params (JSON-schema subset), func, rights_gated_output=False, max_result_chars=3000)`; `validate_args` (types string/integer/number/boolean/array/object, `required`,
  no extra keys, length limits) without a new dependency; `cap_result` (JSON text, truncated with a marker). Sync or async callables.
- `engine_tool(name, description, params, method, path, bridge)`: calls the engine over HTTP through an injected bridge (`engine.mcp.client_bridge.bridge` in production, fake in tests).
- `build_default_registry(bus, bridge=...)`: `atlas_ask` (calls `atlas.service.ask` via `asyncio.to_thread`), `send_message` (sender is the running agent, taken from context, never from the arguments;
  `recipient` must be a role, not `manager`: only the Producer's `raise_inbox` path talks to the manager), `read_inbox`, `atlas_status` (GET `/api/team/atlas/status`).
  The registry refuses any tool whose name contains `approve`, `decide` or `reject` (`ForbiddenTool`).
- `AgentDef(role, title, job, system_prompt, tools, atlas_roles, atlas_guides, handoff_to, ask_when_stuck)`; `AGENTS` has exactly `ROLE_IDS`; `validate_registry(registry)` checks tool names exist,
  targets are roles, no approval-like tools, every prompt <= 1200 chars.
- Tests (`test_team_core_tools.py`, `test_team_core_agents.py`): schema validation cases, cap, engine tool with fake bridge, `test_send_message_sender_is_context_agent`,
  `test_send_message_cannot_address_manager`, `test_registry_rejects_approval_named_tool`, `test_all_nine_roles_defined`, `test_prompts_are_short`, `test_validate_registry_catches_unknown_tool`.

## Task 5 - AgentRuntime
- `AgentRuntime(router, registry, agents=AGENTS, bus=None, default_max_steps=8)`; `await run(agent_id, task, *, channel_id=None, work_order_id=None, stage_key=None, brief_id=None,
  contains_rights_gated=False, max_steps=None, max_tokens=None, reply_to=None) -> RunResult(status, result, steps, tokens_in, tokens_out, latency_ms)`; status `final | step_cap | invalid_action | error`.
- Protocol: model replies one JSON object, `{"action":"tool","name":..,"args":{..}}` or `{"action":"final","result":..}`. The runtime validates it, the tool name against THAT agent's allowlist,
  and args against the tool schema; a bad action costs a step and is answered with a short error observation; 2 invalid actions in a row end the run (`invalid_action`). Hard step cap.
  Tool output is size-capped before it returns to the model; tool errors go back as `ToolError: <class>: <=200 chars`. A tool marked `rights_gated_output` makes every later call rights-gated.
- Model calls only via `router.complete(BrainRequest(..., output_schema=ACTION_SCHEMA))`; router errors (`BrainError`) end the run as `error` with the class/short message. `sdk` and `agy` brains are
  single-turn completions inside this same loop (the SDK's own tool loop is NOT used: noted limit).
- Tests (`test_team_core_runtime.py`, fake router): `test_tool_then_final`, `test_disallowed_tool_refused_and_run_continues`, `test_bad_args_refused`, `test_step_cap`, `test_two_invalid_actions_stop`,
  `test_tool_output_capped`, `test_rights_gated_flag_passed_and_sticky`, `test_only_router_is_called`, `test_brain_error_ends_run`, `test_tool_runs_in_agent_context`, `test_result_message_sent_to_reply_to`,
  gate property tests in `test_team_core_gate_properties.py`: no allowlist contains an approval tool, `send_message` to `manager`/a fake approver cannot change a pending item, direct `decide` with
  agent-looking sources or inside agent context is refused, a tool that calls `decide` is refused when run by the runtime.

## Task 6 - work orders on JobManager
- `StageSpec(key, role, depends_on=(), handler="noop")`; `Template(name, rights_status, params_schema, stages)` validated (unique keys, known deps, acyclic, roles in `ROLE_IDS`).
  `TEMPLATES["short_stickman"]`: concept(director) -> narration(voice_audio), pictures(image_artist) -> animation(animator), music(voice_audio) -> assembly(editor) -> review(quality_reviewer) -> packaging(compliance_publisher).
  `parameterise(template, *, channel_id, length_s, style, budget_usd)` validates and returns a plan (Producer only fills parameters; unknown template -> `UnknownTemplate`).
- `WorkOrderStore.create(plan) -> id`, `get`, `stage_rows`, `ready_stages`, `mark_stage` (status, attempts, result/error). Stage handlers: `register_stage_handler(name, fn)`; shipped: `noop` (returns `{"fake": True}`).
- `run_work_order(work_order_id, *, handlers, ladder=None, bus=None, is_cancelled=lambda: False, progress=lambda p, m: None)`: runs ready stages in dependency order; stages already `done` are skipped
  (restart-safe); a failing stage goes to the ladder when given (else the work order becomes `failed`). Message `task`/`result`/`handoff` rows go to the bus.
- `enqueue_work_order(db, work_order_id)` creates a tracking project (`USER_OWNED`) and calls `enqueue_project_operation(JOB_TYPE="STUDIO_WORK_ORDER", ...)`; `register_operation_factory` at import;
  `engine/jobs/workflow.py` imports the module in its rehydration list.
- Tests (`test_team_core_workorders.py`): template validation (cycle, unknown role, missing dep), `test_parameterise_rejects_bad_params`, `test_noop_run_completes_all_stages_in_order`,
  `test_rerun_skips_done_stages`, `test_failed_stage_without_ladder_fails_order`, `test_factory_registered_and_rehydrates_operation`, `test_channel_id_on_every_row`.

## Task 7 - escalation ladder
- `EscalationLadder(hooks, bus, approvals)`, async `run_stage(ctx, execute) -> LadderOutcome(ok, result, rung, attempts, approval_id)`. Rungs in order: `retry_fix` (hook `fix_recipe` -> changed settings),
  `alt_recipe`, `ask_peer`, `replan`, `t3_consult` (at most ONE per stage run), `inbox` (`approvals.submit`; kind by failure category: `engine_defect`->`code_fix`, `licence`->`licence_question`, `budget`->`spend_over_budget`, anything else->`stuck_stage`).
  A hook returning `None` = rung has nothing (logged as skipped with its reason) and the ladder moves on. After a hook returns changed settings, `execute(settings)` is retried; success stops the ladder.
- Every rung writes an `escalation` message (rung, action, reason, ok) and an `engine_defect` failure also sends an `alert` to the Engineer. `make_t3_consult(router, agent_id)` builds the hook over
  `router.complete(..., escalate_reason=...)`.
- Tests (`test_team_core_ladder.py`): `test_first_rung_fix_succeeds`, `test_rungs_in_documented_order`, `test_none_hook_is_skipped_and_logged`, `test_only_one_t3_consult`, `test_ends_in_inbox_item`,
  `test_every_rung_logged_with_reason`, `test_engine_defect_alerts_engineer`, `test_t3_consult_uses_escalate_reason`.

## Task 8 - real run, docs, handoff
`tools/studio_team/runtime_smoke.py` (isolated temp app-data/db), real Ollama `qwen3.5:9b`, real `atlas_ask` (Atlas built into the temp dir), transcript with steps/tokens/latency.
`docs/STUDIO_TEAM.md` "collaboration core" section; HANDOFF and roadmap updated (state, not verified, carry-overs for E/F).

## Review focus (one opus reviewer on the whole range)
1. Approval gate: any route by which an agent (tool, message, source string, context loss across threads/tasks) could cause `decide` to succeed.
2. Runtime allowlist and schema validation bypasses (case, unicode names, nested args, huge args), and output caps.
3. Rights-gated flag reaching cloud brains; no prompt/task/tool text in logs or stored errors.
4. Durable rehydration (job type registered on restart; done stages never re-run).
5. Router changes keep the Plan B guarantees (one ledger row per attempt, cancel recorded, sanitised errors).
