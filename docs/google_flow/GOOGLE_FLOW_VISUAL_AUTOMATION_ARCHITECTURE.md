# Google Flow Visual Automation Architecture

## Core Design Principle
Browser automation must survive Google Flow UI redesigns without brittle macros or hardcoded screen coordinates.

## Grounding Hierarchy
1. **Accessibility & semantic roles** (`role`, `aria-label`, `placeholder`, `data-testid`) — `page_inspector.ts`
2. **Scoped DOM structure** (`getComposerContainer()` + exclusion regex) — `google_flow_adapter.ts`
3. **Visible text & layout geometry** (bottom-center prompt scoring, rightmost submit icon)
4. **Screenshot visual inspection** (`chrome.tabs.captureVisibleTab` → PNG stored in `flow_snapshots/`)
5. **Coordinate fallback** — last resort only, never primary

## Existing Reused Components
- **Chrome Extension MV3** (`apps/browser-extension/`): Primary controlled interaction layer.
- **Native Messaging Host** (`engine/browser_bridge/native_host.py`): Framed stdio pipe with `SET_PROFILE_ID`.
- **FastAPI Router** (`engine/api/routers/browser_bridge.py`): Profile-filtered command queue, `channel_to_profile` auto-learning, Flow round-robin, per-profile cooldowns.
- **Selector Store** (`engine/browser_bridge/selector_store.py`): Persistent per-provider CSS overrides.
- **Knowledge Base** (`engine/browser_bridge/flow_knowledge.py`): Versioned recipes, observations, UI fingerprints, drift history, secret-free account capability matrix.
- **MCP Tools** (`engine/mcp/tools/browser_bridge_tools.py`): Agent-accessible interface (`panelflow_browser_bridge_inspect_page`, `panelflow_flow_knowledge_search`, `panelflow_flow_record_observation`, `panelflow_flow_account_matrix`).

## New Adaptive Loop
```text
Precondition: INSPECT_PAGE_STATE -> pageState, authState, rateLimitDetected, captchaDetected, fingerprint
     │
     ├── Drift vs previous snapshot? -> Log ui_change_history -> Pause risky actions -> Rediscover controls
     ├── Auth/CAPTCHA? -> STOP -> Request human intervention
     ├── Rate limit? -> Per-profile cooldown -> Skip profile / STOP
     │
Action: Execute scoped DOM action (recipe vN)
     │
Postcondition: Re-check DOM/media state & capture evidence -> Update recipe or trigger recovery
```
