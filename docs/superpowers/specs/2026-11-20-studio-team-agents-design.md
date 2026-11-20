# Studio Team: a professional agent crew for PanelFlow Studio - design

Status: awaiting owner approval (2026-11-20); builder check done, owner decisions in sections 12-13. Nothing is built yet.

## 1. Intent and why

The owner runs YouTube channels (stickman, flat and side animation today, more channels later) and wants to work as a
**manager**: give the team a brief for a channel, let a crew of agents produce the whole video inside PanelFlow Studio, then
review, approve and publish. The output is uploaded straight to monetised channels, so it must be **publishable work, not a
prototype**.

Three pressures shape the design:

1. **Quality.** The crew must work the way a senior production team at a large company would: right tool for each job, checks at
   every stage, redo what is weak, never ship what the checks reject.
2. **Token cost.** Frontier models (Claude Code, Antigravity, Opus-class) are expensive. The crew must do the bulk of the work on
   cheap or local models and call a frontier model only where it clearly earns its cost. PanelFlow must also act as a *guide* for
   outside frontier agents, so they spend few tokens operating it.
3. **Knowledge.** PanelFlow has many overlapping ways to do each job (several image models, several video models and chains, voice,
   music, SFX, watermark removal, ChronoFlow editing, inspectors). Every agent must know which one to pick, how to run it well, what
   fails and how to fix it, and who to ask.

## 2. Goals, non-goals, anti-goals

Goals
- A brief for a channel goes in; a finished, quality-checked video plus upload copy comes out, waiting in the owner's inbox.
- Each agent has an explicit brain (backend + model) the owner can change per agent, per channel if wanted.
- One shared, always-current **Atlas** of PanelFlow's capabilities that agents query instead of carrying everything in their prompts.
- Agents talk to each other directly (task, result, question, escalation) with a recorded trail; stuck work climbs a fixed ladder.
- The owner can supervise from the **desktop app** and from **Claude Code / Antigravity** over MCP, on one shared state.
- The Engineer agent can find and propose fixes to PanelFlow itself, under review.
- Measure the saving: frontier tokens per finished video, before and after.

Non-goals
- Replacing the existing pipelines (original stories, anime review, ChronoFlow, reels tools). The crew *drives* them through the
  engine API and MCP tools; it does not re-implement them.
- A general-purpose coding agent platform. The crew serves video production for the owner's channels.
- Auto-publishing publicly. Public/scheduled release always needs the owner's explicit yes.

