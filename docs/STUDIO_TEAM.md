# Studio Team: the brain layer

Design and decisions: `docs/superpowers/specs/2026-11-20-studio-team-agents-design.md` (sections 5.1, 12, 13).
Code: `engine/studio_team/` (brains) and `engine/api/routers/team.py` (settings API under `/api/team`).

## What it is

Every agent in the Studio Team crew gets its model calls from one place, the **brain router**. The router decides which model
may be used, whether the material is allowed to leave this PC, what happens when a model fails, and writes one line per attempt
into a **ledger** (tokens, time, cost, which model). No agent talks to a model directly. Nothing is mocked: if no brain works,
the call fails with a clear reason instead of returning a made-up answer.

## The nine roles and their default brains

Producer, Director, Image Artist, Animator, Voice and Audio, Editor, Quality Reviewer, Compliance and Publisher, Engineer.
All nine start on the **same local brain: Ollama `qwen3.5:9b` on this PC**, with cloud off and no escalation. Only the "tier"
label differs (Producer, Director and Compliance are T2, Engineer is T3, the others T1); it matters for the ledger and for later
escalation rules ("tier" is just a strength label: T0 no model at all, T1 small or cheap, T2 mid, T3 the strongest, "frontier"). You change a role's brain with `PUT /api/team/profiles/{role}`.

## Adding a provider and a key

A provider is any service that speaks the OpenAI chat format (OpenRouter, LM Studio, Groq, ...); the engine calls this kind a
"gateway". Register it, then put it in a role's profile.

Every call to the engine needs the engine's access token in the `X-PanelFlow-Token` header. The token is the text inside the file
`.engine_token` in the project folder (the launcher creates it), or the value of the `PANELFLOW_ENGINE_TOKEN` environment variable.
Put the real token where `<TOKEN>` stands below and a real key where `PLACEHOLDER-KEY` stands.

In Command Prompt (cmd.exe):

```
curl -X PUT http://127.0.0.1:8765/api/team/providers/openrouter ^
  -H "X-PanelFlow-Token: <TOKEN>" -H "Content-Type: application/json" ^
  -d "{\"kind\":\"openrouter\",\"endpoint\":\"https://openrouter.ai/api/v1\",\"models\":[\"some/model\"],\"api_key\":\"PLACEHOLDER-KEY\"}"
curl -X POST -H "X-PanelFlow-Token: <TOKEN>" http://127.0.0.1:8765/api/team/providers/openrouter/test
```

In PowerShell, use `curl.exe` (plain `curl` there is a different command). Save the JSON in a file first, for example `body.json`
holding `{"kind":"openrouter","endpoint":"https://openrouter.ai/api/v1","models":["some/model"],"api_key":"PLACEHOLDER-KEY"}`, then:

```
curl.exe -X PUT http://127.0.0.1:8765/api/team/providers/openrouter -H "X-PanelFlow-Token: <TOKEN>" -H "Content-Type: application/json" -d "@body.json"
curl.exe -X POST -H "X-PanelFlow-Token: <TOKEN>" http://127.0.0.1:8765/api/team/providers/openrouter/test
```

Delete `body.json` afterwards, since it holds the key in plain text.

Other calls: `GET /api/team/providers`, `DELETE /api/team/providers/{id}`, `GET /api/team/profiles` (all nine roles),
`GET /api/team/profiles/{role}` and `PUT /api/team/profiles/{role}` (one role at a time; there is no call that replaces the whole
list), `GET/PUT /api/team/settings` (the AGY switch), `GET /api/team/ledger/summary`. **Keys are write-only**: you can send one
in, but no call ever returns it (you only see `has_key: true`). They are stored encrypted with Windows DPAPI (the encryption
Windows itself offers to each user account), so the file only opens for your Windows user on this PC.
A key is only sent over https, or to this computer.

## The Gemini key for the Antigravity SDK backend

The SDK backend (a role whose brain is `sdk`) does not use a provider. It has **its own key slot**, set with its own calls, so it
can never collide with a gateway provider (even one you name `gemini`). In Command Prompt:

```
curl -X PUT http://127.0.0.1:8765/api/team/sdk-key ^
  -H "X-PanelFlow-Token: <TOKEN>" -H "Content-Type: application/json" ^
  -d "{\"api_key\":\"PLACEHOLDER-KEY\"}"
curl -H "X-PanelFlow-Token: <TOKEN>" http://127.0.0.1:8765/api/team/sdk-key
```

