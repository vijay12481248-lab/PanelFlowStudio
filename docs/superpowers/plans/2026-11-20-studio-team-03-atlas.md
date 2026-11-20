# Studio Team Plan C: Atlas v1 (lean)

Spec: `docs/superpowers/specs/2026-11-20-studio-team-agents-design.md` section 5.2 (approved, no brainstorming round). Branch `studio-team`.
Goal: a machine-readable catalog of PanelFlow capabilities that agents RETRIEVE FROM (`ask(question, role)` returns a few small entries) instead of carrying the manual in prompts.

## Global constraints
- Pure Python, no new dependency, no embeddings, no network, no LLM call. BM25 over entry text.
- Entries are GENERATED from real sources (`engine/comfyui/workflow_registry.json`, the MCP tool registry, allow-listed API routers via `ast`, allow-listed `docs/*.md` and `.claude/skills/*/SKILL.md`) plus hand-written decision guides (`engine/studio_team/atlas/guides/*.md`, versioned).
- Every entry has `source` (repo-relative path[:line]). Hand-written claims carry `[src: path | needle]`; the build REFUSES a guide whose needle is not found verbatim in its file. No invented measurements: unknown = "not measured".
- Licence facts follow AGENTS.md: HiDream text encoders and Z-Image are UNCHECKED for monetised use; the Atlas never says cleared.
- Built Atlas lives under `<app data>/atlas/atlas.json` (never in the repo). Read-only API, keys never involved.
- Stage only own files; commit per task with the trailer; never push/merge/stash/checkout/reset.
- Tests: `tests/unit/studio_team/test_atlas_*.py` (unique basenames); the 299 existing tests must stay green.

## File structure (`engine/studio_team/atlas/`)
- `models.py` - `AtlasEntry` (id, kind, title, summary, text, tags, roles, owner, source, calls, cost, licence, verified), `AtlasBuildError`.
- `sources.py` - allow-lists: `DOC_SOURCES` (path -> roles, tags), `ROUTER_SOURCES`, `ROLE_BY_DOMAIN`, `WORKFLOW_NOTES` (id -> role, when, licence, source, needle).
- `generate.py` - `workflow_entries(root)`, `tool_entries()`, `route_entries(root)`, `doc_entries(root)`, `guide_entries(root)`.
- `index.py` - `tokenize(text)`, `Bm25Index(entries)`, `search(index, question, role, k)`.
- `drift.py` - `manifest(root, entries)`, `check(root, saved_manifest) -> DriftReport`.
- `service.py` - `build(root, out_dir)`, `load(out_dir)`, `ask(question, role, k, out_dir)`, `status(out_dir)`.
- `guides/*.md` - five decision guides.
- Also: `tools/studio_team/atlas.py` (CLI build/ask/check), 2 routes in `engine/api/routers/team.py`, `engine/mcp/tools/team_tools.py` (`panelflow_team_ask_atlas`), docs section, handoff update.

## Tasks
1. **Models, sources, workflow + tool + route generators.** Tests: `test_atlas_generate.py::test_workflow_entries_cover_every_registry_row`, `::test_retired_workflow_is_marked_retired`, `::test_tool_entries_cover_every_mcp_tool_with_api_path`, `::test_route_entries_have_source_line`, `::test_workflow_note_needles_exist` (each `WORKFLOW_NOTES` needle is in its source file).
2. **Doc/skill chunker + guide loader.** `doc_entries` chunks by `##`/`###` heading keeping verbatim text and `path:line`; `guide_entries` parses front matter (`id,title,roles,tags,verified`) and verifies every `[src: path | needle]`. Tests: `test_atlas_docs.py::test_chunks_keep_verbatim_numbers_and_line`, `::test_guide_with_missing_needle_fails_build`, `::test_real_guides_all_needles_resolve`.
3. **BM25 retrieval.** `Bm25Index`, `search(...)` with role boost (owner/roles x1.6), guide boost x1.3, `k` default 4, snippet cap 600 chars. Tests: `test_atlas_index.py::test_exact_term_ranks_first`, `::test_role_boost_prefers_owner`, `::test_unknown_question_returns_nothing`, `::test_answer_is_small`.
4. **Service + drift.** `build` writes `atlas.json` (entries + manifest: registry sha256, workflow ids, tool names + description hash, route keys, source file hashes, git HEAD); `check` reports added/removed workflows, tools, routes, changed or missing source files, moved HEAD; a copy of the registry with a row removed is detected. Tests: `test_atlas_service.py::test_build_then_ask_roundtrip`, `::test_check_clean_after_build`, `::test_check_detects_registry_drift_on_a_copy`, `::test_check_detects_edited_doc`, `::test_status_without_build`.
5. **CLI, API, MCP tool.** `GET /api/team/atlas/ask?q=&role=&k=`, `GET /api/team/atlas/status`, tool `panelflow_team_ask_atlas(question, role?)` (domain `team`; calls the API through `bridge`; not added to the `creative`/`chronoflow` profiles). Tests: `test_atlas_api.py::test_ask_returns_entries_and_no_secrets`, `::test_unknown_role_is_422`, `::test_status_reports_missing_build`, `test_atlas_mcp.py::test_tool_registered_and_calls_endpoint`, `test_atlas_cli.py::test_cli_build_ask_check_exit_codes`.
6. **Real-data verification, docs, handoff.** Build from the real sources, entries per role, the five real questions, a deliberate-drift demonstration on a copy; `docs/STUDIO_TEAM.md` Atlas section; HANDOFF update (state, not verified, carry-overs for Plan D). Then ONE sonnet reviewer over the whole range, one fix wave.

## Review focus
Path traversal / file reads outside the repo in the generators; every claim traceable; `ask` output size; drift check false alarms (CRLF, line numbers); API stays read-only and key-free; no regressions in the MCP profile tests.
