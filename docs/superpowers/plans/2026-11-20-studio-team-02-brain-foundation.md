# Studio Team Brain Foundation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give every Studio Team agent a configurable brain: per-agent profiles, provider and key management, a token/cost ledger, and a router that calls Ollama, any OpenAI-compatible endpoint, `agy` or the Antigravity SDK with explicit fallback and escalation.

**Architecture:** New package `engine/studio_team/`. A `BrainRouter` reads an agent's `BrainProfile`, tries its listed targets in order through small backends, and records every call in a `Ledger` (SQLite, main DB). Providers and profiles live in JSON under the app-data config dir; API keys are encrypted with Windows DPAPI in a `SecretStore`. Settings are exposed at `/api/team/*`. Nothing here runs agents or tools yet (Plan D does).

**Tech Stack:** Python 3.14, pydantic v2, SQLAlchemy (existing `Base`), httpx 0.28, FastAPI, pytest; `google.antigravity` 0.1.24 (alpha); `agy` 1.5.10 CLI.

**Spec:** `docs/superpowers/specs/2026-11-20-studio-team-agents-design.md` (sections 5.1, 5.5, 6, 12.7, 13).

## Global Constraints

- Python: `.venv\Scripts\python.exe`. Tests: `.venv\Scripts\python.exe -m pytest tests/unit/studio_team -p no:cacheprovider`. `tests/conftest.py` already isolates app-data and DB.
- Never fall back silently to cloud or mock: a fallback happens only to a target listed in the agent's own profile, and is recorded (`fallback_from`).
- Cloud brains are off by default (`allow_cloud=False`); rights-gated third-party material never goes to a cloud brain; cloud calls store sizes and hashes in the ledger, not prompt text.
- Keys never in git, logs, API responses or ledger rows.
- `agy` backend ships disabled (`agy_enabled=false`); the owner turns it on after reading Google's terms; use the unmodified `agy` binary, never read or copy its login tokens.
- One engine (:8765) and one MCP server: add a router to the existing app, no new server.
- Local-first: default profiles point at Ollama `qwen3.5:9b` on `127.0.0.1:11434`.
- Commit per milestone; do not commit unrelated dirty files (see `git status`).

## Review Focus

- Ollama down, model missing, or endpoint hanging: `AllBrainsFailed` within the request timeout, never a hang or a mock answer.
- API key pasted with trailing newline/spaces, or empty: stripped; empty is refused.
- Model output wrapped in markdown fences or `<think>...</think>` when a JSON schema was requested: parsed, not failed.
- 20 concurrent calls recording to the ledger (SQLite) lose no rows and raise no lock errors.
- Corrupt `providers.json` / `profiles.json`: fail loudly naming the file; do not silently reset to defaults.
- Prompt with quotes, newlines and non-ASCII characters through `agy` is passed as one argv element (no shell); a prompt over 20,000 characters is refused, not truncated.

## File Structure

```
engine/studio_team/
  __init__.py
  schemas.py        enums + pydantic models (Tier, Backend, BrainTarget, BrainProfile, BrainRequest, BrainResult, errors)
  json_extract.py   extract_json(text) -> dict | None  (fences, <think> blocks)
  secret_store.py   SecretStore (DPAPI)
  stores.py         ProviderStore, ProfileStore, TeamSettings (JSON under app_data_dir/config)
  defaults.py       the nine role ids + default profiles
  db.py             StudioLedgerRecord table + ensure_tables()
  ledger.py         Ledger
  router.py         BrainRouter
  backends/
    __init__.py
    base.py         BrainBackend protocol
    openai_compat.py  OllamaBackend-as-config + gateway providers
    agy.py          AgyBackend
    sdk.py          SdkBackend
engine/api/routers/team.py      /api/team/* settings API
tools/studio_team/brain_smoke.py  real-call smoke script
docs/STUDIO_TEAM.md
tests/unit/studio_team/         one test file per module
```

---

### Task 1: Schemas, tiers and JSON extraction