The second call answers `{"has_key": true}` and nothing else. In PowerShell save `{"api_key":"PLACEHOLDER-KEY"}` as `body.json`,
use `curl.exe -X PUT ... -d "@body.json"` as above, and delete the file afterwards. The key must be plain printable characters
without spaces. `DELETE /api/team/sdk-key` removes it. **Deleting a provider never removes the SDK key**, and removing the SDK key
never touches a provider's key.

## Cloud rules, in plain words

- Cloud brains are **off by default**. A role may use one only if its profile says `allow_cloud: true`.
- A request that is marked **rights-gated** (anime frames, manga pages) is never sent to a cloud brain, even if the role allows cloud:
  the router skips cloud targets for it. **Nothing marks requests yet**; the crew will do that in a later plan, so today this
  protection exists in the router but no caller switches it on.
- `local` means **this computer only** (`localhost`, `127.0.0.1`, `::1`). Marking a LAN address as `local` is refused.
- `lan_trusted` (a machine on your home network you trust) exists in the store, but you **cannot set it through the API yet**.
- Changing a provider's **address requires entering its key again**, so a saved key can never follow a new host.

## Fallback and escalation

If a brain fails, the router tries the next one **in that role's own profile list**, never one it invents. Escalation (asking a
stronger brain, with a written reason) uses only the profile's own escalation list. Every attempt, success, failure or skip, is
recorded, and the result says which brain was passed over first, so a quiet downgrade is visible.

## The ledger

One row per attempt: role, brain, tier, tokens in and out, time, cost, ok or error, and for the prompt only a **hash and the
length, never the text** (nor system text, keys or answers). Errors are stored in a short sanitised form. When a call is an
escalation, the row also keeps the **escalation reason**: a short label written by the caller (at most 255 characters), never
prompt text. The summary (`/api/team/ledger/summary`) gives calls, tokens, cost and `frontier_share`: the tokens of **cloud calls
at tier T3** divided by all tokens, so it is 0 when everything ran on this PC, even for a T3 role on the local brain.

## Not built or limited on purpose

- The **`agy` backend** runs Google's `agy` program (your Antigravity subscription login) once per call. It is built but
  **switched off**: turn it on with `PUT /api/team/settings` `{"agy_enabled": true}` only after you have read Google's terms
  (the forum answers conflict on whether wrapping `agy` in another program is allowed on a personal plan). While off, an `agy`
  target fails with "agy backend is switched off" and the router moves on to the next target in the profile. Each call runs in an
  empty temporary folder, in plan mode with the sandbox on, so it cannot edit your files. Measured on this PC (agy 1.5.10):
  about **16,000 input tokens of subscription quota for even a tiny request** (agy adds its own long instructions) and 13 to 26
  seconds per call, so use it for a few high-value steps, not for many small ones. agy also keeps its own conversation history
  under your user profile (`.gemini/antigravity`), and that history contains the prompt text. Prompts over 20,000 characters are refused.
  Not verified: a long task, `--effort`, and a Claude model through `agy`.
