# Unified Chat, 3-Tier Synced Memory, & Git-Portable Context Architecture

- **Date:** 2026-11-25
- **Status:** Approved for Phase 1 Implementation
- **Owner:** Vijay Sekar / PanelFlow Studio

## 1. Problem Statement

Currently, prompting free-tier web providers (ChatGPT, Claude, Gemini, Meta AI) via separate browser tabs traps conversation state inside each tab's DOM:
1. Hitting a free-tier rate limit ("You've reached your limit / start a new chat") breaks continuity mid-task.
2. Switching providers for a second or third opinion requires manually copy-pasting long context across tabs.
3. Hardware loss or moving to another laptop loses browser tab state and local runtime SQLite DBs (`%LOCALAPPDATA%\PanelFlow Studio` is outside Git, and `.gitignore` excludes `*.db` / `*.sqlite*`).
4. `AgentRuntime` (`engine/studio_team/runtime.py`) currently keeps no persistent memory across separate runs beyond explicit `MessageBus` messages and `StudioStageRecord` rows.

## 2. Core Design Principle

**PanelFlow Studio is the Single Source of Truth (the Brain). Browser provider tabs are stateless, replaceable compute workers.**

All prompts, responses, locked architecture decisions, and cross-provider critiques live in PanelFlow's SQLite database and portable plaintext sync directory. Browser tabs only execute individual turns and can be reset, swapped, or failed over without losing context.

## 3. Architecture Overview

```text
  Unified Chat UI (Studio / Desktop) ──┐
                                       ├──▶ engine/memory/ (Shared Memory & Capsule Service)
  AgentRuntime & ToolRegistry ─────────┘         │
        │                                        ├──▶ SQLite WAL + FTS5 (Runtime DB)
        ▼                                        └──▶ .panelflow/memory/ (Git-Portable Plaintext)
  BrainRouter / ChatOrchestrator
        │
        ├──▶ Web AI Bridge (/api/browser-bridge/* + SSE) ──▶ Chrome Extension (MV3) ──▶ ChatGPT / Claude / Gemini / Meta AI
        └──▶ Local Ollama (qwen3.5:9b, VRAM-gated via SystemResourceManager)
```

## 4. Three-Tier Synced Memory Model

1. **Tier 1 — Canonical Conversation Log (`chat_threads`, `chat_turns`):**
   - Sequential (`seq`), unified multi-provider timeline per thread (`provider_id`, `model_label`, `status`, `latency_ms`, `content`, `pin_kind`).
   - Switching from ChatGPT to Claude appends directly to the same canonical thread rather than forking an isolated silo.
2. **Tier 2 — Working Memory Capsule (`chat_capsules`, `memory_project_decisions`):**
   - Inspired by Letta (MemGPT) Core Memory Blocks, each active thread maintains a compact, structured **Handoff Capsule** (`<= 1,500–2,500 tokens`):
     - `objective`: current task/goal
     - `summary_md`: distilled rolling context
     - `decisions_json`: locked project/thread decisions
     - `constraints_json`: rejected approaches & hard rules
     - `open_questions_json`: unresolved items
   - **Zero-VRAM maintenance:** updated deterministically from UI pins and optional piggybacked `<pf_state_delta>` blocks emitted by frontier models; `qwen3.5:9b` distillation runs only when `SystemResourceManager` reports idle GPU.
3. **Tier 3 — Archival Cross-Thread Recall (`chat_turns_fts` via SQLite `FTS5`):**
   - Full-text BM25 search across all past turns and projects in-process (~5 ms latency, zero Docker/Qdrant overhead).
   - Phase 4 can optionally layer `sqlite-vec` alongside `chat_turns_fts` for hybrid RRF semantic retrieval.

## 5. Rate-Limit Detection, Delta Sync, & Cross-Provider Failover