**Files:**
- Create: `engine/studio_team/__init__.py`, `engine/studio_team/schemas.py`, `engine/studio_team/json_extract.py`
- Test: `tests/unit/studio_team/test_schemas.py`

**Interfaces:**
- Produces (all in `schemas.py`):
  - `class Tier(IntEnum): T0=0; T1=1; T2=2; T3=3`
  - `class Backend(str, Enum): SDK="sdk"; AGY="agy"; GATEWAY="gateway"; OLLAMA="ollama"`
  - `class BrainTarget(BaseModel): backend: Backend; model: str; provider_id: str | None = None; effort: str | None = None` (gateway targets require `provider_id`)
  - `class BrainProfile(BaseModel): agent_id: str; tier: Tier; targets: list[BrainTarget]; escalation: list[BrainTarget] = []; allow_cloud: bool = False; max_tokens: int = 2048; budget_usd: Decimal | None = None`
  - `class BrainRequest(BaseModel): agent_id: str; prompt: str; system: str | None = None; output_schema: dict | None = None; brief_id: str | None = None; channel_id: str | None = None; temperature: float = 0.2; contains_rights_gated: bool = False; timeout_seconds: int = 180`
  - `class BrainResult(BaseModel): text: str; data: dict | None; backend: Backend; model: str; tokens_in: int; tokens_out: int; cost_usd: Decimal; latency_ms: int; fallback_from: str | None = None; escalated: bool = False`
  - Errors (subclass `BrainError(Exception)`): `NoBrainConfigured`, `AllBrainsFailed(reasons: list[str])`, `BudgetExceeded`, `CloudNotAllowed`, `BrainSchemaError`, `BackendDisabled`, `BrainRequestTooLarge`
  - `def target_label(t: BrainTarget) -> str` -> `"backend:model"` (used in ledger and `fallback_from`)
- Produces (`json_extract.py`): `def extract_json(text: str) -> dict | None`

- [ ] **Step 1: Write the failing tests**
  - `test_gateway_target_requires_provider_id`: `BrainTarget(backend="gateway", model="m")` raises `ValidationError`
  - `test_tiers_order`: `Tier.T3 > Tier.T1`
  - `test_target_label`: `target_label(BrainTarget(backend="ollama", model="qwen3.5:9b")) == "ollama:qwen3.5:9b"`
  - `test_extract_json_plain`, `test_extract_json_fenced` (```` ```json {"a":1} ``` ````), `test_extract_json_think_block` (`<think>..{"x":2}..</think>{"a":1}` returns `{"a":1}`), `test_extract_json_garbage_returns_none`

- [ ] **Step 2: Run to verify it fails.** Run: `.venv\Scripts\python.exe -m pytest tests/unit/studio_team/test_schemas.py -p no:cacheprovider -q` Expected: FAIL (module not found).

- [ ] **Step 3: Implement** the models and errors exactly as listed; `extract_json` strips `<think>…</think>` first, then fences, then takes the outermost balanced `{...}`.

- [ ] **Step 4: Run to verify it passes.** Same command. Expected: PASS.

- [ ] **Step 5: Commit**

```bash
git add engine/studio_team tests/unit/studio_team
git commit -m "feat(studio-team): brain schemas, tiers and JSON extraction"
```

### Task 2: SecretStore (Windows DPAPI)

**Files:**
- Create: `engine/studio_team/secret_store.py` (not `secrets.py`: that name would shadow the standard library module for scripts run from this folder)
- Test: `tests/unit/studio_team/test_secret_store.py`

**Interfaces:**
- Produces: `class SecretStore: __init__(self, path: Path)`; `set(self, ref: str, value: str) -> None` (strips value; empty after strip raises `ValueError`); `get(self, ref: str) -> str | None`; `delete(self, ref: str) -> None`; `has(self, ref: str) -> bool`; `__repr__` never contains values. Storage is one JSON file mapping ref -> base64 DPAPI blob (`CryptProtectData` via `ctypes`, current-user scope). On non-Windows, refuse with `RuntimeError("SecretStore needs Windows DPAPI")` (PanelFlow is Windows-only today).