- The **SDK backend** (Google's Antigravity library, reached with a Gemini key) **ships with all tools switched off** (the model can only answer, never touch files or run commands) and an
  **empty price table**, so SDK calls are recorded with cost 0.
- **Dollar budgets (`budget_usd`) do not work for any brain yet.** The router can enforce a budget, but no backend reports a price:
  gateway calls (OpenRouter and the like) and SDK calls are all recorded with cost 0, and local Ollama is free. A budget would
  therefore never stop anything, so `PUT /api/team/profiles/{role}` **refuses** a `budget_usd` with an error until prices exist
  (a price table is added to a backend). Use `max_tokens` to limit a role for now. A profile file that already holds a budget
  still loads.

## Measured on this PC (2026-11-20, `tools/studio_team/brain_smoke.py`)

The smoke script sends one tiny request (`{"ok": true}` as structured JSON) for each role through the real router to the real
Ollama, in a throwaway data folder so your real keys and database are untouched (`--use-real-config` is the only way to use them).
Result: **9 of 9 roles answered correctly, about 8.2 s each**.

The catch is that `qwen3.5:9b` is a thinking model: for a 10-token answer it spent **556 output tokens** (19 in) on thinking. The
backend refuses an empty or cut-off answer instead of passing it on, so the token limit matters. Measured with `--max-tokens`:
256 and 512 fail ("empty completion, finish_reason=length"); **1024, 2048 (the default), 4096 and 8192 all work**, same 556 tokens,
about 8.4 s. The default of 2048 is therefore fine for tiny requests, but a real task that makes the model think longer needs
more room, so expect to raise `max_tokens` on roles that do long work. A single request can now ask for more room than its profile
(`BrainRequest.max_tokens`; empty means the profile's value), which the agent runtime uses for tool-loop steps.

## Not verified yet

- No real SDK call (no Gemini key exists; the live test is skipped).
- No real gateway provider (OpenRouter and similar) called with a real key.
- No desktop screen for any of this; it is API only.
- The engine on `:8765` was not exercised: the smoke script and tests build the services directly. The `curl` lines above
  follow the code but were not run against a live engine.
- Escalation, budgets and the cloud gate are covered by unit tests only, not by real cloud calls.

## The Atlas (what the agents know about PanelFlow)

Code: `engine/studio_team/atlas/`. Spec: section 5.2. Plan: `docs/superpowers/plans/2026-11-20-studio-team-03-atlas.md`.

The Atlas is a searchable catalog of what PanelFlow can do. An agent does not carry the manual in its prompt; it **asks** and gets back
the three or four entries that matter (about 1,500-3,000 characters), each with its source file, so every claim can be checked.

What is in it (477 entries on 2026-11-20): every workflow in `engine/comfyui/workflow_registry.json` (29), every MCP tool (153, with
the API call behind it), the API routes of the watermark, inspector and YouTube routers (24), the chapters of the project docs and
skills (265) and **six decision guides** written by hand in `engine/studio_team/atlas/guides/` (which image model, which video route,
inpaint or redraw, music with ducking, watermark removal, YouTube upload). A guide may only state what a doc already measured: each line
carries `[src: file | exact words]` and the build **refuses** a guide whose words are not found in that file. What nobody measured is
written "Not measured". HiDream's text encoders and Z-Image are written as **not checked for monetised use**; the Atlas never calls them cleared.

How to use it:

```bash
.venv\Scripts\python.exe tools/studio_team/atlas.py build
.venv\Scripts\python.exe tools/studio_team/atlas.py ask "how do I remove a watermark" --role editor
.venv\Scripts\python.exe tools/studio_team/atlas.py check
```

- `build` writes `<app data>/atlas/atlas.json` (nothing goes into the repo). Rebuild after the registry, the tools or the docs change.
- `check` compares the built Atlas with the registry, the MCP tool list, the routers and the source files (exit code 1 = drift, with the list of what changed). A new commit alone is only a note, not drift.
- API (read-only): `GET /api/team/atlas/ask?q=...&role=...&k=4` and `GET /api/team/atlas/status`. MCP: `panelflow_team_ask_atlas` (in the default profile, not in `creative` or `chronoflow`).
- Search is plain keyword scoring (BM25) in Python: no model, no network, no cost. Entries owned by the asking role rank higher, guides rank first, retired models rank last.

Limits of v1: nothing reads the Atlas automatically; an agent reads it only when it chooses to call its `atlas_ask` tool (Plan D, see "Collaboration core" below); there are no playbooks (saved recipes that worked) yet;
the doc entries are verbatim chapters, so a long chapter can answer a question only roughly; it knows nothing that is not in the registry, the tools, the allow-listed docs or the guides.

## Collaboration core (Plan D, 2026-11-20)

Code only, no screen yet. Everything is in `engine/studio_team/`; tests are `tests/unit/studio_team/test_team_core_*.py`.

- **Agents** (`agents.py`): the nine roles, each with a short system prompt, a tool allowlist, who it hands work to and whom it asks
  when stuck. Today every role has the same three tools: `atlas_ask` (look up how PanelFlow does something), `send_message`
  (talk to another role) and `read_inbox`; the Producer and Engineer also have `atlas_status`. The tools that actually make pictures,
  audio and video are added by the next plans.
- **Tool loop** (`runtime.py`, `AgentRuntime.run`): the model answers with one JSON object per step, either "use this tool with these
  arguments" or "final answer". The runtime checks the tool is on that agent's list and the arguments fit, cuts long tool output,
  and stops after 8 steps (or after two bad replies in a row). Every model call goes through the brain router, so the cloud rules,
  the ledger and the rights rule still apply (material marked rights-gated never reaches a cloud brain). Limit: for a Gemini SDK or
  `agy` brain the runtime still does one call per step; the SDK's own tool loop is not used.
- **Message bus** (`bus.py`): typed notes between roles (task, result, question, handoff, escalation, alert), kept in the app
  database, linked to a work order and stage. A role reads only its own inbox; the Producer can read everything. Logs never contain
  the message text.
- **Work orders** (`workorders.py`): a brief type has a fixed stage template; the Producer only fills in channel, length, style and
  budget. One template exists, `short_stickman` (concept, narration, pictures, music, animation, assembly, review, packaging). The
  stages run as one job in the existing job manager, so after a restart the job is rebuilt, stages already finished are not run
  again, and a stage that was running or failed runs again. The stage handlers are fakes (`noop`) until Plan F.
- **Escalation ladder** (`ladder.py`): when a stage fails: retry with a changed setting from the Atlas fix recipe, then the
  alternative recipe, then ask a peer, then the Producer re-plans, then ONE consult of a stronger model, then an item for you. Every
  rung is written to the bus with its reason. What each rung does is injected; the real recipes arrive with Plan F, so today the running job's ladder has no hooks: a failing stage ends as an inbox item and the job shows "stopped for review". Only the class name of a stage's error is stored; text appears only when a handler raises `StageError` on purpose.
- **Approvals** (`approvals.py`): the items that wait for you: `finished_video`, `model_download` (file, size and source required),
  `code_fix`, `spend_over_budget`, `public_publish`, `made_for_kids`, `licence_question`, and `stuck_stage` (added: the ladder's last
  step needs a kind). **A crew agent can never approve**: no agent has such a tool and none can be registered; a decision is only
  accepted from the desktop app or an outside client (`mcp:<name>`), never from a role name; and it is refused while an agent's tool is
  running. Publishing publicly (approving it) and the made-for-kids answer (approve or reject) are refused unless you give your own
  words in `owner_statement` (at least 10 characters; note the client that decides also writes this text, so it is a speed bump, not proof). Risky kinds are flagged `requires_human_prompt` so the outside client keeps asking you before each call.
  There is no HTTP or MCP door for approvals yet (Plan G).

Measured on this PC with `tools/studio_team/runtime_smoke.py` (real Ollama `qwen3.5:9b`, real `atlas_ask`, throwaway data folder):
two tasks, both ended with a final answer, the JSON protocol held on every one of the 4 model calls (about 2 to 4 s each once the
model is loaded; the first call after idle took 30 s). The Image Artist looked the image workflow up in the Atlas and answered
correctly (HiDream default, Z-Image alternative); the Editor sent a real message to the Image Artist (in a first run it sent the same message twice; the tool result now says "delivered; do not send it again" and the second run sent it once, n=2 runs). Not verified: long tasks,
more than 3 steps, the other seven roles, a cloud brain, the ladder or a work order with real handlers, a restart of a live engine.


## Gates (Plan E, 2026-11-20)

Code only, no screen yet: `engine/studio_team/gates/`, tests `tests/unit/studio_team/test_team_gates_*.py`. A gate only MEASURES a finished video and returns one
result: pass, fail or **not verified** (a check that could not run is never a pass), the numbers it measured, which role must redo what, and a plain list of what it did not check.

- **Loudness** (`loudness.py`): integrated LUFS, loudness range, true peak and clipping from the file with ffmpeg. Target -14 LUFS and -1.0 dBTP come from the existing mastering code (`engine/audio/studio/master.py`).
  Our own rules (not YouTube's): within 1.5 LU of the target, no run of full-scale samples, music at least 4 dB lower under the voice. Ducking needs the voice and music stems; a video with music but no stems is "not verified".
- **Final watch** (`watch.py`): size, duration and pixel format against a render profile (Short 1080x1920, landscape 1080p), audio present, picture/audio length gap, black picture, frozen picture and long silence over the WHOLE file, then 6 full-size frames sent through the existing
  picture inspector (never thumbnails). Fade-in/out black at the edges (up to 1.5 s) is allowed. The stray-text check is skipped on final frames when captions are burned in (they are legitimate text).
- **Sync and captions** (`sync.py`): caption file (.srt or the reels' .ass) order, overlap, reading speed; caption words against the narration script; scene timing (voice inside its picture); and, only when asked, caption text and timing against what is spoken, using the repo's offline Whisper. Each missing input is listed as not verified.
- **YouTube policy** (`policy.py`): four items, each tied to a YouTube Help page that is fetched live; the gate cites url, fetch date and a verbatim snippet of at most 12 words, and keeps a 24-hour cache of snippets only (`policy_cache.json`). It does not judge policy: it checks that the video's declared facts (original content added, realistic synthetic media and its disclosure, every audio source recorded, YOUR made-for-kids answer) exist and agree. A failed fetch, a changed page or a missing declaration is "not verified".
- **Aggregator** (`aggregate.py`): `run_gates(VideoSpec)` runs the four gates; verdict is `ready` only if all pass. `submit_for_approval` files a pending `finished_video` card with a `ready` flag and the per-gate summary. A card that is not ready cannot be approved. You (desktop or an outside MCP client, never an agent) can accept open gates with `ApprovalStore.record_override(card, gates, reason, source=...)` (reason of at least 10 characters, recorded on the card); that is the only way a not-ready card becomes ready. Nothing calls the gates automatically yet (Plan F wires them into stages, Plan G adds the door).

Measured on this PC: the real Short `output/reels/_READY_TO_UPLOAD/01_one_percent.mp4` (1080x1920, 31.8 s): -15.9 LUFS, -1.2 dBTP, no clipping (loudness FAILS our -14 +-1.5 rule, so the owner's existing reels sit below the YouTube target), final watch passes (4 frames through the real inspector, no black/frozen/silence), captions match the spoken words 90 % with the captions 0.35 s early, policy items cited live (2 of 4 not verified for lack of declarations). A deliberately bad file (+24 dB sine: -0.9 LUFS, +0.2 dBTP, 19,940 clipped runs; 3 s black, 5 s frozen) fails with those numbers.
Not verified: the inspector's recall on real final frames (its own audit says gated recall was 2 of 4), ducking on a real reel (stems not time-aligned to the mix), scene timing on a real work order, whether the -14 +-1.5 tolerance is the right bar for the owner's channel.

## Shorts crew (Plan F, 2026-11-20)
A work order of template `short_stickman` now runs real stages. Plan it with `engine.studio_team.shorts.parameterise_real(channel_id, length_s, style, budget_usd, spec_slug)`; the reel itself is still an entry of `tools/reels/specs.py` (a Director that writes new specs is not built).
- **Stages** (`engine/studio_team/shorts/stages.py`, each one role, each callable and redoable alone): concept (Director: spec check), narration + music (Voice and Audio), pictures (Image Artist), animation (Animator), assembly (Editor: video, mix, captions, loudness render, cover if the reel has a plan), review (Quality Reviewer: the four gates), packaging (Compliance and Publisher: writes `package.json`, privacy private, `upload: not done`). Finished files are never redone; a failed stage can be run again alone.
- **make_reel.py** keeps its command line; every stage is also a function (`do_narration`, `do_music`, `do_pictures`, `do_animation`, `do_assembly`, `do_captions`, `do_thumbnail`, `check_spec`). Checked on the real reel r01: captions, mix and every video frame are byte-identical before and after the split.
- **Role tools** (read only): `reel_status`, `reel_spec_check`, `reel_gate_report`.
- **Ladder hooks** (`shorts/hooks.py`): fix recipes (a small table, cites the Atlas entry), alternative recipes (other picture workflow, other clip mode, another music take), peer ask (the role in `ask_when_stuck`), Producer re-plan, frontier consult. Every offer passes an allow-list (`shorts/settings.py`): only `img_wf`, `clip_mode`, `seed_bump` and a few review settings, with fixed value sets; model text can never become an argument.
- **Review stage**: gates run on the real file with real data (scene timing, `.ass` captions, music flag). Declarations are not typed in by an agent: made-for-kids comes only from a DECIDED `made_for_kids` card (approve = made for kids, reject = not; answered in your own words; no card or a pending card = not verified); music/voice rights stay FALSE until you set `licence_checked_by_owner: true` per file in `audio_sources.json` (the pipeline cannot know the licence of a model's output); the synthetic-media disclosure counts as NOT VERIFIED until the upload step records it (Plan G); the freeze limit is planned by the owner (`parameterise_real(freeze_limit_s=...)`), never offered by a model; a retry with changed picture/clip settings redraws every picture of the reel (no mixed models); after you answer the made-for-kids card or tick licences, run `shorts.rereview(slug=, channel_id=, work_order_id=)` to get a fresh card. A failed verdict is a result, not an error: the card is filed pending with the redo list.
- **Carry-overs done**: freeze limit is now `RenderProfile.freeze_limit_s` (setting `freeze_limit_s` on the review stage; stills-only videos need a longer one); an inspector PASS that came from CPU stages only, or with rules skipped, counts as not verified. NOT done: `ArtEngine.auto_repair` in `engine/comfyui/art.py` still accepts an inpainted picture without reading `publishable` (file left untouched on instruction); the crew never asks for auto_repair, but other callers can.
- Run it: `.venv\Scripts\python.exe tools/studio_team/shorts_smoke.py [slug]` (isolated; copies a finished reel, no GPU model; nothing is uploaded).
Measured on this PC (r01 copy, real ffmpeg, real inspector with Ollama, live policy pages): all 8 stages done, 353 s (mostly the vision check); verdict FAILED for the right reasons: loudness -15.9 LUFS vs -14 +-1.5, rights declared not compliant (licences not ticked), made-for-kids unanswered; final watch passed; captions-vs-speech not verified (Whisper off). Two pending cards filed (`made_for_kids`, `finished_video`).
Not verified: a full GPU run of a new Short (narration, pictures, music, animation stages only skip existing files in the smoke run; their real handlers call the same tested functions but were not driven through a work order), the peer-ask / re-plan rungs with a live model (tested with fakes), `thumbs.py` through the handler, a live engine restart of the queued job, `enqueue_work_order` (nothing calls it; Plan G).

## Manager surface (Plan G, 2026-11-21)
One state, three doors: the **Team screen** in the desktop app, the MCP `manager` profile for Claude Code, and the HTTP API under `/api/team/` (code: `engine/api/routers/team_manager.py`, `engine/studio_team/manager/`).

**The Team screen** (dock entry "Team", route `/team`; code `apps/desktop/src/features/team/`). Start the engine as usual, then the desktop app (or `cd apps/desktop && npm run dev` and open the Team entry in a browser). Sections:
- *Inbox*: every card the crew needs you to decide. Pick one to read its evidence (gate results with the numbers, what to redo, the licence list). Approve, Reject, or Redo from a chosen stage. A finished video that did not pass every gate cannot be approved until you accept each open gate with a reason ("Accept this gate"; the reason is saved on the card). A licence question, a made-for-kids card or a public release asks for your own words first; the buttons stay off until you have typed them.
- *Briefs*: type a topic (and optional direction) and send it to the crew; the stage board shows each stage, who owns it, tries and errors. A finished brief offers "Upload as private…", with a confirmation. Nothing here can publish.
- *Agents*: the nine roles, their brain (local model or provider), calls, tokens, cost, last activity.
- *Providers*: add a provider and key (write-only: the field is a password box, cleared after saving, and the list only says "key stored"), test it, and choose the brain per role. A cloud brain lets that role's prompts leave this computer.
- *Budget & tokens*: totals, frontier share, tokens per finished video, per role, and the estimated baseline.

**Claude Code as manager.** Add the server with only the manager tools (8 small tools instead of ~150):
```
claude mcp add panelflow-manager -- E:\VIJAY SEKAR\PanelFlow Studio\.venv\Scripts\python.exe E:\VIJAY SEKAR\PanelFlow Studio\scripts\run_mcp_server.py --profile manager
```
Tools: `panelflow_team_guide` (a short manual: read it once), `panelflow_team_status`, `panelflow_team_submit_brief`, `panelflow_team_inbox`, `panelflow_team_approve`, `panelflow_team_reject`, `panelflow_team_ask_atlas`, `panelflow_team_providers`. The engine must be running. Ask Claude Code "submit a brief for my channel about X, then tell me what is waiting in the inbox".
**Do not put `panelflow_team_approve` or `panelflow_team_reject` on an auto-allow list.** Keep Claude Code's own permission prompt on for them. Every decision records its source (`desktop` or `mcp:<client name>`); a licence answer, a made-for-kids answer or a public release is refused unless the call carries your own words in `owner_statement` (Claude Code must ask you and pass what you said). A crew agent can never decide: its tool calls carry a marker the API refuses, and no approval tool exists for it.

**Compliance and Publisher** (`engine/studio_team/shorts/publisher.py`). After review, the packaging stage lists every model used with its licence status and files a **licence question** card while any is not cleared. Today none is cleared: Z-Image Turbo and HiDream's text encoders are *unchecked*, MiniMax H3-Image excludes the US/EU/UK/South Korea, H3 video and Qwen3-TTS (voice clone) are *not recorded*, ACE-Step is MIT but not confirmed by you, qwen3.5:9b is *not recorded*. The finished-video card cannot be approved, and the video cannot be uploaded, while that question is open; approving it means *you* read the licences (write it in your own words); rejecting it blocks the upload. The stage also writes a cover (the first picture with the hook title; a hand-planned `thumbs.py` cover wins when one exists), title, description (with the AI disclosure line), tags and `package.json`.
**Private upload** (`POST /api/team/briefs/{id}/upload-private`, button in Briefs): only when the latest finished-video card is approved, your made-for-kids answer exists, the licence question is approved, the video file is the one that was reviewed (checksum), and it was not uploaded before. It is always PRIVATE, never scheduled, synthetic-media disclosure on, made-for-kids as you answered. Going public is a separate decision you make on YouTube.

**Briefs and the Director.** A brief is a topic text, not a spec: the concept stage's Director (local qwen3.5:9b, fixed JSON schema, one retry) writes the five-scene reel spec; the spec is checked by the pipeline's own `check_spec` and saved under `<app data>/shorts_specs/`. The Director never sets the voice file, music prompt or slug.

**Not built**: per-channel brain overrides (the channel profile holds look, formats, voice and music policy and a private-only privacy default), saving a licence clearance across videos (you are asked once per video), an Atlas browser in the screen, public/scheduled release.

**First real Shorts through the crew (2026-11-21, brief "Where do lost socks go?", isolated engine on port 8766, real Ollama, Qwen3-TTS, Z-Image Turbo, FastH3 turbo4, ACE-Step, ffmpeg; nothing uploaded).** Files: `output/studio_team_run/b4cc9ab_where_do_lost_socks_go/` (first run) and `output/studio_team_run/b63abce_where_do_lost_socks_go/` (second run, after the Director fixes), each with the `.mp4`, `gate_report.json`, `package.json`.
- Run 1 (19.9 s, 1080x1920): the Director's pictures drew a literal camera on a tripod and a second person (film words and a repeated character sheet in its prompt): fixed. Loudness -15.7 LUFS (fails -14 +-1.5). Run 2 (18.5 s): one character, socks, no camera; -14.9 LUFS, -1.4 dBTP, no clipping; captions matched the speech (Whisper) = pass; a few invented logo-like marks on objects in the last picture; the final-picture inspector did not run (MemoryError) = not verified; ducking not verified; policy gate failed/not verified because licences are not ticked and made-for-kids is unanswered. Both finished-video cards are pending and NOT ready; the licence question (5 models unchecked) and made-for-kids cards wait for you.
- Ledger for run 2 plus run 1's Director calls: 43 local brain calls, 19,931 tokens in, 24,033 out, $0, frontier share 0.0 %; about 22,000 tokens per finished Short (all local qwen3.5:9b; the Director's script takes about 7,000 because the model thinks a long time). Estimated baseline (old way, frontier): about 55,000 fresh tokens per reel plus about 2.4 million re-read context tokens (see `engine/studio_team/manager/baseline.json`; labelled estimated).
- Problems met honestly: the PC's memory (Windows commit limit 69.9 GB) was full because other jobs held ComfyUI (25-31 GB), Ollama (9.6 GB) and an idle ACE-Step daemon (16 GB). Result: Qwen3-TTS failed to load (3 tries), ComfyUI "hostbuf read failed" twice, ACE-Step's daemon segfaulted while loading (4 tries), Ollama failed to load once. Each escalated through the real ladder to the inbox; I retried with the new Redo door after unloading models (ComfyUI `/free`, Ollama keep_alive 0, stopping the idle ACE-Step daemon). A live engine restart rehydrated the queued job once; the second restart marked its job FAILED (retry used up) and left the order "running": fixed as an "orphan" case.
- Not verified: the Team screen was opened in the built-in browser pane against the live engine (Inbox with gate evidence, Providers, Briefs rendered), but Approve/Reject buttons were not clicked on real cards; no upload was done (needs your explicit yes); frame-by-frame review was by me at 5 sampled frames per run, audio by loudness numbers and not by ear.
