---
name: manhua-review-editing
description: Exact Manga Explained-style manhua/manhwa review editing — blurred current-panel background (no watermark), whole panels inset in a center column (never fullscreen scroll), fades through the background between panels, slow Ken Burns zooms and detail punch-ins, no burned captions, gapless 214-237 wpm narration at -14 LUFS. Use when rendering manhua/manhwa chapter review or recap videos in PanelFlow (tools/manhua_editor_agent.py --style ref, tools/voice_qa_agent.py).
---

# Manhua Review Editing (reference-exact)

Evidence base: frame analysis of Manga Explained's "I Can Evolve Infinitely
Through Training" (8:20 h compilation; intro 0-180 s + steady section at
1800-1980 s sampled frame-by-frame) measured 2026-12-15, plus the measured
narration pattern in the `narration-recap-studio` skill (same channel:
214-237 wpm, median 10-11 word sentences, -14 LUFS, gapless voice).
Local sample check: intro 180 s = 692 words = 231 wpm, median segment
9 words, line 1 = title contrast + number.

## Visual grammar (exact)

- **Canvas:** 1920x1080. The background is whatever panel is playing:
  the current panel enlarged to cover the frame, strongly blurred and
  slightly darkened, changing with every shot. No watermark anywhere
  (owner direction 2026-12-16, superseding the earlier permanent branded
  night-sky background).
- **Panels are inset, never fullscreen.** Each manhua panel sits in a
  centered column about 700 px wide (36% of frame width), fitted whole
  (height <= 1000 px, aspect preserved). The blurred-panel background is always
  visible on both sides. No cover-crop fullscreen panels, no pillarbox
  blur of the panel itself (the background IS the pillar).
- **No top/bottom margin gaps, no square panels (owner rule, remembered
  2026-12-16).** Panels fill the FULL frame height (1080 px, flush 0 px
  top/bottom) and are top-anchored at y=0 — never centred with margin
  space left above/below, and never letterboxed into a square-ish column.
  Short/wide panels (wide detail crops) scale UP to fill the height
  (width-capped ~1560 px so the background still shows on both sides,
  nothing cropped) instead of fitting by width into a square.
- **Never include cover/title/credit pages (owner rule, 2026-12-16).**
  The cover page is removed from the video entirely — start on the first
  STORY panel and put the hook line over it. Going forward, no segment
  may use a cover, title, credit or scanlator page as its picture.
- **Whole panels, not page slices.** Show complete panels scaled to fit
  the column. Tall multi-panel page crops are split by the editor into
  per-beat sub-panels (see cuts); a long strip is never scrolled.
- **Transitions fade through the background:** panel fades out over
  ~0.6 s (background shows), next panel fades in over ~0.6 s. No hard
  cuts between panels, no slide/wipe effects.
- **Motion is slow Ken Burns only:** gentle push-in zoom 1.00 -> ~1.07
  across the shot. Opener may reveal: start at 1.3x on the focal region
  and zoom out to fit over the first ~3 s. No vertical scrolling of page
  scans; scroll is reserved for in-panel journey beats only, and even
  then the whole panel stays in the column (fit + slow pan <= 15% height).
- **Detail punch-ins:** for emphasis beats (eyes, object, system text),
  cut/fade to a zoomed crop of that region inside the same column for
  1-3 beats, then back or onward. Never crop text/system cards into
  unreadability — system-card text stays whole-panel inset.
- **Cut cadence:** intro montage ~1 shot per 8 s; steady narration
  1 panel per 1-2 short lines (roughly every 3-6 s at 214-237 wpm).
  Hold reaction/reveal panels longer; pass title/credit cards fast by
  telling their meaning (never dwell on scanlator/credit pages).
- **No burned-in captions.** The narration carries 100% of the story;
  panels may be cropped/rotated and bubbles unreadable. Ship an .srt
  sidecar for accessibility instead of burning text.