- [ ] **Step 1: Write the failing tests**
  - `test_roundtrip`: `set("gemini","abc123\n")` then `get("gemini") == "abc123"`
  - `test_file_has_no_plaintext`: after `set("k","SECRET-VALUE-XYZ")`, `b"SECRET-VALUE-XYZ" not in path.read_bytes()`
  - `test_empty_value_refused`: `set("k","  \n")` raises `ValueError`
  - `test_delete_and_has`, `test_repr_hides_values`
  - `test_second_instance_reads_same_file` (new `SecretStore(path)` sees the key)

- [ ] **Step 2: Run to verify it fails** (module not found).

- [ ] **Step 3: Implement** with `ctypes.windll.crypt32.CryptProtectData` / `CryptUnprotectData` and `LocalFree`; write the file atomically (temp file + `os.replace`).

- [ ] **Step 4: Run to verify it passes.**

- [ ] **Step 5: Commit** `git add engine/studio_team/secret_store.py tests/unit/studio_team/test_secret_store.py` / `feat(studio-team): DPAPI secret store`

### Task 3: Provider, profile and settings stores with default roles

**Files:**
- Create: `engine/studio_team/stores.py`, `engine/studio_team/defaults.py`
- Test: `tests/unit/studio_team/test_stores.py`

**Interfaces:**
- Consumes: `schemas.BrainProfile`, `schemas.BrainTarget`, `secret_store.SecretStore`.
- Produces (`stores.py`):
  - `class ProviderEntry(BaseModel): provider_id: str; kind: Literal["openai_compatible","anthropic","gemini","openrouter"]; endpoint: str; models: list[str] = []; local: bool = False; credential_ref: str | None = None`
  - `class ProviderStore: __init__(self, path: Path, secrets: SecretStore)`; `list() -> list[ProviderEntry]`; `get(provider_id) -> ProviderEntry | None`; `put(entry: ProviderEntry, api_key: str | None = None) -> None` (stores key under `credential_ref = f"provider:{provider_id}"`); `remove(provider_id) -> None`; `api_key(provider_id) -> str | None`
  - `class ProfileStore: __init__(self, path: Path)`; `get(agent_id: str) -> BrainProfile` (default if unset); `put(profile: BrainProfile) -> None` (validates via `validate_profile`); `list() -> list[BrainProfile]`
  - `def validate_profile(profile: BrainProfile, providers: ProviderStore) -> None` raising `ValueError` when: a target is cloud (SDK, AGY, or gateway whose provider is not `local`) and `allow_cloud` is False; a gateway target names an unknown provider.
  - `def is_cloud(target: BrainTarget, providers: ProviderStore) -> bool`
  - `class TeamSettings: __init__(self, path: Path)`; `agy_enabled -> bool` (default False); `set_agy_enabled(value: bool) -> None`
- Produces (`defaults.py`): `ROLE_IDS = ("producer","director","image_artist","animator","voice_audio","editor","quality_reviewer","compliance_publisher","engineer")`; `def default_profile(agent_id: str) -> BrainProfile` giving each role Ollama `qwen3.5:9b` (tiers per spec 5.3: producer T2, director T2, image/animator/voice/editor/quality T1, compliance T2, engineer T3), `allow_cloud=False`, empty escalation.
- A corrupt JSON file raises `StoreCorrupt(path)` (define in `stores.py`, subclass of `Exception`), never resets to defaults.

- [ ] **Step 1: Write the failing tests**
  - `test_defaults_cover_all_nine_roles_and_are_local`
  - `test_profile_roundtrip_survives_new_instance`
  - `test_cloud_target_rejected_without_allow_cloud`; `test_cloud_target_accepted_with_allow_cloud`
  - `test_local_gateway_provider_is_not_cloud` (endpoint `http://127.0.0.1:1234/v1`, `local=True`)
  - `test_provider_key_never_in_json_file` (file bytes lack the key; `api_key()` returns it)
  - `test_corrupt_profiles_file_raises_store_corrupt_with_path`
  - `test_agy_disabled_by_default`

