# Studio Team - plan roadmap

Spec: `docs/superpowers/specs/2026-11-20-studio-team-agents-design.md` (approved 2026-11-20).

The spec is one system delivered in layers, and each layer produces working, testable software on its own. So the work is split into
plans that run in order. The first two are written in full now. Later plans are written when their turn comes, because their exact
interfaces depend on code the earlier plans create (writing them now would be guessing).

| Plan | Delivers | Depends on | State |
|---|---|---|---|
| A. Inspector landing (`2026-11-20-studio-team-01-inspector-landing.md`) | The picture check is trustworthy: audit fixes verified and committed, inpainted pictures never auto-approved | nothing | written |
| B. Brain foundation (`2026-11-20-studio-team-02-brain-foundation.md`) | Per-agent brain profiles, providers and keys (DPAPI-protected), token ledger, router with explicit fallback and escalation, backends (Ollama, OpenAI-compatible gateway, `agy`, Antigravity SDK), settings API | nothing (A is independent) | written |
| C. Atlas v1 | Generated capability catalog + decision guides + `atlas.ask(question, role)` retrieval + drift check | B (ledger, router) | done (Plan C, 2026-11-20) |
| D. Collaboration core | Message bus, work orders as JobManager jobs, tool-loop runtime, agent registry, escalation ladder, approval store | B, C | done (Plan D, 2026-11-20; plan file `2026-11-20-studio-team-04-collaboration-core.md`) |
| E. Gates | Loudness/true-peak QA, sync + caption accuracy, sampled-frame final watch, YouTube policy checklist (fetched and cited), gate aggregator | A | done (Plan E, 2026-11-20; plan `2026-11-20-studio-team-05-gates.md`; not verified + Plan F carry-overs in the HANDOFF) |
| F. Shorts crew | `tools/reels/make_reel.py` split into callable stages; Producer, Director, Image Artist, Animator, Voice & Audio, Editor, Quality Reviewer agents wired to them | B, C, D, E | done (Plan F, 2026-11-21; plan `2026-11-20-studio-team-06-shorts-crew.md`; not verified + carry-overs in the HANDOFF) |
| G. Manager surface + first real Short | MCP `manager` profile (about 8 tools), Team screen (Inbox, Briefs, Agents, Providers, Budget), Compliance & Publisher (private upload), token baseline; one real stickman Short through the whole crew | all above | done (Plan G, 2026-11-21; plan `2026-11-21-studio-team-07-manager-surface.md`; one real Short through the crew, see the HANDOFF) |
| P2, P3, P4 | Long-form + more channels; Engineer with tooling-enforced limits; scale and cost tuning | G | after G |

Owner items that block or shape later plans (nothing is assumed):
- Gemini API key for the SDK backend (owner will create it). Plan B verifies the SDK backend with a fake agent factory and marks the live test skipped until a key exists.
- Turning on the `agy` backend is the owner's switch after reading Google's current terms. Plan B ships it off.
- Inpaint model matched to the art style (may need an approved download) and tighter masks: left open by the 2026-11-20 inspector audit; Plan A does not solve them, it only stops inpainted pictures being auto-approved.
- HiDream text-encoder and Z-Image licences are unchecked for monetised use; Plan G's Compliance step must surface this before any upload.