Anti-goals (a failure even if it technically runs)
- Output that is "good enough as a demo". Every shipped video passes the quality gates in section 8, or it is not shipped.
- Silent fallback to a different brain, cloud, or mock (PanelFlow's local-first rule). Any fallback is declared in the agent's
  profile and visible in the trail.
- Agents downloading models, spending money past a budget, merging code, or publishing without the owner's approval.
- A frontier model reading the whole PanelFlow manual on every call.
- Per-story hand-tuned prompts. The system writes prompts through the shot director and prompt composer; fixes must be generic.

## 3. Constraints (inherited, non-negotiable)

- Rules in `AGENTS.md`: verify on real data; generic fixes only; rights gate stays (UNKNOWN refused, no Content-ID evasion);
  uploads are PRIVATE by default; "made for kids" is the owner's declaration; model downloads need approval with exact file,
  size and source; never commit secrets; do not commit unrelated dirty files.
- Local-first: Ollama `qwen3.5:9b`, ComfyUI on the RTX 5060 Ti 16 GB. GPU jobs are held back when VRAM is not free (existing job
  manager). The crew must schedule through the existing `JobManager`, not around it.
- One engine (:8765) and one MCP server (`scripts/run_mcp_server.py`, profiles). Do not add a second server.
- Art workflows: HiDream default, Z-Image alternative, only through `ArtEngine`. Licences of HiDream's text encoders and of
  Z-Image were not checked: the Compliance step must raise this with the owner before monetised use.
- Python 3.14 venv; `google.antigravity` already imports there (checked 2026-11-20). The SDK is alpha (0.1.24) and may change.

## 4. Approaches considered (owner chose C)

- **A. Official Antigravity SDK only.** Supported, per-use cost, Gemini-only, needs an API key; ignores the owner's Claude and
  subscription access.
- **B. `agy` CLI only.** Uses the Antigravity subscription (Claude Opus/Sonnet 4.6, Gemini 3.8 Flash, GPT-OSS 120B available today);
  terms-of-use for wrapping `agy` are disputed on consumer plans, shares quota with interactive use, slower per call.
- **C. Provider-agnostic brain (chosen).** Each agent has a profile naming a backend: Antigravity SDK (Gemini key, Vertex),
  `agy` subprocess (subscription), the existing AI gateway (OpenRouter, Groq, free-LLM APIs, Anthropic/OpenAI keys, any
  OpenAI-compatible endpoint) or Ollama. Costs: more plumbing up front. Gains: no lock-in, no single point of failure, the owner
  controls cost per role.

## 5. Architecture

New package `engine/studio_team/` exposed as `/api/team/*`, a slim MCP facade, and a desktop "Team" screen. Existing creative
agents (`engine/creative/`) become the story department inside it.

### 5.1 Brain layer
- `BrainProfile` per agent (and optional per-channel override): ordered backend list, model, effort, tier, max tokens per call,
  budget, `allow_fallback` entries listed explicitly, data-sharing flag (may this agent's prompts leave the machine).
- Backends: `sdk` (google.antigravity, `LocalAgentConfig`, Gemini key or Vertex), `agy` (non-interactive `agy -p` with
  `--output-format json|stream-json`, `--json-schema`, `--model`, `--effort`; unmodified binary under the owner's own login;
  never extract or copy tokens; behind a switch the owner turns on after reading Google's terms), `gateway` (extends the existing
  `engine/ai_gateway` adapters; add a generic OpenAI-compatible custom provider), `ollama`.
- **Tiers:** T0 deterministic code (no model), T1 local/cheap (qwen3.5:9b, Gemini Flash, GPT-OSS), T2 mid, T3 frontier
  (Claude Opus/Sonnet, Gemini Pro). Each agent declares a default tier; the router may escalate one step on defined triggers
  (judge disagreement, repeated failure, schema invalid after N tries) and records why.
- Token ledger: every call records agent, backend, model, tokens in/out, cost estimate, brief id. Budget per brief and per
  provider; exceeding it creates an inbox approval, never a silent spend.
- Provider settings: API + desktop screen to add/edit/test providers and keys, pick models, set per-agent profiles. Keys are
  referenced, never stored in git (use the existing `credential_ref` idea; storage mechanism is the builder's call, constraint:
  not plaintext in the repo, not in logs).

### 5.2 The Atlas (what agents know about PanelFlow)
A machine-readable catalog agents *retrieve from* on demand. Entries cover every capability: image models and edit/inpaint/matting,
video models and chains (H3 family, FastH3 modes, Wan 2.1/Wan Animate 2, chain start/continue/stitch), TTS/voices, music (ACE-Step),
SFX/foley, audio mix and mastering, watermark removal, ChronoFlow timeline/colour/fusion, reels tools, anime review, inspectors
(image, temporal, anatomy, judges), YouTube packaging and upload.
Each entry: what it does, when to choose it over alternatives, inputs/outputs, cost (VRAM, time), licence/commercial status,
measured quality and known failure modes, fix recipes, owning agent, the exact API/MCP calls, and last-verified date.
- Sources: generated from `workflow_registry.json`, the MCP tool registry, `docs/*.md`, and `.claude/skills/*` so it cannot drift,
  plus hand-written **decision guides** ("which image model for which shot", "which video route for talking vs action vs long
  continuity", "when to use inpaint vs redraw") seeded from the docs' measured results.
- Served through retrieval (`atlas.ask(question, role)` returns only the relevant entries) so prompts stay small.
- **Playbooks:** when a recipe succeeds on real data and passes the gates, it is saved (inputs, settings, result, cost). Repeat
  jobs start from a proven playbook instead of re-deciding with a model.
- Freshness: a check compares the Atlas with the registry/tool list/git head and flags drift; the Engineer owns repair.

### 5.3 The crew
Each agent: role, owned tools, default tier, Atlas sections it must know, who it hands off to, who it asks when stuck.

| Agent | Job | Default tier |
|---|---|---|
| Producer | Takes the owner's brief for a channel, builds the work order (stages, dependencies, deadlines, budget), assigns, tracks, runs the escalation ladder, assembles the inbox card. Only agent that talks to the manager. | T2 (T3 for hard planning) |
| Director | Story, script, shot plan, pacing for the channel's format (wraps the Showrunner/Novelist/Critic/Cinematographer/Prompt Compiler agents and the shot director). | T2 |
| Image Artist | Chooses image model/workflow per shot (HiDream, Z-Image, H3-Image edit, inpaint, matting), composes via `ArtEngine`, keeps style/character consistency. | T1 + deterministic rules |
| Animator | Chooses video route per shot (FastH3 modes, H3 turbo, Wan, chains, upscale), manages continuity between clips, GPU scheduling. | T1/T2 |
| Voice & Audio | Narration/voices, dialogue, music, SFX/foley, cue sheet, ducking, loudness, stems (audio-studio-production skill, ChronoFlow audio tools). | T1 |
| Editor | Assembles the timeline (ChronoFlow/NLE, reels tools), cuts, captions, colour, watermark removal where lawful, thumbnail and cover cut-downs, render profiles. | T1 |
| Quality Reviewer | Independent of the makers. Runs the gates in section 8 using the inspector, anatomy/text checks, two-judge cross-check, audio QA, sync checks; returns pass/fail with evidence and which agent must redo what. | T1 judges + T3 on disputes |
| Compliance & Publisher | Rights gate, licence status of every model/music/asset used, YouTube policy checklist, packaging (title, description, tags, thumbnail), private upload after approval. | T2 |
| Engineer | Finds PanelFlow defects (from failed gates, repeated escalations, Atlas drift), reproduces them, writes a fix and tests on its own git branch, proposes it. Never merges. | T3 |

Specialist agents may be added later through the existing `AgentForge`, registered with a profile and Atlas sections.

### 5.4 Collaboration and escalation
- Durable message bus in the app database: typed messages `task`, `result`, `question`, `handoff`, `escalation`, `alert`, each
  linked to a work order and stage. Agents address each other by role; the Producer sees all of it.
- Work orders are graphs of stages run as `JobManager` jobs (rehydrated after restart), so a crash or restart never loses a brief.
- **Escalation ladder** for any failure: (1) retry with changed settings from the Atlas fix recipe, (2) try the alternative recipe
  the decision guide names, (3) ask the relevant peer (e.g. Editor asks Image Artist for a redraw), (4) Producer re-plans,
  (5) one T3 consult, (6) inbox item for the manager. Each rung is logged with the reason. Defects in PanelFlow itself also go to
  the Engineer.
- Every question to a model is built from the Atlas retrieval plus the stage's data, not from free-form chat history.

### 5.5 Token economy (the point of the crew)
1. T0 first: anything a function can decide (resolution, loudness, file checks, licence status) uses no model.
2. T1 for the bulk work; T3 is reserved for: the Producer's plan for a new brief type, creative direction sign-off, disputed
   quality verdicts, stuck escalations (rung 5), and Engineer fixes.
3. Retrieval (Atlas) and Playbooks instead of re-reading manuals or re-deriving recipes.
4. Outside frontier clients (Claude Code, Antigravity) see a **slim MCP profile `manager`** (about 8 tools: `team_submit_brief`,
   `team_status`, `team_inbox`, `team_approve`, `team_reject`, `team_ask_atlas`, `team_providers`, `team_guide`) instead of 96
   tools, and `team_guide` returns a short operating manual. The existing profiles stay for people who want direct control.
5. The ledger reports frontier-tier share and tokens per finished video; the first release records a baseline (the same brief
   done the old way with a frontier model driving the 96 tools) so the saving is measured, not assumed.
6. Which role can safely run on a cheap model is **measured** (same stage, tier A vs tier B, compared by the gates), and the
   default tiers in section 5.3 are replaced by measured ones. Until measured they are hypotheses.

## 6. Supervision interfaces

One state, three doors: the desktop **Team** screen, the MCP `manager` profile (Claude Code / Antigravity), and `/api/team/*`.
- Inbox approval kinds: finished video, model download (exact file, size, source), code fix (diff + test result), spend over
  budget, public/scheduled publish, "made for kids" declaration, licence question.
- Desktop screen sections: Inbox, Briefs (stage board per work order), Agents (profile, last activity, brain, cost), Providers
  (add key/endpoint, test, choose models), Budget & tokens, Atlas (browse, freshness), Channels.
- Channels: a channel profile holds look (stickman/flat/side), format targets, voice and music policy, upload rules, default
  privacy (private), and per-channel brain overrides; builds on `youtube_channels.json`.

## 7. Self-improvement (Engineer)
- Triggers: a gate fails twice for the same cause, an escalation reaches the Engineer, Atlas drift, the owner asks.
- Works in a separate git worktree/branch, writes a failing test first, makes a generic fix, runs the unit suite, attaches real
  output (pictures/audio/video) when the fix concerns media, and posts a code-fix inbox item. The owner merges.
- Forbidden for the Engineer: edits to secrets, rights gate, owner rules in `AGENTS.md`, publishing code paths' privacy default,
  provider keys; any model download (asks instead).
- Fixes and their evidence are listed in a ledger the agents also read, so the same mistake is not re-made.

## 8. Quality bar ("publishable")
A video leaves the crew only if all gates pass or the owner explicitly overrides one with a recorded reason.
- Pictures: inspector + anatomy (zoomed tiles, listed hands) + stray-text check; style/character consistency against the channel
  profile; no thumbnail-only judging.
- Motion: temporal/identity checks, no invented speech, continuity across chained clips.
- Audio: narration clarity, loudness to target (YouTube-appropriate integrated LUFS), true-peak limit, ducking under voice,
  no clipping; every effect and track has a recorded source and licence.
- Edit: picture/narration sync, caption accuracy, pacing and hook in the first seconds, correct render profile, end-to-end
  watch of the final file by sampled frames and audio checks.
- Packaging: title/thumbnail pair, description, tags, chapters where relevant.
- Compliance: rights gate; model and asset licences cleared for monetisation (open item: HiDream text encoders, Z-Image);
  YouTube policy review (reused/mass-produced content, disclosure of realistic synthetic media, music rights) against the
  *current* policy text, which the Compliance agent fetches and cites rather than recalls from memory.
- The Quality Reviewer reports what it did **not** verify. No agent grades its own output.

## 9. Delivery in phases (each ends with a real video the owner watches)
- **P1 Foundation and one real channel.** First step (owner decision 2026-11-20): carry out the approved fix list from
  `docs/quality_inspector/AUDIT_2026-11-20.md` (CPU stage recall, inpaint tile-name bug, fail-open behaviour) so the picture gate
  is trustworthy before anything ships; the uncommitted inspector work in the tree is reviewed and committed as part of that.
  Then: Brain layer + provider settings, Atlas v1 (generated + decision guides for image,
  video, audio, edit), message bus + work orders, Producer, Director, Image Artist, Animator, Voice & Audio, Editor, Quality
  Reviewer, Compliance & Publisher (private upload), `manager` MCP profile, Team screen (Inbox, Briefs, Agents, Providers). Proven on
  one stickman Short end to end for the existing channel, with the token ledger and baseline.
- **P2 Long-form and more formats.** Original-story long videos, flat and side animation channel profiles, H3 chains, measured tier
  defaults per role.
- **P3 Engineer and self-improvement.** Branch/worktree fixes, ledger, Atlas drift repair.
- **P4 Scale.** More channels, playbook mining, cost tuning, outside-agent plug-in packaging.
Phase scope can move; the rule that each phase is verified on real output cannot.

## 10. What is not verified yet (risks)
- Whether `agy` may be wrapped by a program on a consumer plan: sources conflict, owner must read Google's current terms.
- No Gemini API key is configured yet (owner will create one); SDK is alpha.
- Cheap-model quality per role is a hypothesis until the A/B in 5.5(6) is run on real stages.
- The 9B local judge is noisy: gates must use agreement between independent witnesses and deterministic rules.
- Desktop UI has not been opened in a real window before (listed in `AGENTS.md` as not done): the Team screen needs a real-window check.

## 11. Left to the builder
Package layout and names, database tables, credential storage mechanism, message schemas, retrieval method for the Atlas (keyword,
embedding, or both), UI component structure, the exact policy/gate thresholds (proposed from measured results in the docs, tuned on
real runs), test strategy, and ordering inside each phase.

## 12. Calls made after the builder review (my calls, owner please check)

1. **What an agent is.** An agent = role profile + system prompt + tool allowlist + brain profile. The Studio Team runtime owns
   the tool loop for `gateway` and `ollama` brains (models without native function calling, such as qwen3.5:9b, use a constrained
   JSON "action" protocol that the runtime validates and executes against engine API tools). The `sdk` backend may use the SDK's own
   loop with the same allowlist; `agy` is one structured turn per call (`--json-schema`). The existing creative agents are wrapped
   as the Director's tools, not rewritten.
2. **Work-order graphs are templates, not free planning.** Each brief type (Short, long-form story, anime review, ...) has a fixed
   stage template that the Producer only parameterises (channel, length, style, budget). A model plans freely only for a brief type
   that has no template yet, and the result is validated and saved as a new template after the owner approves it. This keeps the
   token cost low and the behaviour testable.
3. **P1 stages.** P1 drives the existing `tools/reels/` pipeline, but splits `make_reel.py` into callable stages (concept,
   narration, music, pictures, animation, assembly, captions, thumbnail) so each belongs to one agent and each can be checked and
   redone alone. The split must keep the current reel output identical (verified on a real reel before and after).
4. **Gates in P1.** Gates with no implementation today are built in P1: loudness/true-peak QA, narration-picture sync and caption
   accuracy check, sampled-frame final watch, and the YouTube policy checklist (fetched live and cited). Any gate that cannot run
   is reported as "not verified" and blocks the approval card from being marked ready (the owner can override with a reason).
   See open question A on the inspector.
5. **Engineer safety is enforced by tooling, not instruction.** Worktree-only checkout, path denylist (secrets, `AGENTS.md`,
   rights gate, privacy defaults, credentials), no merge/push tool, no network credentials. Until P3, Atlas drift is handled by
   regenerating the generated parts automatically and flagging hand-written decision guides to the owner.
6. **Channels.** One owner, many channels. `channel_id` is on every table (work orders, ledger, playbooks, budgets, brain
   overrides). Playbooks are keyed by channel with an optional shared pool the owner can enable; the mistakes/fix ledger is shared
   across channels because fixes are generic.
7. **Data sharing defaults.** Local-only by default. An agent may use a cloud brain only when the owner enables it for that agent;
   rights-gated third-party material (anime frames, manga pages) never goes to a cloud brain; original-story text may; pictures go to a
   cloud vision judge only if the owner turns that on per agent. The ledger stores sizes and hashes, not prompt text, for cloud calls.
8. **Baseline.** Estimated from existing Claude Code session transcripts for comparable past work (for example the viral reels
   batch), labelled "estimated"; no extra frontier spend is made just to create a baseline. After P1 the ledger gives real
   numbers for the crew side. A like-for-like frontier run is optional and only on the owner's say.

## 13. Owner decisions (2026-11-20)

9. **Inspector first.** The inspector fix list is the first step of P1 (see section 9).
10. **Approvals over MCP.** The owner chose that Claude Code (MCP `manager` profile) can approve inbox items, not only the desktop
    app. Safeguards I added (my call): every approval records its source (`desktop` or `mcp:<client>`) and who/what triggered it;
    risky kinds (model download, spend over budget, code-fix merge, public/scheduled publish, "made for kids") are flagged so that
    the client's own per-call permission prompt stays on for them (docs tell the owner not to put those calls on an auto-allow
    list); a public/scheduled publish or a "made for kids" answer is refused unless the call carries the owner's explicit words in
    an `owner_statement` field, which is logged. An agent in the crew can never call approve; only an outside client acting for the
    owner or the desktop UI can.