- [ ] **Step 2: Run to verify it fails.**
- [ ] **Step 3: Implement** (JSON files written atomically; paths come from callers, the API task supplies `settings.app_data_dir / "config" / ...`).
- [ ] **Step 4: Run to verify it passes.**
- [ ] **Step 5: Commit** `feat(studio-team): provider, profile and settings stores` (add the two source files and the test).

### Task 4: Ledger

**Files:**
- Create: `engine/studio_team/db.py`, `engine/studio_team/ledger.py`
- Test: `tests/unit/studio_team/test_team_ledger.py` (not `test_ledger.py`: that basename already exists in `tests/unit/narration/`)

**Interfaces:**
- Produces (`db.py`): `class StudioLedgerRecord(Base)` (table `studio_ledger`; columns: `id` autoincrement, `ts` float, `agent_id`, `brief_id`, `channel_id`, `backend`, `model`, `tier` int, `tokens_in`, `tokens_out`, `cost_usd` Numeric, `latency_ms`, `ok` bool, `error` text, `fallback_from`, `escalated` bool, `reason`, `prompt_hash`, `prompt_chars`, `cloud` bool; no prompt text column), `def ensure_tables() -> None` (calls `Base.metadata.create_all(bind=engine, tables=[StudioLedgerRecord.__table__])`; `Base` from `engine.database.models`, `engine` from `engine.database.session`).
- Produces (`ledger.py`): `class Ledger`; `record(self, *, req: BrainRequest, target: BrainTarget, tier: Tier, ok: bool, result: BrainResult | None, error: str | None, cloud: bool, reason: str | None = None) -> None` (hashes the prompt with sha256, stores length only); `spend(self, *, brief_id: str | None = None, agent_id: str | None = None) -> Decimal`; `summary(self, since: float | None = None) -> dict` with keys `calls`, `tokens_in`, `tokens_out`, `cost_usd` (string), `by_tier` (tier -> tokens), `by_backend`, `frontier_share` (T3 tokens / all tokens, 0.0 when none).

- [ ] **Step 1: Write the failing tests**
  - `test_record_stores_hash_not_prompt_text` (query raw row: no column contains the prompt; `prompt_chars == len(prompt)`)
  - `test_spend_filters_by_brief`
  - `test_summary_frontier_share` (1000 T1 tokens + 1000 T3 tokens -> `0.5`)
  - `test_concurrent_records_lose_nothing`: 20 threads each record 5 rows, final count 100, no exception

- [ ] **Step 2: Run to verify it fails.**
- [ ] **Step 3: Implement** with `SessionLocal` per call; `ensure_tables()` invoked in `Ledger.__init__`.
- [ ] **Step 4: Run to verify it passes.**
- [ ] **Step 5: Commit** `feat(studio-team): token and cost ledger`.

### Task 5: OpenAI-compatible backend (Ollama and gateway providers)

**Files:**
- Create: `engine/studio_team/backends/__init__.py`, `engine/studio_team/backends/base.py`, `engine/studio_team/backends/openai_compat.py`
- Test: `tests/unit/studio_team/test_openai_compat.py`

**Interfaces:**
- Produces (`base.py`): `class BrainBackend(Protocol): async def complete(self, target: BrainTarget, profile: BrainProfile, req: BrainRequest) -> BrainResult`
- Produces (`openai_compat.py`): `class OpenAICompatBackend: __init__(self, base_url: str, api_key: str | None = None, client: httpx.AsyncClient | None = None)`; implements `complete` against `POST {base_url}/chat/completions` (messages = optional system + user prompt; `max_tokens=profile.max_tokens`; `temperature`; when `req.output_schema` is set send `response_format={"type":"json_schema","json_schema":{"name":"out","schema":...}}` and set `BrainResult.data` via `extract_json`, raising `BrainSchemaError` if it cannot be parsed); token counts from `usage`; `cost_usd = Decimal("0")` for local endpoints; timeout = `req.timeout_seconds`; HTTP 401/403 -> `BrainError` mentioning authentication without echoing the key; 5xx/timeouts -> `BrainError`.
- Helper: `def ollama_backend() -> OpenAICompatBackend` using `http://127.0.0.1:11434/v1`.