- **Framing guardrails:** faces stay in frame (bias zooms/crops to the
  subject's vertical position); never slice through speech bubbles at
  shot edges; never start every shot at a page top. Sub‑segment slices
  may only cut at detected gutters (dark **or** light near‑uniform rows);
  if no gutter sits near a beat boundary, merge beats instead of slicing
  through a panel (measured: proportional slicing cut artwork on
  ~75–90% of slices before this rule). Merge slices thinner than ~1/3
  of the crop into a neighbour — thin slices are bubble‑only strips and
  leftover‑space frames; every shot must show a substantial illustration
  (owner review 2026‑12‑16).

## Narration grammar (from narration-recap-studio, applied here)

- Hook first line: title contrast restated with a number, or cold-open
  mid-action. Never scene-setting ("In a world...").
- POV follows the source (third person here: "he" + name re-anchoring —
  name the actor constantly; no bare pronouns across character changes).
- Sentence lock: median 10-11 words, >=70% of sentences <= 15 words,
  chained short declaratives (Then / Suddenly / But). Questions 2-8%,
  answered next line. Dialogue paraphrased, not performed (rare quote
  punchline only).
- Numbers carry the telling (ranks, counts, durations from evidence;
  never invented).
- No intro/outro/CTA/recap inside narration; end mid-action on an
  unresolved threat. World rules land in the first ~6 lines.
- Voice: gapless, 214-237 wpm delivered (measure words/voiced seconds on
  the final audio), inter-line pause <= 250 ms, -14.0 +/- 0.5 LUFS,
  true peak <= -1.0 dBTP, zero silences > 0.5 s. One narrator voice.

## PanelFlow implementation

- Editor: `tools/manhua_editor_agent.py --style ref` renders this grammar:
  blurred current-panel background (no watermark asset), per-beat
  sub-segments split at ~11-word boundaries snapped to panel gaps
  (panel slices assigned in order), alpha fades through the background,
  slow zoom/reveal motion, detail punch-ins from the edit plan's
  `focus` regions, no burned subtitles, music bed -18 dB under
  narration, final master -16 LUFS (tool standard) with sidecar SRT
  written from the script timeline.
- Voice: `tools/voice_qa_agent.py` must pass before render (transcribe
  every line, sim >= 0.98 after allowed-variant normalization, auto-fix
  failures by regeneration). Registered voice refs live in
  `%LOCALAPPDATA%/PanelFlow Studio/voice_references/` (id = file stem).
- Shot plan (`edit_plan.json`): per segment choose `hero` (reveal/push
  whole panel), `inset` (whole panel, slow push), `detail` (focus crop
  punch-in), `scroll` (in-column partial pan, rare beats only).

## QA gate (run on the real file, never from script text alone)

- Frames: extract start/mid/end frames per shot type; confirm bg visible
  on both sides, panel whole or intentionally punched-in, no face/bubble
  slicing, no cover/credit pages as segments.
- Audio: transcribe the assembled narration; delivered pace 200-240 wpm;
  -16 LUFS video master (voice lines -14), TP <= -1.0 dBTP; no silence
  > 0.5 s except flagged holds.
- Script: median 9-13 words/sentence, >=70% <= 15 words, questions
  2-8%, facts/numbers only from the analysis evidence, hook in line 1,
  ending mid-action with no summary/CTA.
- Eyes-free test: muted-blind narration alone must make clear who did
  what, where, and why it matters.

## Pitfalls (seen in earlier renders — do not repeat)

- Scrolling every crop top-to-bottom fullscreen (the stock build).
- Showing cover/credit/scanlator pages as story segments.
- Center-cropping hero shots so faces leave the frame.
- Detail-cropping text/system cards into unreadability.
- Burning captions over faces in hero/detail shots.
- Shipping lines that were never transcribed back and checked.
- Centring panels with margin gaps above/below, or width-fitting short
  panels into a square (owner rule: fill the height flush, top-anchor y=0).
- Including the cover/title/credit page as a segment (owner rule: start
  on the first story panel; carry the hook over it).
- A permanent branded/watermarked background unrelated to the playing
  panel (owner rule: background = blurred current panel, no watermark).
