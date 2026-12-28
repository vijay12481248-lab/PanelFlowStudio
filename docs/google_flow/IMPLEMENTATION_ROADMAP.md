# Implementation Roadmap

## Completed (Verified in Code / Tests / Live Engine)
- [x] **Multi-profile auto-identification:** Auto-generated `prof_<8hex>` stored per Chrome profile (`service_worker.ts`, `popup.ts/html`). Live verified: `prof_1c7b2b3b`, `prof_65f22e7d`.
- [x] **Auto `channel_id → profile_id` learning:** Live verified `UCUdv7ZYGiJNgDTNS-tOa_pg → prof_65f22e7d`.
- [x] **Two-level YouTube routing:** Profile-filtered queue (`browser_bridge.py` + `native_host.py`) + Brand Account menu fallback (`youtube_uploader.ts`) + style registry (`data/youtube_channels.json`).
- [x] **Per-profile Flow round-robin & rate-limit cooldown isolation.**
- [x] **Adaptive `INSPECT_PAGE_STATE` engine:** `page_inspector.ts` DOM/a11y snapshot + deterministic UI fingerprint + PNG screenshot capture + drift detection.
- [x] **Persistent Google Flow Knowledge Base:** `flow_knowledge.py` + `/api/browser-bridge/knowledge/*` + 4 MCP tools.
- [x] **Shorts skill, 3-Short demo plan & QA-checked FFmpeg assembler** (`assemble_flow_short.py`, smoke-tested on FFmpeg 8).
- [x] **All 15 engineering deliverables** under `docs/google_flow/`.

## Next (Live Execution Milestones — After User Reloads Extension & Opens Flow)
1. Reload updated extension in `prof_1c7b2b3b`, `prof_65f22e7d`, and 3rd Jio Pro Chrome profile.
2. Open `https://flow.google.com/` in each profile and run `POST /api/browser-bridge/inspect-page` to capture live screenshots, verify exact model/credit labels, and populate `GOOGLE_ACCOUNT_CAPABILITY_MATRIX.md`.
3. Map real `channel_id`/`channel_handle` entries in `data/youtube_channels.json`.
4. Run live Suites C, D, E (controlled image gen, image edit, 9:16 video clip) and log evidence + screenshots into `GOOGLE_FLOW_TEST_REPORT.md`.
5. Run Suite I: generate, assemble, QA, and upload 3 demo Shorts as **`private`** drafts for human review.
6. Optional Phase 2 hardening: add `Frames/Ingredients` file-attachment automation inside `google_flow_adapter.ts`, persist `channel_to_profile` & `profile_registry` across engine restarts, and integrate retention analytics loop.