- [ ] **Step 1: Write the failing tests** using `httpx.MockTransport`:
  - `test_plain_completion_returns_text_and_usage` (usage 12 in / 7 out)
  - `test_schema_request_sends_response_format_and_parses_data`
  - `test_fenced_and_think_wrapped_json_is_parsed`
  - `test_unparseable_json_raises_schema_error`
  - `test_auth_failure_message_does_not_contain_key`
  - `test_timeout_raises_brain_error` (transport raises `httpx.ReadTimeout`)
  - `test_connection_refused_raises_brain_error`

- [ ] **Step 2: Run to verify it fails.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run to verify it passes.**
- [ ] **Step 5: Commit** `feat(studio-team): OpenAI-compatible and Ollama backend`.

### Task 6: `agy` backend

**Files:**
- Create: `engine/studio_team/backends/agy.py`, `tests/unit/studio_team/fixtures/agy_json_sample.json`
- Test: `tests/unit/studio_team/test_agy.py`

**Interfaces:**
- Consumes: `stores.TeamSettings.agy_enabled`.
- Produces: `class AgyBackend: __init__(self, settings: TeamSettings, binary: str = "agy", runner: Callable[[list[str], int], tuple[int, str, str]] | None = None)`; `def build_args(self, target, req, schema_path: Path | None) -> list[str]` returning `[binary, "-p", req.prompt, "--output-format", "json", "--model", target.model, "--print-timeout", f"{req.timeout_seconds}s"]` plus `["--effort", target.effort]` and `["--json-schema", str(schema_path)]` when set; `async complete(...)` raises `BackendDisabled` unless `settings.agy_enabled`, raises `BrainRequestTooLarge` if `len(req.prompt) > 20000`, runs the args via `subprocess.run(args, capture_output=True, text=True, shell=False, timeout=...)` in a thread, and parses the JSON output into `BrainResult` (cost `Decimal("0")`: subscription, tokens from the output if present else 0).

- [ ] **Step 1: Discover the real output shape (one trivial call).** Only after the owner has set `agy_enabled` true: run `agy -p "Reply with exactly {\"ok\": true}" --output-format json --model gemini-3.8-flash-low` once, save stdout verbatim to `tests/unit/studio_team/fixtures/agy_json_sample.json`. If the owner has not enabled it, stop this task and say so; do not guess the format.
- [ ] **Step 2: Write the failing tests**
  - `test_disabled_by_default_raises_backend_disabled`
  - `test_build_args_passes_prompt_as_single_element` (prompt with quotes, newline, and `é`; assert it is exactly one list element and no element equals a shell string)
  - `test_build_args_includes_effort_and_schema_when_set`
  - `test_prompt_over_20000_chars_refused`
  - `test_parse_real_sample_output` (fake `runner` returns the fixture; assert `.text` and `.backend == Backend.AGY`)
  - `test_nonzero_exit_raises_brain_error_without_prompt_text`
- [ ] **Step 3: Run to verify it fails.**
- [ ] **Step 4: Implement** the parser strictly against the fixture's real fields.
- [ ] **Step 5: Run to verify it passes.**
- [ ] **Step 6: Commit** `feat(studio-team): agy backend (disabled by default)`.

### Task 7: Antigravity SDK backend

**Files:**
- Create: `engine/studio_team/backends/sdk.py`
- Test: `tests/unit/studio_team/test_sdk_backend.py`

**Interfaces:**
- Consumes: `secret_store.SecretStore` (key ref `provider:gemini`).
- Produces: `class SdkBackend: __init__(self, secrets: SecretStore, agent_factory: Callable[..., AsyncContextManager] | None = None)`; `async complete(...)` builds `google.antigravity.LocalAgentConfig(system_instructions=req.system or "", tools=[])` with the Gemini key and `target.model`, runs `await agent.chat(req.prompt)` then `await response.text()`, parses JSON when a schema was requested, `cost_usd` from a small per-model price table (unknown model -> `Decimal("0")` and the ledger row notes "cost unknown"). Raises `BrainError("no Gemini key configured")` when the secret is absent.

