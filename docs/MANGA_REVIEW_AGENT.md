# Manga chapter review videos — agent mode

For turning one manga/manhua chapter into a narrated review video when an
**AI coding agent** drives the run. The headless PanelFlow app pipeline is
unchanged (it still uses the local vision/LLM models); this is the fast path
used only by agents. Tool: `tools/manga_review.py`.

## Why agent mode is faster

The old agent run sent every page to the local 9B vision model
(~25 s/page × 41 ≈ 17 min) and then asked the same model to write the script
(~2 min), with a noisy judge to check it. In agent mode the agent reads the
page images itself, writes the evidence (`agent_analysis.jsonl`) and the
script (`agent_script.json`) directly, and a **deterministic** checker
verifies the script against that evidence — no model round-trips at all.

## Workflow

1. **Acquire** the chapter pages (site-dependent; for JS sites capture the
   rendered DOM/network images in a real browser — direct downloads of
   session-bound CDN tokens return 403). Stitch slices into `strip.png`;
   detect full-width gutter bands for panel crops (`panel_bands.json`).
2. **Agent reads every page image** and writes `agent_analysis.jsonl`:
   per page, `panels` (what/where/who/mood) and `texts` (exact bubble,
   caption and SFX text in reading order). Promo/credit pages are marked
   as non-story.
3. **Agent writes `agent_script.json`** — 16 beats bound to crop ids:
   hook, title, recap beats, critique, verdict (last segment holds the
   score, e.g. "7.5 out of 10") + CTA. Paraphrase dialogue; never quote
   long lines verbatim (keeps the video commentary-led, not a re-upload
   of the chapter text).
4. **Fact-check (deterministic, no LLM):**
   `python tools/manga_review.py check --workspace <dir>`
   Reuses Layer 1 from `engine/anime/review/factcheck.py`: invented proper
   names, kinship words, and numbers must literally occur in the evidence
   (the verdict segment is exempt for the score). Fix every FAIL by editing
   the script text — never by weakening the checker.
5. **Voice + render:**
   `python tools/manga_review.py build --workspace <dir> --voice <voice>`
   - **Unique voice per video (required argument).** Stock voices (e.g.
     Kokoro `am_michael`) are identical across thousands of faceless
     channels and risk YouTube reused-content demonetization. Use a
     Qwen3-TTS reference voice (`engine/narration/runtime/audio.py
     Qwen3Tts`, voices in `voices.available()` — e.g.
     `marcus_male_cinematic`) chosen for this video/channel, synthesized
     in one batch session. No silent fallback to another engine: if
     Qwen3-TTS fails, it fails loudly.
   - **Tall panels scroll.** Crop height > 700 px (at 800 px wide source):
     the panel is scaled to full 1920 width and the 16:9 window pans
     top → bottom over the segment, so the viewer sees the whole panel at
     readable size. ≤ 500 px: cover-crop. Between: blurred pillarbox.
   - Captions burned in + `review.srt`; BGM at −24 dB; final master
     loudnorm to −16 LUFS / −1.5 dBTP (measured and printed).
6. **Verify on the real file**: probe frame count == duration × 30,
   extract frames at segment starts/middles (including mid-scroll frames
   of tall panels) and look at them, check loudness printout.
7. **Publish safety**: output stays local with a `source.json` rights
   record (`COMMENTARY_REVIEW` basis, owner-requested). `visibility_default`
   in `youtube_package.json` is PRIVATE — the owner confirms the rights
   basis before any upload.

## Reference run

Gatekeeper Of The Boundless World Ch.1 (`output/gatekeeper_ch1/`):
41 pages agent-read, `agent_analysis.jsonl` + `agent_script.json` written
by the agent, deterministic check clean, voiced with
`marcus_male_cinematic`, tall panels (finale page, corridor page,
communication-plan page) scroll full-width.