### 5.1 Provider Session Cursors (`chat_provider_cursors`)
Tracks `(thread_id, provider_id) -> (tab_url, last_synced_seq, cooldown_until, last_error)`:
- **In-Thread Delta Sync:** If a provider tab is already on the same `tab_url` and at `last_synced_seq = 10`, sending Turn #14 compiles *only* Turns 11–13 as a lightweight delta before the user's question.
- **Cold-Start / Tab-Reset Handoff:** If a provider has never seen the thread, OR `/sync-tabs` detects its `tab_url` changed (e.g., user or automation opened a new chat), `last_synced_seq` resets to `0`. The next prompt automatically compiles the full **Handoff Capsule + top `FTS5` hits + recent turns** so the fresh session catches up immediately.

### 5.2 Rate-Limit Interception (`net_interceptor.ts` + `base_adapter.ts`)
- `apps/browser-extension/src/content/net_interceptor.ts` intercepts both `fetch` and `XMLHttpRequest` including `status >= 400` responses (`HTTP 429`, quota/usage-limit JSON/SSE payloads).
- `BaseProviderAdapter.executeTextGeneration` inspects captured network error events and DOM cooldown banners, returning `rateLimited=True`, `httpStatus`, and `retryAfterSeconds`.
- `BridgeStateManager` sets per-provider `cooldownUntil` so `ChatOrchestrator` automatically checkpoints the unsent turn, compiles a fresh Capsule, and fails over across the configured chain (`chatgpt -> claude -> gemini -> meta_ai -> ollama`) or starts a clean session when thread length caps hit.

## 6. Agent System Extensibility (`engine/studio_team/`)

`engine/memory/` is UI-agnostic so `AgentRuntime`, `BrainRouter`, and `ToolRegistry` share the same memory substrate:
- **Context Injection:** Agent runs prepend the project/thread Handoff Capsule and locked `ProjectDecisionRecord` constraints.
- **Typed Memory Tools:** Safe read/pin tools (`memory_search`, `memory_get_capsule`, `memory_record_decision`) register cleanly in `ToolRegistry` without bypassing `approvals.py` or `FORBIDDEN_PATH_RE`.
- **Failover Web Brains:** Plugging rate-limit-aware Web Bridge completions into `BrainRouter` lets autonomous multi-step loops survive web quota limits.

## 7. Git-Portable "Memory-as-Code" Sync

Runtime SQLite DBs remain in `%LOCALAPPDATA%\PanelFlow Studio\database\` (fast WAL transactions, ignored by Git). To guarantee full survival across hardware failure or fresh laptop `git clone`:
- `engine/memory/portable_sync.py` exports deterministic, merge-friendly plaintext snapshots (e.g., `.panelflow/memory/` or a user-configured private backup Git repo):
  - `project_decisions.json` — locked decisions & constraints
  - `capsules/<thread_id>.md` — readable Handoff Capsules
  - `threads/<thread_id>.jsonl` — 1-JSON-object-per-line canonical turn log
  - `manifest.json` — snapshot metadata & counts
- Secrets, OAuth tokens, `.engine_token`, and browser cookies are **never** exported.
- On a new machine (`git clone` -> install -> start engine), `import_portable_snapshot(..., only_if_empty=True)` idempotently restores SQLite tables and rebuilds `chat_turns_fts`.

## 8. Phased Implementation Plan

- **Phase 1 (Current):** `engine/memory/` SQLite models + `chat_turns_fts`, `init_db()` integration, Git-portable `export_portable_snapshot` / `import_portable_snapshot`, `net_interceptor.ts` HTTP `>= 400` + rate-limit detection, `BridgeStateManager` cooldown & tab-URL cursor reset hooks, unit tests & extension build.
- **Phase 2:** `CapsuleCompiler` (Delta vs Full Capsule + `FTS5` recall), `ChatOrchestrator` auto-failover & 2nd/3rd opinion routing, `/api/chat/*` FastAPI + SSE router.
- **Phase 3:** Unified Chat workspace in Studio UI / Desktop (provider attribution pills, `Ask 2nd Opinion`, `Broadcast Compare`, `Pin Decision`, live editable Capsule drawer, one-click Git snapshot sync).
- **Phase 4:** `AgentRuntime` + `ToolRegistry` integration (`memory_*` tools) + optional `sqlite-vec` RRF semantic search + idle-GPU `qwen3.5:9b` distillation.