- [ ] **Step 1: Discover how the config takes the key and model.** Run `.venv\Scripts\python.exe -c "import inspect, google.antigravity as ag; print(inspect.signature(ag.LocalAgentConfig))"` and read the printed parameters; use the real parameter names for key and model. Record them in a comment in `sdk.py`.
- [ ] **Step 2: Write the failing tests** with a fake `agent_factory` returning an object whose `chat()` returns a response with `async text()`:
  - `test_missing_key_raises_brain_error`
  - `test_returns_text_and_marks_backend_sdk`
  - `test_schema_request_parses_json`
  - `test_live_gemini_call` marked `@pytest.mark.live` and skipped unless the secret exists (a one-word prompt)
- [ ] **Step 3: Run to verify it fails.**
- [ ] **Step 4: Implement.**
- [ ] **Step 5: Run to verify it passes** (live test skipped is acceptable; say so in the report).
- [ ] **Step 6: Commit** `feat(studio-team): Antigravity SDK backend`.

### Task 8: BrainRouter

**Files:**
- Create: `engine/studio_team/router.py`
- Test: `tests/unit/studio_team/test_team_brain_router.py` (not `test_router.py`: that basename already exists in `tests/unit/audio_library/` and `tests/unit/audio_studio/`)

**Interfaces:**
- Consumes: `ProfileStore`, `ProviderStore`, `Ledger`, `BrainBackend` implementations, `is_cloud`, `target_label`.
- Produces: `class BrainRouter: __init__(self, profiles: ProfileStore, providers: ProviderStore, ledger: Ledger, backends: dict[Backend, BrainBackend | Callable[[BrainTarget], BrainBackend]])`; `async complete(self, req: BrainRequest, *, escalate_reason: str | None = None) -> BrainResult`.
  Rules, in this order for each target (profile `targets`, or `escalation` when `escalate_reason` is given and non-empty; an empty reason with escalation raises `ValueError`):
  1. no targets -> `NoBrainConfigured(agent_id)`
  2. target is cloud and (`not profile.allow_cloud`) -> skip and record reason `cloud_not_allowed`; if `req.contains_rights_gated` and target is cloud -> skip, reason `rights_gated`
  3. `profile.budget_usd` set and `ledger.spend(brief_id=req.brief_id) >= budget_usd` -> raise `BudgetExceeded`
  4. call the backend; success -> ledger row, set `fallback_from` to the label of the previous failed target (if any) and `escalated` accordingly; failure -> ledger row `ok=False` with the error text, continue
  5. all skipped/failed -> `AllBrainsFailed(reasons)`; if every target was skipped for cloud rules raise `CloudNotAllowed`.
  Never returns a mock answer.

- [ ] **Step 1: Write the failing tests** with fake backends (a class returning a canned `BrainResult` or raising `BrainError`):
  - `test_first_target_success_no_fallback`
  - `test_failure_falls_back_to_next_listed_target_and_marks_fallback_from`
  - `test_ledger_has_a_row_per_attempt_including_failures`
  - `test_cloud_target_skipped_when_not_allowed_raises_cloud_not_allowed`
  - `test_rights_gated_request_never_reaches_cloud_even_when_allowed`
  - `test_budget_exceeded_raises_before_any_call`
  - `test_escalation_uses_escalation_targets_and_requires_reason`
  - `test_no_targets_raises_no_brain_configured`
  - `test_all_fail_lists_every_reason`
- [ ] **Step 2: Run to verify it fails.**
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run to verify it passes.**
- [ ] **Step 5: Commit** `feat(studio-team): brain router with explicit fallback and escalation`.

### Task 9: Settings API

