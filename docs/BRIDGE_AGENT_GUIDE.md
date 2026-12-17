# Bridge Agent Guide — Generate Images Through the Browser Bridge

**Audience:** any coding/agent (Claude, Cursor, OpenCode, MCP client, scripts) that must produce an
image using PanelFlow's Universal Browser Bridge — i.e. a **logged-in web AI portal in Chrome**
(Meta AI, ChatGPT, Gemini) driven by the browser extension, at zero API cost and zero VRAM.

> Local stills default remains Z-Image Turbo via `engine/comfyui/art.py` (AGENTS.md).
> Use this bridge when the task explicitly wants a web-portal generation (or local GPU is unavailable/busy).

---

## 1. Prerequisites (check these first, in order)

| # | Requirement | Check | If missing |
|---|---|---|---|
| 1 | PanelFlow engine running on `:8765` | `curl http://127.0.0.1:8765/api/system/health` → `{"status":"healthy", ...}` | Start it: `.venv/bin/python run_engine.py` (Windows: `.venv\Scripts\python.exe run_engine.py`) |
| 2 | Browser extension loaded in Chrome | `GET /api/browser-bridge/status` → `extension_active: true` | Load unpacked `apps/browser-extension/` at `chrome://extensions` (see `apps/browser-extension/README.md`) |
| 3 | Provider tab open **and logged in** | Same status response: `providers.<id>.isOpen == true` | `POST /open-tab` (below), then the **human** must log in if a login wall appears — agents cannot log in for the user |

No API token is needed for these localhost endpoints in the current setup.

## 2. Easiest path: the CLI script (recommended for agents)

```bash
# macOS/Linux — Windows: .venv\Scripts\python.exe
.venv/bin/python tools/bridge_generate_image.py "a red paper kite over a rainy coastal town at dusk"
.venv/bin/python tools/bridge_generate_image.py --provider chatgpt --aspect 1:1 --out ~/Pictures/kite.png "…prompt…"
```

The script preflights the bridge → opens the provider tab if needed → queues → polls to completion →
prints JSON (`command_id`, `status`, `raw_prompt`, `engineered_prompt`, `assets[]` with
`id/filename/relative_path/width/height/sha256`) and optionally downloads the first image with `--out`.
Exit codes: `3` extension inactive · `4` timeout · `5` generation failed/no asset.

**Verified live** (2026-12-17): Meta AI tab → 2048×1152 PNG imported as `browser_meta_ai_db7c050e.png`, downloaded copy inspected and matched the prompt.

## 3. Raw REST flow (when you can't run the script)

Base URL: `http://127.0.0.1:8765` · Router: `engine/api/routers/browser_bridge.py`

```bash
# 1) Status — extension? which tabs are open? rate limits?
curl http://127.0.0.1:8765/api/browser-bridge/status

# 2) Open/focus a provider tab (ids: meta_ai, chatgpt, gemini, claude, google_flow)
curl -X POST http://127.0.0.1:8765/api/browser-bridge/open-tab \
  -H 'Content-Type: application/json' -d '{"provider_id":"meta_ai"}'

# 3) Queue an image generation
curl -X POST http://127.0.0.1:8765/api/browser-bridge/execute-automated \
  -H 'Content-Type: application/json' \
  -d '{"provider_id":"meta_ai","prompt":"<your prompt>","modality":"image","aspect_ratio":"16:9","outputs_count":1}'
# → {"success":true,"command_id":"<uuid>","status":"QUEUED","message":"…"}

# 4) Poll until terminal (every ~3 s; engine marks commands stale after 300 s)
curl http://127.0.0.1:8765/api/browser-bridge/command-status/<command_id>
# command.status: QUEUED → DISPATCHED/RUNNING → COMPLETED | FAILED | CANCELLED
# command.steps[]: human-readable live log · command.error / .rate_limited / .retry_after_seconds on failure
# command.imported_assets[]: [{id, filename, relative_path, width, height, sha256, provenance{provider,prompt,source_url}}]

# 5) Retrieve the image file
curl http://127.0.0.1:8765/api/browser-bridge/assets/<asset_id>/file -o out.png
# …or browse recent results: GET /api/browser-bridge/recent-assets?limit=30
```

Notes agents must know:

- **`provider_id: "auto"` maps image→`gemini`, video→`google_flow`** — prefer naming the provider whose tab is actually open (check step 1).
- **Prompt engineering happens engine-side for Meta AI** (`MetaAIPromptEngineer`): your raw prompt is stored as `rawPrompt`; the expanded text actually sent is `engineeredPrompt` (framing/lighting/style/aspect appended). Quote the engineered prompt in reports, not just yours.
- **One generation at a time per provider tab.** Wait for `COMPLETED`/`FAILED` before queueing the next command for the same tab; parallel commands to one tab race the DOM.
- Aspect ratios are provider-limited (Meta AI: `1:1, 16:9, 9:16`; ChatGPT/Gemini image: `1:1, 16:9`). `outputs_count`: 1–4.
- `style_preset` defaults to `manga_cinematic`. Set it only if you intentionally want a different house style.
- The downloaded bytes match the asset's real format (PNG or WebP) regardless of the `--out` filename you choose — pick the extension to match `filename`.

## 4. MCP path (PanelFlow MCP server, `scripts/run_mcp_server.py`)

Available bridge tools: `panelflow_browser_bridge_status`, `panelflow_browser_bridge_connect`,
`panelflow_browser_bridge_list_providers`, `panelflow_browser_bridge_provider_status`,
`panelflow_browser_bridge_open_provider`, `panelflow_browser_bridge_prepare_prompt` (stage-prompt),
`panelflow_browser_bridge_job_status`, `panelflow_browser_bridge_import_image`.

There is **no MCP execute/generate tool** — for automated generation, use the REST flow above
(or the CLI script) after checking/opening the provider via MCP.

## 5. Rules for agents using the bridge

1. **Verify before claiming success** (AGENTS.md): open/read the downloaded image and confirm it matches the requested subject. Report the file path, size, provider, and both raw + engineered prompts.
2. **Generic prompts only** — describe the scene you were asked for; do not hard-code one-off hacks. The engine's prompt engineer adds framing/style.
3. **Never log in for the user**, solve CAPTCHAs, or bypass login/rate-limit walls. If `authState` is not usable or the tab shows a login page, stop and tell the user what to click.
4. **Respect rate limits**: on `FAILED` with `rate_limited`/`retry_after_seconds`, wait that long (or switch provider with user approval) — do not hammer retry.
5. **Rights**: this generates *new* images from your prompt in portals the user is logged into. It is not a scraper — do not use it to harvest third-party copyrighted galleries or bypass any paywall/rights gate.
6. **Provenance**: keep the asset `id`, `sha256`, `source_url`, and provider with the image wherever you file it; they are the audit trail (already stored in `provenance`).

## 6. Troubleshooting

| Symptom | Likely cause → fix |
|---|---|
| `extension_active: false` | Extension not loaded, or Chrome closed, or engine restarted after extension load. Reload extension in `chrome://extensions`, reopen portal tab, re-check status. |
| Command stuck `QUEUED` | Extension didn't claim it (tab closed / service worker asleep). Open the provider tab, click the extension popup *Refresh*, re-check. Cancel via `POST /cancel-command/{id}` if hung. |
| `FAILED` … `COMMAND_STALE_TIMEOUT` (300 s) | Generation never reported back — site may require login/manual action, or a selector drifted. Check `command.steps[]`, then `POST /test-selectors` / `GET /selectors`; selectors are editable per provider. |
| `FAILED` with `http_status: 429` | Portal rate limit. Wait `retry_after_seconds`, reduce `outputs_count`, or ask user to switch provider. |
| Tab open but nothing types | Login wall or consent dialog on the portal page. Human must interact once in that tab; agents must not log in. |
| Wrong aspect/format downloaded | Provider ignored the ratio or bytes are WebP/PNG per `filename`. Re-check `assets[].filename` and rename accordingly. |
| `native_host_registered: false` in status | Harmless — the extension also works over HTTP polling fallback to `:8765`. Run `scripts/register_native_host.py` once per machine to register the native host properly. |

## References

- Architecture & full endpoint list: `docs/UNIVERSAL_WEB_AI_BRIDGE.md`
- Extension setup/build: `apps/browser-extension/README.md`
- Router source (ground truth): `engine/api/routers/browser_bridge.py`
- One-command generator: `tools/bridge_generate_image.py`