**Files:**
- Create: `engine/api/routers/team.py`, `tests/unit/studio_team/test_team_api.py`
- Modify: `engine/api/app.py` (add the router import beside the other router imports and `app.include_router(team.router)` after `app.include_router(inspector.router)` near line 157)

**Interfaces:**
- Consumes: stores, router, ledger. A module-level `get_services()` builds them from `settings.app_data_dir / "config"` (files `studio_team_providers.json`, `studio_team_profiles.json`, `studio_team_settings.json`, `studio_team_secrets.json`) and is overridable in tests (`monkeypatch.setattr(team, "get_services", ...)`).
- Produces endpoints under prefix `/api/team`:
  - `GET /providers` -> `[{provider_id, kind, endpoint, models, local, has_key}]` (never a key)
  - `PUT /providers/{provider_id}` body `{kind, endpoint, models, local, api_key?}`; `DELETE /providers/{provider_id}`
  - `POST /providers/{provider_id}/test` -> `{ok, latency_ms, error}` via a one-word completion through `OpenAICompatBackend`
  - `GET /profiles`; `GET /profiles/{agent_id}`; `PUT /profiles/{agent_id}` (422 with the validation message on cloud-without-allow or unknown provider)
  - `GET /settings` and `PUT /settings` body `{agy_enabled: bool}`
  - `GET /ledger/summary?since=<epoch>` -> `Ledger.summary` output

- [ ] **Step 1: Write the failing tests** with `TestClient` on a `FastAPI()` that includes only `team.router`:
  - `test_provider_put_then_list_shows_has_key_but_never_the_key` (assert the key string is absent from the response body of every endpoint)
  - `test_profile_put_cloud_without_allow_returns_422`
  - `test_default_profile_returned_for_unset_agent`
  - `test_settings_agy_disabled_by_default_and_togglable`
  - `test_ledger_summary_shape` (keys listed above)
  - `test_provider_test_endpoint_reports_failure_for_unreachable_endpoint`
- [ ] **Step 2: Run to verify it fails.**
- [ ] **Step 3: Implement** the router and register it in `app.py`.
- [ ] **Step 4: Run to verify it passes**, then the existing app-level tests that build the full app: `.venv\Scripts\python.exe -m pytest tests/unit -k "app or router or api" -p no:cacheprovider -q` Expected: no new failures versus before the change.
- [ ] **Step 5: Commit** `feat(studio-team): /api/team settings API`.

### Task 10: Real-call smoke, docs and the project pointer

**Files:**
- Create: `tools/studio_team/brain_smoke.py`, `docs/STUDIO_TEAM.md`
- Modify: `AGENTS.md` (one bullet under "What exists")

**Interfaces:**
- Produces: `brain_smoke.py` prints, for each role's default profile target, the result of a one-sentence structured request (`{"ok": true}` schema) plus the ledger summary; it skips and says "not verified" for any backend that is disabled or has no key.

- [ ] **Step 1: Write the script** using the real stores and router (not mocks).
- [ ] **Step 2: Run it against real Ollama** (`ollama` serving `qwen3.5:9b`): `.venv\Scripts\python.exe tools/studio_team/brain_smoke.py`. Expected: one OK line for the `ollama:qwen3.5:9b` target, a ledger summary with `frontier_share` 0.0, and "not verified" lines for `agy` and `sdk`. Paste the real output into the report.
- [ ] **Step 3: Write `docs/STUDIO_TEAM.md`** (about one page): what the brain layer is, how to add a provider and key, how fallback and escalation work, what is stored where, what is not verified yet.
- [ ] **Step 4: Add the `AGENTS.md` bullet** pointing at `docs/STUDIO_TEAM.md` and the spec.
- [ ] **Step 5: Run the whole new suite**: `.venv\Scripts\python.exe -m pytest tests/unit/studio_team -p no:cacheprovider -q` Expected: all pass (live SDK test skipped).
- [ ] **Step 6: Commit**

```bash
git add tools/studio_team docs/STUDIO_TEAM.md AGENTS.md
git commit -m "docs(studio-team): brain layer guide, smoke script and project pointer"
```
